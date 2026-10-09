"""Chronological evaluation contracts for results-only baselines."""

import math

from backend.canonical import stable_id
from backend.baselines import FrequencyBaseline, PoissonBaseline, result_rows, training_rows
from backend.temporal import DataError, iso_date

VERSION = 'chronological-evaluation-v1'


class TrainingTransform:
    """Freeze identity goal transforms or optional numeric scaling on train only."""
    version = 'training-transform-v1'

    def fit(self, rows, before, columns=()):
        self.before = iso_date(before)
        if not rows or any(r['date'] >= self.before for r in rows):
            raise DataError('Transform fitting requires nonempty strictly earlier training data')
        self.columns = tuple(columns)
        self.training_id = stable_id('training', rows)
        self.parameters = {}
        for column in columns:
            values = [r['features'][column] for r in rows]
            if any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in values):
                raise DataError('Transform values must be finite numeric features')
            mean = sum(values) / len(values)
            scale = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) or 1.0
            self.parameters[column] = {'mean': mean, 'scale': scale}
        return self

    def apply(self, rows):
        transformed = []
        for row in rows:
            features = dict(row.get('features', {}))
            for column, param in self.parameters.items():
                value = features[column]
                if not isinstance(value, (int, float)) or not math.isfinite(value):
                    raise DataError('Transform values must be finite numeric features')
                features[column] = (value - param['mean']) / param['scale']
            transformed.append({**row, **({'features': features} if self.columns else {})})
        return transformed

    def snapshot(self):
        return {'version': self.version, 'fit_before': self.before,
                'training_id': self.training_id, 'parameters': self.parameters,
                'method': 'standard_scaling' if self.columns else 'identity_regular_goals'}


def chronological_split(rows, validation_start, test_start, test_end=None):
    validation_start, test_start = iso_date(validation_start), iso_date(test_start)
    test_end = iso_date(test_end) if test_end else None
    if validation_start >= test_start or (test_end and test_end <= test_start):
        raise DataError('Split boundaries must increase strictly')
    parts = {'train': [], 'validation': [], 'test': []}
    ids = set()
    for r in sorted(rows, key=lambda r: (r['date'], r['fixture_id'])):
        iso_date(r['date'])
        if r['fixture_id'] in ids:
            raise DataError('Duplicate fixture in evaluation dataset')
        ids.add(r['fixture_id'])
        if test_end and r['date'] >= test_end:
            continue
        part = 'train' if r['date'] < validation_start else 'validation' if r['date'] < test_start else 'test'
        parts[part].append(r)
    if any(not part for part in parts.values()):
        raise DataError('Each chronological split needs at least one match')
    return {'version': VERSION, 'boundaries': {'validation_start': validation_start,
            'test_start': test_start, 'test_end_exclusive': test_end}, 'parts': parts}


def rolling_backtest(rows, validation_start, test_start, *, test_end=None,
                     retrospective=False, store=None, recorded_at=None, min_train=30):
    """Expanding refits once per day; earlier holdout outcomes may train later days."""
    if type(min_train) is not int or min_train < 1:
        raise DataError('min_train must be a positive integer')
    if not retrospective and store is None:
        raise DataError('Contemporary backtests need a store for historical revision queries')
    if len({r['competition_id'] for r in rows}) != 1:
        raise DataError('Backtest each competition independently')
    split = chronological_split(rows, validation_start, test_start, test_end)
    competition = rows[0]['competition_id']
    history_start = min(r['date'] for r in rows)
    forecasts, skipped, fits = [], [], []
    for part in ('validation', 'test'):
        targets = split['parts'][part]
        for day in sorted({r['date'] for r in targets}):
            forecast_at = day + 'T00:00:00Z'
            available = rows if retrospective else result_rows(store, competition, known_at=forecast_at,
                                                              recorded_at=recorded_at)
            available = [r for r in available if r['date'] >= history_start]
            train = training_rows(available, forecast_at, retrospective=retrospective)
            daily = [r for r in targets if r['date'] == day]
            if len(train) < min_train:
                skipped.extend({'fixture_id': r['fixture_id'], 'partition': part,
                                'reason': 'insufficient_training'} for r in daily)
                continue
            transform = TrainingTransform().fit(train, day)
            models = [cls().fit(transform.apply(train)) for cls in (FrequencyBaseline, PoissonBaseline)]
            fit = {'forecast_at': forecast_at, 'partition': part, 'training_size': len(train),
                   'trained_through': max(r['date'] for r in train), 'transform': transform.snapshot()}
            fits.append(fit)
            for target in daily:
                if not retrospective:
                    snapshot = store.get('fixture', target['fixture_id'], known_at=forecast_at, recorded_at=recorded_at)
                    if snapshot is None or not snapshot['data']['scheduled_date']:
                        skipped.append({'fixture_id': target['fixture_id'], 'partition': part,
                                        'reason': 'target_not_known'})
                        continue
                    f = snapshot['data']
                    if (forecast_at[:10] > f['scheduled_date'] or
                            (f['scheduled_utc'] and forecast_at >= f['scheduled_utc'])):
                        skipped.append({'fixture_id': target['fixture_id'], 'partition': part,
                                        'reason': 'target_schedule_ineligible'})
                        continue
                    prediction_fixture = {'competition_id': competition, 'home': f['home_club_id'],
                                          'away': f['away_club_id'], 'neutral': f['neutral_site']}
                else:
                    prediction_fixture = target
                for model in models:
                    prediction = model.predict(prediction_fixture)
                    forecasts.append({'fixture_id': target['fixture_id'], 'partition': part,
                                      'forecast_at': forecast_at, 'data_cutoff': fit['trained_through'],
                                      'training_id': transform.training_id, 'prediction': prediction,
                                      'actual': {'home': target['home_goals'], 'away': target['away_goals']}})
    return {'version': VERSION, 'competition_id': competition, 'split': split['boundaries'],
            'knowledge_mode': 'retrospective' if retrospective else 'contemporary',
            'recorded_at': recorded_at, 'min_train': min_train,
            'policy': 'expanding_daily_refit_previous_days_only_fixed_models',
            'dataset_id': stable_id('evaluation', rows), 'fits': fits, 'forecasts': forecasts, 'skipped': skipped,
            'flags': ['retrospective_sources_not_contemporary_evidence'] if retrospective else []}
