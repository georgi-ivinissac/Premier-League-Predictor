import unittest
from backend.analytics import grouped_performance, rolling_performance, drift_report, calibration_report


def forecasts(count=60):
    return [dict(fixture_id=str(i),date=f'2023-01-{1+i%28:02d}',prediction=dict(probabilities={'home':.5,'draw':.3,'away':.2}),
                 actual={'home':1,'away':0},features={'results.ppg':float(i%3),'rating.value':None},
                 metadata=dict(league='league',season='2023',division_transition='changed' if i%2 else 'stable',
                               competition_type='league',manager_change='unknown',coverage='results_only_or_partial')) for i in range(count)]


class AnalyticsTests(unittest.TestCase):
    def test_historical_conditions_are_date_bounded_and_expose_pooling(self):
        from backend.analytics import historical_conditions_report
        rows=[dict(fixture_id='old',date='2023-01-01',home='a',away='b',home_goals=1,away_goals=0,conditions={'neutral':False}),
              dict(fixture_id='future',date='2023-02-01',home='a',away='b',home_goals=0,away_goals=9,conditions={'neutral':False})]
        data=dict(rows=rows,knowledge_mode='retrospective',dataset_id='dataset',flags=['retrospective_sources_not_contemporary_evidence'])
        report=historical_conditions_report(data,'2023-01-02',club_id='a',conditions={'neutral':False})
        self.assertEqual(report['estimate']['observed']['sample_size'],1)
        self.assertEqual(report['estimate']['points_per_game'],3)
        self.assertIn('pooled_sparse_group',report['estimate']['flags'])
    def test_rating_changes_do_not_bridge_missing_dates_or_methods(self):
        import tempfile
        from pathlib import Path
        from backend.canonical import CanonicalStore
        from backend.analytics import rating_changes
        with tempfile.TemporaryDirectory() as tmp, CanonicalStore(Path(tmp)/'db',clock=lambda:'2026-01-01T00:00:00Z') as store:
            source=dict(provider='test',source='synthetic')
            store.put('player',dict(id='p',name='Player'),source)
            for i,value in enumerate((50,60,None,70)):
                store.put('rating',dict(id=str(i),subject_kind='player',subject_id='p',methodology_version='v1',
                          effective_date=f'2023-01-0{i+1}',value=value,components_json={}),source,
                          first_known_at='2023-01-01T00:00:00Z')
            report=rating_changes(store,'2023-01-04',known_at='2023-01-05T00:00:00Z')
        self.assertEqual([r['change'] for r in report['histories'][0]['history']],[None,10,None,None])
    def test_historical_standings_uses_existing_dated_rules_contract(self):
        from unittest.mock import patch
        from backend.analytics import historical_standings_report
        with patch('backend.standings.calculate_standings',return_value={'flags':['unconfigured_historical_rules']}) as query:
            result=historical_standings_report('store','league',2023,'2023-12-01',known_at='2023-12-02T00:00:00Z')
        self.assertEqual(result['flags'],['unconfigured_historical_rules'])
        self.assertEqual(query.call_args.kwargs['known_at'],'2023-12-02T00:00:00Z')
    def test_calibration_reports_keep_bin_counts(self):
        report=calibration_report(forecasts(12))
        self.assertEqual(sum(b['sample_size'] for b in report['classes']['home']['bins']),12)
        self.assertIn('sparse_calibration',report['by_league']['league']['flags'])
    def test_drift_distinguishes_missing_and_shifted_values(self):
        old=forecasts(12)
        new=forecasts(12)
        for row in new:
            row['features']['results.ppg']+=10
        report=drift_report(old,new)
        self.assertGreater(report['features']['results.ppg']['standardized_mean_shift'],5)
        self.assertIsNone(report['features']['rating.value']['standardized_mean_shift'])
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
