"""Deterministic train-only transforms and contextual probability models."""
import math
import warnings
import numpy as np
from sklearn.linear_model import LogisticRegression, PoissonRegressor
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.exceptions import ConvergenceWarning
from threadpoolctl import threadpool_limits

from backend.baselines import OUTCOMES, outcome, poisson_probabilities
from backend.canonical import stable_id
from backend.temporal import DataError

VERSION = 'context-models-v1'


class NumericTransform:
    def fit(self, rows, before, groups):
        if not rows or any(r['date'] >= before for r in rows):
            raise DataError('Fit requires strictly earlier training rows')
        self.columns = sorted(k for k in rows[0]['features'] if k.split('.')[0] in groups)
        if not self.columns or any(set(r['features']) != set(rows[0]['features']) for r in rows):
            raise DataError('Require a consistent nonempty feature schema')
        self.parameters = {}
        for key in self.columns:
            values = [r['features'][key] for r in rows if r['features'][key] is not None]
            if any(type(v) not in (int, float) or not math.isfinite(v) for v in values):
                raise DataError('Nonfinite training features')
            median = float(np.median(values)) if values else 0.0
            filled = [median if r['features'][key] is None else r['features'][key] for r in rows]
            self.parameters[key] = dict(median=median, mean=float(np.mean(filled)), scale=float(np.std(filled)) or 1)
        self.before = before
        self.training_id = stable_id('training', rows)
        return self

    def apply(self, rows):
        output = []
        for row in rows:
            values = []
            for key in self.columns:
                if key not in row['features']:
                    raise DataError('Prediction feature schema mismatch')
                value = row['features'][key]
                p = self.parameters[key]
                if value is None:
                    value = p['median']
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise DataError('Nonfinite prediction features')
                values.append((value-p['mean'])/p['scale'])
            output.append(values)
        return np.asarray(output)

    def snapshot(self):
        return dict(version='numeric-transform-v1', fit_before=self.before, training_id=self.training_id,
                    columns=self.columns, parameters=self.parameters, all_missing_policy='zero with explicit missing indicator')


class ContextModel:
    kind = 'logistic'

    def estimator(self):
        return LogisticRegression(C=1, max_iter=1000, random_state=0)

    def fit(self, rows, before, groups=('results', 'tactical', 'rating', 'condition')):
        if len(rows) < 30 or set(outcome(r['home_goals'], r['away_goals']) for r in rows) != set(OUTCOMES):
            raise DataError('Context models need at least 30 rows and all three outcomes')
        if len({r['competition_id'] for r in rows}) != 1:
            raise DataError('Fit each competition independently')
        self.transform = NumericTransform().fit(rows, before, groups)
        self.groups, self.competition_id, self.sample_size = tuple(groups), rows[0]['competition_id'], len(rows)
        self.model = self.estimator()
        with threadpool_limits(limits=1), warnings.catch_warnings():
            warnings.simplefilter('error', ConvergenceWarning)
            self.model.fit(self.transform.apply(rows), [outcome(r['home_goals'],r['away_goals']) for r in rows])
        self.version = VERSION + ':' + self.kind + ':' + '+'.join(groups)
        self.id = stable_id('model', self.version, self.transform.snapshot(), self.model.get_params())
        return self

    def predict_many(self, rows):
        if any(r['competition_id'] != self.competition_id for r in rows):
            raise DataError('Prediction competition mismatch')
        with threadpool_limits(limits=1):
            probabilities = self.model.predict_proba(self.transform.apply(rows))
        return [dict(probabilities={k:float(values[list(self.model.classes_).index(k)]) for k in OUTCOMES},
                     expected_goals=None, model_version=self.version, model_id=self.id, sample_size=self.sample_size,
                     flags=[], explanation=dict(groups=self.groups, transform=self.transform.snapshot()))
                for values in probabilities]


class GradientModel(ContextModel):
    kind = 'gradient'

    def estimator(self):
        # No random validation subset or early stopping across temporal boundaries.
        return HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=7, l2_regularization=1,
                                               learning_rate=.05, early_stopping=False, random_state=0)


