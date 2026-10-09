import unittest

from backend.ratings import player_rating
from backend.ratings import save_rating, dated_rating, METHODOLOGY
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

    def test_rating_versions_dates_methods_and_replay(self):
        self.statistics()
        rating = player_rating(self.store, 'p2', '2023-02-01', '2023-02-01T00:00:00Z')
        identifier = save_rating(self.store, rating)
        self.assertEqual(save_rating(self.store, rating), identifier)
        self.assertEqual(len(self.store.history('rating', identifier)), 1)
        # Derived snapshots created today must not masquerade as published in 2023.
        self.assertIsNone(dated_rating(self.store, 'p2', '2023-02-01', '2023-02-01T00:00:00Z'))
        rating['value'] = 55
        save_rating(self.store, rating)
        self.assertEqual(len(self.store.history('rating', identifier)), 2)
        self.assertEqual(self.store.get('rating', identifier, revision=1)['data']['value'], 50)
        self.assertNotEqual(save_rating(self.store, dict(rating, methodology_version='experimental')), identifier)
