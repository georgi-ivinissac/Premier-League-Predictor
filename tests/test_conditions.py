import unittest
from backend.conditions import validate_context_weights, condition_statistics, manager_statistics, pooled_statistics
from backend.temporal import DataError


class ConditionTests(unittest.TestCase):
    def test_empty_group_pools_only_against_supported_history(self):
        empty = condition_statistics([], club_id='a')
        pool = condition_statistics(self.rows(), club_id='a')
        self.assertEqual(pooled_statistics(empty, pool)['points_per_game'], pool['points_per_game'])
        self.assertIsNone(pooled_statistics(empty, empty)['points_per_game'])
    def test_manager_statistics_are_oriented_and_tenure_bounded(self):
        rows = self.rows()
        rows[0]['managers'] = {'away':dict(manager_id='m', tenure_id='t')}
        self.assertEqual(manager_statistics(rows, manager_id='m', tenure_id='t')['points_per_game'], 3)
        self.assertEqual(manager_statistics(rows, manager_id='m', tenure_id='other')['sample_size'], 0)
    def test_team_condition_statistics_and_uncertainty(self):
        stats = condition_statistics(self.rows(), club_id='a', conditions={'neutral':True})
        self.assertEqual(stats['sample_size'], 6)
        self.assertAlmostEqual(stats['points_per_game'], 4/3)
        low, high = stats['win_rate_interval_95']
        self.assertLess(low, stats['win_rate'])
        self.assertGreater(high, stats['win_rate'])
        self.assertIsNone(condition_statistics([], club_id='a')['points_per_game'])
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
