import unittest

from backend.recruitment import player_fit, squad_fit, external_fit, rank_roles, validate_input
from backend.temporal import DataError
from backend.recruitment import rank_transfers, save_recommendation, transfer_activity, save_fit
from backend.valuations import convert_value, save_valuation
from tests import test_personnel as fixtures


class RecruitmentTests(unittest.TestCase):
    setUp = fixtures.PersonnelTests.setUp
    put = fixtures.PersonnelTests.put
    export = fixtures.PersonnelTests.export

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

    def test_role_ranking_exposes_depth_uncertainty_and_stable_order(self):
        self.setup_fit()
        result = rank_roles(self.store, 'club', 'manager', [], '2023-02-01', '2023-02-01T00:00:00Z')
        role = result['roles']['creator']
        self.assertEqual([row['player_id'] for row in role['players']], ['p3', 'p2', 'p1'])
        self.assertEqual(role['observed_suitable_depth'], 1)
        self.assertIsNone(role['depth_gap'])
        self.put('personnel_coverage', id='coverage', competition_id='league', club_id='club',
                 data_type='squads', effective_from='2023-01-01', effective_to='2024-01-01',
                 status='available', complete=1, fields_json=['first_team'])
        self.assertEqual(rank_roles(self.store, 'club', 'manager', [], '2023-02-01',
                         '2023-02-01T00:00:00Z')['roles']['creator']['depth_gap'], 1)

    def setup_transfer(self):
        self.setup_fit()
        self.put('squad_membership', id='reg-p3', club_id='borrower')
        self.put('player', id='p3', birth_date='2000-01-01')
        self.put('personnel_coverage', id='coverage', competition_id='league', club_id='club',
                 data_type='squads', effective_from='2023-01-01', effective_to='2024-01-01',
                 status='available', complete=1, fields_json=['first_team'])
        self.put('recruitment_input', id='budget', kind='club_constraints', subject_id='club',
                 effective_from='2023-01-01', definition_version='v1', details_json=dict(reviewed=True,
                 currency='EUR', budget=20_000_000, annual_wage_budget=2_000_000, age_range=[18, 30]))
        self.put('recruitment_input', id='candidate', kind='candidate', subject_id='p3',
                 effective_from='2023-01-01', definition_version='v1', details_json=dict(reviewed=True,
                 available=True, eligibility={'club': True}, annual_wage=1_000_000, currency='EUR'))
        self.put('availability', id='available', player_id='p3', club_id='borrower', reason='available',
                 effective_from='2023-01-01')
        self.put('contract', id='contract', player_id='p3', club_id='borrower', effective_from='2022-01-01',
                 effective_to='2025-01-01')
        self.put('valuation', id='fee', player_id='p3', effective_date='2023-01-01', kind='expected_fee',
                 status='available', low_amount=5_000_000, high_amount=10_000_000, currency='EUR')

    def test_transfer_budget_eligibility_and_loan_feasibility(self):
        self.setup_transfer()
        args = (self.store, 'club', 'manager', ['p3'], '2023-02-01', '2023-02-01T00:00:00Z')
        candidate = rank_transfers(*args)['candidates'][0]
        self.assertEqual(candidate['feasibility'], 'feasible')
        self.put('valuation', id='fee', high_amount=30_000_000)
        self.assertIn('fee_above_budget', rank_transfers(*args)['candidates'][0]['blockers'])
        self.put('squad_membership', id='loan', player_id='p3', club_id='borrower', kind='loan_in',
                 effective_from='2023-01-01')
        self.assertIn('loan_release_unconfirmed', rank_transfers(*args)['candidates'][0]['unknown'])

    def test_transfer_missing_evidence_is_unknown_and_late_changes_do_not_leak(self):
        self.setup_transfer()
        args = (self.store, 'club', 'manager', ['p3'], '2023-02-01', '2023-02-01T00:00:00Z')
        original = rank_transfers(*args)
        self.known = '2023-03-01T00:00:00Z'
        self.put('recruitment_input', id='candidate', details_json=dict(reviewed=True, available=False))
        self.assertEqual(original, rank_transfers(*args))
        result = rank_transfers(self.store, 'club', 'manager', ['p3'], '2023-03-02',
                                '2023-03-02T00:00:00Z')['candidates'][0]
        self.assertEqual(result['feasibility'], 'infeasible')
        self.assertIn('eligibility_unknown', result['unknown'])

    def test_activity_separates_recommendations_reports_and_completed_transfers(self):
        self.setup_transfer()
        result = rank_transfers(self.store, 'club', 'manager', ['p3'], '2023-02-01', '2023-02-01T00:00:00Z')
        saved = save_recommendation(self.store, result)
        self.assertEqual(saved, save_recommendation(self.store, result))
        self.put('transfer', id='report', player_id='p3', from_club_id='borrower', to_club_id='club',
                 effective_date='2023-07-01', status='reported', move_type='permanent')
        self.put('transfer', id='completed', player_id='p1', from_club_id='borrower', to_club_id='club',
                 effective_date='2023-01-01', status='completed', move_type='permanent')
        activity = transfer_activity(self.store, 'club', '2023-02-01', '2023-02-01T00:00:00Z')
        self.assertEqual(activity['recommendations'], [])  # generated in 2026, never backdated
        self.assertEqual({row['label'] for row in activity['transfers']}, {'sourced_report', 'completed_transfer'})
        current = transfer_activity(self.store, 'club', '2026-10-10', '2026-10-10T00:00:00Z')
        self.assertEqual(current['recommendations'][0]['label'], 'recommendation')
        with self.assertRaises(DataError):
            self.put('event', id=saved, details_json={'changed': True})

    def test_recommendation_replay_with_later_clock_preserves_creation_timestamp(self):
        self.setup_transfer()
        result = rank_transfers(self.store, 'club', 'manager', ['p3'], '2023-02-01', '2023-02-01T00:00:00Z')
        saved = save_recommendation(self.store, result)
        original = self.store.current('event', saved)
        self.store.clock = lambda: '2026-10-10T12:00:00Z'
        self.assertEqual(saved, save_recommendation(self.store, result))
        self.assertEqual(original, self.store.current('event', saved))

    def test_converted_fee_is_selected_in_club_budget_currency(self):
        self.setup_transfer()
        self.put('valuation', id='fee', currency='GBP')
        self.put('exchange_rate', id='fx', base_currency='GBP', quote_currency='EUR',
                 effective_date='2023-01-01', rate=1.1, definition_version='v1')
        value = self.store.current('valuation', 'fee')
        value.pop('id')
        converted = convert_value(self.store, value, 'EUR', '2023-02-01T00:00:00Z')
        save_valuation(self.store, converted)
        self.store.clock = lambda: '2026-10-10T12:00:00Z'
        # Saved converted value is known when generated, so inspect a current view.
        candidate = rank_transfers(self.store, 'club', 'manager', ['p3'], '2026-10-11',
                                   '2026-10-11T00:00:00Z')['candidates'][0]
        self.assertEqual(candidate['expected_fee']['currency'], 'EUR')
        self.assertEqual(candidate['expected_fee']['high_amount'], 11_000_000)

    def test_fit_snapshot_is_immutable_and_replay_preserves_original_timestamp(self):
        self.setup_fit()
        fit = player_fit(self.store, 'manager', 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        identifier = save_fit(self.store, fit)
        original = self.store.current('event', identifier)
        self.store.clock = lambda: '2026-10-10T12:00:00Z'
        self.assertEqual(identifier, save_fit(self.store, fit))
        self.assertEqual(original, self.store.current('event', identifier))
        with self.assertRaises(DataError):
            self.put('event', id=identifier, details_json={'changed': True})

    def test_reviewed_export_retains_raw_input_and_rejects_invalid_role_atomically(self):
        data = dict(id='imported', kind='manager_requirements', subject_id='manager',
                    effective_from='2023-01-01', definition_version='v1', details_json=dict(reviewed=True,
                    system='4-3-3', roles={'creator': dict(positions=['CM'], targets={'passing': 60}, depth=2)}))
        result = self.export('recruitment', [dict(kind='recruitment_input', data=data)])
        self.assertIn('content_hash', self.store.get('recruitment_input', 'imported')['provenance'])
        self.assertEqual(result['rows']['recruitment_input'], 1)
        data['details_json']['roles'] = {'unsupported': {}}
        with self.assertRaises(DataError):
            self.export('recruitment', [dict(kind='recruitment_input', data=data)])
        self.assertEqual(len(self.store.history('recruitment_input', 'imported')), 1)
