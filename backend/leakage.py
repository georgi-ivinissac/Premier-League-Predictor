"""Independent temporal checks of persisted baseline evidence."""

from backend.temporal import DataError, utc_timestamp

VERSION = 'baseline-leakage-audit-v1'


def audit_forecast(store, forecast):
    features = forecast['features']
    at = utc_timestamp(forecast['forecast_at'])
    cutoff = utc_timestamp(forecast['data_cutoff'])
    retrospective = features['knowledge_mode'] == 'retrospective'
    recorded_at = features['recorded_at']
    if cutoff >= at or cutoff[:10] != features['history_through']:
        raise DataError('Audit: inconsistent forecast/data boundaries')
    if features['forecast_at'] != at or features['fixture_id'] != forecast['fixture_id']:
        raise DataError('Audit: inconsistent feature target or forecast time')
    target = store.get('fixture', forecast['fixture_id'], revision=features['fixture_version'])
    if not target:
        raise DataError('Audit: missing target revision')
    t = target['data']
    if (t['competition_id'] != features['competition_id'] or
            any(features['clubs'][side]['club_id'] != t[side + '_club_id'] for side in ('home', 'away'))):
        raise DataError('Audit: feature club or competition differs from target revision')
    if (not t['scheduled_date'] or at[:10] > t['scheduled_date']
            or (t['scheduled_utc'] and at >= t['scheduled_utc'])):
        raise DataError('Audit: forecast does not precede target kickoff/date')

    def eligible_revision(revision):
        if not revision:
            raise DataError('Audit: evidence revision unavailable')
        if not retrospective and (revision['first_known_at'] or revision['observed_at']) > at:
            raise DataError('Audit: later-known information')
        if recorded_at and revision['recorded_at'] > utc_timestamp(recorded_at):
            raise DataError('Audit: later-recorded information')

    eligible_revision(target)
    competition = store.get('competition', features['competition_id'], revision=features['competition_version'])
    eligible_revision(competition)
    if competition['data']['competition_type'] != 'league':
        raise DataError('Audit: nonleague training context')
    references = list(forecast['training_evidence'])

    def collect(value):
        if isinstance(value, dict):
            if 'evidence' in value:
                references.extend(value['evidence'])
            for key, child in value.items():
                if key != 'evidence':
                    collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(features['clubs'])
    checked = set()
    for reference in references:
        key = (reference['fixture_id'], reference['fixture_version'], reference['result_id'], reference['result_version'])
        if key in checked:
            continue
        fixture = store.get('fixture', key[0], revision=key[1])
        result = store.get('result', key[2], revision=key[3])
        eligible_revision(fixture)
        eligible_revision(result)
        f, r = fixture['data'], result['data']
        if (key[0] == forecast['fixture_id'] or not f['actual_date'] or f['actual_date'] > cutoff[:10]
                or f['actual_date'] >= at[:10] or f['competition_id'] != features['competition_id']
                or (f['actual_utc'] and f['actual_utc'] >= at)
                or r['fixture_id'] != key[0] or r['result_status'] != 'played'):
            raise DataError('Audit: target/future/other-league/ineligible result evidence')
        if reference.get('date', reference.get('played_date')) != f['actual_date']:
            raise DataError('Audit: evidence date differs from source revision')
        checked.add(key)
    transform = forecast['transform']
    if transform['fit_before'] != at[:10] or transform['training_id'] != forecast['dataset_id']:
        raise DataError('Audit: transform training boundary or dataset differs')
    return {'version': VERSION, 'forecast_at': at, 'unique_evidence_matches': len(checked),
            'training_size': len(forecast['training_evidence']), 'knowledge_mode': features['knowledge_mode'],
            'passed': True, 'flags': ['retrospective_availability_not_proven'] if retrospective else []}
