import json
import tempfile
import unittest
from pathlib import Path

from backend.canonical import CanonicalStore
from backend.personnel_import import import_export
from backend.personnel_import import validate_personnel
from backend.temporal import DataError
from backend.historical import relations_as_of


PROVENANCE = {'provider': 'test', 'source': 'synthetic:milestone4'}


class PersonnelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = CanonicalStore(self.root / 'canonical.sqlite', clock=lambda: '2026-10-09T12:00:00Z')
        self.addCleanup(self.store.close)
        self.known = '2023-01-01T00:00:00Z'
        self.put('competition', id='league', name='League', country='GB', division=1,
                 competition_type='league', season_format='calendar_year')
        for club in ('club', 'borrower'):
            self.put('club', id=club, name=club, country='GB')
        for player in ('p1', 'p2', 'p3'):
            self.put('player', id=player, name=player, position='CM')
        self.put('manager', id='manager', name='Manager')

    def put(self, entity_kind, **data):
        return self.store.put(entity_kind, data, PROVENANCE, first_known_at=self.known)

    def export(self, data_type, records):
        value = dict(provider='test', source='synthetic:export', terms_reference='synthetic fixture',
                     rights_confirmed=True, retrieved_at='2023-02-01T00:00:00Z', data_type=data_type,
                     records=records, coverage=[dict(competition_id='league', club_id='club',
                     effective_from='2023-01-01', effective_to='2024-01-01', status='available',
                     complete=1, fields_json=['synthetic'])])
        path = self.root / 'export.json'
        path.write_text(json.dumps(value), encoding='utf-8')
        return import_export(self.store, path, self.root / 'raw')

    def test_statistics_import_retains_raw_provenance_and_dated_coverage(self):
        record = dict(kind='profile_input', data=dict(id='stats', subject_kind='player', subject_id='p1',
                      club_id='club', competition_id='league', effective_date='2023-01-10',
                      position='CM', minutes=90, metrics_json={'passes': 50}, definition_version='v1'))
        result = self.export('player_statistics', [record])
        self.assertTrue(Path(result['raw_path']).exists())
        self.export('player_statistics', [record])
        self.assertEqual(len(self.store.history('profile_input', 'stats')), 1)
        self.assertIsNone(self.store.get('profile_input', 'stats', known_at='2023-01-31T00:00:00Z'))
        self.assertEqual(self.store.get('profile_input', 'stats')['provenance']['content_hash'], result['content_hash'])

    def test_invalid_import_rolls_back_all_canonical_rows(self):
        with self.assertRaises(DataError):
            self.export('player_statistics', [dict(kind='player', data=dict(id='new', name='New')),
                        dict(kind='profile_input', data=dict(id='bad', metrics_json={'passes': -1}))])
        self.assertIsNone(self.store.current('player', 'new'))

    def test_squad_export_preserves_registration_dates(self):
        self.export('squads', [dict(kind='squad_membership', data=dict(id='reg', player_id='p1',
                    club_id='club', kind='registration', first_team=True,
                    effective_from='2023-01-01', effective_to='2023-07-01'))])
        self.assertEqual(len(self.store.squad_at('club', '2023-06-30')), 1)
        self.assertEqual(self.store.squad_at('club', '2023-07-01'), [])

    def lineup(self):
        self.put('season', id='season', competition_id='league', start_year=2023, label='2023')
        self.put('fixture', id='fixture', competition_id='league', season_id='season',
                 home_club_id='club', away_club_id='borrower', status='scheduled', scheduled_date='2023-02-01')
        players = [f'xi{i}' for i in range(11)]
        for player in players:
            self.put('player', id=player, name=player, position='CM')
        return dict(id='xi', fixture_id='fixture', club_id='club', effective_date='2023-02-01',
                    status='confirmed', formation='4-3-3', player_ids_json=players)

    def test_lineup_import_and_consistency(self):
        data = self.lineup()
        self.export('lineups', [dict(kind='lineup', data=data)])
        self.assertEqual(self.store.current('lineup', 'xi')['status'], 'confirmed')
        with self.assertRaises(DataError):
            validate_personnel(self.store, 'lineup', dict(data, player_ids_json=['p1'] * 11))
        with self.assertRaises(DataError):
            validate_personnel(self.store, 'lineup', dict(data, club_id='other'))

    def test_injury_and_suspension_dates_and_information_cutoff(self):
        for reason, player in [('injury', 'p1'), ('suspension', 'p2')]:
            self.export('availability', [dict(kind='availability', data=dict(id=reason,
                        player_id=player, club_id='club', reason=reason,
                        effective_from='2023-02-01', effective_to='2023-02-10'))])
        self.assertEqual(len(relations_as_of(self.store, 'availability', '2023-02-09')), 2)
        self.assertEqual(relations_as_of(self.store, 'availability', '2023-02-10'), [])
        self.assertEqual(relations_as_of(self.store, 'availability', '2023-02-01',
                         known_at='2023-01-31T00:00:00Z'), [])

    def test_manager_export_preserves_tenure_and_coverage(self):
        self.export('manager_tenures', [dict(kind='manager_tenure', data=dict(id='tenure',
                    manager_id='manager', club_id='club', effective_from='2023-02-01',
                    effective_to='2023-06-01'))])
        self.assertEqual(len(relations_as_of(self.store, 'manager_tenure', '2023-05-31')), 1)
        self.assertEqual(relations_as_of(self.store, 'manager_tenure', '2023-06-01'), [])

    def test_unavailable_coverage_and_missing_rights_are_not_silently_accepted(self):
        self.export('squads', [])
        path = self.root / 'export.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['coverage'][0].update(status='unavailable', complete=0)
        path.write_text(json.dumps(data), encoding='utf-8')
        import_export(self.store, path, self.root / 'raw')
        from backend.historical import snapshots
        self.assertEqual(list(snapshots(self.store, 'personnel_coverage'))[0]['data']['status'], 'unavailable')
        data['rights_confirmed'] = False
        path.write_text(json.dumps(data), encoding='utf-8')
        with self.assertRaises(DataError):
            import_export(self.store, path, self.root / 'raw')

    def test_invalid_statistic_fixture_context_is_rejected(self):
        self.lineup()
        with self.assertRaises(DataError):
            self.export('player_statistics', [dict(kind='profile_input', data=dict(id='bad',
                        subject_kind='player', subject_id='p1', club_id='club', competition_id='league',
                        fixture_id='fixture', effective_date='2023-02-01', minutes=90,
                        definition_version='v1', metrics_json={'passes_completed': 50}))])


if __name__ == '__main__':
    unittest.main()
