"""Coverage-aware model performance and historical analytics."""
from collections import defaultdict
from backend.metrics import evaluate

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
