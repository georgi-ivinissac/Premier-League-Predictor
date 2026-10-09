import unittest

from backend.evaluation import chronological_split
from backend.temporal import DataError
from test_baselines import row


class EvaluationTests(unittest.TestCase):
    def setUp(self):
        self.rows = [row('2023-01-01'), row('2023-02-01'), row('2023-03-01')]

    def test_splits_are_half_open_and_keep_same_day_together(self):
        rows = self.rows + [row('2023-02-01', identifier='same-day')]
        split = chronological_split(rows, '2023-02-01', '2023-03-01')
        self.assertEqual([len(split['parts'][k]) for k in ('train', 'validation', 'test')], [1, 2, 1])
        with self.assertRaises(DataError):
            chronological_split(rows, '2023-03-01', '2023-02-01')
        with self.assertRaises(DataError):
            chronological_split(rows + [rows[0]], '2023-02-01', '2023-03-01')