class CalibratedGoalModel(ContextModel):
    kind = 'calibrated_goals'

    def fit(self, rows, before, groups=('results','tactical','rating','condition')):
        if len(rows) < 60 or any(r['date'] >= before for r in rows):
            raise DataError('Calibrated goals need 60 prior rows for an inner chronological calibration holdout')
        if len({r['competition_id'] for r in rows}) != 1:
            raise DataError('Fit each competition independently')
        ordered=sorted(rows,key=lambda r:(r['date'],r['fixture_id']))
        calibration_start=ordered[int(.8*len(ordered))]['date']
        fitting=[r for r in ordered if r['date'] < calibration_start]
        calibration=[r for r in ordered if r['date'] >= calibration_start]
        if len(fitting)<30 or len(calibration)<10:
            raise DataError('Insufficient disjoint inner fitting and calibration days')
        self.transform=NumericTransform().fit(fitting,calibration_start,groups)
        self.groups,self.competition_id,self.sample_size=tuple(groups),rows[0]['competition_id'],len(fitting)
        self.goals={}
        with threadpool_limits(limits=1), warnings.catch_warnings():
            warnings.simplefilter('error',ConvergenceWarning)
            for side in ('home','away'):
                if sum(r[side+'_goals'] for r in fitting)==0:
                    raise DataError('Goal regression needs observed scoring')
                self.goals[side]=PoissonRegressor(alpha=1,max_iter=1000).fit(
                    self.transform.apply(fitting),[r[side+'_goals'] for r in fitting])
            raw={side:np.clip(model.predict(self.transform.apply(calibration)),.05,10)
                 for side,model in self.goals.items()}
        self.scales={side:float(np.clip(sum(r[side+'_goals'] for r in calibration)/sum(values),.5,2))
                     for side,values in raw.items()}
        probabilities=[poisson_probabilities(float(np.clip(h*self.scales['home'],.05,10)),
                                              float(np.clip(a*self.scales['away'],.05,10)))
                       for h,a in zip(raw['home'],raw['away'])]
        def loss(temperature):
            return sum(-math.log(max(1e-15,self.temper(p,temperature)[outcome(r['home_goals'],r['away_goals'])]))
                       for r,p in zip(calibration,probabilities))/len(calibration)
        self.temperature=min((.7,1.,1.4,2.),key=lambda t:(loss(t),abs(t-1),t))
        self.calibration=dict(start=calibration_start,end=max(r['date'] for r in calibration),
                              sample_size=len(calibration),dataset_id=stable_id('calibration',calibration),
                              goal_scales=self.scales,temperature=self.temperature,
                              method='held-out goal mean scaling and probability temperature')
        self.version=VERSION+':'+self.kind+':'+ '+'.join(groups)
        self.id=stable_id('model',self.version,self.transform.snapshot(),self.calibration)
        return self

    @staticmethod
    def temper(p,temperature):
        values={k:max(p[k],1e-15)**(1/temperature) for k in OUTCOMES}
        return {k:v/sum(values.values()) for k,v in values.items()}

    def predict_many(self,rows):
        if any(r['competition_id']!=self.competition_id for r in rows):
            raise DataError('Prediction competition mismatch')
        with threadpool_limits(limits=1):
            goals={side:np.clip(model.predict(self.transform.apply(rows))*self.scales[side],.05,10)
                   for side,model in self.goals.items()}
        output=[]
        for home,away in zip(goals['home'],goals['away']):
            output.append(dict(probabilities=self.temper(poisson_probabilities(float(home),float(away)),self.temperature),
                               expected_goals=dict(home=float(home),away=float(away)),model_version=self.version,
                               model_id=self.id,sample_size=self.sample_size,flags=[],
                               explanation=dict(calibration=self.calibration,transform=self.transform.snapshot())))
        return output


MODEL_TYPES = {'logistic': ContextModel, 'gradient': GradientModel, 'calibrated_goals': CalibratedGoalModel}
