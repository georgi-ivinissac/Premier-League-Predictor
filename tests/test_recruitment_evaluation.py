import unittest

from backend.recruitment import player_fit, save_fit
from backend.recruitment_evaluation import evaluate_fit
from tests import test_recruitment as fixtures


class RecruitmentEvaluationTests(unittest.TestCase):
    setUp = fixtures.RecruitmentTests.setUp
    put = fixtures.RecruitmentTests.put
    setup_fit = fixtures.RecruitmentTests.setup_fit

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
