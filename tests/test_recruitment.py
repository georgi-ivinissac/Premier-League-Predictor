import unittest

from backend.recruitment import player_fit, squad_fit, external_fit, validate_input
from backend.temporal import DataError
from tests import test_personnel as fixtures


class RecruitmentTests(unittest.TestCase):
    setUp = fixtures.PersonnelTests.setUp
    put = fixtures.PersonnelTests.put

    def setup_fit(self):
        self.put('recruitment_input', id='requirements', kind='manager_requirements', subject_id='manager',
                 effective_from='2023-01-01', definition_version='reviewed-v1',
                 details_json=dict(reviewed=True, system='4-3-3 possession', roles={
                     'creator': dict(positions=['CM'], targets={'passing': 60, 'creation': 60}, depth=2)}))
        for player, rate in [('p1', 10), ('p2', 20), ('p3', 30)]:
            self.put('squad_membership', id='reg-' + player, player_id=player, club_id='club',
                     kind='registration', first_team=True, effective_from='2023-01-01')
            for n in range(5):
                self.put('profile_input', id=f'{player}-{n}', subject_kind='player', subject_id=player,
                         club_id='club', competition_id='league', position='CM', minutes=90,
                         effective_date=f'2023-01-{10+n}', definition_version='v1',
                         metrics_json=dict(passes_completed=rate, chances_created=rate,
                                           progressive_actions=rate, pressures=rate))

    def test_squad_fit_explains_gaps_and_excludes_loaned_out_players(self):
        self.setup_fit()
        self.put('squad_membership', id='out', player_id='p3', club_id='club', kind='loan_out',
                 first_team=True, effective_from='2023-01-01')
        result = squad_fit(self.store, 'club', 'manager', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual([row['player_id'] for row in result['players']], ['p1', 'p2'])
        self.assertAlmostEqual(result['players'][0]['roles']['creator']['score'], 100 - (60 - 100/6))
        self.assertIn('passing', result['players'][0]['roles']['creator']['gaps'])
        self.assertIn('squad_coverage_incomplete', result['squad']['flags'])

    def test_fit_preserves_historical_requirements_and_missing_evidence(self):
        self.setup_fit()
        args = (self.store, 'manager', 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        original = player_fit(*args)
        self.known = '2023-03-01T00:00:00Z'
        self.put('recruitment_input', id='requirements', details_json=dict(reviewed=True,
                 system='new', roles={'creator': dict(positions=['CM'], targets={'passing': 99}, depth=1)}))
        self.assertEqual(original, player_fit(*args))
        self.assertEqual(player_fit(self.store, 'manager', 'p1', '2022-12-01',
                         '2022-12-01T00:00:00Z')['roles'], {})

    def test_invalid_requirement_and_future_cutoff_are_rejected(self):
        with self.assertRaises(DataError):
            validate_input(self.store, dict(kind='manager_requirements', subject_id='manager',
                           details_json=dict(reviewed=True, roles={'invented': {}})))
        with self.assertRaises(DataError):
            player_fit(self.store, 'manager', 'p1', '2023-01-01', '2023-02-01T00:00:00Z')

    def test_external_fit_filters_current_players_and_flags_unknown_profiles(self):
        self.setup_fit()
        self.put('player', id='external', name='External', position='ST')
        result = external_fit(self.store, 'club', 'manager', ['p1', 'external', 'external', 'unknown'],
                              '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual([row['player_id'] for row in result['players']], ['external', 'unknown'])
        self.assertIsNone(result['players'][0]['roles']['creator']['score'])
        self.assertIn('position_unavailable', result['players'][1]['player_profile']['flags'])
