import unittest

from backend.profiles import position_attributes
from backend.profiles import tactical_roles
from backend.profiles import fit_normalizer, normalized_attributes
from backend.temporal import DataError


class ProfileDefinitionTests(unittest.TestCase):
    def test_position_specific_weights_and_unknown_positions(self):
        self.assertEqual(sum(position_attributes('GK').values()), 1)
        self.assertNotIn('goalkeeping', position_attributes('ST'))
        with self.assertRaises(DataError):
            position_attributes('unknown')

    def test_roles_require_all_components_and_position_support(self):
        self.assertEqual(tactical_roles({'passing': 60}, 'CM'), {})
        self.assertEqual(tactical_roles({'passing': 60, 'progression': 80}, 'CM'), {'distributor': 70})
        self.assertNotIn('shot_stopper', tactical_roles({'goalkeeping': 90}, 'ST'))

    def test_normalization_minutes_peers_competition_era_and_opposition(self):
        def row(player, count, minutes=90, competition='league', day='2023-01-01', strength=1):
            return dict(entity_id=player + competition + day, version=1, content_hash=player,
                        data=dict(subject_id=player, subject_kind='player', competition_id=competition,
                        effective_date=day, position='CM', definition_version='v1', minutes=minutes,
                        opposition_strength=strength, metrics_json={'passes_completed': count}))
        rows = [row('a', 10), row('b', 20), row('c', 60, 180)]
        model = fit_normalizer(rows)
        self.assertAlmostEqual(normalized_attributes(model, 'b', 'CM')['passing'], 50)
        self.assertEqual(normalized_attributes(fit_normalizer(rows[:2]), 'b', 'CM'), {})
        self.assertEqual(normalized_attributes(fit_normalizer([rows[0], rows[1],
                         row('c', 20, competition='other')]), 'b', 'CM'), {})
        self.assertEqual(normalized_attributes(fit_normalizer([rows[0], rows[1],
                         row('c', 20, day='2013-01-01')]), 'b', 'CM'), {})
        adjusted = fit_normalizer([row('a', 10, strength=2), row('b', 20), row('c', 30)])
        self.assertAlmostEqual(normalized_attributes(adjusted, 'a', 'CM')['passing'], 100 / 3)
