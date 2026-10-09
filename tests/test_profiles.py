import unittest

from backend.profiles import position_attributes
from backend.temporal import DataError


class ProfileDefinitionTests(unittest.TestCase):
    def test_position_specific_weights_and_unknown_positions(self):
        self.assertEqual(sum(position_attributes('GK').values()), 1)
        self.assertNotIn('goalkeeping', position_attributes('ST'))
        with self.assertRaises(DataError):
            position_attributes('unknown')
