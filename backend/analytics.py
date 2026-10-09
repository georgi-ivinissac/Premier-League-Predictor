"""Coverage-aware model performance and historical analytics."""
from collections import defaultdict
from backend.metrics import evaluate, calibration
from backend.temporal import DataError
import math

DIMENSIONS=('league','season','division_transition','competition_type','manager_change','confidence','coverage')


def grouped_performance(forecasts):
    reports={}
    for dimension in DIMENSIONS:
        groups=defaultdict(list)
        for f in forecasts:
            if dimension=='confidence':
                confidence=max(f['prediction']['probabilities'].values())
                value='high' if confidence >= .7 else 'medium' if confidence >= .5 else 'low'
            else:
                value=f.get('metadata',{}).get(dimension,'unknown')
            groups[value].append(f)
        reports[dimension]={key:dict(evaluate(rows),flags=['sparse_segment'] if len(rows)<30 else [])
                            for key,rows in sorted(groups.items())}
    return reports


def rolling_performance(forecasts,window=100):
    if type(window) is not int or window<1:
        raise DataError('Rolling window must be a positive integer')
    ordered=sorted(forecasts,key=lambda f:(f['date'],f['fixture_id']))
    # A report point includes whole dates, never an arbitrary ordering within a day.
    points=[]
    for day in sorted({f['date'] for f in ordered}):
        available=[f for f in ordered if f['date']<=day]
        nominal=available[-window:]
        start=nominal[0]['date']
        selected=[f for f in available if f['date']>=start]
        points.append(dict(through=day,from_date=start,requested_window=window,metrics=evaluate(selected)))
    return dict(window=window,policy='most recent fixtures expanded to whole dates',points=points)


def drift_report(reference,recent):
    keys=sorted({k for f in reference+recent for k in f.get('features',{}) if not k.endswith('.missing')})
    features={}
    for key in keys:
        old=[r['features'].get(key) for r in reference if r['features'].get(key) is not None]
        new=[r['features'].get(key) for r in recent if r['features'].get(key) is not None]
        shift=None
        if old and new:
            mean=sum(old)/len(old)
            scale=math.sqrt(sum((v-mean)**2 for v in old)/len(old))
            shift=(sum(new)/len(new)-mean)/scale if scale else (0 if all(v==mean for v in new) else None)
        features[key]=dict(reference_count=len(old),recent_count=len(new),standardized_mean_shift=shift,
                           reference_missing_rate=1-len(old)/len(reference) if reference else None,
                           recent_missing_rate=1-len(new)/len(recent) if recent else None,
                           flags=['insufficient_or_constant_reference'] if shift is None else [])
    labeled=bool(reference and recent and all('prediction' in r and 'actual' in r for r in reference+recent))
    performance_delta=(evaluate(recent)['log_loss']-evaluate(reference)['log_loss']) if labeled else None
    return dict(reference_sample_size=len(reference),recent_sample_size=len(recent),features=features,
                log_loss_delta=performance_delta,
                interpretation='descriptive covariate coverage and loss changes; no causal or significance claim')


def calibration_report(forecasts,bins=10):
    return dict(calibration(forecasts,bins),
                by_league={league:calibration([f for f in forecasts if f.get('metadata',{}).get('league','unknown')==league],bins)
                           for league in sorted({f.get('metadata',{}).get('league','unknown') for f in forecasts})},
                interpretation='one-vs-rest reliability with bin counts; sparse bins do not establish calibration')


def historical_standings_report(store,competition_id,start_year,as_of,*,known_at=None,recorded_at=None):
    from backend.standings import calculate_standings
    return calculate_standings(store,competition_id,start_year,as_of,known_at=known_at,recorded_at=recorded_at)


def rating_changes(store,as_of,*,known_at=None,recorded_at=None):
    from backend.historical import snapshots
    from backend.temporal import iso_date
    day=iso_date(as_of)
    groups=defaultdict(list)
    for row in snapshots(store,'rating',known_at,recorded_at):
        r=row['data']
        if r['effective_date']<=day:
            groups[(r['subject_kind'],r['subject_id'],r['methodology_version'])].append(row)
    histories=[]
    for (kind,subject,method),rows in sorted(groups.items()):
        previous=None
        changes=[]
        for row in sorted(rows,key=lambda r:(r['data']['effective_date'],r['entity_id'])):
            value=row['data']['value']
            changes.append(dict(effective_date=row['data']['effective_date'],value=value,
                                change=value-previous if value is not None and previous is not None else None,
                                confidence=row['data']['confidence'],rating_id=row['entity_id'],revision=row['version']))
            previous=value
        histories.append(dict(subject_kind=kind,subject_id=subject,methodology_version=method,history=changes))
    return dict(as_of=day,known_at=known_at,recorded_at=recorded_at,histories=histories,
                flags=[] if histories else ['rating_history_unavailable'],
                policy='same-methodology changes; unavailable dates break the change chain')


def historical_conditions_report(data,through,*,club_id=None,manager_id=None,tenure_id=None,conditions=None):
    from backend.conditions import condition_statistics,manager_statistics,pooled_statistics
    from backend.temporal import iso_date
    day=iso_date(through)
    if (club_id is None)==(manager_id is None):
        raise DataError('Select exactly one club or manager')
    rows=[r for r in data['rows'] if r['date']<=day]
    if club_id is not None:
        group=condition_statistics(rows,club_id=club_id,conditions=conditions)
        pool=condition_statistics(rows,club_id=club_id)
    else:
        group=manager_statistics(rows,manager_id=manager_id,tenure_id=tenure_id,conditions=conditions)
        pool=manager_statistics(rows,manager_id=manager_id,tenure_id=tenure_id)
    return dict(through=day,knowledge_mode=data['knowledge_mode'],dataset_id=data['dataset_id'],
                estimate=pooled_statistics(group,pool),
                flags=data.get('flags',[]),supported_conditions=sorted({k for r in rows for k,v in r.get('conditions',{}).items() if v is not None}))
