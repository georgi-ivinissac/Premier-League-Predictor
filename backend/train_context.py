"""Compare contextual models and feature groups on chronological validation."""
import argparse
import json
from pathlib import Path
from backend.canonical import CanonicalStore, canonical_json, stable_id
from backend.config import DEFAULT_SETTINGS, load_config
from backend.context_dataset import dataset, RetrospectiveView
from backend.experiments import compare_models, feature_contributions, confirm_final_test, forecast_rows
from backend.analytics import grouped_performance,rolling_performance,drift_report,calibration_report,historical_conditions_report
from backend.registry import Registry
from backend.temporal import DataError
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
    parser.add_argument('--reuse-datasets',action='store_true',help='Verify and reuse retained feature datasets from the output directory')
    parser.add_argument('--output',type=Path,default=Path('data/derived/context'))
    args=parser.parse_args()
    if not args.history_start < args.validation_start < args.test_start < args.test_end:
        parser.error('History validation test and end boundaries must increase')
    config=load_config(args.config)
    args.output.mkdir(parents=True,exist_ok=True)
    evidence={}
    registry=Registry(args.output/'registry')
    personnel_methods=registry.register_personnel_methods()
    with CanonicalStore(args.database or config.canonical_directory/'football.sqlite') as store:
        print('Loading canonical result snapshots',flush=True)
        view=RetrospectiveView(store,args.history_start,args.test_end,args.recorded_at) if args.retrospective else store
        for league in args.competitions:
            print(f'{league}: building pre-match dataset',flush=True)
            if args.reuse_datasets:
                data=json.loads((args.output/(league+'-dataset.json')).read_text(encoding='utf-8'))
                if data['dataset_id']!=stable_id('evaluation',data['rows']):
                    raise DataError('Cached dataset hash mismatch')
                if (data['history_start']!=args.history_start or data['end_exclusive']!=args.test_end
                        or data['knowledge_mode']!=('retrospective' if args.retrospective else 'contemporary')
                        or data['recorded_at']!=args.recorded_at):
                    raise DataError('Cached dataset boundaries or knowledge mode differ')
                if args.retrospective:
                    for row in data['rows']:
                        row['metadata']['division_transition']=view.transition(row)
                    data['dataset_id']=stable_id('evaluation',data['rows'])
            else:
                data=dataset(view,league,args.history_start,args.test_end,
                             retrospective=args.retrospective,recorded_at=args.recorded_at)
            (args.output/(league+'-dataset.json')).write_text(canonical_json(data),encoding='utf-8')
            print(f'{league}: comparing models on validation ({len(data["rows"])} rows)',flush=True)
            run=compare_models(data['rows'],args.validation_start,args.test_start,args.test_end,
                               candidates=('logistic','gradient','calibrated_goals'))
            contributions=feature_contributions(run)
            repeated=compare_models(data['rows'],args.validation_start,args.test_start,args.test_end,
                                     candidates=('logistic','gradient','calibrated_goals'))
            if canonical_json(run['report'])!=canonical_json(repeated['report']):
                raise DataError('Model validation failed to reproduce')
            if canonical_json(contributions)!=canonical_json(feature_contributions(repeated)):
                raise DataError('Feature contributions failed to reproduce')
            final=confirm_final_test(run)
            if canonical_json(final)!=canonical_json(confirm_final_test(repeated)):
                raise DataError('Selected final test failed to reproduce')
            feature_id=registry.register_features(data['rows'][0]['features'])
            dataset_id=registry.register_dataset(league,data,run['report']['split'])
            model_ids={name:registry.save_model(league+':'+name,model,
                        dict(competition_id=league,trained_before=args.validation_start,
                             training_dataset_id=model.transform.training_id if hasattr(model,'transform') else
                                stable_id('training',run['split']['parts']['train']),
                             feature_registry_id=feature_id,dataset_registry_id=dataset_id,method_registry_ids=personnel_methods,
                             knowledge_mode=data['knowledge_mode'],selection=final['selection']))
                       for name,model in run['models'].items()}
            for name,model in run['models'].items():
                loaded=registry.load_model(model_ids[name])
                if canonical_json(forecast_rows(model,data['rows'][-3:],'replay'))!=canonical_json(forecast_rows(loaded,data['rows'][-3:],'replay')):
                    raise DataError('Registered model artifact failed forecast replay')
            validation_forecasts=run['validation_forecasts'][final['selected_model']]
            analytics=dict(segments=grouped_performance(final['forecasts']),rolling=rolling_performance(final['forecasts']),
                           calibration=calibration_report(final['forecasts']),
                           drift=drift_report(validation_forecasts,final['forecasts']))
            evidence[league]=dict(report=run['report'],contributions=contributions,
                                  dataset_id=data['dataset_id'],knowledge_mode=data['knowledge_mode'],
                                  flags=data['flags'],skipped=data['skipped'])
            evidence[league].update(final_test=final,analytics=analytics,registry=dict(features=feature_id,dataset=dataset_id,
                                    methods=personnel_methods,models=model_ids,selected_model=model_ids[final['selected_model']]),
                                    repeat_equal=True,evaluation_hash=digest(dict(validation=run['report'],final=final,contributions=contributions)))
            print(f'{league}: validation comparisons complete',flush=True)
            (args.output/'validation.json').write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
            (args.output/'evaluation.json').write_text(json.dumps(evidence,indent=2,allow_nan=False),encoding='utf-8')
    registry.close()
    print(f'Validation evidence saved to {args.output}',flush=True)


if __name__=='__main__':
    main()
