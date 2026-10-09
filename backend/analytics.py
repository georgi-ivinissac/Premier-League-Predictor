"""Coverage-aware model performance and historical analytics."""
from collections import defaultdict
from backend.metrics import evaluate
from backend.temporal import DataError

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
