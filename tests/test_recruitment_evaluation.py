import unittest
import io
import json
from contextlib import redirect_stdout
from unittest.mock import patch

from backend.recruitment import player_fit, save_fit, rank_transfers, save_recommendation
from backend.recruitment_evaluation import evaluate_fit, evaluate_transfers, evaluate_valuations
from backend.valuations import estimate_market_value, save_valuation
from tests import test_valuations as value_fixtures
from tests import test_recruitment as fixtures


class RecruitmentEvaluationTests(unittest.TestCase):
    setUp = fixtures.RecruitmentTests.setUp
    put = fixtures.RecruitmentTests.put
    setup_fit = fixtures.RecruitmentTests.setup_fit
    setup_transfer = fixtures.RecruitmentTests.setup_transfer
    setup_values = value_fixtures.ValuationTests.setup_values

    def test_fit_evaluation_uses_later_observations_and_reports_retrospection(self):
        self.setup_fit()
        for player, performance in [('p1', 30), ('p3', 90)]:
            fit = player_fit(self.store, 'manager', player, '2023-02-01', '2023-02-01T00:00:00Z')
            save_fit(self.store, fit)
            self.put('event', id='outcome-' + player, player_id=player, event_type='recruitment_fit_observation',
                     occurred_date='2023-03-01', timestamp_precision='date', details_json=dict(reviewed=True,
                     manager_id='manager', role='creator', minutes=450, performance_index=performance,
                     definition_version='synthetic-performance-v1'))
        result = evaluate_fit(self.store, '2026-10-10T00:00:00Z')
        self.assertEqual(result['sample_size'], 2)
        self.assertEqual(result['role_adoption_rate'], 1)
        self.assertEqual(result['performance_groups']['synthetic-performance-v1']['concordance'], 1)
        self.assertTrue(all(row['retrospective'] for row in result['rows']))
        self.assertEqual(evaluate_fit(self.store, '2023-02-01T00:00:00Z')['sample_size'], 0)

    def test_fit_evaluation_excludes_prior_same_day_and_other_manager_observations(self):
        self.setup_fit()
        save_fit(self.store, player_fit(self.store, 'manager', 'p1', '2023-02-01', '2023-02-01T00:00:00Z'))
        for n, day, manager in [(1, '2023-01-01', 'manager'), (2, '2023-02-01', 'manager'),
                                (3, '2023-03-01', 'other')]:
            self.put('event', id=str(n), player_id='p1', event_type='recruitment_fit_observation',
                     occurred_date=day, timestamp_precision='date', details_json=dict(reviewed=True,
                     manager_id=manager, role='creator', minutes=90, performance_index=80, definition_version='v1'))
        self.assertEqual(evaluate_fit(self.store, '2026-10-10T00:00:00Z')['sample_size'], 0)

    def test_transfer_evaluation_requires_coverage_and_compares_same_pool_baselines(self):
        self.setup_transfer()
        self.put('player', id='external', name='Unknown candidate', position='CM')
        result = rank_transfers(self.store, 'club', 'manager', ['external', 'p3'],
                                '2023-02-01', '2023-02-01T00:00:00Z')
        save_recommendation(self.store, result)
        self.put('transfer', id='later', player_id='p3', from_club_id='borrower', to_club_id='club',
                 effective_date='2023-05-01', move_type='permanent', status='completed')
        self.assertEqual(evaluate_transfers(self.store, '2026-10-10T00:00:00Z')['sample_size'], 0)
        self.put('personnel_coverage', id='transfers', competition_id='league', club_id='club',
                 data_type='transfers', effective_from='2023-01-01', effective_to='2024-01-01',
                 complete=1, status='available', fields_json=['completed_moves'])
        metrics = evaluate_transfers(self.store, '2026-10-10T00:00:00Z', k=1)['rows'][0]['metrics']
        self.assertEqual(metrics['model']['precision_at_k'], 1)
        self.assertEqual(metrics['rating_only']['precision_at_k'], 1)
        self.assertEqual(metrics['canonical_id']['precision_at_k'], 0)
        self.assertEqual(metrics['lowest_fee']['reciprocal_rank'], 1)

    def test_valuation_evaluation_matches_later_disclosed_fees_by_currency(self):
        self.setup_values()
        estimate = estimate_market_value(self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z')
        save_valuation(self.store, estimate)
        self.put('transfer', id='target', player_id='p1', from_club_id='club', to_club_id='borrower',
                 effective_date='2023-03-01', status='completed', move_type='permanent',
                 fee_amount=2_500_000, currency='EUR')
        result = evaluate_valuations(self.store, '2026-10-10T00:00:00Z')
        self.assertEqual(result['sample_size'], 1)
        self.assertAlmostEqual(result['metrics']['estimated_market:EUR']['mean_absolute_error'], 500_000)
        self.assertEqual(result['metrics']['estimated_market:EUR']['range_coverage'], 1)
        self.assertTrue(result['rows'][0]['retrospective'])
        self.put('transfer', id='target', currency='GBP')
        result = evaluate_valuations(self.store, '2026-10-10T00:00:00Z')
        self.assertEqual(result['sample_size'], 0)
        self.assertEqual(result['exclusions'][0]['reason'], 'currency_mismatch')

    def test_undisclosed_fee_is_excluded_and_zero_fee_is_observed(self):
        self.setup_values()
        save_valuation(self.store, estimate_market_value(self.store, 'p1', '2023-02-01', '2023-02-01T00:00:00Z'))
        self.put('transfer', id='target', player_id='p1', from_club_id='club', to_club_id='borrower',
                 effective_date='2023-03-01', status='completed', move_type='permanent')
        result = evaluate_valuations(self.store, '2026-10-10T00:00:00Z')
        self.assertEqual(result['exclusions'][0]['reason'], 'undisclosed_fee')
        self.assertEqual(result['selection_audit']['fee_disclosure_rate'], 0)
        self.assertEqual(result['selection_audit']['exclusion_counts']['undisclosed_fee'], 1)
        self.put('transfer', id='target', fee_amount=0, currency='EUR')
        self.assertEqual(evaluate_valuations(self.store, '2026-10-10T00:00:00Z')['sample_size'], 1)

    def test_recruitment_valuation_and_evaluation_cli_output_contracts(self):
        from backend import recruitment, valuations, recruitment_evaluation
        self.setup_transfer()
        commands = [
            (recruitment.main, ['--club', 'club', '--manager', 'manager', '--candidates', 'p3',
             '--as-of', '2023-02-01', '--known-at', '2023-02-01T00:00:00Z']),
            (valuations.main, ['--all', '--as-of', '2023-02-01', '--known-at', '2023-02-01T00:00:00Z']),
            (recruitment_evaluation.main, ['--evaluated-at', '2026-10-10T00:00:00Z'])]
        results = []
        for command, args in commands:
            output = io.StringIO()
            with patch('sys.argv', ['command', '--database', str(self.store.path), *args]), redirect_stdout(output):
                command()
            results.append(json.loads(output.getvalue()))
        self.assertEqual(results[0]['candidates'][0]['player_id'], 'p3')
        self.assertEqual(len(results[1]), 3)
        self.assertEqual(set(results[2]), {'fit', 'transfers', 'valuations'})
