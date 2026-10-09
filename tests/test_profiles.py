import unittest

from backend.profiles import position_attributes
from backend.profiles import tactical_roles
from backend.profiles import fit_normalizer, normalized_attributes
from backend.profiles import player_profile, save_profile
from backend.profiles import manager_profile
from backend.profiles import team_profile
from backend.profiles import observed_style
from tests import test_personnel as fixtures
from backend.temporal import DataError


class ProfileDefinitionTests(unittest.TestCase):
    def test_position_specific_weights_and_unknown_positions(self):
        self.assertEqual(sum(position_attributes('GK').values()), 1)
        self.assertNotIn('goalkeeping', position_attributes('ST'))
        with self.assertRaises(DataError):
            position_attributes('unknown')

    def test_roles_require_all_components_and_position_support(self):
        self.assertEqual(tactical_roles({'passing': 60}, 'CM'), {})
        self.assertEqual(tactical_roles({'passing': 60, 'progression': 80}, 'CM'), {'distributor': 70})
        self.assertNotIn('shot_stopper', tactical_roles({'goalkeeping': 90}, 'ST'))

    def test_normalization_minutes_peers_competition_era_and_opposition(self):
        def row(player, count, minutes=90, competition='league', day='2023-01-01', strength=1):
            return dict(entity_id=player + competition + day, version=1, content_hash=player,
                        data=dict(subject_id=player, subject_kind='player', competition_id=competition,
                        effective_date=day, position='CM', definition_version='v1', minutes=minutes,
                        opposition_strength=strength, metrics_json={'passes_completed': count}))
        rows = [row('a', 10), row('b', 20), row('c', 60, 180)]
        model = fit_normalizer(rows)
        self.assertAlmostEqual(normalized_attributes(model, 'b', 'CM')['passing'], 50)
        self.assertEqual(normalized_attributes(fit_normalizer(rows[:2]), 'b', 'CM'), {})
        self.assertEqual(normalized_attributes(fit_normalizer([rows[0], rows[1],
                         row('c', 20, competition='other')]), 'b', 'CM'), {})
        self.assertEqual(normalized_attributes(fit_normalizer([rows[0], rows[1],
                         row('c', 20, day='2013-01-01')]), 'b', 'CM'), {})
        adjusted = fit_normalizer([row('a', 10, strength=2), row('b', 20), row('c', 30)])
        self.assertAlmostEqual(normalized_attributes(adjusted, 'a', 'CM')['passing'], 100 / 3)


class DatedProfileTests(unittest.TestCase):
    setUp = fixtures.PersonnelTests.setUp
    put = fixtures.PersonnelTests.put

    def statistics(self):
        for player, count in [('p1', 20), ('p2', 40), ('p3', 60)]:
            for n in range(5):
                self.put('profile_input', id=f'{player}-{n}', subject_kind='player', subject_id=player,
                         club_id='club', competition_id='league', effective_date=f'2023-01-{10+n}',
                         position='CM', minutes=90, definition_version='v1', opposition_strength=1,
                         metrics_json=dict(passes_completed=count, chances_created=count / 10,
                         progressive_actions=count / 5, pressures=count / 2))

    def test_player_profile_evidence_dates_confidence_and_replay(self):
        self.statistics()
        profile = player_profile(self.store, 'p2', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(profile['sample_size'], 5)
        self.assertEqual(profile['attributes']['passing'], 50)
        self.assertGreater(profile['confidence'], 0)
        self.assertEqual(save_profile(self.store, profile), save_profile(self.store, profile))
        self.assertEqual(len(self.store.history('style_profile', save_profile(self.store, profile))), 1)
        self.assertEqual(player_profile(self.store, 'p2', '2023-01-10',
                         '2023-01-10T00:00:00Z')['sample_size'], 0)
        self.known = '2023-03-01T00:00:00Z'
        self.put('profile_input', id='p2-0', metrics_json={'passes_completed': 10000})
        self.assertEqual(profile, player_profile(self.store, 'p2', '2023-02-01', '2023-02-01T00:00:00Z'))

    def club_statistics(self):
        self.put('manager_tenure', id='tenure', manager_id='manager', club_id='club',
                 effective_from='2023-01-12')
        for n in range(5):
            self.put('profile_input', id=f'club-{n}', subject_kind='club', subject_id='club',
                     club_id='club', competition_id='league', effective_date=f'2023-01-{10+n}',
                     minutes=90, definition_version='v1', metrics_json=dict(pressures=90, possession_seconds=2700))

    def test_manager_style_uses_only_supported_tenure_evidence(self):
        self.club_statistics()
        profile = manager_profile(self.store, 'manager', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(profile['sample_size'], 3)
        self.assertEqual(profile['attributes']['possession']['value'], 0.5)
        self.assertEqual(profile['attributes']['pressing']['value'], 90)
        self.assertNotIn('width', profile['attributes'])
        self.assertEqual(profile['tenure_revisions'], {'tenure': 1})

    def test_team_style_evolves_at_manager_boundary(self):
        self.club_statistics()
        before = team_profile(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(before['sample_size'], 3)
        self.put('manager_tenure', id='tenure', effective_to='2023-02-02')
        self.put('manager', id='new', name='New')
        self.put('manager_tenure', id='new-tenure', manager_id='new', club_id='club', effective_from='2023-02-02')
        after = team_profile(self.store, 'club', '2023-02-03', '2023-02-03T00:00:00Z')
        self.assertEqual(after['sample_size'], 0)
        self.assertNotEqual(before['tenure_revisions'], after['tenure_revisions'])

    def test_incompatible_style_metric_definitions_are_unavailable(self):
        self.club_statistics()
        self.put('profile_input', id='club-3', definition_version='incompatible')
        profile = manager_profile(self.store, 'manager', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(profile['attributes'], {})
        self.assertIn('manager_style_evidence_unavailable', profile['flags'])

    def test_manager_formations_require_eligible_confirmed_tenure_lineups(self):
        data = fixtures.PersonnelTests.lineup(self)
        self.put('lineup', **data)
        self.put('manager_tenure', id='appointment', manager_id='manager', club_id='club', effective_from='2023-01-01')
        profile = manager_profile(self.store, 'manager', '2023-02-02', '2023-02-02T00:00:00Z')
        self.assertEqual(profile['formations'], {'4-3-3': 1})
        self.put('lineup', id='xi', status='likely')
        self.assertEqual(manager_profile(self.store, 'manager', '2023-02-02',
                         '2023-02-02T00:00:00Z')['formations'], {})
