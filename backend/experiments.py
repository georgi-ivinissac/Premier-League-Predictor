"""Frozen chronological train/validation comparisons with reserved final tests."""
from backend.baselines import FrequencyBaseline, PoissonBaseline
from backend.evaluation import chronological_split
from backend.metrics import evaluate
from backend.models import MODEL_TYPES
from backend.conditions import validate_context_weights
from backend.baselines import outcome
from backend.temporal import DataError
import math


def forecast_rows(model, rows, partition):
    predictions = model.predict_many(rows) if hasattr(model, 'predict_many') else [model.predict(r) for r in rows]
    return [dict(fixture_id=r['fixture_id'], date=r['date'], partition=partition,
                 prediction=p, actual={'home':r['home_goals'],'away':r['away_goals']},
                 metadata=r.get('metadata', {}), features=r['features']) for r,p in zip(rows,predictions)]


def compare_models(rows, validation_start, test_start, test_end=None, candidates=('logistic',)):
    split = chronological_split(rows, validation_start, test_start, test_end)
    train, validation = split['parts']['train'], split['parts']['validation']
    validate_context_weights(train, validation_start+'T00:00:00Z')
    fitted = {'frequency':FrequencyBaseline().fit(train), 'poisson':PoissonBaseline().fit(train)}
    unsupported = {}
    for name in candidates:
        try:
            fitted[name] = MODEL_TYPES[name]().fit(train, validation_start)
        except ValueError as exc:
            unsupported[name] = str(exc)
    forecasts = {name:forecast_rows(model, validation, 'validation') for name,model in fitted.items()}
    report = dict(split=split['boundaries'], policy='frozen train-only models; final test reserved until selection',
                  training_size=len(train), validation={k:evaluate(v) for k,v in forecasts.items()}, unsupported=unsupported)
    return dict(report=report, models=fitted, validation_forecasts=forecasts, split=split)


def feature_contributions(run):
    train=run['split']['parts']['train']
    validation=run['split']['parts']['validation']
    before=run['split']['boundaries']['validation_start']
    variants={'results':('results',),'results+tactical':('results','tactical'),
              'results+rating':('results','rating'),'results+condition':('results','condition'),
              'all':('results','tactical','rating','condition')}
    fitted,forecasts={},{}
    for name,groups in variants.items():
        try:
            model=MODEL_TYPES['logistic']().fit(train,before,groups)
            fitted[name]=model
            forecasts[name]=forecast_rows(model,validation,'validation')
        except DataError as exc:
            return dict(status='unavailable',reason=str(exc))
    base=forecasts['results']
    report={}
    for name,fs in forecasts.items():
        deltas=[-math.log(max(1e-15,f['prediction']['probabilities'][outcome(f['actual']['home'],f['actual']['away'])]))
                +math.log(max(1e-15,b['prediction']['probabilities'][outcome(b['actual']['home'],b['actual']['away'])]))
                for f,b in zip(fs,base)]
        mean=sum(deltas)/len(deltas)
        se=math.sqrt(sum((d-mean)**2 for d in deltas)/(len(deltas)-1)/len(deltas)) if len(deltas)>1 else None
        groups=variants[name]
        supported={g:sum(any(v is not None and not k.endswith('.missing') and k.startswith(g+'.')
                             for k,v in r['features'].items()) for r in validation) for g in groups}
        report[name]=dict(metrics=evaluate(fs),log_loss_delta_vs_results=mean,
                          paired_delta_interval_95=[mean-1.96*se,mean+1.96*se] if se is not None else None,
                          supported_fixture_counts=supported,
                          uncertainty='descriptive paired standard error; serial match dependence not modeled')
    return dict(status='measured_on_validation',variants=report,
                interpretation='negative delta favors added groups; absent coverage cannot establish contribution')


def select_model(validation_metrics):
    eligible={name:metrics for name,metrics in validation_metrics.items()
              if metrics['sample_size'] and metrics['log_loss'] is not None and metrics['brier_score'] is not None}
    if not eligible or len({m['sample_size'] for m in eligible.values()})!=1:
        raise DataError('Select on nonempty equally covered validation results')
    if any(not math.isfinite(m[key]) for m in eligible.values() for key in ('log_loss','brier_score')):
        raise DataError('Selection metrics must be finite')
    chosen=min(eligible,key=lambda name:(eligible[name]['log_loss'],eligible[name]['brier_score'],name))
    return dict(selected=chosen,policy='validation log loss then Brier then stable model name',
                validation_metrics=eligible[chosen],test_used_for_selection=False)


def confirm_final_test(run):
    selection=select_model(run['report']['validation'])
    rows=run['split']['parts']['test']
    chosen=selection['selected']
    selected=forecast_rows(run['models'][chosen],rows,'test')
    benchmarks={name:evaluate(forecast_rows(run['models'][name],rows,'test')) for name in ('frequency','poisson')}
    return dict(selection=selection,selected_model=chosen,metrics=evaluate(selected),forecasts=selected,
                benchmarks=benchmarks,test_dataset_id=__import__('backend.canonical',fromlist=['stable_id']).stable_id('test',rows),
                policy='selection frozen before test predictions; no tuning or promotion using test results')
