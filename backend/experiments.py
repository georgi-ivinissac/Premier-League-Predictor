"""Frozen chronological train/validation comparisons with reserved final tests."""
from backend.baselines import FrequencyBaseline, PoissonBaseline
from backend.evaluation import chronological_split
from backend.metrics import evaluate
from backend.models import MODEL_TYPES
from backend.conditions import validate_context_weights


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
