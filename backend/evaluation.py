"""Chronological evaluation contracts for results-only baselines."""

from backend.temporal import DataError, iso_date

VERSION = 'chronological-evaluation-v1'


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
