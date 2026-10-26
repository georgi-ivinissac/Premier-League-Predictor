import json
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from backend.api import FootballApi, NotFoundError
from backend.canonical import CanonicalStore
from backend.serve import handler_for
from backend.temporal import DataError


PROVENANCE = {'provider': 'test', 'source': 'synthetic:api'}


class ApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.database = self.root / 'canonical.sqlite'
        self.store = CanonicalStore(
            self.database, clock=lambda: '2024-01-01T00:00:00Z')
        self.addCleanup(self.store.close)
        self.put('competition', id='league', name='League', country='GB', division=1,
                 competition_type='league', season_format='calendar_year')
        self.put('season', id='league:2023', competition_id='league', label='2023',
                 start_year=2023)
        for club_id, name in (('home', 'Home'), ('away', 'Away')):
            self.put('club', id=club_id, name=name, country='GB')
        self.put('fixture', id='fixture', competition_id='league', season_id='league:2023',
                 home_club_id='home', away_club_id='away', status='scheduled',
                 scheduled_date='2023-12-20')

    def put(self, kind, **data):
        return self.store.put(kind, data, PROVENANCE,
                              first_known_at='2023-01-01T00:00:00Z')

    def test_fixture_browsing_includes_entities_and_saved_forecast(self):
        self.put('prediction', id='forecast', fixture_id='fixture',
                 forecast_at='2023-12-19T12:00:00Z', data_cutoff='2023-12-19T12:00:00Z',
                 model_version='model-v1', feature_version='features-v1',
                 target='regular_time', home_probability=.5, draw_probability=.3,
                 away_probability=.2, confidence=.5, explanation_json={})
        rows = FootballApi(self.store).get('/api/fixtures', {'status': 'upcoming'})
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['home']['name'], 'Home')
        self.assertEqual(rows[0]['kickoff']['status'], 'date_only')
        self.assertEqual(rows[0]['kickoff']['flag'], 'kickoff_time_unavailable')
        self.assertEqual(rows[0]['forecast']['id'], 'forecast')
        evidence = rows[0]['evidence']
        self.assertEqual(evidence['coverage']['status'], 'partial')
        self.assertEqual(evidence['confidence']['value'], .5)
        self.assertEqual(evidence['sources'][0]['source'], 'synthetic:api')

    def test_fixture_filters_respect_dated_manager_tenure_and_observed_conditions(self):
        self.put('manager', id='manager', name='Manager')
        self.put('manager_tenure', id='tenure', manager_id='manager', club_id='home',
                 role='manager', effective_from='2023-01-01', effective_to='2024-01-01')
        self.put('condition_observation', id='travel', fixture_id='fixture', club_id='home',
                 category='travel', valid_from='2023-12-20T00:00:00Z',
                 valid_until='2023-12-21T00:00:00Z', reliability='reviewed',
                 metrics_json={'distance_km': 100}, definition_version='v1')
        api = FootballApi(self.store)
        rows = api.get('/api/fixtures', {'manager_id': 'manager', 'tenure_id': 'tenure',
                                         'condition': 'travel'})
        self.assertEqual([row['fixture']['id'] for row in rows], ['fixture'])
        self.assertEqual(api.get('/api/fixtures', {'manager_id': 'manager',
                                                   'condition': 'weather'}), [])
        self.assertEqual(api.get('/api/manager-tenures', {'manager_id': 'manager'})[0]['id'],
                         'tenure')

    def test_dated_player_profile_and_valuation_report_missing_evidence(self):
        self.put('player', id='player', name='Player', position='CM')
        profile = FootballApi(self.store).get('/api/players/player/profile', {
            'as_of': '2023-12-20', 'known_at': '2023-12-20T00:00:00Z'})
        self.assertIn('supported_peer_statistics_unavailable', profile['profile']['flags'])
        valuations = FootballApi(self.store).get('/api/valuations', {
            'player_id': 'player', 'as_of': '2023-12-20',
            'known_at': '2023-12-20T00:00:00Z'})
        self.assertEqual(valuations['values']['published']['data']['status'], 'unavailable')

    def test_competition_coverage_reports_only_observed_fixture_limits(self):
        coverage = FootballApi(self.store).get('/api/competition-coverage', {})
        self.assertEqual(coverage[0]['competition_id'], 'league')
        self.assertEqual(coverage[0]['fixture_count'], 1)
        self.assertEqual(coverage[0]['first_fixture_date'], '2023-12-20')
        self.assertEqual(coverage[0]['last_fixture_date'], '2023-12-20')
        self.assertIn('not inferred', coverage[0]['coverage_limit_semantics'])

    def test_invalid_query_and_unknown_route_are_explicit(self):
        api = FootballApi(self.store)
        with self.assertRaises(DataError):
            api.get('/api/fixtures', {'limit': '0'})
        with self.assertRaises(NotFoundError):
            api.get('/api/not-a-route', {})
        with self.assertRaises(DataError):
            api.get('/api/fixtures', {'status': 'invented'})

    def test_http_exposes_json_envelope_and_request_errors(self):
        handler = handler_for(self.database)
        self.addCleanup(handler.close_store)
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(thread.join, 2)
        origin = f'http://127.0.0.1:{server.server_address[1]}'

        with urlopen(origin + '/') as response:
            self.assertEqual(response.status, 200)
            self.assertIn(b'Football Predictor', response.read())
        with urlopen(origin + '/api/competitions') as response:
            payload = json.loads(response.read())
            self.assertEqual(response.status, 200)
            self.assertEqual(payload['data'][0]['id'], 'league')
        with self.assertRaises(HTTPError) as error:
            urlopen(origin + '/api/standings')
        self.assertEqual(error.exception.code, 400)
        with error.exception:
            payload = json.loads(error.exception.read())
        self.assertEqual(payload['error']['code'], 'invalid_request')
        with self.assertRaises(HTTPError) as missing:
            urlopen(origin + '/api/not-found')
        self.assertEqual(missing.exception.code, 404)
        missing.exception.close()

    def test_concurrent_http_queries_are_serialized_against_sqlite_schema_open(self):
        handler = handler_for(self.database)
        self.addCleanup(handler.close_store)
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(thread.join, 2)
        origin = f'http://127.0.0.1:{server.server_address[1]}'

        def status(path):
            with urlopen(origin + path) as response:
                return response.status

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(status, ['/api/competitions', '/api/clubs']))
        self.assertEqual(statuses, [200, 200])


if __name__ == '__main__':
    unittest.main()
