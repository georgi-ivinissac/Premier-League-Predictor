"""Deterministic train-only transforms and contextual probability models."""
import math
import warnings
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.exceptions import ConvergenceWarning
from threadpoolctl import threadpool_limits

from backend.baselines import OUTCOMES, outcome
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


MODEL_TYPES = {'logistic': ContextModel, 'gradient': GradientModel}
