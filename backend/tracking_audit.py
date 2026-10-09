"""Verify immutable forecast lifecycle records against original result revisions."""
from backend.baselines import outcome
from backend.metrics import evaluate
from backend.settlement import forecast_history
from backend.temporal import DataError


def verify_settlement_history(store,forecast_id,known_at=None):
    forecast=store.get('prediction',forecast_id,known_at=known_at)
    if not forecast or len(store.history('prediction',forecast_id))!=1:
        raise DataError('Forecast must exist as one immutable original revision')
    p=forecast['data']
    settlements=[]
    events=forecast_history(store,forecast_id,known_at)
    for event in events:
        e=event['data']
        if e['fixture_id']!=p['fixture_id']:
            raise DataError('Lifecycle event belongs to another fixture')
        if e['event_type']!='forecast_settlement':
            continue
        details=e['details_json']
        result=store.get('result',details['result_id'],revision=details['result_version'])
        fixture=store.get('fixture',p['fixture_id'],revision=details['fixture_version'])
        if not result or not fixture or result['data']['fixture_id']!=p['fixture_id']:
            raise DataError('Settlement revision reference unavailable or mismatched')
        if any((r['first_known_at'] or r['observed_at'])>e['occurred_at'] for r in (result,fixture)):
            raise DataError('Settlement references later-known source data')
        actual=dict(home=result['data']['regular_home_goals'],away=result['data']['regular_away_goals'])
        prediction=dict(probabilities=dict(home=p['home_probability'],draw=p['draw_probability'],away=p['away_probability']),
                        expected_goals=dict(home=p['expected_home_goals'],away=p['expected_away_goals'])
                        if p['expected_home_goals'] is not None else None)
        if (details['actual']!=actual or details['outcome']!=outcome(actual['home'],actual['away'])
                or details['metrics']!=evaluate([dict(prediction=prediction,actual=actual)])
                or result['data']['result_status']!='played' or fixture['data']['status']!='completed'):
            raise DataError('Settlement score status or metric does not match retained revisions')
        settlements.append(event['entity_id'])
    return dict(forecast_id=forecast_id,passed=True,settlement_ids=settlements,event_count=len(events),
                original_feature_version=p['feature_version'],model_version=p['model_version'])


def verify_revision_history(store,forecast_id,known_at=None):
    audit=verify_settlement_history(store,forecast_id,known_at)
    events=forecast_history(store,forecast_id,known_at)
    ids={e['entity_id']:e for e in events}
    counts={}
    for event in events:
        kind=event['data']['event_type']
        details=event['data']['details_json']
        counts[kind]=counts.get(kind,0)+1
        if kind=='forecast_revision':
            old=store.get('prediction',details['original_forecast_id'])
            new=store.get('prediction',details['revised_forecast_id'])
            if (not old or not new or old['data']['fixture_id']!=new['data']['fixture_id']
                    or old['data']['forecast_at']>=new['data']['forecast_at']):
                raise DataError('Invalid forecast revision lineage')
        parent=details.get('supersedes_settlement_id')
        if parent and (parent not in ids or ids[parent]['data']['event_type']!='forecast_settlement'):
            raise DataError('Lifecycle correction has no retained parent settlement')
    return dict(audit,event_counts=counts)
