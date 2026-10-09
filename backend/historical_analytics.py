"""Publish dated standings, rating, condition, and lifecycle analytics as JSON."""
import argparse
import json
from pathlib import Path
from backend.canonical import CanonicalStore
from backend.analytics import historical_standings_report,rating_changes,historical_conditions_report
from backend.tracking_audit import verify_revision_history


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True,type=Path)
    parser.add_argument('--kind',required=True,choices=('standings','ratings','conditions','lifecycle'))
    parser.add_argument('--as-of')
    parser.add_argument('--known-at')
    parser.add_argument('--recorded-at')
    parser.add_argument('--competition')
    parser.add_argument('--season',type=int)
    parser.add_argument('--dataset',type=Path)
    parser.add_argument('--club')
    parser.add_argument('--manager')
    parser.add_argument('--tenure')
    parser.add_argument('--conditions',default='{}',help='JSON condition values; unknown values cannot define groups')
    parser.add_argument('--forecast')
    args=parser.parse_args()
    if args.kind!='lifecycle' and not args.as_of:
        parser.error('--as-of is required for dated analytics')
    if args.kind=='standings' and (not args.competition or args.season is None):
        parser.error('Standings need --competition and --season')
    if args.kind=='conditions' and not args.dataset:
        parser.error('Condition reports need a registered dataset JSON snapshot')
    if args.kind=='lifecycle' and not args.forecast:
        parser.error('Lifecycle reports need --forecast')
    with CanonicalStore(args.database) as store:
        if args.kind=='standings':
            result=historical_standings_report(store,args.competition,args.season,args.as_of,
                        known_at=args.known_at,recorded_at=args.recorded_at)
        elif args.kind=='ratings':
            result=rating_changes(store,args.as_of,known_at=args.known_at,recorded_at=args.recorded_at)
        elif args.kind=='conditions':
            data=json.loads(args.dataset.read_text(encoding='utf-8'))
            from backend.canonical import stable_id
            from backend.temporal import DataError
            if data['dataset_id']!=stable_id('evaluation',data['rows']):
                raise DataError('Condition dataset hash mismatch')
            result=historical_conditions_report(data,args.as_of,club_id=args.club,manager_id=args.manager,
                                                tenure_id=args.tenure,conditions=json.loads(args.conditions))
        else:
            result=verify_revision_history(store,args.forecast,args.known_at)
    print(json.dumps(result,indent=2,allow_nan=False))


if __name__=='__main__':
    main()
