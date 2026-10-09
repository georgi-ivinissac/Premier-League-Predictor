import unittest
from backend.analytics import grouped_performance, rolling_performance


def forecasts(count=60):
    return [dict(fixture_id=str(i),date=f'2023-01-{1+i%28:02d}',prediction=dict(probabilities={'home':.5,'draw':.3,'away':.2}),
                 actual={'home':1,'away':0},features={'results.ppg':float(i%3),'rating.value':None},
                 metadata=dict(league='league',season='2023',division_transition='changed' if i%2 else 'stable',
                               competition_type='league',manager_change='unknown',coverage='results_only_or_partial')) for i in range(count)]


class AnalyticsTests(unittest.TestCase):
    def test_rolling_metrics_use_complete_dates(self):
        rows=forecasts(60)
        report=rolling_performance(rows,5)
        self.assertEqual(report['points'][-1]['through'],'2023-01-28')
        self.assertGreaterEqual(report['points'][-1]['metrics']['sample_size'],5)
        self.assertEqual(report['points'][0]['metrics']['sample_size'],3)
    def test_performance_segments_keep_unknown_and_sparse_groups(self):
        report=grouped_performance(forecasts(12))
        self.assertEqual(report['division_transition']['changed']['sample_size'],6)
        self.assertEqual(report['manager_change']['unknown']['sample_size'],12)
        self.assertIn('sparse_segment',report['confidence']['medium']['flags'])
