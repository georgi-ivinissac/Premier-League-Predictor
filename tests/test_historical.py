"""Effective-date and information-date queries must not leak later revisions."""

import tempfile
import unittest
from pathlib import Path

from backend.canonical import CanonicalStore
from backend.historical import club_as_of, matches_as_of, relations_as_of
from backend.standings import DEFAULT_RULES, calculate_standings, load_rules


PROVENANCE = {'provider': 'test', 'source': 'synthetic:dated-history'}


class HistoricalTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = CanonicalStore(Path(directory.name) / 'history.sqlite', clock=lambda: '2026-10-07T12:00:00Z')
        self.addCleanup(self.store.close)
        self.known = '2023-08-01T12:00:00Z'
        for league, division in [('eng-premier-league', 1), ('eng-championship', 2)]:
            self.put('competition', id=league, name=league, country='GB', division=division,
                     competition_type='league', season_format='autumn_spring')
            self.put('season', id=league + ':2023', competition_id=league, start_year=2023, label='2023-24')
        for club in ('owner', 'borrower'):
            self.put('club', id=club, name=club, country='GB')
        self.put('player', id='player', name='Player')
        for manager in ('old-manager', 'new-manager'):
            self.put('manager', id=manager, name=manager)

    def put(self, entity_kind, **data):
        return self.store.put(entity_kind, data, PROVENANCE, first_known_at=self.known)

    def game(self):
        self.put('fixture', id='match', competition_id='eng-premier-league', season_id='eng-premier-league:2023',
                 home_club_id='owner', away_club_id='borrower', status='completed',
                 scheduled_date='2023-09-01', actual_date='2023-09-01')
        self.put('result', id='result', fixture_id='match', regular_home_goals=1, regular_away_goals=0)

    def test_match_result_correction_has_separate_effective_and_known_cutoffs(self):
        self.game()
        self.known = '2023-10-01T12:00:00Z'
        self.put('result', id='result', regular_home_goals=0, regular_away_goals=2)
        early = matches_as_of(self.store, '2023-09-02', known_at='2023-09-02T23:00:00Z')
        retrospective = matches_as_of(self.store, '2023-09-02')
        self.assertEqual(early['matches'][0]['result']['data']['regular_home_goals'], 1)
        self.assertEqual(retrospective['matches'][0]['result']['data']['regular_away_goals'], 2)
        self.assertEqual(matches_as_of(self.store, '2023-08-31')['matches'], [])
        self.assertEqual(early['knowledge_mode'], 'contemporary')
        self.assertEqual(retrospective['knowledge_mode'], 'retrospective')

    def test_historical_standings_uses_eligible_result_revision(self):
        self.game()
        self.known = '2023-10-01T12:00:00Z'
        self.put('result', id='result', regular_home_goals=0, regular_away_goals=2)
        rules = load_rules(DEFAULT_RULES, 'eng-premier-league', 2023)
        early = calculate_standings(self.store, 'eng-premier-league', 2023, '2023-09-02', rules=rules,
                                   known_at='2023-09-02T23:00:00Z')
        later = calculate_standings(self.store, 'eng-premier-league', 2023, '2023-09-02', rules=rules)
        self.assertEqual(early['rows'][0]['club_id'], 'owner')
        self.assertEqual(later['rows'][0]['club_id'], 'borrower')

    def test_membership_filters_historical_payload_not_current_projection(self):
        self.put('club_membership', id='membership', club_id='owner', competition_id='eng-championship',
                 season_id='eng-championship:2023', effective_from='2023-08-01', effective_to='2024-01-01',
                 boundary_precision='exact', basis='synthetic-registration')
        self.known = '2023-10-01T12:00:00Z'
        self.put('club_membership', id='membership', competition_id='eng-premier-league',
                 season_id='eng-premier-league:2023')
        early = relations_as_of(self.store, 'club_membership', '2023-09-01',
                                known_at='2023-09-02T23:00:00Z', competition_id='eng-championship')
        self.assertEqual(len(early), 1)
        self.assertEqual(relations_as_of(self.store, 'club_membership', '2023-09-01',
                         competition_id='eng-championship'), [])
        self.assertEqual(club_as_of(self.store, 'owner', '2024-01-01')['memberships'], [])

    def test_loan_departure_and_return_use_exclusive_end_dates(self):
        self.put('squad_membership', id='registration', player_id='player', club_id='owner',
                 kind='registration', first_team=True, effective_from='2023-08-01')
        self.store.register_loan('player', 'owner', 'borrower', '2023-09-01', '2024-01-01', PROVENANCE,
                                 first_known_at=self.known)
        self.assertEqual(len(club_as_of(self.store, 'owner', '2023-08-31')['squad']), 1)
        self.assertEqual(club_as_of(self.store, 'owner', '2023-09-01')['squad'], [])
        self.assertEqual(len(club_as_of(self.store, 'borrower', '2023-09-01')['squad']), 1)
        self.assertEqual(len(club_as_of(self.store, 'owner', '2024-01-01')['squad']), 1)
        self.assertEqual(club_as_of(self.store, 'borrower', '2024-01-01')['squad'], [])

    def test_manager_change_boundary_and_later_correction_do_not_leak(self):
        self.put('manager_tenure', id='old', manager_id='old-manager', club_id='owner',
                 effective_from='2023-08-01', effective_to='2023-10-01')
        self.put('manager_tenure', id='new', manager_id='new-manager', club_id='owner', effective_from='2023-10-01')
        self.assertEqual(club_as_of(self.store, 'owner', '2023-09-30')['managers'][0]['manager']['entity_id'], 'old-manager')
        self.assertEqual(club_as_of(self.store, 'owner', '2023-10-01')['managers'][0]['manager']['entity_id'], 'new-manager')
        self.known = '2023-11-01T12:00:00Z'
        self.put('manager_tenure', id='new', club_id='borrower')
        early = club_as_of(self.store, 'owner', '2023-10-01', known_at='2023-10-02T12:00:00Z')
        self.assertEqual(early['managers'][0]['manager']['entity_id'], 'new-manager')

    def test_missing_first_known_uses_observation_time_conservatively(self):
        self.store.put('player', {'id': 'late-player', 'name': 'Late source'}, PROVENANCE, event_at='2000-01-01')
        self.put('squad_membership', id='late-registration', player_id='late-player', club_id='owner',
                 kind='registration', effective_from='2023-08-01')
        context = club_as_of(self.store, 'owner', '2023-09-01', known_at='2023-09-02T12:00:00Z')
        self.assertIn('player_identity_unavailable', context['flags'])
        self.assertIsNone(context['squad'][0]['player'])

    def test_recording_cutoff_is_independent_of_first_known(self):
        context = club_as_of(self.store, 'owner', '2023-09-01', recorded_at='2023-09-01T12:00:00Z')
        self.assertIn('club_unavailable_at_cutoff', context['flags'])

    def test_completed_fixture_without_result_is_explicitly_missing(self):
        self.game()
        self.known = '2023-10-01T12:00:00Z'
        self.put('fixture', id='missing', competition_id='eng-premier-league', season_id='eng-premier-league:2023',
                 home_club_id='owner', away_club_id='borrower', status='completed',
                 scheduled_date='2023-09-02', actual_date='2023-09-02')
        self.assertEqual(matches_as_of(self.store, '2023-09-02')['missing_results'], ['missing'])
        self.assertIn('results_unavailable', matches_as_of(self.store, '2023-09-02')['flags'])

    def test_awarded_result_uses_decision_date_without_inventing_play_time(self):
        self.game()
        self.put('fixture', id='match', actual_date=None)
        self.put('result', id='result', result_status='awarded')
        self.assertEqual(len(matches_as_of(self.store, '2023-09-01')['matches']), 1)
        self.assertIsNone(matches_as_of(self.store, '2023-09-01')['matches'][0]['fixture']['data']['actual_utc'])

    def test_postponed_fixture_is_counted_only_on_actual_play_date(self):
        self.put('fixture', id='late', competition_id='eng-premier-league', season_id='eng-premier-league:2023',
                 home_club_id='owner', away_club_id='borrower', status='postponed', scheduled_date='2024-05-26')
        self.assertEqual(matches_as_of(self.store, '2024-05-26')['matches'], [])
        self.put('fixture', id='late', status='completed', actual_date='2024-06-02')
        self.put('result', id='late-result', fixture_id='late', regular_home_goals=2, regular_away_goals=3)
        self.assertEqual(matches_as_of(self.store, '2024-05-26')['matches'], [])
        self.assertEqual(len(matches_as_of(self.store, '2024-06-02')['matches']), 1)


if __name__ == '__main__':
    unittest.main()
