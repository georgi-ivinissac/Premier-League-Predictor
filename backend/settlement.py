"""Settle saved forecasts without mutating their original probabilities."""

import argparse
import json
from pathlib import Path

from backend.baselines import outcome
from backend.canonical import CanonicalStore, stable_id
from backend.config import DEFAULT_SETTINGS, load_config
from backend.historical import snapshots
from backend.metrics import evaluate
from backend.temporal import utc_timestamp

VERSION = 'forecast-settlement-v1'


def forecast_history(store, forecast_id, known_at=None):
    return sorted([r for r in snapshots(store, 'event', known_at=known_at)
                   if forecast_id in (r['data']['details_json'].get('forecast_id'),
                                      r['data']['details_json'].get('original_forecast_id'),
                                      r['data']['details_json'].get('revised_forecast_id'))],
                  key=lambda r: (r['data']['occurred_at'],
                                 {'forecast_result_correction': 0, 'forecast_postponement': 1,
                                  'forecast_settlement': 2, 'forecast_void': 3}.get(r['data']['event_type'], 0),
                                 r['entity_id']))


def lifecycle_event(store, forecast, kind, at, identity, details):
    identifier = stable_id(kind, forecast['id'], identity)
    if store.get('event', identifier):
        return None
    store.put('event', {'id': identifier, 'fixture_id': forecast['fixture_id'], 'event_type': kind,
              'occurred_at': at, 'timestamp_precision': 'timestamp',
              'details_json': {'forecast_id': forecast['id'], **details}},
              {'provider': 'forecast-settlement', 'source': identifier, 'version': VERSION},
              first_known_at=at, event_at=at)
    return identifier


def settle_forecasts(store, settled_at):
    at = utc_timestamp(settled_at)
    results = {r['data']['fixture_id']: r for r in snapshots(store, 'result', known_at=at)}
    created, pending = [], []
    with store.transaction():
        for forecast in snapshots(store, 'prediction', known_at=at):
            p = forecast['data']
            if p['target'] != 'regular_time':
                pending.append(p['id'])
                continue
            fixture = store.get('fixture', p['fixture_id'], known_at=at)
            result = results.get(p['fixture_id'])
            if not fixture or p['forecast_at'] >= at:
                pending.append(p['id'])
                continue
            history = forecast_history(store, p['id'], known_at=at)
            previous_settlements = [e for e in history if e['data']['event_type'] == 'forecast_settlement']
            previous = previous_settlements[-1] if previous_settlements else None
            # Record every then-known schedule transition, including rescheduling
            # between settlement runs. Original fixture versions remain available.
            revisions = store.history('fixture', p['fixture_id'])
            revisions = [f for f in revisions if (f['first_known_at'] or f['observed_at']) <= at]
            for old, new in zip(revisions, revisions[1:]):
                if (new['first_known_at'] or new['observed_at']) <= p['forecast_at']:
                    continue
                if (old['data']['scheduled_date'], old['data']['scheduled_utc']) != (
                        new['data']['scheduled_date'], new['data']['scheduled_utc']) or (
                        new['data']['status'] == 'postponed' and old['data']['status'] != 'postponed'):
                    event = lifecycle_event(store, p, 'forecast_postponement', at, new['version'],
                             {'old_fixture_version': old['version'], 'fixture_version': new['version'],
                              'old_date': old['data']['scheduled_date'], 'new_date': new['data']['scheduled_date'],
                              'source_known_at': new['first_known_at'] or new['observed_at']})
                    if event:
                        created.append(event)
            if previous and result and (previous['data']['details_json']['result_id'],
                    previous['data']['details_json']['result_version']) != (result['entity_id'], result['version']):
                event = lifecycle_event(store, p, 'forecast_result_correction', at,
                         [result['entity_id'], result['version']],
                         {'supersedes_settlement_id': previous['entity_id'], 'result_id': result['entity_id'],
                          'result_version': result['version'], 'result_status': result['data']['result_status']})
                if event:
                    created.append(event)
            void_reason = None
            if fixture and fixture['data']['status'] in ('cancelled', 'abandoned'):
                void_reason = fixture['data']['status']
            elif result and result['data']['result_status'] == 'awarded':
                void_reason = 'awarded_not_played'
            elif previous and fixture and fixture['data']['status'] != 'completed':
                void_reason = 'completed_result_withdrawn'
            if void_reason:
                event = lifecycle_event(store, p, 'forecast_void', at,
                        [fixture['version'] if fixture else None, result['version'] if result else None],
                        {'reason': void_reason, 'supersedes_settlement_id': previous['entity_id'] if previous else None})
                if event:
                    created.append(event)
                continue
            if (not fixture or fixture['data']['status'] != 'completed' or not result
                    or not fixture['data']['actual_date'] or fixture['data']['actual_date'] > at[:10]
                    or result['data']['result_status'] != 'played' or p['forecast_at'] >= at):
                pending.append(p['id'])
                continue
            r = result['data']
            identifier = stable_id('settlement', p['id'], result['entity_id'], result['version'], fixture['version'])
            if store.get('event', identifier):
                continue
            actual = {'home': r['regular_home_goals'], 'away': r['regular_away_goals']}
            metrics = evaluate([{'prediction': {'probabilities': {'home': p['home_probability'],
                         'draw': p['draw_probability'], 'away': p['away_probability']},
                         'expected_goals': {'home': p['expected_home_goals'], 'away': p['expected_away_goals']}
                         if p['expected_home_goals'] is not None else None}, 'actual': actual}])
            store.put('event', {'id': identifier, 'fixture_id': p['fixture_id'], 'event_type': 'forecast_settlement',
                      'occurred_at': at, 'timestamp_precision': 'timestamp',
                      'details_json': {'forecast_id': p['id'], 'result_id': result['entity_id'],
                                       'result_version': result['version'], 'fixture_version': fixture['version'],
                                       'actual': actual, 'outcome': outcome(actual['home'], actual['away']),
                                       'metrics': metrics}},
                      {'provider': 'forecast-settlement', 'source': identifier, 'version': VERSION},
                      first_known_at=at, event_at=at)
            created.append(identifier)
    return {'settled_at': at, 'created_events': created, 'pending_forecasts': pending}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--settled-at', required=True)
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            report = settle_forecasts(store, args.settled_at)
        print(json.dumps(report, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Settlement error: {exc}\n')


if __name__ == '__main__':
    main()
