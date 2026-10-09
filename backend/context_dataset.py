"""Build reproducible context datasets from revision-aware canonical history."""
from datetime import date, timedelta
from bisect import bisect_right
from backend.baselines import result_rows
from backend.canonical import stable_id
from backend.contextual import build_context_features
from backend.feature_matrix import numeric_features
from backend.historical import snapshots, relations_as_of
from backend.temporal import DataError, iso_date


class RetrospectiveView:
    """Cache current historical result revisions; personnel still uses real cutoffs."""
    def __init__(self, store, history_start, end, recorded_at=None):
        self.store=store
        self.recorded_at=recorded_at
        self.connection=store.connection
        self._table=store._table
        fixtures=[r for r in snapshots(store,'fixture',recorded_at=recorded_at)
                  if history_start <= (r['data']['actual_date'] or r['data']['scheduled_date'] or '') < end]
        ids={r['entity_id'] for r in fixtures}
        self.cache={'fixture':{r['entity_id']:r for r in fixtures},
                    'result':{r['entity_id']:r for r in snapshots(store,'result',recorded_at=recorded_at)
                              if r['data']['fixture_id'] in ids}}
        results={r['data']['fixture_id']:r for r in self.cache['result'].values()}
        self.history={None:[]}
        for fixture in fixtures:
            f=fixture['data']
            if f['status'] == 'completed' and f['actual_date']:
                match=dict(fixture=fixture,result=results.get(f['id']))
                self.history[None].append(match)
                self.history.setdefault(f['competition_id'],[]).append(match)
        for matches in self.history.values():
            matches.sort(key=lambda m:(m['fixture']['data']['actual_date'],m['fixture']['entity_id']))
        self.history_days={key:[m['fixture']['data']['actual_date'] for m in matches] for key,matches in self.history.items()}

    def match_history(self,day,competition_id=None,season_id=None):
        matches=self.history.get(competition_id,[])
        selected=matches[:bisect_right(self.history_days.get(competition_id,[]),day)]
        if season_id is not None:
            selected=[m for m in selected if m['fixture']['data']['season_id'] == season_id]
        return dict(effective_date=day,known_at=None,recorded_at=self.recorded_at,knowledge_mode='retrospective',
                    matches=selected,missing_results=[m['fixture']['entity_id'] for m in selected if not m['result']],
                    flags=[] if selected else ['matches_unavailable_at_cutoff'])

    def iter_snapshots(self,kind,known_at=None,recorded_at=None,**filters):
        if kind in self.cache and known_at is None and recorded_at == self.recorded_at:
            yield from (r for r in self.cache[kind].values() if all(r['data'].get(k)==v for k,v in filters.items()))
        else:
            yield from snapshots(self.store,kind,known_at,recorded_at,**filters)

    def get(self,kind,identifier,*,known_at=None,recorded_at=None,revision=None):
        if kind in self.cache and known_at is None and revision is None and recorded_at == self.recorded_at:
            return self.cache[kind].get(identifier)
        return self.store.get(kind,identifier,known_at=known_at,recorded_at=recorded_at,revision=revision)


def dataset(store,competition_id,history_start,end,*,retrospective=False,recorded_at=None):
    start,end=iso_date(history_start),iso_date(end)
    if start >= end:
        raise DataError('Dataset dates must increase')
    if retrospective and not isinstance(store,RetrospectiveView):
        store=RetrospectiveView(store,start,end,recorded_at)
    rows=[]
    skipped=[]
    for row in result_rows(store,competition_id,recorded_at=recorded_at,include_context=True):
        if not start <= row['date'] < end:
            continue
        at=row['date']+'T00:00:00Z'
        try:
            context=build_context_features(store,row['fixture_id'],at,retrospective=retrospective,recorded_at=recorded_at)
        except DataError as exc:
            skipped.append(dict(fixture_id=row['fixture_id'],reason=str(exc)))
            continue
        managers={}
        for side in ('home','away'):
            tenures=relations_as_of(store,'manager_tenure',row['date'],at,recorded_at,club_id=row[side],role='manager')
            if len(tenures)==1:
                t=tenures[0]
                managers[side]=dict(manager_id=t['data']['manager_id'],tenure_id=t['entity_id'],revision=t['version'])
        ratings=[context['clubs'][s]['ratings']['full_squad']['value'] for s in ('home','away')]
        metadata=dict(league=competition_id,season=row['season_id'],competition_type=context['competition_context']['type'],
                      division_transition='unknown',manager_change='unknown',
                      coverage='personnel_supported' if all(r is not None for r in ratings) else 'results_only_or_partial')
        changed=[]
        for side in ('home','away'):
            assignment=managers.get(side)
            if assignment:
                tenure=store.get('manager_tenure',assignment['tenure_id'],known_at=at,recorded_at=recorded_at)
                changed.append((date.fromisoformat(row['date'])-date.fromisoformat(tenure['data']['effective_from'])).days <= 30)
        if len(changed)==2:
            metadata['manager_change']='recent' if any(changed) else 'stable'
        transitions=[]
        if isinstance(store,RetrospectiveView):
            for side in ('home','away'):
                previous=[]
                for match in store.history[None]:
                    f=match['fixture']['data']
                    if f['actual_date']>=row['date'] or f['season_id']==row['season_id'] or row[side] not in (f['home_club_id'],f['away_club_id']):
                        continue
                    comp=store.get('competition',f['competition_id'],recorded_at=recorded_at)
                    if comp and comp['data']['competition_type']=='league':
                        previous.append((f['actual_date'],comp['data']['division']))
                if previous:
                    transitions.append(max(previous)[1] != context['competition_context']['division'])
        if len(transitions)==2:
            metadata['division_transition']='changed' if any(transitions) else 'stable'
        rows.append(dict(row,features=numeric_features(context),forecast_at=at,
                         context_snapshot_id=stable_id('context',context),metadata=metadata,managers=managers,
                         conditions={'neutral':context['venue']['neutral'],
                                     'competition_type':context['competition_context']['type']},
                         feature_evidence=context['results']['clubs']))
    return dict(version='context-dataset-v1',rows=rows,skipped=skipped,
                dataset_id=stable_id('evaluation',rows),recorded_at=recorded_at,history_start=start,end_exclusive=end,
                knowledge_mode='retrospective' if retrospective else 'contemporary',
                flags=['retrospective_sources_not_contemporary_evidence'] if retrospective else [])
