import unittest

from backend.forecasting import create_forecast, save_forecast
from backend.temporal import utc_timestamp
import test_features


class ForecastTests(unittest.TestCase):
    setUp = test_features.FeatureTests.setUp
    put = test_features.FeatureTests.put
    game = test_features.FeatureTests.game

    def test_forecast_persists_original_inputs_versions_and_confidence(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        forecast = create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', min_train=1)
        identifier = save_forecast(self.store, forecast)
        saved = self.store.get('prediction', identifier)['data']
        self.assertEqual(saved['explanation_json']['features'], forecast['features'])
        self.assertEqual(saved['confidence'], max(forecast['prediction']['probabilities'].values()))
        self.assertEqual(saved['data_cutoff'], utc_timestamp('2023-09-14T23:59:59Z'))
        self.assertEqual(identifier, save_forecast(self.store, forecast))
        self.assertEqual(len(self.store.history('prediction', identifier)), 1)
