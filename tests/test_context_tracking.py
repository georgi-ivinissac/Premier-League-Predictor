import unittest
import tempfile
from tests import test_features
from tests.test_models import sample_rows
from backend.baselines import PoissonBaseline
from backend.registry import Registry
from backend.context_forecasting import create_context_forecast,save_context_forecast
from backend.temporal import DataError


class ContextTrackingTests(unittest.TestCase):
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
