import unittest
import tempfile
from tests import test_features
from tests.test_models import sample_rows
from backend.baselines import PoissonBaseline
from backend.registry import Registry
from backend.context_forecasting import create_context_forecast,save_context_forecast
from backend.temporal import DataError


class ContextTrackingTests(unittest.TestCase):
    def test_result_corrections_preserve_forecast_and_old_settlement(self):
        from backend.settlement import settle_forecasts
        from backend.tracking_audit import verify_revision_history
        identifier=save_context_forecast(self.store,self.forecast())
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
        identifier=save_context_forecast(self.store,self.forecast())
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
        self.addCleanup(registry.close)
        model=PoissonBaseline().fit(sample_rows()[:30])
        identifier=registry.save_model('league',model,dict(competition_id='league',trained_before='2023-02-01'))
        return create_context_forecast(self.store,registry,identifier,'target','2023-09-15T10:00:00Z',retrospective=True)

    def test_context_snapshot_is_immutable_and_tampering_rejected(self):
        forecast=self.forecast()
        identifier=save_context_forecast(self.store,forecast)
        saved=self.store.get('prediction',identifier)['data']['explanation_json']
        self.assertEqual(saved['numeric_features'],forecast['numeric_features'])
        forecast['numeric_features']['condition.neutral']=99
        with self.assertRaises(DataError):
            save_context_forecast(self.store,forecast)
        with self.assertRaises(DataError):
            self.put('prediction',id=identifier,home_probability=.4)
