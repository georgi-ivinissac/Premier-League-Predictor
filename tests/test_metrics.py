import math
import unittest

from backend.metrics import probability_metrics
from backend.temporal import DataError


def forecast(p, hg=1, ag=0, goals=None):
    return {'prediction': {'probabilities': dict(zip(('home', 'draw', 'away'), p)),
                           'expected_goals': goals}, 'actual': {'home': hg, 'away': ag}}


class MetricTests(unittest.TestCase):
    def test_probability_scores_against_hand_calculations(self):
        result = probability_metrics([forecast([.5, .3, .2])])
        self.assertAlmostEqual(result['log_loss'], math.log(2))
        self.assertAlmostEqual(result['brier_score'], .38)
        self.assertEqual(probability_metrics([forecast([1, 0, 0])])['brier_score'], 0)
        self.assertAlmostEqual(probability_metrics([forecast([0, 1, 0])])['log_loss'], -math.log(1e-15))
        self.assertIsNone(probability_metrics([])['log_loss'])
        with self.assertRaises(DataError):
            probability_metrics([forecast([.5, .5, .5])])
