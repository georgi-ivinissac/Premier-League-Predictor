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


def settle_forecasts(store, settled_at):
    at = utc_timestamp(settled_at)
    results = {r['data']['fixture_id']: r for r in snapshots(store, 'result', known_at=at)}
    created, pending = [], []
    with store.transaction():
        for forecast in snapshots(store, 'prediction', known_at=at):
            p = forecast['data']
            fixture = store.get('fixture', p['fixture_id'], known_at=at)
            result = results.get(p['fixture_id'])
            if (not fixture or fixture['data']['status'] != 'completed' or not result
                    or not fixture['data']['actual_date'] or fixture['data']['actual_date'] > at[:10]
                    or result['data']['result_status'] != 'played' or p['forecast_at'] >= at):
                pending.append(p['id'])
                continue
            r = result['data']
            identifier = stable_id('settlement', p['id'], result['entity_id'], result['version'])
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
