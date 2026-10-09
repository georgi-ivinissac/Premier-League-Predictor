import unittest

from backend.evaluate_baselines import evaluate_league
import test_features


class EvaluationReproductionTests(unittest.TestCase):
    setUp = test_features.FeatureTests.setUp
    put = test_features.FeatureTests.put
    game = test_features.FeatureTests.game

    def test_chronological_evaluation_reproduction(self):
        for day in range(1, 31):
            self.game(f'past-{day}', f'2023-08-{day:02}', 'a', 'b', day % 3, day % 2)
        self.game('validation', '2023-10-01', 'a', 'b', 1, 1)
        self.game('test', '2024-01-01', 'a', 'b', 0, 1)
        result = evaluate_league(self.store, 'league', history_start='2023-08-01',
                                validation_start='2023-10-01', test_start='2024-01-01',
                                test_end='2024-06-01', retrospective=True)
        self.assertTrue(result['repeat_equal'])
        self.assertEqual(len(result['run']['forecasts']), 4)

    def test_contemporary_training_respects_selected_history_range(self):
        self.game('too-old', '2023-01-01', 'a', 'b', 99, 0)
        for day in range(1, 31):
            self.game(f'past-{day}', f'2023-08-{day:02}', 'a', 'b', day % 3, day % 2)
        self.game('validation', '2023-10-01', 'a', 'b', 1, 1)
        self.game('test', '2024-01-01', 'a', 'b', 0, 1)
        result = evaluate_league(self.store, 'league', history_start='2023-08-01',
                                validation_start='2023-10-01', test_start='2024-01-01', test_end='2024-06-01')
        self.assertEqual([r['training_size'] for r in result['run']['fits']], [30, 31])
