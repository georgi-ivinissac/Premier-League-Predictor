"""Forecast from verified registered models and preserve complete input snapshots."""
import argparse
import json
from pathlib import Path
from backend.canonical import CanonicalStore, stable_id, canonical_json
from backend.contextual import build_context_features
from backend.feature_matrix import numeric_features
from backend.metrics import validate_probabilities
from backend.registry import Registry
from backend.temporal import DataError, utc_timestamp


def create_context_forecast(store,registry,model_id,fixture_id,forecast_at,*,retrospective=False,recorded_at=None):
    at=utc_timestamp(forecast_at)
    entry=registry.get(model_id)
    payload=entry['payload']
    if entry['kind']!='model' or payload['trained_before']>at[:10]:
        raise DataError('Model training must precede forecast time')
    if not retrospective and utc_timestamp(entry['created_at'])>at:
        raise DataError('Model artifact was not available at forecast time')
    context=build_context_features(store,fixture_id,at,retrospective=retrospective,recorded_at=recorded_at)
    if payload['competition_id']!=context['competition_id']:
        raise DataError('Registered model competition mismatch')
    model=registry.load_model(model_id)
    fit_before=model.transform.before if hasattr(model,'transform') else None
    trained_through=getattr(model,'trained_through',None)
    if (model.competition_id!=payload['competition_id'] or (fit_before and fit_before>payload['trained_before'])
            or (trained_through and trained_through>=payload['trained_before'])):
        raise DataError('Registered model training metadata differs from fitted artifact')
    fixture=store.get('fixture',fixture_id,revision=context['fixture_version'])['data']
    row=dict(competition_id=context['competition_id'],home=fixture['home_club_id'],away=fixture['away_club_id'],
             neutral=fixture['neutral_site'],features=numeric_features(context))
    prediction=model.predict_many([row])[0] if hasattr(model,'predict_many') else model.predict(row)
    validate_probabilities(prediction['probabilities'])
    return dict(tracking_version='context-forecast-v1',fixture_id=fixture_id,forecast_at=at,data_cutoff=at,
                data_cutoff_semantics='inclusive first-known cutoff; results strictly before forecast day',
                model_version=prediction['model_version'],feature_version=context['version'],
                model_registry_id=model_id,registry_payload=payload,context=context,numeric_features=row['features'],
                confidence=max(prediction['probabilities'].values()),
                confidence_method='maximum outcome probability; not evidence certainty',prediction=prediction)


def save_context_forecast(store,forecast,registry):
    context=forecast['context']
    if forecast['data_cutoff']!=forecast['forecast_at']:
        raise DataError('Context forecast must retain its inclusive information cutoff')
    verified=create_context_forecast(store,registry,forecast['model_registry_id'],forecast['fixture_id'],forecast['forecast_at'],
                    retrospective=context['knowledge_mode']=='retrospective',recorded_at=context['recorded_at'])
    if canonical_json(verified)!=canonical_json(forecast):
        raise DataError('Forecast tracking metadata differs from registered model replay')
    probabilities=forecast['prediction']['probabilities']
    validate_probabilities(probabilities)
    identifier=stable_id('forecast',forecast)
    goals=forecast['prediction']['expected_goals'] or {}
    store.put('prediction',dict(id=identifier,fixture_id=forecast['fixture_id'],forecast_at=forecast['forecast_at'],
              data_cutoff=forecast['data_cutoff'],model_version=forecast['model_version'],feature_version=forecast['feature_version'],
              target='regular_time',home_probability=probabilities['home'],draw_probability=probabilities['draw'],
              away_probability=probabilities['away'],expected_home_goals=goals.get('home'),expected_away_goals=goals.get('away'),
              confidence=forecast['confidence'],explanation_json=forecast),
              {'provider':'context-model','source':forecast['model_registry_id'],'version':'context-forecast-v1'},
              first_known_at=forecast['forecast_at'])
    return identifier


def revise_context_forecast(store,original_id,forecast,reason,registry):
    original=store.get('prediction',original_id)
    if (not original or original['data']['fixture_id']!=forecast['fixture_id']
            or forecast['forecast_at']<=original['data']['forecast_at'] or not reason.strip()):
        raise DataError('Forecast revision requires the same fixture a later time and a reason')
    with store.transaction():
        revised=save_context_forecast(store,forecast,registry)
        identifier=stable_id('forecast-revision',original_id,revised)
        store.put('event',dict(id=identifier,fixture_id=forecast['fixture_id'],event_type='forecast_revision',
                  occurred_at=forecast['forecast_at'],timestamp_precision='timestamp',
                  details_json=dict(original_forecast_id=original_id,revised_forecast_id=revised,reason=reason)),
                  {'provider':'context-model','source':revised},first_known_at=forecast['forecast_at'])
    return revised


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',required=True,type=Path)
    parser.add_argument('--registry',required=True,type=Path)
    parser.add_argument('--model-id',required=True)
    parser.add_argument('--fixture',required=True)
    parser.add_argument('--forecast-at',required=True)
    parser.add_argument('--retrospective',action='store_true')
    parser.add_argument('--recorded-at')
    parser.add_argument('--save',action='store_true')
    args=parser.parse_args()
    registry=Registry(args.registry)
    try:
        with CanonicalStore(args.database) as store:
            forecast=create_context_forecast(store,registry,args.model_id,args.fixture,args.forecast_at,
                        retrospective=args.retrospective,recorded_at=args.recorded_at)
            if args.save:
                forecast['id']=save_context_forecast(store,forecast,registry)
        print(json.dumps(forecast,indent=2,allow_nan=False))
    finally:
        registry.close()


if __name__=='__main__':
    main()
