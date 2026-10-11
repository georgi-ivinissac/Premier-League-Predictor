"""Chronological acceptance measurements over retained recruitment snapshots."""

import math
from datetime import date

from backend.historical import snapshots
from backend.recruitment import evidence
from backend.profiles import ROLES
from backend.temporal import DataError, iso_date, utc_timestamp


def validate_observation(data):
    details = data.get('details_json', {})
    if (data.get('event_type') != 'recruitment_fit_observation' or not data.get('player_id')
            or not data.get('occurred_date') or details.get('reviewed') is not True
            or not details.get('manager_id') or details.get('role') not in ROLES
            or not isinstance(details.get('definition_version'), str)
            or type(details.get('minutes')) not in (int, float) or details['minutes'] <= 0
            or not math.isfinite(details['minutes'])
            or type(details.get('performance_index')) not in (int, float)
            or not 0 <= details['performance_index'] <= 100):
        raise DataError('Fit observation requires reviewed role, minutes and defined 0-100 performance index')
    iso_date(data['occurred_date'])


def concordance(rows, predicted, observed):
    pairs, concordant = 0, 0.0
    for n, left in enumerate(rows):
        for right in rows[n + 1:]:
            delta = left[observed] - right[observed]
            if delta == 0:
                continue
            pairs += 1
            product = delta * (left[predicted] - right[predicted])
            concordant += 1 if product > 0 else 0.5 if product == 0 else 0
    return dict(comparable_pairs=pairs, concordance=concordant / pairs if pairs else None)


def evaluate_fit(store, evaluated_at, recorded_at=None, horizon_days=180):
    cutoff = utc_timestamp(evaluated_at)
    if type(horizon_days) is not int or horizon_days <= 0:
        raise DataError('Evaluation horizon must be positive')
    observations = list(snapshots(store, 'event', cutoff, recorded_at, event_type='recruitment_fit_observation'))
    rows, excluded = [], []
    for saved in snapshots(store, 'event', cutoff, recorded_at, event_type='recruitment_fit'):
        fit = saved['data']['details_json']
        roles = [(role, value) for role, value in fit['roles'].items() if value['score'] is not None]
        if not roles:
            excluded.append(dict(id=saved['entity_id'], reason='fit_unavailable'))
            continue
        role, best = max(roles, key=lambda item: (item[1]['score'], item[0]))
        eligible = []
        for observed in observations:
            data = observed['data']
            validate_observation(data)
            lag = (date.fromisoformat(data['occurred_date']) - date.fromisoformat(fit['effective_date'])).days
            if (data['player_id'] == fit['player_id'] and data['details_json']['manager_id'] == fit['manager_id']
                    and 0 < lag <= horizon_days and data['occurred_date'] <= cutoff[:10]):
                eligible.append(observed)
        eligible.sort(key=lambda row: (row['data']['occurred_date'], row['entity_id']))
        if not eligible:
            excluded.append(dict(id=saved['entity_id'], reason='later_observation_unavailable'))
            continue
        observed = eligible[0]
        detail = observed['data']['details_json']
        rows.append(dict(prediction=evidence(saved), observation=evidence(observed), player_id=fit['player_id'],
                         manager_id=fit['manager_id'], predicted_role=role, observed_role=detail['role'],
                         fit_score=best['score'], performance=detail['performance_index'],
                         performance_definition=detail['definition_version'], minutes=detail['minutes'],
                         role_adopted=int(role == detail['role']),
                         retrospective=saved['data']['occurred_date'] > fit['effective_date']))
    groups = {}
    for definition in sorted({row['performance_definition'] for row in rows}):
        group = [row for row in rows if row['performance_definition'] == definition]
        groups[definition] = dict(sample_size=len(group), **concordance(group, 'fit_score', 'performance'))
    return dict(evaluated_at=cutoff, horizon_days=horizon_days, sample_size=len(rows), rows=rows,
                exclusions=excluded, performance_groups=groups,
                role_adoption_rate=sum(row['role_adopted'] for row in rows) / len(rows) if rows else None,
                flags=['no_later_observations'] if not rows else [],
                limitations=['observational association, not causal fit benefit',
                             'retrospective reconstructions explicitly identified'])
