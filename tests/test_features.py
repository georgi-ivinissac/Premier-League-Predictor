"""Pre-match feature boundaries, sample coverage, and revision eligibility."""

import tempfile
import unittest
from pathlib import Path

from backend.canonical import CanonicalStore
from backend.features import build_fixture_features
from backend.temporal import DataError


SOURCE = {'provider': 'test', 'source': 'synthetic:feature-history'}


class FeatureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.store = CanonicalStore(Path(temporary.name) / 'features.sqlite', clock=lambda: '2026-10-08T12:00:00Z')
        self.addCleanup(self.store.close)
        self.known = '2023-08-01T12:00:00Z'
        for league in ('league', 'lower'):
            self.put('competition', id=league, name=league, country='GB', division=1,
                     competition_type='league', season_format='autumn_spring')
            for year in (2022, 2023):
                self.put('season', id=f'{league}:{year}', competition_id=league, start_year=year, label=str(year))
        for club in ('a', 'b', 'c', 'd'):
            self.put('club', id=club, name=club, country='GB')
        self.put('fixture', id='target', competition_id='league', season_id='league:2023', home_club_id='a',
                 away_club_id='b', scheduled_date='2023-09-15', scheduled_time='15:00', source_timezone='UTC', status='scheduled')

    def put(self, entity_kind, **data):
        return self.store.put(entity_kind, data, SOURCE, first_known_at=self.known)

    def game(self, identifier, day, home, away, hg, ag, *, league='league', year=2023, **patch):
        self.put('fixture', id=identifier, competition_id=league, season_id=f'{league}:{year}',
                 home_club_id=home, away_club_id=away, scheduled_date=day, actual_date=day, status='completed', **patch)
        self.put('result', id=identifier + ':result', fixture_id=identifier, regular_home_goals=hg, regular_away_goals=ag)

    def features(self, **options):
        return build_fixture_features(self.store, 'target', '2023-09-15T10:00:00Z', **options)

    def test_form_orders_and_windows_past_matches_across_seasons(self):
        self.game('old', '2023-05-01', 'a', 'c', 4, 0, year=2022)
        self.game('one', '2023-09-01', 'c', 'a', 1, 0)
        self.game('two', '2023-09-05', 'a', 'c', 1, 1)
        self.game('three', '2023-09-10', 'a', 'd', 2, 0)
        form = self.features(window=3)['clubs']['home']['form']
        self.assertEqual(form['outcomes_oldest_first'], 'LDW')
        self.assertEqual(form['form_points_per_game'], 4 / 3)
        self.assertEqual([row['fixture_id'] for row in form['evidence']], ['one', 'two', 'three'])
        self.assertEqual(self.features(window=4)['clubs']['home']['form']['sample_size'], 4)

    def test_target_future_same_day_and_other_division_results_never_enter(self):
        self.game('past', '2023-09-01', 'a', 'c', 1, 0)
        self.game('same-day', '2023-09-15', 'a', 'c', 0, 9)
        self.game('future', '2023-09-16', 'a', 'c', 0, 9)
        self.game('different-division', '2023-09-02', 'a', 'c', 0, 9, league='lower')
        self.put('fixture', id='target', actual_date='2023-09-15', status='completed')
        self.put('result', id='target:result', fixture_id='target', regular_home_goals=0, regular_away_goals=9)
        result = self.features()['clubs']['home']['form']
        self.assertEqual((result['sample_size'], result['outcomes_oldest_first']), (1, 'W'))

    def test_later_result_correction_does_not_change_contemporary_features(self):
        self.game('past', '2023-09-01', 'a', 'c', 1, 0)
        early = self.features()
        self.known = '2023-10-01T12:00:00Z'
        self.put('result', id='past:result', regular_home_goals=0, regular_away_goals=9)
        self.assertEqual(self.features(), early)
        retrospective = self.features(retrospective=True)
        self.assertEqual(retrospective['clubs']['home']['form']['outcomes_oldest_first'], 'L')
        self.assertIn('retrospective_sources_not_contemporary_evidence', retrospective['flags'])

    def test_missing_history_is_null_and_sparse_history_is_flagged(self):
        form = self.features()['clubs']['home']['form']
        self.assertIsNone(form['win_rate'])
        self.assertIsNone(form['form_points_per_game'])
        self.assertIn('history_unavailable', form['flags'])
        self.game('past', '2023-09-01', 'a', 'c', 1, 0)
        self.assertIn('short_window', self.features()['clubs']['home']['form']['flags'])

    def test_awards_knockouts_and_extra_periods_are_not_played_form(self):
        self.game('award', '2023-09-01', 'a', 'c', 3, 0)
        self.put('result', id='award:result', result_status='awarded')
        self.game('cup', '2023-09-02', 'a', 'c', 3, 0, round='Playoff, Final')
        self.game('extra', '2023-09-03', 'a', 'c', 1, 1)
        self.put('result', id='extra:result', extra_home_goals=1, extra_away_goals=0)
        features = self.features()
        self.assertEqual(features['clubs']['home']['form']['sample_size'], 0)
        self.assertEqual(set(features['excluded_fixtures'].values()),
                         {'awarded_result', 'knockout_round', 'nonleague_score_periods'})

    def test_forecast_and_information_cutoffs_are_required(self):
        for timestamp in ('2023-09-15T15:00:00Z', '2023-09-16T10:00:00Z', '2023-09-15T10:00:00'):
            with self.assertRaises(DataError):
                build_fixture_features(self.store, 'target', timestamp)
        with self.assertRaises(DataError):
            self.features(window=True)
        with self.assertRaises(DataError):
            self.features(recorded_at='2023-09-15T10:00:00Z')
        self.store.put('fixture', {'id': 'late', 'competition_id': 'league', 'season_id': 'league:2023',
                       'home_club_id': 'a', 'away_club_id': 'b', 'scheduled_date': '2023-09-15', 'status': 'scheduled'}, SOURCE)
        with self.assertRaises(DataError):
            build_fixture_features(self.store, 'late', '2023-09-15T10:00:00Z')
        self.assertIn('target_kickoff_unverified', build_fixture_features(self.store, 'late',
                      '2023-09-15T10:00:00Z', retrospective=True)['flags'])

    def test_venue_windows_are_independent_of_overall_recent_window(self):
        self.game('home-old', '2023-09-01', 'a', 'c', 1, 0)
        self.game('away-one', '2023-09-02', 'c', 'a', 2, 0)
        self.game('away-two', '2023-09-03', 'd', 'a', 0, 0)
        a = self.features(window=2)['clubs']['home']
        self.assertEqual(a['form']['outcomes_oldest_first'], 'LD')
        self.assertEqual(a['venue']['home']['outcomes_oldest_first'], 'W')
        self.assertEqual(a['venue']['away']['outcomes_oldest_first'], 'LD')
        self.assertEqual(a['venue']['home']['form_points_per_game'], 3)
        self.assertEqual(a['venue']['away']['form_points_per_game'], 0.5)

    def test_neutral_matches_enter_form_but_not_venue_splits(self):
        self.game('neutral', '2023-09-01', 'a', 'c', 1, 0, neutral_site=True)
        a = self.features()['clubs']['home']
        self.assertEqual(a['form']['sample_size'], 1)
        self.assertEqual(a['venue']['home']['sample_size'], 0)
        self.assertEqual(a['venue']['neutral_matches_excluded'], 1)
        self.assertIn('neutral_matches_excluded', a['venue']['flags'])

    def test_venue_unknown_neutrality_and_missing_away_samples_are_explicit(self):
        self.game('home', '2023-09-01', 'a', 'c', 1, 0)
        venue = self.features()['clubs']['home']['venue']
        self.assertIn('neutral_site_unverified', venue['flags'])
        self.assertIsNone(venue['away']['win_rate'])
        self.assertIn('history_unavailable', venue['away']['flags'])
        self.put('fixture', id='home', neutral_site=False)
        self.assertNotIn('neutral_site_unverified', self.features()['clubs']['home']['venue']['flags'])

    def test_goals_and_half_splits_use_club_orientation_and_actual_denominators(self):
        self.game('away', '2023-09-01', 'c', 'a', 2, 1)
        self.game('home', '2023-09-02', 'a', 'd', 3, 0)
        self.put('result', id='away:result', halftime_home_goals=1, halftime_away_goals=1)
        self.put('result', id='home:result', halftime_home_goals=0, halftime_away_goals=0)
        a = self.features()['clubs']['home']
        goals = a['goals']
        self.assertEqual((goals['goals_for'], goals['goals_against'], goals['goal_difference']), (4, 2, 2))
        self.assertEqual((goals['goals_for_per_game'], goals['goals_against_per_game']), (2, 1))
        self.assertEqual((goals['clean_sheet_rate'], goals['failed_to_score_rate'],
                          goals['both_teams_scored_rate'], goals['over_2_5_goals_rate']), (0.5, 0, 0.5, 1))
        self.assertEqual((goals['first_half_goals_for_per_game'], goals['second_half_goals_for_per_game']), (0.5, 1.5))
        self.assertEqual(a['venue']['home']['goals']['goals_for_per_game'], 3)
        self.assertEqual(a['venue']['away']['goals']['goals_against_per_game'], 2)

    def test_partial_half_coverage_and_empty_goal_history_do_not_create_zero_averages(self):
        self.game('known-half', '2023-09-01', 'a', 'c', 1, 0)
        self.put('result', id='known-half:result', halftime_home_goals=0, halftime_away_goals=0)
        self.game('unknown-half', '2023-09-02', 'a', 'd', 2, 0)
        features = self.features()
        goals = features['clubs']['home']['goals']
        self.assertEqual(goals['halftime_sample_size'], 1)
        self.assertIsNone(goals['first_half_goals_for_per_game'])
        self.assertIn('halftime_unavailable', goals['flags'])
        self.assertIsNone(features['clubs']['away']['goals']['goals_for_per_game'])

    def test_goal_window_excludes_old_scores_and_future_goal_corrections(self):
        self.game('old', '2023-09-01', 'a', 'c', 9, 0)
        self.game('recent', '2023-09-02', 'a', 'c', 1, 0)
        early = self.features(window=1)
        self.assertEqual(early['clubs']['home']['goals']['goals_for'], 1)
        self.known = '2023-09-16T12:00:00Z'
        self.put('result', id='recent:result', regular_home_goals=20)
        self.assertEqual(self.features(window=1), early)

    def test_opposition_strength_excludes_subject_games_and_weights_encounters(self):
        self.game('a-c-one', '2023-09-01', 'a', 'c', 9, 0)
        self.game('a-c-two', '2023-09-02', 'c', 'a', 0, 9)
        self.game('a-d', '2023-09-03', 'a', 'd', 0, 0)
        self.game('c-d', '2023-09-04', 'c', 'd', 2, 0)
        self.game('b-d', '2023-09-05', 'b', 'd', 1, 1)
        opposition = self.features()['clubs']['home']['opposition']
        # C: 3 points/game. D: a loss and a draw = 0.5, excluding its draw with A.
        self.assertAlmostEqual(opposition['mean_recent_opponent_form_ppg'], (3 + 3 + 0.5) / 3)
        self.assertEqual(opposition['coverage_ratio'], 1)
        self.assertEqual(opposition['target_opponent']['form']['form_points_per_game'], 1)
        c = next(row for row in opposition['recent_opponents'] if row['club_id'] == 'c')
        self.assertEqual(c['meetings_in_form_window'], 2)
        self.assertEqual([row['fixture_id'] for row in c['form']['evidence']], ['c-d'])

    def test_unknown_opposition_does_not_silently_drop_uncovered_encounters(self):
        self.game('a-c', '2023-09-01', 'a', 'c', 1, 0)
        self.game('a-d', '2023-09-02', 'a', 'd', 1, 0)
        self.game('c-b', '2023-09-03', 'c', 'b', 1, 0)
        opposition = self.features()['clubs']['home']['opposition']
        self.assertEqual((opposition['recent_encounters'], opposition['covered_encounters']), (2, 1))
        self.assertEqual(opposition['coverage_ratio'], 0.5)
        self.assertIsNone(opposition['mean_recent_opponent_form_ppg'])
        self.assertIn('recent_opposition_coverage_incomplete', opposition['flags'])

    def test_opposition_ignores_other_divisions_and_future_results_or_corrections(self):
        self.game('a-c', '2023-09-01', 'a', 'c', 1, 0)
        self.game('c-d', '2023-09-02', 'c', 'd', 1, 0)
        early = self.features()
        self.game('c-lower', '2023-09-03', 'c', 'd', 0, 9, league='lower')
        self.game('c-future', '2023-09-16', 'c', 'd', 0, 9)
        self.known = '2023-09-16T12:00:00Z'
        self.put('result', id='c-d:result', regular_home_goals=0, regular_away_goals=9)
        self.assertEqual(self.features(), early)

    def test_cup_competitions_are_not_silently_treated_as_league_form(self):
        self.put('competition', id='league', competition_type='domestic_cup', division=None)
        with self.assertRaisesRegex(DataError, 'league competition'):
            self.features()
