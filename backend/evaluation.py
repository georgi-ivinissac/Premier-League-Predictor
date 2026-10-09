"""Chronological evaluation contracts for results-only baselines."""

import math

from backend.canonical import stable_id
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
