import unittest

from backend.profiles import position_attributes
from backend.profiles import tactical_roles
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
