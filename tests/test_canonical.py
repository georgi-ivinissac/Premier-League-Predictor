import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from backend.canonical import AmbiguousIdentity, CanonicalStore, ENTITY_TABLES
from backend.canonical_import import load_timezone_mapping
from backend.temporal import DataError, normalize_kickoff


PROVENANCE = {'provider': 'test', 'source': 'synthetic:test-fixture'}


class CanonicalTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.store = CanonicalStore(self.root / 'test.sqlite', clock=lambda: '2026-10-07T12:00:00Z')
        self.addCleanup(self.store.close)
        self.put('competition', id='league', name='League', country='GB', division=1,
                 competition_type='league', season_format='autumn_spring')
        self.put('season', id='season', competition_id='league', label='2020-21', start_year=2020)
        self.put('club', id='home', name='Same Name FC', country='GB')
        self.put('club', id='away', name='Same Name FC', country='GB')
        self.put('player', id='player-one', name='Alex Smith', birth_date='1990-01-01')
        self.put('player', id='player-two', name='Alex Smith', birth_date='1995-01-01')

    def put(self, entity_kind, **data):
        return self.store.put(entity_kind, data, PROVENANCE)

    def fixture(self, **patch):
        data = {'id': 'fixture', 'competition_id': 'league', 'season_id': 'season',
                'home_club_id': 'home', 'away_club_id': 'away', 'status': 'scheduled',
                'scheduled_date': '2020-08-01', 'scheduled_time': '15:00', 'source_timezone': 'Europe/London'}
        self.put('fixture', **{**data, **patch})

    def test_all_requested_tables_and_schema_version(self):
        tables = {row[0] for row in self.store.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertTrue(set(ENTITY_TABLES.values()).issubset(tables))
        self.assertEqual(self.store.connection.execute('PRAGMA user_version').fetchone()[0], 1)

    def test_provider_identity_and_no_silent_reassignment(self):
        self.store.map_provider('provider', 'player', '123', 'player-one', PROVENANCE)
        self.assertEqual(self.store.resolve_provider('provider', 'player', '123'), 'player-one')
        with self.assertRaises(DataError):
            self.store.map_provider('provider', 'player', '123', 'player-two', PROVENANCE)
        self.assertIsNone(self.store.resolve_provider('another-provider', 'player', '123'))

    def test_same_named_players_and_clubs_are_not_merged(self):
        for player in ('player-one', 'player-two'):
            self.store.add_alias('player', 'GB', 'Alex Smith', player, PROVENANCE)
        with self.assertRaises(AmbiguousIdentity):
            self.store.resolve_alias('player', 'GB', ' ALEX   SMITH ', '2020-01-01')
        self.assertNotEqual(self.store.current('club', 'home')['id'], self.store.current('club', 'away')['id'])

    def test_historical_alias_intervals(self):
        self.store.add_alias('club', 'GB', 'Historical Name', 'home', PROVENANCE,
                             effective_from='2000-01-01', effective_to='2010-01-01')
        self.assertEqual(self.store.resolve_alias('club', 'GB', 'historical name', '2009-12-31'), 'home')
        self.assertIsNone(self.store.resolve_alias('club', 'GB', 'historical name', '2010-01-01'))
        self.assertIsNone(self.store.resolve_alias('club', 'FR', 'historical name', '2009-12-31'))

    def test_memberships_and_exact_exclusive_end(self):
        self.put('club_membership', id='membership', club_id='home', competition_id='league',
                 season_id='season', effective_from='2020-08-01', effective_to='2021-06-01',
                 boundary_precision='exact', basis='provider-registration')
        self.assertEqual(len(self.store.records_at('club_membership', '2020-08-01', club_id='home')), 1)
        self.assertEqual(self.store.records_at('club_membership', '2021-06-01', club_id='home'), [])

    def test_loans_affect_dated_squads_and_return_at_end(self):
        self.put('squad_membership', id='registration', player_id='player-one', club_id='home',
                 kind='registration', first_team=True, effective_from='2020-01-01')
        self.store.register_loan('player-one', 'home', 'away', '2020-08-01', '2021-01-01', PROVENANCE)
        self.assertEqual(self.store.squad_at('home', '2020-08-01'), [])
        self.assertEqual(self.store.squad_at('away', '2020-08-01')[0]['data']['kind'], 'loan_in')
        self.assertEqual(len(self.store.squad_at('home', '2021-01-01')), 1)
        self.assertEqual(self.store.squad_at('away', '2021-01-01'), [])

    def test_manager_tenures_and_contracts(self):
        self.put('manager', id='manager', name='Manager')
        self.put('manager_tenure', id='tenure', manager_id='manager', club_id='home',
                 effective_from='2020-01-01', effective_to='2020-07-01')
        self.put('contract', id='contract', player_id='player-one', club_id='home',
                 effective_from='2020-01-01', effective_to='2022-01-01',
                 wage_amount=1000, currency='GBP', wage_period='week')
        self.assertEqual(len(self.store.records_at('manager_tenure', '2020-06-30')), 1)
        self.assertEqual(self.store.records_at('manager_tenure', '2020-07-01'), [])
        self.assertEqual(len(self.store.records_at('contract', '2021-01-01')), 1)

    def test_local_utc_conversion_preserves_timezone_round_and_neutral_flag(self):
        self.fixture(round='Matchday 1', neutral_site=True, venue_timezone='Europe/Paris')
        fixture = self.store.current('fixture', 'fixture')
        self.assertEqual(fixture['scheduled_utc'], '2020-08-01T14:00:00.000000+00:00')
        self.assertEqual(fixture['source_timezone'], 'Europe/London')
        self.assertEqual(fixture['venue_timezone'], 'Europe/Paris')
        self.assertEqual(fixture['round'], 'Matchday 1')
        self.assertEqual(fixture['neutral_site'], 1)
        self.assertEqual(fixture['actual_precision'], 'unknown')

    def test_date_only_and_unresolved_source_timezone(self):
        self.fixture(scheduled_time=None)
        fixture = self.store.current('fixture', 'fixture')
        self.assertIsNone(fixture['scheduled_utc'])
        self.assertEqual(fixture['scheduled_precision'], 'date_only')
        self.fixture(source_timezone=None)
        fixture = self.store.current('fixture', 'fixture')
        self.assertIsNone(fixture['scheduled_utc'])
        self.assertEqual(fixture['scheduled_precision'], 'local_time_unresolved')

    def test_postponement_tbd_and_rescheduling_preserve_fixture_id(self):
        self.fixture()
        self.store.map_provider('provider', 'fixture', 'original-fixture-id', 'fixture', PROVENANCE)
        self.store.reschedule('fixture', None, None, PROVENANCE, reason='Weather', status='postponed',
                              occurred_at='2020-07-31T12:00:00Z')
        self.store.reschedule('fixture', '2020-08-08', '15:00', PROVENANCE, reason='New date announced',
                              occurred_at='2020-08-02T12:00:00Z')
        self.assertEqual(self.store.current('fixture', 'fixture')['scheduled_date'], '2020-08-08')
        changes = self.store.records_at('fixture_schedule_change', '2020-08-08')
        self.assertEqual(len(changes), 2)
        self.assertEqual(self.store.resolve_provider('provider', 'fixture', 'original-fixture-id'), 'fixture')
        self.assertEqual(len(self.store.history('fixture', 'fixture')), 3)

    def test_separate_score_periods(self):
        self.fixture(status='completed')
        self.put('result', id='result', fixture_id='fixture', regular_home_goals=1, regular_away_goals=1,
                 extra_home_goals=0, extra_away_goals=0, penalty_home_goals=5, penalty_away_goals=4)
        result = self.store.current('result', 'result')
        self.assertEqual(result['regular_home_goals'], 1)
        self.assertEqual(result['extra_home_goals'], 0)
        self.assertEqual(result['penalty_home_goals'], 5)
        with self.assertRaises(DataError):
            self.put('result', id='result', extra_away_goals=None)

    def test_first_known_prevents_future_correction_leakage(self):
        self.store.put('player', {'id': 'player-one', 'name': 'Original'}, PROVENANCE,
                       event_at='2020-01-01', first_known_at='2020-01-01T12:00:00Z')
        self.store.put('player', {'id': 'player-one', 'name': 'Corrected'}, PROVENANCE,
                       event_at='2020-01-01', first_known_at='2021-01-01T12:00:00Z')
        old = self.store.get('player', 'player-one', known_at='2020-06-01T12:00:00Z')
        self.assertEqual(old['data']['name'], 'Original')
        self.assertEqual(self.store.get('player', 'player-one')['data']['name'], 'Corrected')
        self.assertEqual(old['event_at'], '2020-01-01')
        self.assertEqual(old['first_known_at'], '2020-01-01T12:00:00.000000+00:00')

    def test_unknown_first_known_uses_observation_time_without_fabrication(self):
        record = self.store.get('player', 'player-one')
        self.assertIsNone(record['first_known_at'])
        self.assertIsNone(self.store.get('player', 'player-one', known_at='2020-01-01T00:00:00Z'))

    def test_historical_relation_filter_uses_historical_payload(self):
        data = {'id': 'registration', 'player_id': 'player-one', 'club_id': 'home',
                'kind': 'registration', 'effective_from': '2020-01-01'}
        self.store.put('squad_membership', data, PROVENANCE, first_known_at='2020-01-01T00:00:00Z')
        self.store.put('squad_membership', {**data, 'club_id': 'away'}, PROVENANCE,
                       first_known_at='2021-01-01T00:00:00Z')
        old = self.store.records_at('squad_membership', '2020-06-01',
                                    known_at='2020-06-01T00:00:00Z', club_id='home')
        self.assertEqual(len(old), 1)

    def test_idempotence_and_append_only_history(self):
        baseline = len(self.store.history('player', 'player-one'))
        self.put('player', id='player-one', name='Alex Smith', birth_date='1990-01-01')
        self.assertEqual(len(self.store.history('player', 'player-one')), baseline)
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.connection.execute('DELETE FROM revisions')
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.connection.execute("UPDATE observations SET observed_at='2020'")

    def test_failed_record_is_atomic_and_references_are_enforced(self):
        before = self.store.connection.execute('SELECT count(*) FROM revisions').fetchone()[0]
        with self.assertRaises(DataError):
            self.put('manager_tenure', id='invalid', manager_id='missing', club_id='home', effective_from='2020-01-01')
        self.assertIsNone(self.store.current('manager_tenure', 'invalid'))
        self.assertEqual(self.store.connection.execute('SELECT count(*) FROM revisions').fetchone()[0], before)

    def test_rating_valuation_prediction_statistic_event_and_venue_schemas(self):
        self.fixture()
        self.put('venue', id='venue', name='Ground', timezone='Europe/London')
        self.put('match_statistic', id='stat', fixture_id='fixture', club_id='home', metric='shots',
                 value=12, unit='count', period='regular_time', definition_version='v1')
        self.put('rating', id='rating', subject_kind='player', subject_id='player-one',
                 effective_date='2020-01-01', value=70, confidence=0.7, methodology_version='v1')
        self.put('valuation', id='value', player_id='player-one', effective_date='2020-01-01',
                 kind='estimated_market', status='unavailable')
        self.put('prediction', id='prediction', fixture_id='fixture', forecast_at='2020-07-31T12:00:00Z',
                 data_cutoff='2020-07-31T10:00:00Z', model_version='v1', feature_version='v1',
                 target='regular_time', home_probability=0.5, draw_probability=0.3, away_probability=0.2)
        self.store.put('event', {'id': 'event', 'fixture_id': 'fixture', 'event_type': 'goal',
                       'occurred_at': '2020-08-01T15:01:00+01:00', 'timestamp_precision': 'instant'},
                       PROVENANCE, first_known_at='2020-08-01T14:02:00Z', event_at='2020-08-01T14:01:00Z')
        self.assertEqual(self.store.current('event', 'event')['occurred_at'], '2020-08-01T14:01:00.000000+00:00')
        with self.assertRaises(DataError):
            self.put('rating', id='rating', value=101)
        with self.assertRaises(DataError):
            self.put('prediction', id='prediction', home_probability=0.9)

    def test_timezone_declaration_requires_evidence(self):
        path = self.root / 'zones.json'
        path.write_text(json.dumps({'provider': {'league': {'timezone': 'Europe/London'}}}))
        with self.assertRaises(DataError):
            load_timezone_mapping(path)


class TimezoneTests(unittest.TestCase):
    def test_dst_winter_summer_and_fixed_offsets(self):
        self.assertEqual(normalize_kickoff('2020-01-01', '15:00', 'Europe/London')['utc'],
                         '2020-01-01T15:00:00.000000+00:00')
        self.assertEqual(normalize_kickoff('2020-08-01', '15:00', 'Europe/Berlin')['utc'],
                         '2020-08-01T13:00:00.000000+00:00')
        self.assertEqual(normalize_kickoff('2020-08-01', '15:00', '+02:00')['utc'],
                         '2020-08-01T13:00:00.000000+00:00')

    def test_ambiguous_and_nonexistent_times(self):
        with self.assertRaises(DataError):
            normalize_kickoff('2020-03-29', '01:30', 'Europe/London')
        with self.assertRaises(DataError):
            normalize_kickoff('2020-10-25', '01:30', 'Europe/London')
        early = normalize_kickoff('2020-10-25', '01:30', 'Europe/London', fold=0)
        late = normalize_kickoff('2020-10-25', '01:30', 'Europe/London', fold=1)
        self.assertNotEqual(early['utc'], late['utc'])

    def test_contradictory_utc_and_date_only_clock_invention(self):
        with self.assertRaises(DataError):
            normalize_kickoff('2020-08-01', '15:00', 'Europe/London', utc='2020-08-01T15:00:00Z')
        with self.assertRaises(DataError):
            normalize_kickoff('2020-08-01', utc='2020-08-01T00:00:00Z')


if __name__ == '__main__':
    unittest.main()
