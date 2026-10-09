import tempfile
import unittest
from pathlib import Path
from backend.registry import Registry
from backend.temporal import DataError


class RegistryTests(unittest.TestCase):
    def test_all_context_models_replay_after_serialization(self):
        from backend.models import MODEL_TYPES
        from tests.test_models import sample_rows
        from backend.canonical import canonical_json
        rows=sample_rows(180)
        for kind,cls in MODEL_TYPES.items():
            model=cls().fit(rows[:90],'2023-04-01')
            identifier=self.registry.save_model(kind,model,dict(competition_id='league',trained_before='2023-04-01'))
            loaded=self.registry.load_model(identifier)
            self.assertEqual(canonical_json(model.predict_many(rows[90:93])),canonical_json(loaded.predict_many(rows[90:93])))
    def test_dataset_registry_verifies_content_and_split(self):
        from backend.canonical import stable_id
        data=dict(rows=[],dataset_id=stable_id('evaluation',[]),version='v1',knowledge_mode='retrospective',
                  recorded_at=None,history_start='2022-01-01',end_exclusive='2024-01-01',flags=[])
        identifier=self.registry.register_dataset('league',data,{'test_start':'2023-01-01'})
        self.assertEqual(self.registry.get(identifier)['payload']['split']['test_start'],'2023-01-01')
        data['rows'].append({'future':'revision'})
        with self.assertRaises(DataError):
            self.registry.register_dataset('league',data,{})
    def test_personnel_registry_preserves_method_versions(self):
        ids=self.registry.register_personnel_methods()
        self.assertEqual(self.registry.get(ids['profile'])['kind'],'profile')
        self.assertEqual(self.registry.get(ids['rating'])['payload']['team_mean'],'unweighted arithmetic mean')
    def test_feature_registry_freezes_schema_and_source(self):
        a=self.registry.register_features(['results.ppg','results.ppg.missing'])
        b=self.registry.register_features(['results.gf'])
        self.assertNotEqual(a,b)
        self.assertEqual(self.registry.get(a)['payload']['columns'],['results.ppg','results.ppg.missing'])
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.registry=Registry(tmp.name)
        self.addCleanup(self.registry.close)

    def test_versions_are_content_addressed_and_tampering_is_detected(self):
        r=self.registry
        first=r.register('model','league','v1',{'train':'dataset-a'},b'weights')
        self.assertEqual(first,r.register('model','league','v1',{'train':'dataset-a'},b'weights'))
        self.assertNotEqual(first,r.register('model','league','v1',{'train':'dataset-b'},b'weights'))
        self.assertEqual(r.artifact(first),b'weights')
        with self.assertRaises(Exception):
            r.connection.execute('UPDATE entries SET name=? WHERE id=?',('changed',first))
        (r.root/(r.get(first)['artifact_hash']+'.bin')).write_bytes(b'tampered')
        with self.assertRaises(DataError):
            r.artifact(first)
