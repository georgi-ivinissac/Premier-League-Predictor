"""Append-only content-addressed registries and verified local artifacts."""
import hashlib
import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from backend.canonical import canonical_json, stable_id
from backend.temporal import DataError
import json

KINDS={'model','feature','profile','rating','dataset'}


class Registry:
    def __init__(self,root):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.connection=sqlite3.connect(self.root/'registry.sqlite')
        self.connection.row_factory=sqlite3.Row
        self.connection.executescript('''
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, name TEXT NOT NULL, version TEXT NOT NULL,
                payload_json TEXT NOT NULL, artifact_hash TEXT, created_at TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS registry_no_update BEFORE UPDATE ON entries
                BEGIN SELECT RAISE(ABORT,'Registry entries are immutable'); END;
            CREATE TRIGGER IF NOT EXISTS registry_no_delete BEFORE DELETE ON entries
                BEGIN SELECT RAISE(ABORT,'Registry entries are append-only'); END;
        ''')

    def close(self):
        self.connection.close()

    def register(self,kind,name,version,payload,artifact=None):
        if kind not in KINDS or not name or not version:
            raise DataError('Registry entries require supported kind name and version')
        artifact_hash=hashlib.sha256(artifact).hexdigest() if artifact is not None else None
        identifier=stable_id(kind,name,version,payload,artifact_hash)
        if artifact is not None:
            path=self.root/(artifact_hash+'.bin')
            if path.exists():
                if hashlib.sha256(path.read_bytes()).hexdigest()!=artifact_hash:
                    raise DataError('Existing registered artifact hash mismatch')
            else:
                with path.open('xb') as handle:
                    handle.write(artifact)
        with self.connection:
            self.connection.execute('INSERT OR IGNORE INTO entries VALUES (?,?,?,?,?,?,?)',
                (identifier,kind,name,version,canonical_json(payload),artifact_hash,datetime.now(timezone.utc).isoformat()))
        return identifier

    def get(self,identifier):
        row=self.connection.execute('SELECT * FROM entries WHERE id=?',(identifier,)).fetchone()
        if row is None:
            raise DataError('Registry entry unavailable')
        record=dict(row)
        record['payload']=json.loads(record.pop('payload_json'))
        if stable_id(record['kind'],record['name'],record['version'],record['payload'],record['artifact_hash'])!=identifier:
            raise DataError('Registry metadata hash mismatch')
        return record

    def models_for(self,competition_ids):
        """Return verified registered model IDs grouped by competition."""
        available={identifier:[] for identifier in competition_ids}
        rows=self.connection.execute(
            'SELECT id FROM entries WHERE kind=? ORDER BY created_at DESC,id',
            ('model',),
        ).fetchall()
        for row in rows:
            entry=self.get(row['id'])
            competition=entry['payload'].get('competition_id')
            if competition in available:
                self.artifact(entry['id'])
                available[competition].append(entry['id'])
        return {competition:identifiers for competition,identifiers in available.items()
                if identifiers}

    def artifact(self,identifier):
        entry=self.get(identifier)
        if not entry['artifact_hash']:
            raise DataError('Registry entry has no artifact')
        data=(self.root/(entry['artifact_hash']+'.bin')).read_bytes()
        if hashlib.sha256(data).hexdigest()!=entry['artifact_hash']:
            raise DataError('Registered artifact hash mismatch')
        return data

    def save_model(self,name,model,payload):
        import joblib
        import io
        import sklearn
        import sys
        buffer=io.BytesIO()
        joblib.dump(model,buffer,compress=3)
        return self.register('model',name,getattr(model,'version','baseline-v1'),
                             dict(payload,python=sys.version,sklearn=sklearn.__version__),buffer.getvalue())

    def load_model(self,identifier):
        import joblib
        import io
        if self.get(identifier)['kind']!='model':
            raise DataError('Require a registered model artifact')
        return joblib.load(io.BytesIO(self.artifact(identifier)))

    def register_features(self,columns):
        from backend.feature_matrix import VERSION, GROUPS
        source=b''.join(Path(__file__).with_name(name).read_bytes() for name in
                        ('feature_matrix.py','contextual.py','features.py','conditions.py'))
        return self.register('feature','context-matrix',VERSION,
                             dict(columns=sorted(columns),groups=GROUPS,
                                  source_sha256=hashlib.sha256(source).hexdigest(),
                                  missing_policy='null values plus explicit numeric indicators'))

    def register_personnel_methods(self):
        from backend import profiles, ratings
        profile=self.register('profile','personnel-style',profiles.METHODOLOGY,
                             dict(attributes=profiles.ATTRIBUTES,positions=profiles.POSITION_WEIGHTS,
                                  style_metrics=profiles.STYLE_METRICS,
                                  source_sha256=hashlib.sha256(Path(profiles.__file__).read_bytes()).hexdigest()))
        rating=self.register('rating','sporting-ratings',ratings.METHODOLOGY,
                            dict(min_minutes=ratings.MIN_MINUTES,min_samples=ratings.MIN_SAMPLES,
                                 fallback='prior-180d-confidence-decay-v1',team_mean='unweighted arithmetic mean',
                                 source_sha256=hashlib.sha256(Path(ratings.__file__).read_bytes()).hexdigest()))
        return dict(profile=profile,rating=rating)

    def register_dataset(self,name,data,split):
        rows=data['rows']
        expected=stable_id('evaluation',rows)
        if data['dataset_id']!=expected:
            raise DataError('Evaluation dataset content hash mismatch')
        return self.register('dataset',name,data['version'],
            dict(dataset_id=expected,split=split,knowledge_mode=data['knowledge_mode'],
                 recorded_at=data['recorded_at'],history_start=data['history_start'],end_exclusive=data['end_exclusive'],
                 row_count=len(rows),flags=data['flags']),canonical_json(data).encode('utf-8'))
