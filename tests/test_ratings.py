import unittest
import json
import subprocess
import sys
from backend.canonical import stable_id

from backend.ratings import player_rating
from backend.ratings import save_rating, dated_rating, METHODOLOGY
from backend.ratings import active_squad
from backend.ratings import team_rating
from backend.ratings import fallback_rating, save_team_rating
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

    def test_player_rating_pipeline_across_five_top_leagues(self):
        leagues = (
            ('eng-premier-league', 'GB'),
            ('ger-bundesliga', 'DE'),
            ('esp-la-liga', 'ES'),
            ('fra-ligue-one', 'FR'),
            ('ita-serie-a', 'IT'),
        )
        for competition_id, country in leagues:
            self.put('competition', id=competition_id, name=competition_id,
                     country=country, division=1, competition_type='league',
                     season_format='calendar_year')
            for player_index, player in enumerate(
                    f'{competition_id}-p{index}' for index in range(3)):
                self.put('player', id=player, name=player, position='CM')
                for sample in range(5):
                    value = (player_index + 1) * 20
                    self.put(
                        'profile_input', id=f'{player}-{sample}',
                        subject_kind='player', subject_id=player,
                        club_id='club', competition_id=competition_id,
                        effective_date=f'2023-01-{10 + sample}', position='CM',
                        minutes=90, definition_version='synthetic-v1',
                        opposition_strength=1,
                        metrics_json={
                            'passes_completed': value,
                            'chances_created': value,
                            'progressive_actions': value,
                            'pressures': value,
                        },
                    )
            rating = player_rating(
                self.store, f'{competition_id}-p1',
                '2023-02-01', '2023-02-01T00:00:00Z',
            )
            self.assertEqual(rating['status'], 'available', competition_id)
            self.assertEqual(rating['value'], 50, competition_id)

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

    def rating_records(self, day='2023-02-01', values=(20, 50, 80)):
        for player, value in zip(('p1', 'p2', 'p3'), values):
            self.put('rating', id=stable_id('rating', player, day, METHODOLOGY), subject_kind='player',
                     subject_id=player, effective_date=day, value=value, confidence=0.8,
                     methodology_version=METHODOLOGY, data_cutoff=day + 'T00:00:00Z',
                     components_json={'basis': 'synthetic fixture'})

    def test_full_squad_mean_is_unweighted_and_lists_all_members(self):
        self.registrations()
        self.rating_records(values=(10, 40, 100))
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')['full_squad']
        self.assertEqual(result['value'], 50)
        self.assertEqual(result['member_count'], 3)
        self.assertEqual([row['value'] for row in result['members']], [10, 40, 100])

    def test_supported_prior_fallback_is_explicit_and_confidence_decays(self):
        self.registrations()
        self.rating_records(day='2023-01-25')
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')['full_squad']
        self.assertEqual(result['value'], 50)
        self.assertEqual(result['estimated_player_ids'], ['p1', 'p2', 'p3'])
        self.assertLess(result['confidence'], 0.4)
        self.assertIsNone(fallback_rating(self.store, 'p1', '2024-02-01', '2024-02-01T00:00:00Z'))

    def test_unrated_member_makes_full_mean_unavailable_without_omission(self):
        self.registrations()
        self.rating_records(values=(20, 50, None))
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')['full_squad']
        self.assertIsNone(result['value'])
        self.assertEqual(result['member_count'], 3)
        self.assertEqual(result['missing_player_ids'], ['p3'])
        self.assertIn('unrated_players_without_supported_fallback', result['flags'])
        self.put('personnel_coverage', id='coverage', complete=0, status='partial')
        self.rating_records()
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')['full_squad']
        self.assertIsNone(result['value'])
        self.assertIn('squad_coverage_incomplete', result['flags'])

    def test_starting_xi_has_explicit_membership_and_distinct_mean(self):
        self.registrations()
        self.rating_records()
        data = fixtures.fixtures.PersonnelTests.lineup(self)
        for player in data['player_ids_json']:
            self.put('squad_membership', id='reg-' + player, player_id=player, club_id='club',
                     kind='registration', first_team=True, effective_from='2023-01-01')
            self.put('rating', id=stable_id('rating', player, '2023-02-01', METHODOLOGY), subject_kind='player',
                     subject_id=player, effective_date='2023-02-01', value=90, confidence=0.8,
                     methodology_version=METHODOLOGY, data_cutoff='2023-02-01T00:00:00Z')
        self.put('lineup', **data)
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z', fixture_id='fixture')
        self.assertEqual(result['starting_xi']['value'], 90)
        self.assertEqual(result['starting_xi']['member_count'], 11)
        self.assertEqual(result['starting_xi']['lineup_status'], 'confirmed')
        self.assertAlmostEqual(result['full_squad']['value'], (150 + 990) / 14)

    def test_available_squad_requires_coverage_and_excludes_known_absences(self):
        self.registrations()
        self.rating_records()
        self.put('availability', id='injury', player_id='p1', club_id='club', reason='injury',
                 effective_from='2023-01-20', effective_to='2023-02-10')
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertIsNone(result['available_squad']['value'])
        self.put('personnel_coverage', id='fitness', competition_id='league', club_id='club',
                 data_type='availability', effective_from='2023-01-01', effective_to='2024-01-01',
                 status='available', complete=1, fields_json=['injury', 'suspension'])
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(result['available_squad']['value'], 65)
        self.assertEqual(result['available_squad']['excluded_player_ids'], ['p1'])
        self.assertEqual(result['full_squad']['value'], 50)

    def test_historical_transfer_and_late_registration_correction(self):
        self.registrations()
        self.rating_records()
        self.put('squad_membership', id='reg-p1', effective_to='2023-02-01')
        self.put('squad_membership', id='borrower-p1', player_id='p1', club_id='borrower',
                 kind='registration', first_team=True, effective_from='2023-02-01')
        cutoff = '2023-02-01T00:00:00Z'
        original = team_rating(self.store, 'club', '2023-02-01', cutoff)
        self.assertEqual(original['full_squad']['value'], 65)
        self.assertEqual(active_squad(self.store, 'borrower', '2023-02-01', cutoff)['player_ids'], ['p1'])
        self.known = '2023-03-01T00:00:00Z'
        self.put('squad_membership', id='reg-p1', effective_to='2023-03-01')
        self.assertEqual(original, team_rating(self.store, 'club', '2023-02-01', cutoff))
        self.assertEqual(active_squad(self.store, 'club', '2023-01-31',
                         '2023-01-31T00:00:00Z')['player_ids'], ['p1', 'p2', 'p3'])

    def test_reserve_and_unknown_first_team_status_are_explicit(self):
        self.registrations()
        self.put('squad_membership', id='reg-p3', first_team=False)
        squad = active_squad(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(squad['player_ids'], ['p1', 'p2'])
        self.assertTrue(squad['complete'])
        self.put('squad_membership', id='reg-p3', first_team=None)
        squad = active_squad(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertFalse(squad['complete'])
        self.assertIn('first_team_designation_unknown', squad['flags'])

    def test_player_and_team_reproduce_after_future_evidence_and_snapshot_replay(self):
        self.statistics()
        self.registrations()
        day, cutoff = '2023-02-01', '2023-02-01T00:00:00Z'
        player = player_rating(self.store, 'p2', day, cutoff)
        team = team_rating(self.store, 'club', day, cutoff)
        self.assertEqual(team['full_squad']['value'], 50)
        identifier = save_team_rating(self.store, team)
        self.assertEqual(save_team_rating(self.store, team), identifier)
        self.assertEqual(len(self.store.history('rating', identifier)), 1)
        self.known = '2023-03-01T00:00:00Z'
        self.put('profile_input', id='future', subject_kind='player', subject_id='p2',
                 club_id='club', competition_id='league', effective_date='2023-03-01',
                 position='CM', minutes=1000, definition_version='v1', metrics_json={'passes_completed': 100000})
        self.assertEqual(player, player_rating(self.store, 'p2', day, cutoff))
        self.assertEqual(team, team_rating(self.store, 'club', day, cutoff))

    def test_five_league_synthetic_rating_reproducibility(self):
        for league in ('eng-premier-league', 'ger-bundesliga', 'esp-la-liga', 'fra-ligue-one', 'ita-serie-a'):
            self.put('competition', id=league, name=league, country='test', division=1,
                     competition_type='league', season_format='autumn_spring')
            club = league + '-club'
            self.put('club', id=club, name=club, country='test')
            for index, count in enumerate((20, 40, 60)):
                player = league + f'-player-{index}'
                self.put('player', id=player, name=player, position='CM')
                self.put('squad_membership', id='reg-' + player, player_id=player, club_id=club,
                         kind='registration', first_team=True, effective_from='2023-01-01')
                for n in range(5):
                    self.put('profile_input', id=player + f'-{n}', subject_kind='player', subject_id=player,
                             club_id=club, competition_id=league, effective_date=f'2023-01-{10+n}',
                             position='CM', minutes=90, definition_version='v1', opposition_strength=1,
                             metrics_json=dict(passes_completed=count, chances_created=count / 10,
                                               progressive_actions=count / 5, pressures=count / 2))
            self.put('personnel_coverage', id='coverage-' + league, competition_id=league, club_id=club,
                     data_type='squads', effective_from='2023-01-01', effective_to='2024-01-01',
                     status='available', complete=1, fields_json=['first_team'])
            first = team_rating(self.store, club, '2023-02-01', '2023-02-01T00:00:00Z')
            self.assertEqual(first['full_squad']['value'], 50)
            self.assertEqual(first, team_rating(self.store, club, '2023-02-01', '2023-02-01T00:00:00Z'))

    def test_rating_and_profile_command_line_stages(self):
        self.statistics()
        self.registrations()
        common = ['--database', str(self.store.path), '--subject', 'club', '--kind', 'club',
                  '--as-of', '2023-02-01', '--known-at', '2023-02-01T00:00:00Z']
        rated = subprocess.run([sys.executable, '-m', 'backend.ratings', *common, '--save'],
                               capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(rated.stdout)['rating']['full_squad']['value'], 50)
        profiled = subprocess.run([sys.executable, '-m', 'backend.profiles', *common],
                                  capture_output=True, text=True, check=True)
        self.assertIn('team_style_evidence_unavailable', json.loads(profiled.stdout)['flags'])

    def test_loan_inclusion_exclusion_return_and_later_correction_in_means(self):
        self.registrations()
        self.rating_records()
        self.rating_records(day='2023-03-01')
        self.store.register_loan('p1', 'club', 'borrower', '2023-02-01', '2023-03-01',
                                fixtures.fixtures.PROVENANCE, first_known_at=self.known)
        loan = stable_id('loan', 'p1', 'borrower', 'loan_in', '2023-02-01')
        self.put('squad_membership', id=loan, first_team=True)
        self.put('personnel_coverage', id='borrower-coverage', competition_id='league', club_id='borrower',
                 data_type='squads', effective_from='2023-01-01', effective_to='2024-01-01',
                 status='available', complete=1, fields_json=['first_team'])
        cutoff = '2023-02-01T00:00:00Z'
        owner = team_rating(self.store, 'club', '2023-02-01', cutoff)
        borrower = team_rating(self.store, 'borrower', '2023-02-01', cutoff)
        self.assertEqual(owner['full_squad']['value'], 65)
        self.assertEqual(borrower['full_squad']['value'], 20)
        self.assertEqual(borrower['squad']['player_ids'], ['p1'])
        self.assertEqual(team_rating(self.store, 'club', '2023-03-01',
                         '2023-03-01T00:00:00Z')['full_squad']['value'], 50)
        self.assertIsNone(team_rating(self.store, 'borrower', '2023-03-01',
                          '2023-03-01T00:00:00Z')['full_squad']['value'])
        self.known = '2023-04-01T00:00:00Z'
        self.put('squad_membership', id=loan, first_team=False)
        self.assertEqual(borrower, team_rating(self.store, 'borrower', '2023-02-01', cutoff))

    def test_unsupported_fallbacks_and_future_ratings_cannot_fill_missing_members(self):
        self.registrations()
        self.rating_records(day='2023-01-25')
        prior = stable_id('rating', 'p3', '2023-01-25', METHODOLOGY)
        self.put('rating', id=prior, confidence=0.1)
        result = team_rating(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')['full_squad']
        self.assertIsNone(result['value'])
        self.assertEqual(result['missing_player_ids'], ['p3'])
        self.known = '2023-03-01T00:00:00Z'
        self.put('rating', id=prior, confidence=1.0)
        self.assertEqual(result, team_rating(self.store, 'club', '2023-02-01',
                         '2023-02-01T00:00:00Z')['full_squad'])
        self.assertIsNone(fallback_rating(self.store, 'p3', '2023-01-24', '2023-01-24T00:00:00Z'))

    def test_sparse_required_attribute_cannot_borrow_other_metric_minutes(self):
        self.statistics()
        for n in range(1, 5):
            self.put('profile_input', id=f'p2-{n}', metrics_json=dict(passes_completed=40,
                     chances_created=4, progressive_actions=8))
        rating = player_rating(self.store, 'p2', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertIsNone(rating['value'])
        self.assertIn('pressing', rating['components']['sparse_attributes'])
