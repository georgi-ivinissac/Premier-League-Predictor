import unittest
import tempfile
from tests import test_features
from tests.test_models import sample_rows
from backend.baselines import PoissonBaseline
from backend.registry import Registry
from backend.context_forecasting import create_context_forecast,save_context_forecast
from backend.temporal import DataError


class ContextTrackingTests(unittest.TestCase):
    def test_prediction_tampering_fails_registered_model_replay(self):
        forecast=self.forecast()
        forecast['prediction']['probabilities']=dict(home=.9,draw=.05,away=.05)
        with self.assertRaises(DataError):
            save_context_forecast(self.store,forecast,self.registry)

    def test_context_forecast_revision_keeps_both_originals(self):
        from backend.context_forecasting import revise_context_forecast
        from backend.tracking_audit import verify_revision_history
        original=self.forecast()
        identifier=save_context_forecast(self.store,original,self.registry)
        revised=create_context_forecast(self.store,self.registry,original['model_registry_id'],'target',
                                        '2023-09-15T11:00:00Z',retrospective=True)
        new_id=revise_context_forecast(self.store,identifier,revised,'Updated information',self.registry)
        self.assertNotEqual(identifier,new_id)
        self.assertEqual(verify_revision_history(self.store,identifier)['event_counts']['forecast_revision'],1)

    def test_result_corrections_preserve_forecast_and_old_settlement(self):
        from backend.settlement import settle_forecasts
        from backend.tracking_audit import verify_revision_history
        forecast=self.forecast()
        identifier=save_context_forecast(self.store,forecast,self.registry)
        original=self.store.get('prediction',identifier)
        self.known='2023-09-15T18:00:00Z'
        self.put('fixture',id='target',actual_date='2023-09-15',status='completed')
        self.put('result',id='r',fixture_id='target',regular_home_goals=2,regular_away_goals=1)
        settle_forecasts(self.store,'2023-09-15T19:00:00Z')
        self.known='2023-09-16T09:00:00Z'
        self.put('result',id='r',regular_home_goals=0)
        settle_forecasts(self.store,'2023-09-16T10:00:00Z')
        audit=verify_revision_history(self.store,identifier)
        self.assertEqual(audit['event_counts']['forecast_settlement'],2)
        self.assertEqual(audit['event_counts']['forecast_result_correction'],1)
        self.assertEqual(self.store.get('prediction',identifier),original)
    def test_context_forecast_settlement_is_idempotent_and_auditable(self):
        from backend.settlement import settle_forecasts
        from backend.tracking_audit import verify_settlement_history
        forecast=self.forecast()
        identifier=save_context_forecast(self.store,forecast,self.registry)
        self.known='2023-09-15T18:00:00Z'
        self.put('fixture',id='target',actual_date='2023-09-15',status='completed')
        self.put('result',id='target:r',fixture_id='target',regular_home_goals=2,regular_away_goals=1)
        settle_forecasts(self.store,'2023-09-15T19:00:00Z')
        self.assertEqual(len(verify_settlement_history(self.store,identifier)['settlement_ids']),1)
        self.assertEqual(settle_forecasts(self.store,'2023-09-15T20:00:00Z')['created_events'],[])
    setUp=test_features.FeatureTests.setUp
    put=test_features.FeatureTests.put
    game=test_features.FeatureTests.game

    def forecast(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        registry=Registry(tmp.name)
        self.registry=registry
        self.addCleanup(registry.close)
        model=PoissonBaseline().fit(sample_rows()[:30])
        identifier=registry.save_model('league',model,dict(competition_id='league',trained_before='2023-02-01'))
        return create_context_forecast(self.store,registry,identifier,'target','2023-09-15T10:00:00Z',retrospective=True)

    def test_context_snapshot_is_immutable_and_tampering_rejected(self):
        forecast=self.forecast()
        identifier=save_context_forecast(self.store,forecast,self.registry)
        saved=self.store.get('prediction',identifier)['data']['explanation_json']
        self.assertEqual(saved['numeric_features'],forecast['numeric_features'])
        forecast['numeric_features']['condition.neutral']=99
        with self.assertRaises(DataError):
            save_context_forecast(self.store,forecast,self.registry)
        with self.assertRaises(DataError):
            self.put('prediction',id=identifier,home_probability=.4)
