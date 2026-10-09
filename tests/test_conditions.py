import unittest
from backend.conditions import validate_context_weights, condition_statistics
from backend.temporal import DataError


class ConditionTests(unittest.TestCase):
    def rows(self):
        return [dict(fixture_id=str(i), competition_id='league', date='2023-01-01', home='a', away='b',
                     home_goals=i%3, away_goals=1, conditions={'neutral': bool(i%2)}) for i in range(12)]

    def test_weights_reject_future_results_and_unsupported_pooling(self):
        rows = self.rows()
        self.assertEqual(validate_context_weights(rows, '2023-02-01T00:00:00Z')['competition_weight'], 1)
        for patch in ({'date':'2023-02-01'}, {'weight':.5}, {'competition_id':'cup'},
                      {'opposition_strength':1.1}, {'opposition_strength':3, 'strength_cutoff':'2023-01-01'}):
            with self.assertRaises(DataError):
                validate_context_weights([dict(rows[0], **patch), rows[1]], '2023-02-01T00:00:00Z')
