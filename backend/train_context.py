"""Compare contextual models and feature groups on chronological validation."""
import argparse
import json
from pathlib import Path
from backend.canonical import CanonicalStore, canonical_json
from backend.config import DEFAULT_SETTINGS, load_config
from backend.context_dataset import dataset, RetrospectiveView
from backend.experiments import compare_models, feature_contributions
from backend.verify_baselines import LEAGUES, digest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=DEFAULT_SETTINGS)
    parser.add_argument('--database',type=Path)
    parser.add_argument('--competitions',nargs='+',default=LEAGUES)
    parser.add_argument('--history-start',default='2022-07-01')
    parser.add_argument('--validation-start',default='2023-10-01')
    parser.add_argument('--test-start',default='2024-01-01')
    parser.add_argument('--test-end',default='2024-06-01')
    parser.add_argument('--retrospective',action='store_true')
    parser.add_argument('--recorded-at')
    parser.add_argument('--output',type=Path,default=Path('data/derived/context'))
    args=parser.parse_args()
    if not args.history_start < args.validation_start < args.test_start < args.test_end:
        parser.error('History validation test and end boundaries must increase')
    config=load_config(args.config)
    args.output.mkdir(parents=True,exist_ok=True)
    evidence={}
    with CanonicalStore(args.database or config.canonical_directory/'football.sqlite') as store:
        print('Loading canonical result snapshots',flush=True)
        view=RetrospectiveView(store,args.history_start,args.test_end,args.recorded_at) if args.retrospective else store
        for league in args.competitions:
            print(f'{league}: building pre-match dataset',flush=True)
            data=dataset(view,league,args.history_start,args.test_end,
                         retrospective=args.retrospective,recorded_at=args.recorded_at)
            (args.output/(league+'-dataset.json')).write_text(canonical_json(data),encoding='utf-8')
            print(f'{league}: comparing models on validation ({len(data["rows"])} rows)',flush=True)
            run=compare_models(data['rows'],args.validation_start,args.test_start,args.test_end,
                               candidates=('logistic','gradient','calibrated_goals'))
            contributions=feature_contributions(run)
            evidence[league]=dict(report=run['report'],contributions=contributions,
                                  dataset_id=data['dataset_id'],knowledge_mode=data['knowledge_mode'],
                                  flags=data['flags'],skipped=data['skipped'])
            print(f'{league}: validation comparisons complete',flush=True)
            (args.output/'validation.json').write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
    print(f'Validation evidence saved to {args.output}',flush=True)


if __name__=='__main__':
    main()
