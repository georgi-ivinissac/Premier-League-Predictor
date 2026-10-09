"""Run and reproduce chronological baseline evaluations from retained data."""

import argparse
import json
from pathlib import Path

from backend.baselines import result_rows
from backend.canonical import CanonicalStore, canonical_json
from backend.config import DEFAULT_SETTINGS, load_config
from backend.evaluation import rolling_backtest
from backend.metrics import summarize_backtest
from backend.temporal import DataError, iso_date
from backend.verify_baselines import LEAGUES, digest


def evaluate_league(store, competition_id, *, history_start, validation_start, test_start,
                    test_end, retrospective=False, recorded_at=None):
    history_start = iso_date(history_start)
    validation_start, test_start, test_end = map(iso_date, (validation_start, test_start, test_end))
    if not history_start < validation_start < test_start < test_end:
        raise DataError('History, validation, test and end dates must increase')
    rows = [r for r in result_rows(store, competition_id, recorded_at=recorded_at)
            if history_start <= r['date'] < test_end]
    options = {'test_end': test_end, 'retrospective': retrospective, 'store': store,
               'recorded_at': recorded_at}
    first = rolling_backtest(rows, validation_start, test_start, **options)
    repeated = rolling_backtest(rows, validation_start, test_start, **options)
    if canonical_json(first) != canonical_json(repeated):
        raise DataError(f'Evaluation reproduction failed for {competition_id}')
    summary = summarize_backtest(first)
    if summary != summarize_backtest(repeated):
        raise DataError(f'Metric reproduction failed for {competition_id}')
    return {'history_start': history_start, 'evaluation_hash': digest(first),
            'summary_hash': digest(summary), 'repeat_equal': True, 'metrics': summary, 'run': first}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--competitions', nargs='+', default=LEAGUES)
    parser.add_argument('--history-start', default='2022-07-01')
    parser.add_argument('--validation-start', default='2023-10-01')
    parser.add_argument('--test-start', default='2024-01-01')
    parser.add_argument('--test-end', default='2024-06-01')
    parser.add_argument('--retrospective', action='store_true')
    parser.add_argument('--recorded-at')
    parser.add_argument('--output', type=Path, default=Path('data/derived/baselines/evaluation.json'))
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        evidence = {}
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            for league in args.competitions:
                evidence[league] = evaluate_league(store, league, history_start=args.history_start,
                        validation_start=args.validation_start, test_start=args.test_start, test_end=args.test_end,
                        retrospective=args.retrospective, recorded_at=args.recorded_at)
                print(f'{league}: chronological forecasts and metrics reproduce', flush=True)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(evidence, indent=2, allow_nan=False), encoding='utf-8')
        print(f'Evaluation saved: {args.output}')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Evaluation error: {exc}\n')


if __name__ == '__main__':
    main()
