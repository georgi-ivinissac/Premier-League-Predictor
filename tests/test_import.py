"""Parser, retrieval, merge, and end-to-end import tests using synthetic sources."""

import copy
import io
import json
import tempfile
import unittest
from datetime import date
from email.utils import formatdate
from dataclasses import replace
from pathlib import Path
from urllib.error import HTTPError, URLError

from backend.config import ConfigError, load_config
from backend.canonical import CanonicalStore
from backend.canonical_import import promote_import
from backend.dataset_import import club_identity, import_seasons, merge_records, run_import
from backend.parsers import parse_csv, parse_text
from backend.sources import SourceStore


TEXT = b'= Test League\nSat Dec 18 1999\n  15:00 Leicester City FC v Other FC 2-1 (1-0)\nSat Jan 8 2000\n  Leicester City FC 0-0 Other FC\n'


class Clock:
    def __init__(self):
        self.now = 1000.0
        self.delays = []

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.delays.append(seconds)
        self.now += seconds


class Response(io.BytesIO):
    status = 200


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        default = load_config()
        self.provider = default.providers['openfootball']
        self.config = replace(default, cache=replace(default.cache, directory=self.root / 'cache'),
                              raw_directory=self.root / 'raw', output_directory=self.root / 'derived' / 'imports',
                              canonical_directory=self.root / 'canonical', derived_directory=self.root / 'derived',
                              reports_directory=self.root / 'output')
        self.clock = Clock()
        self.calls = []

    def test_incremental_import_targets_current_active_season(self):
        config = load_config()
        selected = ('eng-premier-league',)
        self.assertEqual(
            import_seasons(config, selected, date(2026, 10, 26), incremental=True),
            {'eng-premier-league': [2026]},
        )
        self.assertEqual(
            import_seasons(config, selected, date(2026, 2, 1), incremental=True),
            {'eng-premier-league': [2025]},
        )
        self.assertEqual(
            import_seasons(config, selected, date(2026, 10, 26), season_starts=[2025],
                           incremental=True),
            {'eng-premier-league': []},
        )

    def store(self, responses, offline=False):
        def opener(request, timeout):
            self.calls.append(request.full_url)
            value = responses.pop(0)
            if isinstance(value, Exception):
                raise value
            return Response(value)
        return SourceStore(self.config, offline=offline, opener=opener,
                           sleep=self.clock.sleep, clock=self.clock)

    def test_text_formats_dates_and_missing_times(self):
        matches, rejected, pending, fields = parse_text(TEXT, 1999)
        self.assertEqual([match['date'] for match in matches], ['1999-12-18', '2000-01-08'])
        self.assertEqual(matches[0]['home_half_time_goals'], 1)
        self.assertEqual(matches[0]['kickoff_local'], '15:00')
        self.assertIsNone(matches[1]['kickoff_local'])
        self.assertIsNone(matches[0]['kickoff_utc'])
        self.assertEqual(matches[1]['timestamp_precision'], 'date_only')
        self.assertEqual((rejected, pending), ([], 0))

    def test_text_missing_invalid_dates_and_future_fixtures(self):
        data = b'= Test\n A v B 1-0\nSat Feb 30\n A v B 1-0\nSat Jan 8\n A v B\n'
        matches, rejected, pending, fields = parse_text(data, 1999)
        self.assertEqual(matches, [])
        self.assertEqual(len(rejected), 3)
        self.assertEqual(pending, 1)

    def test_extended_scores_and_awards_do_not_become_team_names(self):
        content = (b'= Test\nSat Jan 8 2000\n'
                   b' A v B 3-4 a.e.t. (2-2, 0-1)\n'
                   b' C v D 2-4 pen. 1-0 a.e.t. (1-0, 1-0)\n'
                   b' E v F 1-1 a.e.t. (0-0) 5-4 pen.\n'
                   b' G v H 0-1 [awarded]\n'
                   b' K 3-2 pen. 1-2 a.e.t. (1-2, 1-0) L\n'
                   b' M 1-0 a.e.t. N\n'
                   b' I v J 1-0 [unknown annotation]\n')
        matches, rejected, pending, fields = parse_text(content, 1999)
        self.assertEqual(len(matches), 5)
        self.assertEqual([(row['home_team'], row['away_team']) for row in matches],
                         [('A', 'B'), ('C', 'D'), ('E', 'F'), ('G', 'H'), ('K', 'L')])
        self.assertEqual((matches[0]['home_goals'], matches[0]['away_goals']), (2, 2))
        self.assertEqual((matches[0]['extra_home_goals'], matches[0]['extra_away_goals']), (1, 2))
        self.assertEqual((matches[1]['penalty_home_goals'], matches[1]['penalty_away_goals']), (2, 4))
        self.assertEqual((matches[2]['penalty_home_goals'], matches[2]['penalty_away_goals']), (5, 4))
        self.assertEqual(matches[3]['result_status'], 'awarded')
        self.assertEqual((matches[4]['home_goals'], matches[4]['penalty_home_goals']), (1, 3))
        self.assertEqual(len(rejected), 2)
        self.assertEqual(pending, 0)

    def test_csv_dates_halftime_validation_and_unfinished_results(self):
        data = (b'Date,HomeTeam,AwayTeam,FTHG,FTAG,HTHG,HTAG,Time\n'
                b'01/01/00,A,B,2,1,1,0,15:00\n'
                b'02/01/2000,B,A,1,0,2,0,\n'
                b'2000-01-03,A,B,0,0,,,\n'
                b'04/01/00,A,B,,,,,\n')
        matches, rejected, pending, fields = parse_csv(data, 1999)
        self.assertEqual(len(matches), 2)
        self.assertEqual(matches[0]['date'], '2000-01-01')
        self.assertEqual(len(rejected), 1)
        self.assertEqual(pending, 1)

    def test_delayed_season_does_not_reset_july_or_august_to_previous_year(self):
        data = (b'= Test\n# Date Sat Aug 24 2019 - Sat Aug 1 2020\n'
                b'Sat Aug 24\n A 1-0 B\nSat Jan 4\n A 1-0 C\n'
                b'Wed Jul 1\n A 1-0 D\nSat Aug 1\n A 1-0 E\n')
        matches, rejected, pending, fields = parse_text(data, 2019)
        self.assertEqual([match['date'] for match in matches],
                         ['2019-08-24', '2020-01-04', '2020-07-01', '2020-08-01'])
        self.assertEqual(rejected, [])

    def test_html_and_invalid_csv_are_not_results(self):
        for parser in (parse_text, parse_csv):
            with self.assertRaises(ValueError):
                parser(b'<html>an error page</html>', 2023)

    def test_raw_retention_cache_hits_and_offline_staleness(self):
        store = self.store([TEXT])
        source = self.provider.result_locations('eng-premier-league', 1999)[0]
        first = store.retrieve(self.provider, source)
        self.assertEqual(Path(first.metadata['raw_path']).read_bytes(), TEXT)
        self.assertTrue(first.metadata['terms_reference'])
        second = store.retrieve(self.provider, source)
        self.assertTrue(second.metadata['from_cache'])
        self.assertEqual(len(self.calls), 1)
        self.clock.now += 86401
        offline = self.store([], offline=True).retrieve(self.provider, source)
        self.assertTrue(offline.metadata['stale'])
        self.assertEqual(offline.data, TEXT)
        self.assertEqual(offline.metadata['retrieved_at'], first.metadata['retrieved_at'])
        self.assertEqual(len(self.calls), 1)

    def test_offline_missing_and_corrupted_raw_never_use_network(self):
        source = self.provider.result_locations('eng-premier-league', 1999)[0]
        missing = self.store([], offline=True).retrieve(self.provider, source)
        self.assertEqual(missing.metadata['status'], 'offline_missing')
        fetched = self.store([TEXT]).retrieve(self.provider, source)
        Path(fetched.metadata['raw_path']).write_bytes(b'corrupt')
        broken = self.store([], offline=True).retrieve(self.provider, source)
        self.assertEqual(broken.metadata['status'], 'offline_missing')
        self.assertEqual(len(self.calls), 1)

    def test_retries_honor_retry_after_and_request_spacing(self):
        error = HTTPError('https://example.com', 429, 'limited', {'Retry-After': '5'}, None)
        store = self.store([error, TEXT, TEXT])
        first = store.retrieve(self.provider, 'https://example.com/one')
        store.retrieve(self.provider, 'https://example.com/two')
        self.assertEqual(first.metadata['attempts'], 2)
        self.assertIn(5, self.clock.delays)
        self.assertTrue(any(delay >= 1 for delay in self.clock.delays))
        self.assertEqual(len(self.calls), 3)

    def test_long_retry_after_defers_without_early_retry(self):
        error = HTTPError('https://example.com', 429, 'limited', {'Retry-After': '120'}, None)
        result = self.store([error]).retrieve(self.provider, 'https://example.com/one')
        self.assertEqual(result.metadata['status'], 'deferred_rate_limit')
        self.assertIn('retry_at', result.metadata)
        self.assertEqual(len(self.calls), 1)

    def test_http_date_retry_after(self):
        future = formatdate(self.clock.now + 8, usegmt=True)
        error = HTTPError('https://example.com', 503, 'busy', {'Retry-After': future}, None)
        result = self.store([error, TEXT]).retrieve(self.provider, 'https://example.com')
        self.assertEqual(result.metadata['status'], 'ok')
        self.assertIn(8, self.clock.delays)

    def test_provider_refresh_can_expire_before_cache_ttl(self):
        provider = replace(self.provider, refresh_seconds={'results': 2})
        store = self.store([TEXT, TEXT + b'\n'])
        store.retrieve(provider, 'https://example.com')
        self.clock.now += 3
        refreshed = store.retrieve(provider, 'https://example.com')
        self.assertFalse(refreshed.metadata['from_cache'])
        self.assertEqual(len(self.calls), 2)

    def test_online_cache_disabled_still_retains_raw_and_offline_replay(self):
        self.config = replace(self.config, cache=replace(self.config.cache, enabled=False))
        store = self.store([TEXT, TEXT])
        store.retrieve(self.provider, 'https://example.com')
        store.retrieve(self.provider, 'https://example.com')
        offline = self.store([], offline=True).retrieve(self.provider, 'https://example.com')
        self.assertEqual(offline.data, TEXT)
        self.assertEqual(len(self.calls), 2)

    def test_404_is_cached_without_retries(self):
        error = HTTPError('https://example.com', 404, 'missing', {}, None)
        store = self.store([error])
        result = store.retrieve(self.provider, 'https://example.com/one')
        cached = store.retrieve(self.provider, 'https://example.com/one')
        self.assertEqual(result.metadata['status'], 'missing_source')
        self.assertTrue(cached.metadata['from_cache'])
        self.assertEqual(len(self.calls), 1)

    def test_network_error_retries_are_bounded(self):
        result = self.store([URLError('failed')] * 3).retrieve(self.provider, 'https://example.com')
        self.assertEqual(result.metadata['status'], 'network_error')
        self.assertEqual(len(self.calls), 3)

    def test_restricted_provider_never_downloads(self):
        provider = self.config.providers['football-data']
        result = self.store([]).retrieve(provider, provider.result_locations('eng-premier-league', 1999)[0])
        self.assertEqual(result.metadata['status'], 'blocked_terms')
        self.assertEqual(self.calls, [])

    def test_merge_precedence_and_conflicts_are_deterministic(self):
        record = dict(parse_text(TEXT, 1999)[0][1], competition_id='eng-premier-league',
                      season_start=1999, home_club_id='home', away_club_id='away',
                      provider='preferred', provider_priority=10, source='a',
                      sha256='a' * 64, retrieved_at='now', parser_version='v1')
        duplicate = copy.deepcopy(record)
        conflicting = dict(record, provider='secondary', provider_priority=20, source='b', home_goals=1)
        merged, conflicts = merge_records([conflicting, duplicate, record])
        reversed_matches, reversed_conflicts = merge_records([record, duplicate, conflicting])
        self.assertEqual(merged, reversed_matches)
        self.assertEqual(conflicts, reversed_conflicts)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]['home_goals'], 0)
        self.assertEqual(len(merged[0]['provenance']), 3)
        self.assertEqual(conflicts[0]['fields'], ['home_goals'])
        self.assertEqual(len(conflicts[0]['observations']), 3)

    def local_config(self):
        provider = replace(self.config.providers['local-openfootball'], enabled=True, root=self.root / 'local')
        return replace(self.config, providers={provider.id: provider},
                       enabled_competitions=('eng-premier-league', 'eng-championship'),
                       historical=replace(self.config.historical, end_year=2002))

    def write_local(self, season, filename, content):
        path = self.root / 'local' / season / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')

    def test_end_to_end_date_filtering_division_history_and_opponents(self):
        config = self.local_config()
        self.write_local('1999-00', '1-premierleague.txt', TEXT.decode())
        self.write_local('2000-01', '2-division1.txt', '= Test\nSat Jan 6\n Leicester City 1-0 Rival FC\n Rival FC 1-1 Third FC\n')
        self.write_local('2001-02', '1-premierleague.txt', '= Test\nSat Jan 5\n Leicester City FC 2-0 Other FC\n')
        result = run_import(config, season_starts=[1999, 2000, 2001], offline=True)
        self.assertEqual(len(result['matches']), 4)
        self.assertTrue(all(match['date'] >= '2000-01-01' for match in result['matches']))
        history = result['tracked_clubs'][0]
        self.assertEqual([row['division'] for row in history['history']], [1, 2, 1])
        self.assertEqual([event['direction'] for event in history['transitions']], ['relegation', 'promotion'])
        self.assertEqual(len(history['history'][1]['opponents']), 1)
        # Retain the other clubs' match, not just the tracked club's matches.
        self.assertTrue(any(match['home_team'] == 'Rival FC' for match in result['matches']))
        output = result['directory']
        self.assertTrue((output / 'coverage.md').exists())
        self.assertTrue(result['reports_directory'].is_relative_to(config.reports_directory))
        self.assertEqual((result['reports_directory'] / 'coverage.md').read_text(), (output / 'coverage.md').read_text())
        self.assertEqual(json.loads((output / 'conflicts.json').read_text()), [])
        self.assertTrue(any(source['filtered_rows'] for source in result['provenance']))
        self.assertTrue(all(source['parser_version'] for source in result['provenance']))

    def test_coverage_includes_every_season_and_unsupported_type(self):
        result = run_import(self.local_config(), season_starts=[1999], offline=True)
        rows = result['coverage']['rows']
        self.assertEqual(len(rows), 26)
        self.assertTrue(all(row['status'] == 'source_not_found' for row in rows if row['data_type'] == 'results'))
        self.assertTrue(all(row['status'] == 'not_imported' for row in rows if row['data_type'] == 'player_statistics'))
        self.assertEqual(result['tracked_clubs'][0]['status'], 'not_observed')
        self.assertEqual(result['tracked_clubs'][0]['missing_seasons'], [1999])

    def test_canonical_promotion_preserves_evidence_precision_and_replays(self):
        config = self.local_config()
        self.write_local('1999-00', '1-premierleague.txt',
                         '= Test\n\u25aa Round 1\nSat Jan 8 2000\n'
                         ' 15:00 Leicester City FC 2-1 Other FC\n'
                         ' Other FC 0-0 Third FC\n'
                         ' Fourth FC v Fifth FC 1-1 a.e.t. (0-0) 4-5 pen.\n'
                         ' Sixth FC v Seventh FC 0-1 [awarded]\n')
        imported = run_import(config, season_starts=[1999], offline=True)
        database = self.root / 'canonical.sqlite'
        zones = {'local-openfootball': {'eng-premier-league': {
            'timezone': 'Europe/London', 'reference': 'synthetic:test-source-zone'}}}
        first = promote_import(config, imported['directory'], database, zones)
        second = promote_import(config, imported['directory'], database, zones)
        self.assertEqual(first['fixtures'], 4)
        self.assertGreater(first['new_revisions'], 0)
        self.assertEqual(second['new_revisions'], 0)
        with CanonicalStore(database) as store:
            fixtures = store.records_at('fixture', '2000-01-08')
            timed = next(row for row in fixtures if row['data']['scheduled_time'])
            date_only = next(row for row in fixtures if not row['data']['scheduled_time'])
            self.assertEqual(timed['data']['scheduled_utc'], '2000-01-08T15:00:00.000000+00:00')
            self.assertEqual(timed['data']['round'], 'Round 1')
            self.assertIsNone(timed['data']['neutral_site'])
            self.assertIsNone(timed['first_known_at'])
            self.assertEqual(timed['provenance']['sha256'], imported['matches'][0]['sha256'])
            self.assertEqual(date_only['data']['scheduled_precision'], 'date_only')
            self.assertIsNone(date_only['data']['scheduled_utc'])
            extra = store.connection.execute('SELECT * FROM results WHERE extra_home_goals IS NOT NULL').fetchone()
            self.assertEqual((extra['regular_home_goals'], extra['extra_home_goals'], extra['penalty_away_goals']),
                             (0, 1, 5))
            awarded = store.connection.execute("SELECT fixture_id FROM results WHERE result_status='awarded'").fetchone()
            self.assertIsNone(store.current('fixture', awarded['fixture_id'])['actual_date'])
            self.assertEqual(store.connection.execute('PRAGMA foreign_key_check').fetchall(), [])
        # A damaged retained source must fail before changing canonical records.
        source = next(row for row in imported['provenance'] if row['status'] == 'ok')
        (config.raw_directory / source['provider'] / (source['sha256'] + '.raw')).write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            promote_import(config, imported['directory'], database, zones)
        run_path = imported['directory'] / 'run.json'
        old_run = json.loads(run_path.read_text())
        old_run['parser_version'] = 'results-v2'
        run_path.write_text(json.dumps(old_run))
        with self.assertRaisesRegex(ValueError, 'current parser'):
            promote_import(config, imported['directory'], database, zones)

    def test_aliases_do_not_implicitly_merge_distinct_names(self):
        a = club_identity(self.config, 'GB', 'Leicester City FC')
        b = club_identity(self.config, 'GB', 'Leicester City')
        self.assertEqual(a, b)
        self.assertNotEqual(club_identity(self.config, 'GB', 'Other'),
                            club_identity(self.config, 'GB', 'Other FC'))
        self.assertNotEqual(club_identity(self.config, 'FR', 'Leicester City'), b)

    def test_invalid_records_are_quarantined_while_valid_neighbours_promote(self):
        config = self.local_config()
        self.write_local('1999-00', '1-premierleague.txt',
                         '= Test\nSat Jan 8 2000\n Leicester City FC 1-0 Other FC\n Other FC 2-0 Third FC\n')
        imported = run_import(config, season_starts=[1999], offline=True)
        first, second = imported['matches']
        invalid_score = dict(first, home_goals=99)
        invalid_club = dict(first, home_team='Invented FC')
        invalid_observation = dict(first, provenance=[dict(first['provenance'][0], source_row=999)])
        path = imported['directory'] / 'matches.jsonl'
        path.write_text('\n'.join([json.dumps(first), json.dumps(invalid_score), '{broken',
                        '{"not_finite": NaN}', json.dumps(invalid_club), json.dumps(invalid_observation),
                        json.dumps(first), json.dumps(second)]) + '\n', encoding='utf-8')
        summary = promote_import(config, imported['directory'], self.root / 'valid.sqlite')
        self.assertEqual(summary['fixtures'], 2)
        self.assertEqual(summary['quarantined'], 6)
        report = Path(summary['validation_report'])
        self.assertTrue(report.is_relative_to(config.reports_directory))
        quarantine = json.loads((report.parent / 'quarantine.json').read_text())
        self.assertEqual(len({row['line_number'] for row in quarantine}), 6)
        self.assertTrue({'source_value_mismatch', 'identity_mismatch', 'observations', 'duplicate_fixture'}
                        .issubset({row['code'] for row in quarantine}))
        self.assertTrue(all(row['reason'] and row['record_hash'] for row in quarantine))
        with CanonicalStore(self.root / 'valid.sqlite') as store:
            self.assertEqual(store.connection.execute('SELECT count(*) FROM fixtures').fetchone()[0], 2)
            self.assertEqual(store.connection.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_invalid_canonical_mapping_rolls_back_fixture_and_its_identities(self):
        config = self.local_config()
        self.write_local('1999-00', '1-premierleague.txt',
                         '= Test\nSat Jan 8 2000\n Leicester City FC 1-0 Other FC\n Third FC 2-0 Fourth FC\n')
        imported = run_import(config, season_starts=[1999], offline=True)
        database = self.root / 'rollback.sqlite'
        with CanonicalStore(database) as store:
            store.put('club', {'id': 'conflicting', 'name': 'Conflicting', 'country': 'GB'},
                      {'provider': 'test', 'source': 'synthetic:conflict'})
            store.map_provider('local-openfootball', 'club', 'GB:Other FC', 'conflicting',
                               {'provider': 'test', 'source': 'synthetic:conflict'})
        summary = promote_import(config, imported['directory'], database)
        self.assertEqual((summary['fixtures'], summary['quarantined']), (1, 1))
        with CanonicalStore(database) as store:
            failed_club = imported['matches'][0]['home_club_id']
            self.assertIsNone(store.current('club', failed_club))
            self.assertIsNone(store.get('club', failed_club))

    def test_import_rejects_unknown_selection(self):
        with self.assertRaises(ConfigError):
            run_import(self.config, competition_ids=['unknown'])


if __name__ == '__main__':
    unittest.main()
