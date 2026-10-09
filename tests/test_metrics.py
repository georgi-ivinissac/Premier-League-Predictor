import math
import unittest

from backend.metrics import calibration, probability_metrics, supporting_metrics
from backend.temporal import DataError


def forecast(p, hg=1, ag=0, goals=None):
    return {'prediction': {'probabilities': dict(zip(('home', 'draw', 'away'), p)),
                           'expected_goals': goals}, 'actual': {'home': hg, 'away': ag}}


class MetricTests(unittest.TestCase):
    def test_accuracy_macro_f1_and_goal_error_denominators(self):
        rows = [forecast([.8, .1, .1], 2, 0, {'home': 1, 'away': 1}),
                forecast([.1, .8, .1], 0, 1)]
        metrics = supporting_metrics(rows)
        self.assertEqual(metrics['accuracy'], .5)
        self.assertEqual(metrics['macro_f1'], 1 / 3)
        self.assertEqual(metrics['goal_sample_size'], 1)
        self.assertEqual((metrics['goal_mae'], metrics['goal_rmse']), (1, 1))
        self.assertIsNone(supporting_metrics([rows[1]])['goal_mae'])

    def test_calibration_edges_empty_bins_and_hand_ece(self):
        result = calibration([forecast([1, 0, 0]), forecast([0, 1, 0], 0, 0)], bins=2)
        self.assertEqual(result['classes']['home']['ece'], 0)
        self.assertEqual(result['classes']['away']['bins'][1]['sample_size'], 0)
        self.assertIsNone(result['classes']['away']['bins'][1]['observed_rate'])
        self.assertAlmostEqual(calibration([forecast([.5, .3, .2])])['classes']['home']['ece'], .5)
        self.assertIsNone(calibration([])['classes']['home']['ece'])

    def test_probability_scores_against_hand_calculations(self):
        result = probability_metrics([forecast([.5, .3, .2])])
        self.assertAlmostEqual(result['log_loss'], math.log(2))
        self.assertAlmostEqual(result['brier_score'], .38)
        self.assertEqual(probability_metrics([forecast([1, 0, 0])])['brier_score'], 0)
        self.assertAlmostEqual(probability_metrics([forecast([0, 1, 0])])['log_loss'], -math.log(1e-15))
        self.assertIsNone(probability_metrics([])['log_loss'])
        with self.assertRaises(DataError):
            probability_metrics([forecast([.5, .5, .5])])
