import unittest

from backend.evaluation import TrainingTransform, chronological_split, rolling_backtest
from backend.temporal import DataError
from test_baselines import row


class EvaluationTests(unittest.TestCase):
    def test_rolling_refits_are_pre_day_and_reproducible(self):
        args = (self.rows, '2023-02-01', '2023-03-01')
        run = rolling_backtest(*args, retrospective=True, min_train=1)
        self.assertEqual(run, rolling_backtest(*args, retrospective=True, min_train=1))
        self.assertEqual([f['training_size'] for f in run['fits']], [1, 2])
        self.assertEqual(len(run['forecasts']), 4)
        self.assertTrue(all(f['trained_through'] < f['forecast_at'][:10] for f in run['fits']))
        with self.assertRaises(DataError):
            rolling_backtest(*args)

    def test_transform_is_frozen_on_training_only(self):
        train = [{**row('2023-01-01'), 'features': {'x': 1}},
                 {**row('2023-01-02'), 'features': {'x': 3}}]
        transform = TrainingTransform().fit(train, '2023-02-01', ['x'])
        holdout = [{**row('2023-03-01'), 'features': {'x': 100}}]
        before = transform.snapshot()
        self.assertEqual(transform.apply(holdout)[0]['features']['x'], 98)
        self.assertEqual(transform.snapshot(), before)
        self.assertEqual(TrainingTransform().fit(train, '2023-02-01').apply(train), train)
        with self.assertRaises(DataError):
            TrainingTransform().fit(holdout, '2023-02-01', ['x'])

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
