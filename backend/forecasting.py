"""Auditable pre-match forecasts over canonical results and feature snapshots."""

import argparse
import json
from pathlib import Path

from backend.baselines import FrequencyBaseline, PoissonBaseline, result_rows, training_rows
from backend.canonical import CanonicalStore, stable_id
from backend.config import DEFAULT_SETTINGS, load_config
from backend.evaluation import TrainingTransform
from backend.features import build_fixture_features
from backend.metrics import validate_probabilities
from backend.leakage import audit_forecast
from backend.temporal import DataError, utc_timestamp

VERSION = 'forecast-tracking-v1'
MODELS = {'frequency': FrequencyBaseline, 'poisson': PoissonBaseline}


def create_forecast(store, fixture_id, forecast_at, *, model='poisson', retrospective=False,
                    recorded_at=None, window=5, min_train=30):
    if model not in MODELS:
        raise DataError('Model must be frequency or poisson')
    if type(min_train) is not int or min_train < 1:
        raise DataError('min_train must be a positive integer')
    features = build_fixture_features(store, fixture_id, forecast_at, window=window,
                                      retrospective=retrospective, recorded_at=recorded_at)
    known = None if retrospective else features['forecast_at']
    fixture = store.get('fixture', fixture_id, known_at=known, recorded_at=recorded_at)['data']
    if fixture['status'] in ('cancelled', 'abandoned', 'in_progress') or (
            fixture['status'] == 'completed' and not retrospective):
        raise DataError('Target is no longer an eligible pre-match fixture')
    rows = result_rows(store, features['competition_id'], known_at=known, recorded_at=recorded_at)
    train = training_rows(rows, features['forecast_at'], retrospective=retrospective)
    if len(train) < min_train:
        raise DataError(f'Need at least {min_train} eligible training matches; found {len(train)}')
    transform = TrainingTransform().fit(train, features['forecast_at'][:10])
    fitted = MODELS[model]().fit(transform.apply(train))
    prediction = fitted.predict({'competition_id': features['competition_id'],
                'home': fixture['home_club_id'], 'away': fixture['away_club_id'], 'neutral': fixture['neutral_site']})
    return {'tracking_version': VERSION, 'fixture_id': fixture_id,
            'forecast_at': features['forecast_at'],
            'data_cutoff': features['history_through'] + 'T23:59:59Z',
            'feature_version': features['version'], 'model_version': prediction['model_version'],
            'dataset_id': stable_id('training', train), 'transform': transform.snapshot(),
            'confidence': max(prediction['probabilities'].values()),
            'confidence_method': 'maximum_outcome_probability_not_calibrated_certainty',
            'prediction': prediction, 'features': features,
            'training_evidence': [{'fixture_id': r['fixture_id'], 'fixture_version': r['fixture_version'],
                                   'result_id': r['result_id'], 'result_version': r['result_version'],
                                   'date': r['date']} for r in train]}


def save_forecast(store, forecast):
    audit_forecast(store, forecast)
    prediction = forecast['prediction']
    p = prediction['probabilities']
    validate_probabilities(p)
    forecast_at = utc_timestamp(forecast['forecast_at'])
    cutoff = utc_timestamp(forecast['data_cutoff'])
    if cutoff >= forecast_at:
        raise DataError('Forecast data cutoff must precede forecast time')
    identifier = stable_id('forecast', forecast)
    goals = prediction['expected_goals'] or {}
    explanation = {key: value for key, value in forecast.items() if key != 'prediction'}
    explanation['prediction'] = prediction
    store.put('prediction', {'id': identifier, 'fixture_id': forecast['fixture_id'],
              'forecast_at': forecast_at, 'data_cutoff': cutoff, 'model_version': forecast['model_version'],
              'feature_version': forecast['feature_version'], 'target': 'regular_time',
              'home_probability': p['home'], 'draw_probability': p['draw'], 'away_probability': p['away'],
              'expected_home_goals': goals.get('home'), 'expected_away_goals': goals.get('away'),
              'confidence': forecast['confidence'], 'explanation_json': explanation},
              {'provider': 'results-baseline', 'source': forecast['dataset_id'], 'version': VERSION},
              event_at=forecast_at, first_known_at=forecast_at)
    return identifier


def revise_forecast(store, original_id, forecast, reason):
    original = store.get('prediction', original_id)
    if not original or original['data']['fixture_id'] != forecast['fixture_id']:
        raise DataError('Revision must reference a forecast for the same fixture')
    if utc_timestamp(forecast['forecast_at']) <= original['data']['forecast_at']:
        raise DataError('Revised forecast time must be later than its parent')
    if not isinstance(reason, str) or not reason.strip():
        raise DataError('Forecast revision needs a reason')
    with store.transaction():
        revised_id = save_forecast(store, forecast)
        event_id = stable_id('forecast-revision', original_id, revised_id)
        store.put('event', {'id': event_id, 'fixture_id': forecast['fixture_id'],
                  'event_type': 'forecast_revision', 'occurred_at': forecast['forecast_at'],
                  'timestamp_precision': 'timestamp',
                  'details_json': {'original_forecast_id': original_id, 'revised_forecast_id': revised_id,
                                   'reason': reason}},
                  {'provider': 'results-baseline', 'source': revised_id, 'version': VERSION},
                  first_known_at=forecast['forecast_at'])
    return revised_id


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--fixture', required=True)
    parser.add_argument('--forecast-at', required=True)
    parser.add_argument('--model', choices=MODELS, default='poisson')
    parser.add_argument('--retrospective', action='store_true')
    parser.add_argument('--recorded-at')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            forecast = create_forecast(store, args.fixture, args.forecast_at, model=args.model,
                                       retrospective=args.retrospective, recorded_at=args.recorded_at)
            if args.save:
                forecast['id'] = save_forecast(store, forecast)
        print(json.dumps(forecast, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Forecast error: {exc}\n')


if __name__ == '__main__':
    main()
