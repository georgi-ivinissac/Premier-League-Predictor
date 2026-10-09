"""Audit temporal and revision evidence for retained-data baseline forecasts."""

import argparse
import json
from pathlib import Path

from backend.baselines import result_rows
from backend.canonical import CanonicalStore
from backend.config import DEFAULT_SETTINGS, load_config
from backend.forecasting import create_forecast
from backend.leakage import audit_forecast
from backend.verify_baselines import LEAGUES


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--output', type=Path, default=Path('data/output/baseline-leakage-audit.json'))
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        evidence = {}
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            for league in LEAGUES:
                rows = result_rows(store, league)
                target = next((r for r in rows if '2023-10-01' <= r['date'] < '2024-01-01'), None)
                if target is None:
                    raise ValueError(f'No audit target for {league}')
                # Both baselines share this training/feature eligibility pipeline.
                forecast = create_forecast(store, target['fixture_id'], target['date'] + 'T00:00:00Z',
                                           retrospective=True)
                evidence[league] = audit_forecast(store, forecast)
                print(f'{league}: source revision and temporal evidence audit passed', flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding='utf-8')
        print(f'Leakage audit saved: {args.output}')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Audit error: {exc}\n')


if __name__ == '__main__':
    main()
