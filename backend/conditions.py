"""Supported condition statistics, uncertainty, and explicit pooling."""
import math
from backend.temporal import DataError


def validate_context_weights(rows, forecast_at):
    if not rows or len({r['competition_id'] for r in rows}) != 1:
        raise DataError('Unvalidated cross-competition pooling is forbidden')
    for row in rows:
        if (row['date'] >= forecast_at[:10] or row.get('weight', 1) != 1
                or (row.get('actual_utc') and row['actual_utc'] >= forecast_at)):
            raise DataError('Require prior results and validated unit competition weights')
        strength = row.get('opposition_strength')
        if strength is not None and (not math.isfinite(strength) or not .5 <= strength <= 2
                or row.get('strength_cutoff', forecast_at) >= forecast_at):
            raise DataError('Opposition adjustment needs bounded strictly prior evidence')
    return {'competition_weight': 1, 'cross_competition_pooling': False,
            'opposition_method': 'prior within-competition form; no asserted absolute cross-league strength'}


def condition_statistics(rows, *, club_id, conditions=None):
    conditions = conditions or {}
    if any(value is None for value in conditions.values()):
        raise DataError('Unknown conditions cannot define an observed condition group')
    selected = [r for r in rows if club_id in (r['home'], r['away'])
                and all(r.get('conditions', {}).get(k) == v for k, v in conditions.items())]
    points, goals, wins = [], [], 0
    for row in selected:
        home = row['home'] == club_id
        gf, ga = (row['home_goals'], row['away_goals']) if home else (row['away_goals'], row['home_goals'])
        points.append(3 if gf > ga else 1 if gf == ga else 0)
        goals.append(gf)
        wins += gf > ga
    n = len(selected)
    rate = wins/n if n else None
    # Wilson interval for the observed binary win rate.
    if n:
        z = 1.96
        center = (rate + z*z/(2*n))/(1+z*z/n)
        radius = z*math.sqrt(rate*(1-rate)/n + z*z/(4*n*n))/(1+z*z/n)
        interval = [max(0, center-radius), min(1, center+radius)]
    else:
        interval = None
    return dict(sample_size=n, win_rate=rate, win_rate_interval_95=interval,
                points_per_game=sum(points)/n if n else None, goals_per_game=sum(goals)/n if n else None,
                conditions=conditions, evidence=[r['fixture_id'] for r in selected],
                flags=['sparse_condition_group'] if n < 20 else [])


def manager_statistics(rows, *, manager_id, tenure_id=None, conditions=None):
    attributed = []
    for row in rows:
        for side in ('home', 'away'):
            assignment = row.get('managers', {}).get(side)
            if (assignment and assignment['manager_id'] == manager_id
                    and (tenure_id is None or assignment['tenure_id'] == tenure_id)):
                attributed.append(dict(row, home='subject' if side == 'home' else 'opponent',
                                       away='subject' if side == 'away' else 'opponent'))
    return dict(condition_statistics(attributed, club_id='subject', conditions=conditions),
                manager_id=manager_id, tenure_id=tenure_id,
                attribution='unique dated pre-match manager tenure only')


def pooled_statistics(group, pool, prior_matches=20):
    if type(prior_matches) is not int or prior_matches < 1:
        raise DataError('Pooling prior must be a positive integer')
    n = group['sample_size']
    supported = pool['sample_size'] > 0
    values = {}
    for key in ('win_rate', 'points_per_game', 'goals_per_game'):
        values[key] = ((n * (group[key] or 0) + prior_matches * pool[key]) / (n + prior_matches)
                       if supported else group[key])
    return dict(**values, sample_size=n, pool_sample_size=pool['sample_size'],
                observed=group, pool=pool, prior_matches=prior_matches,
                method='fixed pseudo-match shrinkage; intervals refer to observed samples',
                flags=['pooled_sparse_group'] if n < prior_matches else [])
