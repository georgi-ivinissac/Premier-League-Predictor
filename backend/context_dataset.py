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
            result=results.get(f['id'])
            played_day=f['scheduled_date'] if result and result['data']['result_status']=='awarded' else f['actual_date']
            if f['status'] == 'completed' and played_day:
                match=dict(fixture=fixture,result=results.get(f['id']))
                self.history[None].append(match)
                self.history.setdefault(f['competition_id'],[]).append(match)
        for matches in self.history.values():
            matches.sort(key=lambda m:(self.match_day(m),m['fixture']['entity_id']))
        self.history_days={key:[self.match_day(m) for m in matches] for key,matches in self.history.items()}
        self.competitions={r['entity_id']:r for r in snapshots(store,'competition',recorded_at=recorded_at)}
        self.club_history={}
        for match in self.history[None]:
            f=match['fixture']['data']
            comp=self.competitions.get(f['competition_id'])
            if comp and comp['data']['competition_type']=='league' and match['result'] and match['result']['data']['result_status']=='played':
                for club in (f['home_club_id'],f['away_club_id']):
                    self.club_history.setdefault(club,[]).append((f['actual_date'],f['season_id'],comp['data']['division']))

    @staticmethod
    def match_day(match):
        awarded=match['result'] and match['result']['data']['result_status']=='awarded'
        return match['fixture']['data']['scheduled_date' if awarded else 'actual_date']

    def transition(self,row):
        transitions=[]
        division=self.competitions[row['competition_id']]['data']['division']
        for side in ('home','away'):
            previous=[r for r in self.club_history.get(row[side],[]) if r[0]<row['date'] and r[1]!=row['season_id']]
            if previous:
                transitions.append(previous[-1][2]!=division)
        return ('changed' if any(transitions) else 'stable') if len(transitions)==2 else 'unknown'

    def match_history(self,day,competition_id=None,season_id=None):
        matches=self.history.get(competition_id,[])
        selected=matches[:bisect_right(self.history_days.get(competition_id,[]),day)]
        if season_id is not None:
            selected=[m for m in selected if m['fixture']['data']['season_id'] == season_id]
        missing=[m['fixture']['entity_id'] for m in selected if not m['result']]
        return dict(effective_date=day,known_at=None,recorded_at=self.recorded_at,knowledge_mode='retrospective',
                    matches=selected,missing_results=missing,
                    flags=['results_unavailable'] if missing else [] if selected else ['matches_unavailable_at_cutoff'])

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
        if isinstance(store,RetrospectiveView):
            metadata['division_transition']=store.transition(row)
        rows.append(dict(row,features=numeric_features(context),forecast_at=at,
                         context_snapshot_id=stable_id('context',context),metadata=metadata,managers=managers,
                         conditions={'neutral':context['venue']['neutral'],
                                     'competition_type':context['competition_context']['type']},
                         feature_evidence=context['results']['clubs']))
    return dict(version='context-dataset-v1',rows=rows,skipped=skipped,
                dataset_id=stable_id('evaluation',rows),recorded_at=recorded_at,history_start=start,end_exclusive=end,
                knowledge_mode='retrospective' if retrospective else 'contemporary',
                flags=['retrospective_sources_not_contemporary_evidence'] if retrospective else [])
