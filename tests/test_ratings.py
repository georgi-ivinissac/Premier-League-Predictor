import unittest

from backend.ratings import player_rating
from tests import test_profiles as fixtures


class RatingTests(unittest.TestCase):
    setUp = fixtures.DatedProfileTests.setUp
    put = fixtures.DatedProfileTests.put
    statistics = fixtures.DatedProfileTests.statistics

    def test_position_rating_scale_components_and_evidence_minimum(self):
        self.statistics()
        rating = player_rating(self.store, 'p2', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(rating['value'], 50)
        self.assertEqual(rating['methodology_version'], 'sporting-peer-rating-v1')
        self.assertEqual(player_rating(self.store, 'p2', '2023-01-12',
                         '2023-01-12T00:00:00Z')['status'], 'unavailable')
        self.assertIn('profile', rating['components'])
