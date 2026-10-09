import copy
import unittest

from backend.baselines import result_rows
from backend.evaluation import rolling_backtest
from backend.forecasting import create_forecast
from backend.leakage import audit_forecast
from backend.temporal import DataError
import test_features


class LeakageTests(unittest.TestCase):
    setUp = test_features.FeatureTests.setUp
    put = test_features.FeatureTests.put
    game = test_features.FeatureTests.game

    def test_previous_local_date_cannot_hide_a_future_utc_kickoff(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        before = create_forecast(self.store, 'target', '2023-09-15T00:00:00Z', min_train=1)
        self.game('utc-future', '2023-09-14', 'a', 'b', 99, 0,
                  actual_time='23:30', source_timezone='-02:00')
        after = create_forecast(self.store, 'target', '2023-09-15T00:00:00Z', min_train=1)
        self.assertEqual(before['prediction'], after['prediction'])
        self.assertEqual(before['training_evidence'], after['training_evidence'])
        self.assertTrue(audit_forecast(self.store, after)['passed'])

    def test_future_and_later_known_corrections_leave_both_forecasts_unchanged(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        original = {m: create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', model=m, min_train=1)
                    for m in ('frequency', 'poisson')}
        self.game('same-day', '2023-09-15', 'a', 'b', 99, 0)
        self.game('future', '2023-09-16', 'a', 'b', 99, 0)
        self.known = '2023-10-01T12:00:00Z'
        self.put('result', id='past:result', regular_home_goals=0, regular_away_goals=99)
        for model in ('frequency', 'poisson'):
            current = create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', model=model, min_train=1)
            self.assertEqual(current, original[model])
            self.assertTrue(audit_forecast(self.store, current)['passed'])
        reconstruction = create_forecast(self.store, 'target', '2023-09-15T10:00:00Z',
                                         retrospective=True, min_train=1)
        self.assertIn('retrospective_availability_not_proven', audit_forecast(self.store, reconstruction)['flags'])

    def test_audit_rejects_injected_target_and_future_evidence(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        forecast = create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', min_train=1)
        self.game('future', '2023-09-16', 'a', 'b', 9, 0)
        bad = copy.deepcopy(forecast)
        bad['training_evidence'].append({'fixture_id': 'future', 'fixture_version': 1,
                    'result_id': 'future:result', 'result_version': 1, 'date': '2023-09-16'})
        with self.assertRaisesRegex(DataError, 'future'):
            audit_forecast(self.store, bad)
        bad = copy.deepcopy(forecast)
        bad['transform']['fit_before'] = '2023-10-01'
        with self.assertRaisesRegex(DataError, 'transform'):
            audit_forecast(self.store, bad)

    def test_cancelled_and_completed_targets_cannot_receive_live_forecasts(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        for status in ('cancelled', 'abandoned', 'in_progress', 'completed'):
            self.put('fixture', id='target', status=status)
            with self.assertRaisesRegex(DataError, 'no longer'):
                create_forecast(self.store, 'target', '2023-09-15T10:00:00Z', min_train=1)


    def test_contemporary_backtest_uses_original_training_revision(self):
        self.game('past', '2023-09-01', 'a', 'b', 2, 1)
        self.game('validation', '2023-09-10', 'a', 'b', 1, 1)
        self.game('test', '2023-09-15', 'a', 'b', 0, 1)
        def run():
            return rolling_backtest(result_rows(self.store, 'league'), '2023-09-10', '2023-09-15',
                                    store=self.store, min_train=1)
        before = run()
        self.known = '2023-10-01T12:00:00Z'
        self.put('result', id='past:result', regular_home_goals=0, regular_away_goals=99)
        after = run()
        self.assertEqual(before['forecasts'], after['forecasts'])
        self.assertEqual(before['fits'], after['fits'])
        self.assertNotEqual(before['dataset_id'], after['dataset_id'])
