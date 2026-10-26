"""Configuration contracts and boundaries; no network or credentials needed."""

import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from backend.config import ConfigError, DEFAULT_SETTINGS, load_config


class ConfigurationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.settings = json.loads(DEFAULT_SETTINGS.read_text(encoding="utf-8"))
        self.registry = json.loads((DEFAULT_SETTINGS.parent / "competitions.json")
                                   .read_text(encoding="utf-8"))

    def load(self):
        (self.root / "competitions.json").write_text(json.dumps(self.registry), encoding="utf-8")
        path = self.root / "settings.json"
        path.write_text(json.dumps(self.settings), encoding="utf-8")
        return load_config(path)

    def test_default_competitions_and_mappings(self):
        config = load_config()
        self.assertEqual(len(config.competitions), 12)
        top = {c.id for c in config.competitions.values() if c.division == 1}
        self.assertEqual(top, {'eng-premier-league', 'ger-bundesliga', 'esp-la-liga',
                               'fra-ligue-one', 'ita-serie-a'})
        self.assertTrue(top.issubset(config.enabled_competitions))
        for identifier in config.enabled_competitions:
            self.assertIn(identifier, config.providers['football-data'].mappings)
        championship = config.competitions['eng-championship']
        self.assertEqual(championship.promotion_to, ('eng-premier-league',))
        self.assertIn('Football League First Division', championship.historical_names)

    def test_settings_summary_includes_path_and_content_hash(self):
        config = load_config()
        self.assertEqual(config.settings_path, DEFAULT_SETTINGS.resolve())
        self.assertEqual(
            config.config_hash,
            hashlib.sha256(DEFAULT_SETTINGS.read_bytes()).hexdigest(),
        )
        self.assertEqual(config.summary()['config_hash'], config.config_hash)

    def test_storage_roles_cannot_share_or_nest_roots(self):
        for key in ('canonical_directory', 'derived_directory', 'reports_directory'):
            with self.subTest(key=key):
                settings = copy.deepcopy(self.settings)
                self.settings[key] = self.settings['raw_directory'] + '/nested'
                with self.assertRaises(ConfigError):
                    self.load()
                self.settings = settings

    def test_staged_imports_cannot_overwrite_published_outputs(self):
        self.settings['output_directory'] = self.settings['reports_directory'] + '/imports'
        with self.assertRaises(ConfigError):
            self.load()

    def test_invalid_registry_links(self):
        for target in ('unknown-league', 'fra-ligue-two', 'eng-league-two'):
            with self.subTest(target=target):
                self.registry['competitions'][0]['relegation_to'] = [target]
                with self.assertRaises(ConfigError):
                    self.load()

    def test_nonreciprocal_link(self):
        self.registry['competitions'][1]['promotion_to'] = []
        with self.assertRaisesRegex(ConfigError, 'reciprocal'):
            self.load()

    def test_duplicate_competition_ids(self):
        self.registry['competitions'].append(copy.deepcopy(self.registry['competitions'][0]))
        with self.assertRaises(ConfigError):
            self.load()

    def test_additional_league_needs_only_configuration(self):
        self.registry['competitions'].append({
            'id': 'por-primeira-liga', 'name': 'Primeira Liga', 'country': 'PT',
            'division': 1, 'season_format': 'autumn_spring', 'historical_names': [],
            'competition_type': 'league', 'promotion_to': [], 'relegation_to': [],
        })
        self.settings['enabled_competitions'].append('por-primeira-liga')
        self.settings['providers']['football-data']['mappings']['por-primeira-liga'] = {'code': 'P1'}
        self.settings['providers']['openfootball']['mappings']['por-primeira-liga'] = {
            'paths': ['europe/master/portugal/{season}_pt1.txt']}
        config = self.load()
        self.assertIn('por-primeira-liga', config.enabled_competitions)
        self.assertTrue(config.providers['football-data']
                        .result_locations('por-primeira-liga', 2000)[0].endswith('/0001/P1.csv'))

    def test_missing_enabled_provider_mapping(self):
        for provider in self.settings['providers'].values():
            provider['enabled'] = False
        with self.assertRaisesRegex(ConfigError, 'no enabled provider'):
            self.load()

    def test_unknown_provider_mapping(self):
        self.settings['providers']['football-data']['mappings']['unknown-league'] = {'code': 'Z0'}
        with self.assertRaises(ConfigError):
            self.load()

    def test_history_defaults_and_preceding_season(self):
        self.settings['historical'] = {}
        config = self.load()
        history = config.historical
        self.assertEqual(history.start_year, 2000)
        years = list(history.season_start_years(config.competitions['eng-premier-league'],
                                              today=date(2026, 10, 7)))
        self.assertEqual((years[0], years[-1]), (1999, 2026))
        self.assertFalse(history.contains(date(1999, 12, 31), today=date(2026, 10, 7)))
        self.assertTrue(history.contains(date(2000, 1, 1), today=date(2026, 10, 7)))
        self.assertFalse(history.contains(date(2027, 1, 1), today=date(2026, 10, 7)))

    def test_bounded_history_and_calendar_season(self):
        self.settings['historical'] = {'start_year': 2000, 'end_year': 2001}
        entry = copy.deepcopy(self.registry['competitions'][0])
        entry.update(id='example-calendar-league', name='Calendar League', country='US',
                     season_format='calendar_year', promotion_to=[], relegation_to=[])
        self.registry['competitions'].append(entry)
        config = self.load()
        self.assertEqual(list(config.historical.season_start_years(
            config.competitions['example-calendar-league'])), [2000, 2001])
        self.assertFalse(config.historical.contains(date(2002, 1, 1)))

    def test_invalid_history(self):
        for history in ({'start_year': True}, {'start_year': 0},
                        {'start_year': 2000, 'end_year': 1999}):
            with self.subTest(history=history):
                self.settings['historical'] = history
                with self.assertRaises(ConfigError):
                    self.load()

    def test_source_locations_handle_century_and_aliases(self):
        config = self.load()
        location = config.providers['football-data'].result_locations('eng-premier-league', 1999)
        self.assertEqual(location, ('https://www.football-data.co.uk/mmz4281/9900/E0.csv',))
        paths = config.providers['local-openfootball'].result_locations('eng-championship', 1999)
        self.assertEqual([Path(path).name for path in paths],
                         ['2-championship.txt', '2-division1.txt'])
        self.assertTrue(all(Path(path).parent.name == '1999-00' for path in paths))

    def test_cache_and_refresh_configuration(self):
        self.settings['cache'].update(directory='custom-cache', ttl_seconds=1800, enabled=False)
        self.settings['providers']['football-data']['refresh_seconds']['results'] = 3600
        config = self.load()
        self.assertEqual(config.cache.directory, self.root / 'custom-cache')
        self.assertEqual(config.cache.ttl_seconds, 1800)
        self.assertFalse(config.cache.enabled)
        self.assertEqual(config.providers['football-data'].refresh_seconds['results'], 3600)
        self.assertFalse(config.cache.directory.exists())

    def test_provider_cost_rate_requires_valid_currency_and_is_redacted_in_summary(self):
        provider = self.settings['providers']['openfootball']
        provider['cost_per_1000_requests'] = 2.5
        provider['cost_currency'] = 'USD'
        config = self.load()
        self.assertEqual(config.providers['openfootball'].cost_per_1000_requests, 2.5)
        self.assertEqual(config.summary()['providers']['openfootball']['cost_currency'], 'USD')
        for cost, currency in ((None, 'USD'), (True, 'USD'), (-1, 'USD'),
                               (float('inf'), 'USD'), (2.5, 'usd')):
            with self.subTest(cost=cost, currency=currency):
                provider['cost_per_1000_requests'] = cost
                provider['cost_currency'] = currency
                with self.assertRaises(ConfigError):
                    self.load()

    def test_invalid_intervals_and_booleans(self):
        original = copy.deepcopy(self.settings)
        for value in (0, -1, True, '3600'):
            for section in ('cache', 'refresh'):
                with self.subTest(value=value, section=section):
                    self.settings = copy.deepcopy(original)
                    if section == 'cache':
                        self.settings['cache']['ttl_seconds'] = value
                    else:
                        self.settings['providers']['football-data']['refresh_seconds']['results'] = value
                    with self.assertRaises(ConfigError):
                        self.load()
        self.settings = copy.deepcopy(original)
        self.settings['cache']['enabled'] = 'true'
        with self.assertRaises(ConfigError):
            self.load()

    def test_credentials_are_lazy_required_and_redacted(self):
        self.settings['providers']['football-data']['credential_env'] = {'api_key': 'TEST_PROVIDER_KEY'}
        config = self.load()
        provider = config.providers['football-data']
        with self.assertRaisesRegex(ConfigError, 'TEST_PROVIDER_KEY'):
            provider.credentials({})
        with self.assertRaises(ConfigError):
            provider.credentials({'TEST_PROVIDER_KEY': '   '})
        credentials = provider.credentials({'TEST_PROVIDER_KEY': 'test-secret-do-not-log'})
        self.assertEqual(credentials.values['api_key'], 'test-secret-do-not-log')
        for output in (repr(credentials), repr(config), json.dumps(config.summary())):
            self.assertNotIn('test-secret-do-not-log', output)
        self.assertEqual(provider.credentials({'TEST_PROVIDER_KEY': 'rotated'}).values['api_key'], 'rotated')

    def test_plaintext_credentials_and_url_secrets(self):
        provider = self.settings['providers']['football-data']
        provider['api_key'] = 'a-secret'
        with self.assertRaises(ConfigError) as caught:
            self.load()
        self.assertNotIn('a-secret', str(caught.exception))
        del provider['api_key']
        provider['url_template'] = 'https://user:a-secret@example.com/{season}/{code}.csv'
        with self.assertRaises(ConfigError) as caught:
            self.load()
        self.assertNotIn('a-secret', str(caught.exception))

    def test_invalid_local_filename(self):
        self.settings['providers']['local-openfootball']['mappings']['eng-premier-league'] = {
            'filenames': ['../secret.txt']}
        with self.assertRaises(ConfigError):
            self.load()

    def test_malformed_and_escaped_url_templates(self):
        for url in ('https://[broken/{season}/{code}.csv',
                    'https://example.com/{{season}}/{{code}}.csv',
                    'https://example.com/{season}/{code}/{extra}.csv',
                    'https://example.com/{season}/{code!r}.csv',
                    'https://example.com/{season}/{code}.csv?key=secret'):
            with self.subTest(url=url):
                self.settings['providers']['football-data']['url_template'] = url
                with self.assertRaises(ConfigError):
                    self.load()

    def test_duplicate_json_keys(self):
        path = self.root / 'bad.json'
        path.write_text('{"schema_version": 1, "schema_version": 2}', encoding='utf-8')
        with self.assertRaisesRegex(ConfigError, 'Duplicate JSON'):
            load_config(path)

    def test_cli_valid_settings_and_invalid_file(self):
        project = DEFAULT_SETTINGS.parent.parent
        valid = subprocess.run([sys.executable, '-m', 'backend.config'], cwd=project,
                               capture_output=True, text=True)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertEqual(json.loads(valid.stdout)['historical']['start_year'], 2000)
        invalid = subprocess.run([sys.executable, '-m', 'backend.config', '--config',
                                  str(self.root / 'missing.json')], cwd=project,
                                 capture_output=True, text=True)
        self.assertEqual(invalid.returncode, 2)
        self.assertIn('Configuration error:', invalid.stderr)
        self.assertNotIn('Traceback', invalid.stderr)

    def test_offline_and_season_path_overrides(self):
        self.settings['offline'] = True
        config = self.load()
        self.assertTrue(config.offline)
        location = config.providers['openfootball'].result_locations('eng-premier-league', 1999)[0]
        self.assertIn('/archive/1990s/1999-00/', location)
        self.assertNotIn('/archive/', config.providers['openfootball']
                         .result_locations('eng-premier-league', 2000)[0])
        self.settings['offline'] = 'true'
        with self.assertRaises(ConfigError):
            self.load()

    def test_unsafe_source_path_override(self):
        mapping = self.settings['providers']['openfootball']['mappings']['eng-premier-league']
        mapping['season_paths'] = {'1999': ['../{season}/secret.txt']}
        with self.assertRaises(ConfigError):
            self.load()

    def test_alias_chains_are_rejected(self):
        self.settings['club_aliases'] = {'GB': {'A': 'B', 'B': 'C'}}
        with self.assertRaises(ConfigError):
            self.load()


if __name__ == '__main__':
    unittest.main()
