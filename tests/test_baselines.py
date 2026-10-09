import unittest

from backend.baselines import FrequencyBaseline, PoissonBaseline, poisson_probabilities, training_rows
from backend.temporal import DataError


def row(day, hg=1, ag=0, home='a', away='b', identifier=None):
    return {'fixture_id': identifier or day, 'competition_id': 'league', 'date': day,
            'home_goals': hg, 'away_goals': ag, 'home': home, 'away': away, 'neutral': False,
            'known_at': day + 'T23:00:00Z'}


class BaselineTests(unittest.TestCase):
    def test_poisson_distribution_and_sparse_fallback(self):
        p = poisson_probabilities(1, 1)
        self.assertAlmostEqual(sum(p.values()), 1)
        self.assertAlmostEqual(p['home'], p['away'])
        self.assertAlmostEqual(p['draw'], .308508322553671, places=10)
        model = PoissonBaseline().fit([row('2023-01-01', 2, 1)])
        prediction = model.predict({'competition_id': 'league', 'home': 'new', 'away': 'other', 'neutral': False})
        self.assertEqual(prediction['expected_goals'], {'home': 2, 'away': 1})
        self.assertIn('sparse_club_history_pooled', prediction['flags'])
        neutral = model.predict({'competition_id': 'league', 'home': 'a', 'away': 'b', 'neutral': True})
        self.assertEqual(neutral['expected_goals'], {'home': 1.5, 'away': 1.5})
        with self.assertRaises(DataError):
            poisson_probabilities(float('nan'), 1)

    def test_frequency_smoothing_and_league_guard(self):
        model = FrequencyBaseline().fit([row('2023-01-01'), row('2023-01-02', 0, 0)])
        prediction = model.predict({'competition_id': 'league'})
        self.assertEqual(prediction['probabilities'], {'home': .4, 'draw': .4, 'away': .2})
        with self.assertRaises(DataError):
            model.predict({'competition_id': 'other'})
        with self.assertRaises(DataError):
            FrequencyBaseline().fit([])

    def test_information_and_same_day_cutoffs(self):
        past = row('2023-01-01')
        late = {**past, 'known_at': '2023-02-01T00:00:00Z'}
        same = row('2023-01-02')
        self.assertEqual(training_rows([past, late, same], '2023-01-02T12:00:00Z'), [past])
        self.assertEqual(training_rows([past, late, same], '2023-01-02T12:00:00Z', retrospective=True), [past, late])
