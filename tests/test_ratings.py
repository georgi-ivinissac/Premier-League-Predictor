import unittest
from backend.canonical import stable_id

from backend.ratings import player_rating
from backend.ratings import save_rating, dated_rating, METHODOLOGY
from backend.ratings import active_squad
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

    def registrations(self):
        for player in ('p1', 'p2', 'p3'):
            self.put('squad_membership', id='reg-' + player, player_id=player, club_id='club',
                     kind='registration', first_team=True, effective_from='2023-01-01')
        self.put('personnel_coverage', id='coverage', competition_id='league', club_id='club',
                 data_type='squads', effective_from='2023-01-01', effective_to='2024-01-01',
                 status='available', complete=1, fields_json=['first_team'])

    def test_active_squad_first_team_deduplication_and_loan_status(self):
        self.registrations()
        self.put('squad_membership', id='duplicate', player_id='p1', club_id='club',
                 kind='registration', first_team=True, effective_from='2023-01-01')
        self.store.register_loan('p1', 'club', 'borrower', '2023-02-01', '2023-03-01',
                                fixtures.fixtures.PROVENANCE, first_known_at=self.known)
        self.put('squad_membership', id=stable_id('loan', 'p1', 'borrower', 'loan_in', '2023-02-01'), first_team=True)
        squad = active_squad(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(squad['player_ids'], ['p2', 'p3'])
        self.assertTrue(squad['complete'])
