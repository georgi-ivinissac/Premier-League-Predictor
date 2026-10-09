"""Reproducibility evidence from retained canonical results, without downloads."""

import argparse
import hashlib
import json
from pathlib import Path

from backend.baselines import result_rows
from backend.canonical import CanonicalStore, canonical_json
from backend.config import DEFAULT_SETTINGS, load_config
from backend.forecasting import create_forecast

LEAGUES = ('eng-premier-league', 'ger-bundesliga', 'esp-la-liga', 'fra-ligue-one', 'ita-serie-a')


def digest(value):
    return hashlib.sha256(canonical_json(value).encode('utf-8')).hexdigest()


def verify_forecasts(store, *, target_start='2023-10-01', target_end='2024-01-01'):
    evidence = {}
    for league in LEAGUES:
        rows = result_rows(store, league)
        target = next((r for r in rows if target_start <= r['date'] < target_end), None)
        if target is None:
            raise ValueError(f'No verification target for {league}')
        forecasts = {}
        for model in ('frequency', 'poisson'):
            options = {'model': model, 'retrospective': True}
            first = create_forecast(store, target['fixture_id'], target['date'] + 'T00:00:00Z', **options)
            repeated = create_forecast(store, target['fixture_id'], target['date'] + 'T00:00:00Z', **options)
            if canonical_json(first) != canonical_json(repeated):
                raise ValueError(f'Forecast reproduction failed: {league}/{model}')
            if any(r['date'] >= first['forecast_at'][:10] or r['fixture_id'] == target['fixture_id']
                   for r in first['training_evidence']):
                raise ValueError(f'Training leakage: {league}/{model}')
            forecasts[model] = {'hash': digest(first), 'prediction': first['prediction'],
                                'dataset_id': first['dataset_id'], 'data_cutoff': first['data_cutoff'],
                                'training_size': len(first['training_evidence'])}
        evidence[league] = {'fixture_id': target['fixture_id'], 'date': target['date'],
                            'forecasts': forecasts, 'repeat_equal': True}
        print(f'{league}: both full forecasts reproduce', flush=True)
    return {'knowledge_mode': 'retrospective', 'flags': ['retrospective_sources_not_contemporary_evidence'],
            'leagues': evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--output', type=Path, default=Path('data/output/baseline-verification.json'))
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            evidence = verify_forecasts(store)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding='utf-8')
        print(f'Five-league verification passed: {args.output}')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Verification error: {exc}\n')


if __name__ == '__main__':
    main()
