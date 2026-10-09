import unittest
from backend.models import NumericTransform, ContextModel
from backend.experiments import compare_models
from backend.canonical import canonical_json
from backend.temporal import DataError


def sample_rows(count=90):
    rows=[]
    for i in range(count):
        hg, ag = ((2,0),(1,1),(0,2))[i%3]
        rows.append(dict(fixture_id=str(i), competition_id='league', home='a',away='b', neutral=False,
                         date=f'2023-{1+i//30:02d}-{1+i%28:02d}',home_goals=hg,away_goals=ag,
                         features={'results.ppg':float(i%5),'results.ppg.missing':0,'rating.value':None,'rating.value.missing':1}))
    return rows


class ModelTests(unittest.TestCase):
    def test_final_test_does_not_change_validation_selection(self):
        from backend.experiments import confirm_final_test, select_model
        run=compare_models(sample_rows(),'2023-02-01','2023-03-01')
        chosen=select_model(run['report']['validation'])['selected']
        result=confirm_final_test(run)
        self.assertEqual(result['selected_model'],chosen)
        self.assertEqual(result['metrics']['sample_size'],30)
        self.assertTrue(all(f['partition']=='test' for f in result['forecasts']))
        for row in run['split']['parts']['test']:
            row['home_goals']=100
        self.assertEqual(confirm_final_test(run)['selected_model'],chosen)
    def test_selection_reads_validation_only_with_deterministic_ties(self):
        from backend.experiments import select_model
        metrics={'a':dict(sample_size=10,log_loss=1,brier_score=.5),
                 'b':dict(sample_size=10,log_loss=.9,brier_score=.6)}
        self.assertEqual(select_model(metrics)['selected'],'b')
        self.assertFalse(select_model(metrics)['test_used_for_selection'])
        metrics['b']['sample_size']=9
        with self.assertRaises(DataError):
            select_model(metrics)
    def test_ablation_uses_identical_validation_fixture_sets(self):
        from backend.experiments import feature_contributions
        run=compare_models(sample_rows(),'2023-02-01','2023-03-01')
        report=feature_contributions(run)
        self.assertEqual(report['status'],'measured_on_validation')
        self.assertEqual(report['variants']['results+rating']['supported_fixture_counts']['rating'],0)
        self.assertAlmostEqual(report['variants']['results+rating']['log_loss_delta_vs_results'],0)
    def test_goal_calibration_uses_disjoint_days_within_train(self):
        from backend.models import CalibratedGoalModel
        rows=sample_rows(180)
        run=compare_models(rows,'2023-04-01','2023-05-01',candidates=('calibrated_goals',))
        model=run['models']['calibrated_goals']
        self.assertLess(model.calibration['end'],'2023-04-01')
        self.assertEqual(model.transform.before,model.calibration['start'])
        forecasts=run['validation_forecasts']['calibrated_goals']
        self.assertAlmostEqual(sum(forecasts[0]['prediction']['probabilities'].values()),1)
        self.assertIsNotNone(forecasts[0]['prediction']['expected_goals'])
    def test_gradient_is_deterministic_on_the_same_chronological_rows(self):
        a=compare_models(sample_rows(),'2023-02-01','2023-03-01',candidates=('gradient',))
        b=compare_models(sample_rows(),'2023-02-01','2023-03-01',candidates=('gradient',))
        self.assertEqual(a['report'],b['report'])
        self.assertEqual(a['report']['validation']['gradient']['sample_size'],30)
    def test_training_transform_freezes_parameters_and_preserves_missing_column(self):
        train=sample_rows()[:30]
        transform=NumericTransform().fit(train,'2023-02-01',('results','rating'))
        snapshot=canonical_json(transform.snapshot())
        target=dict(train[0], features=dict(train[0]['features'], **{'results.ppg':10000}))
        transform.apply([target])
        self.assertEqual(canonical_json(transform.snapshot()),snapshot)
        self.assertEqual(transform.parameters['rating.value']['median'],0)
        with self.assertRaises(DataError):
            NumericTransform().fit(train,'2023-01-01',('results',))

    def test_logistic_comparison_is_reproducible_and_test_is_reserved(self):
        first=compare_models(sample_rows(),'2023-02-01','2023-03-01')
        second=compare_models(sample_rows(),'2023-02-01','2023-03-01')
        self.assertEqual(canonical_json(first['report']),canonical_json(second['report']))
        self.assertNotIn('test',first['report'])
        self.assertEqual(first['report']['validation']['logistic']['sample_size'],30)
        self.assertTrue(all(f['partition']=='validation' for fs in first['validation_forecasts'].values() for f in fs))
