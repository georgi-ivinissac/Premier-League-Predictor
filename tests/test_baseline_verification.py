import unittest
from unittest.mock import patch

from backend.verify_baselines import verify_forecasts
import test_features


class VerificationTests(unittest.TestCase):
    setUp = test_features.FeatureTests.setUp
    put = test_features.FeatureTests.put
    game = test_features.FeatureTests.game

    def test_full_forecast_replay_and_missing_target_failure(self):
        for day in range(1, 31):
            self.game(f'past-{day}', f'2023-08-{day:02}', 'a', 'b', day % 3, day % 2)
        self.game('verification', '2023-10-01', 'a', 'b', 1, 1)
        with patch('backend.verify_baselines.LEAGUES', ('league',)):
            evidence = verify_forecasts(self.store)
            self.assertTrue(evidence['leagues']['league']['repeat_equal'])
            self.assertEqual(len(evidence['leagues']['league']['forecasts']), 2)
            with self.assertRaisesRegex(ValueError, 'No verification target'):
                verify_forecasts(self.store, target_start='2024-01-01', target_end='2024-02-01')
