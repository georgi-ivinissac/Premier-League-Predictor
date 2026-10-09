import unittest

from backend.forecasting import create_forecast, revise_forecast, save_forecast
from backend.temporal import DataError, utc_timestamp
from backend.settlement import forecast_history, settle_forecasts
import test_features


class ForecastTests(unittest.TestCase):
    setUp = test_features.FeatureTests.setUp
    put = test_features.FeatureTests.put
    game = test_features.FeatureTests.game

    def test_postponement_void_and_result_corrections_are_separate_events(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        identifier = save_forecast(self.store, create_forecast(self.store, 'target',
                                  '2023-09-15T10:00:00Z', min_train=1))
        self.known = '2023-09-15T12:00:00Z'
        self.put('fixture', id='target', status='postponed', scheduled_date='2023-09-16')
        settle_forecasts(self.store, '2023-09-15T18:00:00Z')
        self.known = '2023-09-16T18:00:00Z'
        self.put('fixture', id='target', status='completed', actual_date='2023-09-16')
        self.put('result', id='target:result', fixture_id='target', regular_home_goals=1, regular_away_goals=0)
        settle_forecasts(self.store, '2023-09-16T19:00:00Z')
        self.known = '2023-09-17T18:00:00Z'
        self.put('result', id='target:result', regular_home_goals=0, regular_away_goals=2)
        settle_forecasts(self.store, '2023-09-17T19:00:00Z')
        self.known = '2023-09-18T18:00:00Z'
        self.put('fixture', id='target', status='cancelled')
        settle_forecasts(self.store, '2023-09-18T19:00:00Z')
        history = forecast_history(self.store, identifier)
        kinds = [e['data']['event_type'] for e in history]
        self.assertEqual(kinds, ['forecast_postponement', 'forecast_settlement',
                                'forecast_result_correction', 'forecast_settlement', 'forecast_void'])
        self.assertEqual(len(forecast_history(self.store, identifier, '2023-09-16T20:00:00Z')), 2)
        self.assertEqual(settle_forecasts(self.store, '2023-09-19T19:00:00Z')['created_events'], [])
        with self.assertRaises(DataError):
            self.put('event', id=history[0]['entity_id'], details_json={'changed': True})

    def test_completed_results_settle_once_and_never_mutate_forecasts(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        forecast = create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', min_train=1)
        identifier = save_forecast(self.store, forecast)
        original = self.store.get('prediction', identifier)
        self.assertIn(identifier, settle_forecasts(self.store, '2023-09-15T18:00:00Z')['pending_forecasts'])
        self.known = '2023-09-15T18:00:00Z'
        self.put('fixture', id='target', status='completed', actual_date='2023-09-15')
        self.put('result', id='target:result', fixture_id='target', regular_home_goals=0, regular_away_goals=1)
        settled = settle_forecasts(self.store, '2023-09-15T19:00:00Z')
        self.assertEqual(len(settled['created_events']), 1)
        event = self.store.get('event', settled['created_events'][0])['data']
        self.assertEqual(event['details_json']['outcome'], 'away')
        self.assertEqual(settle_forecasts(self.store, '2023-09-15T20:00:00Z')['created_events'], [])
        self.assertEqual(self.store.get('prediction', identifier), original)

    def test_revisions_preserve_original_and_reject_direct_overwrite(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        first = create_forecast(self.store, 'target', '2023-09-14T10:00:00Z', min_train=1)
        original_id = save_forecast(self.store, first)
        original = self.store.get('prediction', original_id)
        revised = create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', min_train=1)
        revised_id = revise_forecast(self.store, original_id, revised, 'new forecast date')
        self.assertNotEqual(original_id, revised_id)
        self.assertEqual(self.store.get('prediction', original_id), original)
        self.assertEqual(forecast_history(self.store, original_id)[0]['data']['event_type'], 'forecast_revision')
        self.assertEqual(forecast_history(self.store, revised_id)[0]['data']['event_type'], 'forecast_revision')
        with self.assertRaises(DataError):
            self.put('prediction', id=original_id, confidence=.1)
        self.assertEqual(self.store.get('prediction', original_id), original)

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
