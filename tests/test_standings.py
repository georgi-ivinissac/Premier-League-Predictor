"""League rules, corrections, cutoffs, sanctions, and reproducible outputs."""

import copy
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from backend.canonical import CanonicalStore
from backend.config import load_config
from backend.standings import (DEFAULT_RULES, _rank, _row, calculate_standings, import_adjustments,
                               load_rules, publish_standings, validate_rules)
from backend.temporal import DataError


EVIDENCE = {'provider': 'test', 'source': 'synthetic:standings'}


class StandingsTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.store = CanonicalStore(self.root / 'table.sqlite', clock=lambda: '2026-10-07T12:00:00Z')
        self.addCleanup(self.store.close)
        self.put('competition', id='eng-premier-league', name='Test league', country='GB', division=1,
                 competition_type='league', season_format='autumn_spring')
        self.put('season', id='eng-premier-league:2023', competition_id='eng-premier-league', start_year=2023, label='2023-24')
        for club in ('a', 'b', 'c'):
            self.put('club', id=club, name=club.upper(), country='GB')
        self.rules = copy.deepcopy(load_rules(DEFAULT_RULES, 'eng-premier-league', 2023))
        self.rules['teams'] = 2
        self.rules['decision_boundaries'] = [1]
        self.serial = 0

    def put(self, kind, **data):
        return self.store.put(kind, data, EVIDENCE)

    def game(self, home, away, hg, ag, day='2023-09-01', **patch):
        self.serial += 1
        identifier = 'game-' + str(self.serial)
        self.put('fixture', id=identifier, competition_id='eng-premier-league', season_id='eng-premier-league:2023',
                 home_club_id=home, away_club_id=away, scheduled_date=day, actual_date=day, status='completed', **patch)
        self.put('result', id=identifier + ':result', fixture_id=identifier, regular_home_goals=hg, regular_away_goals=ag)
        return identifier

    def table(self, day='2024-05-20', **options):
        return calculate_standings(self.store, 'eng-premier-league', 2023, day, rules=self.rules, **options)

    def rank(self, league, rows, games, final=False, decisive=False):
        rules = load_rules(DEFAULT_RULES, league, 2023)
        flags = set()
        return _rank(list(rows), rows, games, rules, {}, final, decisive, flags), flags

    def test_profiles_are_dated_and_unknown_seasons_are_not_guessed(self):
        document = json.loads(DEFAULT_RULES.read_text())
        for profile in document['profiles']:
            validate_rules(profile)
        self.assertIsNone(load_rules(DEFAULT_RULES, 'fra-ligue-one', 2019))
        self.assertIsNone(load_rules(DEFAULT_RULES, 'eng-championship', 2023))
        invalid = copy.deepcopy(self.rules)
        invalid['criteria'] = ['alphabetical']
        with self.assertRaises(DataError):
            validate_rules(invalid)

    def test_future_games_and_knockout_rounds_do_not_change_table(self):
        self.game('a', 'b', 1, 0)
        self.game('b', 'a', 9, 0, day='2024-06-01')
        self.game('b', 'c', 8, 0, round='Playoff, Final')
        table = self.table()
        self.assertEqual(table['matches_counted'], 1)
        self.assertEqual(table['rows'][0]['points'], 3)
        self.assertEqual(len(table['excluded_fixtures']), 1)
        self.assertNotIn('c', [row['club_id'] for row in table['rows']])

    def test_regular_time_and_halftime_are_independent_and_missing_halftime_is_null(self):
        identifier = self.game('a', 'b', 2, 1)
        self.put('result', id=identifier + ':result', halftime_home_goals=0, halftime_away_goals=1)
        table = self.table()
        self.assertEqual(table['rows'][0]['points'], 3)
        self.assertEqual(table['rows'][0]['halftime']['points'], 0)
        self.game('b', 'a', 0, 0)
        self.assertTrue(all(row['halftime'] is None for row in self.table()['rows']))

    def test_extra_time_and_shootouts_are_excluded_from_league_table(self):
        identifier = self.game('a', 'b', 1, 1)
        self.put('result', id=identifier + ':result', extra_home_goals=1, extra_away_goals=0,
                 penalty_home_goals=4, penalty_away_goals=3)
        table = self.table()
        self.assertEqual(table['matches_counted'], 0)
        self.assertIn('nonleague_score_periods_excluded', table['flags'])

    def test_unknown_rules_keep_goals_but_withhold_points_and_positions(self):
        self.game('a', 'b', 2, 0)
        file = self.root / 'rules.json'
        file.write_text('{"profiles": []}')
        table = calculate_standings(self.store, 'eng-premier-league', 2023, '2024-05-20', rules_path=file)
        self.assertIn('competition_rules_unavailable', table['flags'])
        self.assertIsNone(table['rows'][0]['points'])
        self.assertIsNone(table['rows'][0]['position'])
        self.assertNotIn('shared_position', table['rows'][0]['flags'])
        self.assertEqual(sum(row['goals_for'] for row in table['rows']), 2)

    def test_dated_adjustments_apply_deltas_without_rewriting_earned_points(self):
        self.game('a', 'b', 1, 0)
        for identifier, day, points in [('deduction', '2023-11-17', -10), ('appeal', '2024-02-26', 4)]:
            self.put('event', id=identifier, club_id='a', event_type='points_adjustment', occurred_date=day,
                     timestamp_precision='date_only',
                     details_json={'competition_id': 'eng-premier-league', 'season_id': 'eng-premier-league:2023', 'points': points})
        def a(day):
            return next(row for row in self.table(day)['rows'] if row['club_id'] == 'a')
        self.assertEqual(a('2023-11-16')['points'], 3)
        self.assertEqual(a('2023-11-17')['points'], -7)
        self.assertEqual(a('2024-02-26')['points'], -3)
        self.assertEqual(a('2024-02-26')['earned_points'], 3)

    def test_rule_points_are_configurable(self):
        self.rules['points']['win'] = 2
        self.game('a', 'b', 2, 0)
        self.assertEqual(self.table()['rows'][0]['points'], 2)

    def test_final_requires_complete_two_leg_schedule(self):
        self.game('a', 'b', 1, 0)
        self.assertIn('final_table_incomplete', self.table(final=True)['flags'])
        self.game('b', 'a', 1, 0)
        self.assertTrue(self.table(final=True)['final'])

    def test_premier_league_uses_joint_positions_except_decisive_final_ties(self):
        rows = {club: _row(club, club) for club in ('a', 'b')}
        games = [('a', 'b', 1, 0), ('b', 'a', 0, 0)]
        self.assertEqual(self.rank('eng-premier-league', rows, games)[0], [['a', 'b']])
        self.assertEqual(self.rank('eng-premier-league', rows, games, True, True)[0], [['a'], ['b']])

    def test_germany_uses_aggregate_score_not_h2h_points(self):
        rows = {club: _row(club, club) for club in ('a', 'b', 'c')}
        # A wins four narrow games; B's heavy victory wins the aggregate criterion.
        games = [('a', 'b', 1, 0), ('b', 'a', 5, 0), ('a', 'c', 1, 0),
                 ('c', 'a', 0, 1), ('b', 'c', 0, 1), ('c', 'b', 1, 0)]
        ranked, _ = self.rank('ger-bundesliga', rows, games)
        self.assertEqual(ranked[0], ['b'])

    def test_germany_does_not_use_away_goals_before_direct_legs_complete(self):
        rows = {club: _row(club, club) for club in ('a', 'b')}
        rows['b']['away_goals'] = 9
        ranked, flags = self.rank('ger-bundesliga', rows, [('a', 'b', 0, 0)])
        self.assertEqual(ranked, [['a', 'b']])
        self.assertIn('head_to_head_incomplete', flags)

    def test_france_skips_incomplete_h2h_then_uses_overall_goals(self):
        rows = {club: _row(club, club) for club in ('a', 'b')}
        rows['b']['goals_for'] = 9
        self.assertEqual(self.rank('fra-ligue-one', rows, [('a', 'b', 2, 0)])[0], [['b'], ['a']])

    def test_france_h2h_precedes_overall_goals_when_both_legs_complete(self):
        rows = {club: _row(club, club) for club in ('a', 'b')}
        rows['b']['goals_for'] = 9
        self.assertEqual(self.rank('fra-ligue-one', rows,
                         [('a', 'b', 2, 0), ('b', 'a', 0, 0)])[0], [['a'], ['b']])

    def test_fair_play_missing_does_not_invent_order(self):
        rows = {club: _row(club, club) for club in ('a', 'b')}
        ranked, flags = self.rank('fra-ligue-one', rows, [('a', 'b', 0, 0), ('b', 'a', 0, 0)])
        self.assertEqual(ranked, [['a', 'b']])
        self.assertIn('fair_play_unavailable', flags)
        rules = load_rules(DEFAULT_RULES, 'fra-ligue-one', 2023)
        self.assertEqual(_rank(list(rows), rows, [('a', 'b', 0, 0), ('b', 'a', 0, 0)],
                         rules, {'a': 4, 'b': 2}, True, False, set()), [['b'], ['a']])

    def test_spain_restarts_partial_mini_league_for_remaining_pair(self):
        rows = {club: _row(club, club) for club in ('a', 'b', 'c')}
        # A and B earn seven each in the mini-league, C earns three.
        # Aggregate mini-league GD favours B, but the pair's direct GD favours A.
        games = [('a', 'b', 1, 0), ('b', 'a', 0, 0), ('a', 'c', 1, 0),
                 ('c', 'a', 1, 0), ('b', 'c', 8, 0), ('c', 'b', 0, 8)]
        ranked, _ = self.rank('esp-la-liga', rows, games)
        self.assertEqual(ranked, [['a'], ['b'], ['c']])

    def test_italy_final_title_points_tie_requires_playoff_despite_seeding(self):
        self.rules = copy.deepcopy(load_rules(DEFAULT_RULES, 'ita-serie-a', 2023))
        self.rules['teams'] = 2
        self.rules['points_playoff_boundaries'] = [1]
        self.game('a', 'b', 1, 0)
        self.game('b', 'a', 3, 0)
        table = self.table(final=True)
        self.assertIn('points_tie_playoff_required', table['flags'])
        self.assertEqual(table['rows'][0]['club_id'], 'b')
        self.assertTrue(all(row['position'] is None for row in table['rows']))

    def test_export_separates_derived_snapshots_and_published_csv(self):
        self.game('a', 'b', 1, 0)
        config = replace(load_config(), derived_directory=self.root / 'derived', reports_directory=self.root / 'output')
        first = publish_standings(config, self.table())
        second = publish_standings(config, self.table())
        self.assertEqual(first, second)
        self.assertTrue(Path(first['snapshot']).is_relative_to(config.derived_directory))
        self.assertTrue(Path(first['csv']).is_relative_to(config.reports_directory))
        self.assertIn('points_adjustments_unverified', json.loads(Path(first['snapshot']).read_text())['flags'])

    def test_home_away_and_before_after_halftime_legacy_statistics(self):
        first = self.game('a', 'b', 3, 1)
        second = self.game('b', 'a', 2, 2)
        self.put('result', id=first + ':result', halftime_home_goals=1, halftime_away_goals=1)
        self.put('result', id=second + ':result', halftime_home_goals=1, halftime_away_goals=0)
        a = next(row for row in self.table()['rows'] if row['club_id'] == 'a')
        self.assertEqual((a['home_points'], a['away_points'], a['home_goals'], a['away_goals']), (3, 1, 3, 2))
        self.assertEqual((a['goals_before_halftime'], a['goals_after_halftime'], a['conceded_before_halftime'],
                          a['conceded_after_halftime']), (1, 4, 2, 1))
        self.assertEqual(a['points_per_game'], 2)

    def test_adjustment_declarations_rollback_as_a_unit(self):
        path = self.root / 'adjustments.json'
        good = {'id': 'adjustment', 'event_type': 'points_adjustment', 'club_id': 'a',
                'effective_date': '2023-10-01', 'reference': 'https://example.test/decision',
                'details': {'competition_id': 'eng-premier-league', 'season_id': 'eng-premier-league:2023', 'points': -1}}
        path.write_text(json.dumps({'events': [good, {**good, 'id': 'bad', 'reference': ''}]}))
        with self.assertRaises(DataError):
            import_adjustments(self.store, path)
        self.assertIsNone(self.store.current('event', 'adjustment'))
