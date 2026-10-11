"""Chronological acceptance measurements over retained recruitment snapshots."""

import math
from datetime import date, timedelta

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


def ranking_metrics(order, actual, k):
    top = order[:k]
    first = next((n for n, player in enumerate(order, 1) if player in actual), None)
    return dict(precision_at_k=sum(player in actual for player in top) / len(top) if top else None,
                recall_at_k=sum(player in actual for player in top) / len(actual) if actual else None,
                reciprocal_rank=1 / first if first else 0)


def evaluate_transfers(store, evaluated_at, recorded_at=None, horizon_days=180, k=5):
    cutoff = utc_timestamp(evaluated_at)
    if type(horizon_days) is not int or horizon_days <= 0 or type(k) is not int or k <= 0:
        raise DataError('Horizon and ranking k must be positive integers')
    moves = list(snapshots(store, 'transfer', cutoff, recorded_at, status='completed'))
    coverage = list(snapshots(store, 'personnel_coverage', cutoff, recorded_at, data_type='transfers'))
    rows, excluded = [], []
    for saved in snapshots(store, 'event', cutoff, recorded_at, event_type='recruitment_recommendation'):
        result = saved['data']['details_json']
        day = result['effective_date']
        end = (date.fromisoformat(day) + timedelta(days=horizon_days)).isoformat()
        covered = [row for row in coverage if row['data']['club_id'] == result['club_id']
                   and row['data']['complete'] == 1 and row['data']['effective_from'] <= day
                   and row['data']['effective_to'] > end]
        if end > cutoff[:10] or not covered or not result['candidates']:
            excluded.append(dict(id=saved['entity_id'], reason='immature_horizon_or_incomplete_transfer_coverage'))
            continue
        candidates = result['candidates']
        pool = {row['player_id'] for row in candidates}
        observed = [row for row in moves if row['data']['to_club_id'] == result['club_id']
                    and row['data']['move_type'] in ('permanent', 'loan')
                    and day < row['data']['effective_date'] <= end]
        actual = {row['data']['player_id'] for row in observed} & pool
        rating_order = sorted(candidates, key=lambda row: (row['contribution']['value'] is None,
                              -(row['contribution']['value'] or 0), row['player_id']))
        fee_order = sorted(candidates, key=lambda row: (not row['expected_fee'],
                           row['expected_fee']['high_amount'] if row['expected_fee'] else 0, row['player_id']))
        currencies = {row['expected_fee']['currency'] for row in candidates if row['expected_fee']}
        orders = dict(model=[row['player_id'] for row in candidates],
                      rating_only=[row['player_id'] for row in rating_order],
                      canonical_id=sorted(pool))
        if len(currencies) <= 1:
            orders['lowest_fee'] = [row['player_id'] for row in fee_order]
        rows.append(dict(prediction=evidence(saved), completed_moves=[evidence(row) for row in observed],
                         coverage=[evidence(row) for row in covered], club_id=result['club_id'],
                         candidate_count=len(pool), observed_in_pool=sorted(actual),
                         observed_outside_pool=sorted({row['data']['player_id'] for row in observed} - pool),
                         metrics={name: ranking_metrics(order, actual, k) for name, order in orders.items()},
                         retrospective=saved['data']['occurred_date'] > day))
    return dict(evaluated_at=cutoff, horizon_days=horizon_days, k=k, sample_size=len(rows), rows=rows,
                exclusions=excluded, flags=[] if rows else ['ranking_evaluation_unavailable'],
                target='later completed moves within supplied pool; not transfer success',
                limitations=['club choices reflect budgets, scouting and private information',
                             'coverage declarations are required to label non-moves',
                             'candidate pool selection affects measured ranking'])


def evaluate_valuations(store, evaluated_at, recorded_at=None, horizon_days=180):
    cutoff = utc_timestamp(evaluated_at)
    if type(horizon_days) is not int or horizon_days <= 0:
        raise DataError('Valuation evaluation horizon must be positive')
    moves = list(snapshots(store, 'transfer', cutoff, recorded_at, status='completed', move_type='permanent'))
    paired, excluded = {}, []
    for value in snapshots(store, 'valuation', cutoff, recorded_at):
        data = value['data']
        if data['effective_date'] > cutoff[:10]:
            continue
        if data['status'] != 'available':
            excluded.append(dict(id=value['entity_id'], reason='valuation_unavailable'))
            continue
        driver_cutoff = data['drivers_json'].get('data_cutoff')
        if driver_cutoff and utc_timestamp(driver_cutoff)[:10] > data['effective_date']:
            raise DataError('Valuation input cutoff follows its effective date')
        later = [move for move in moves if move['data']['player_id'] == data['player_id']
                 and 0 < (date.fromisoformat(move['data']['effective_date'])
                          - date.fromisoformat(data['effective_date'])).days <= horizon_days
                 and move['data']['effective_date'] <= cutoff[:10]]
        later.sort(key=lambda move: (move['data']['effective_date'], move['entity_id']))
        if not later:
            excluded.append(dict(id=value['entity_id'], reason='later_completed_fee_unavailable'))
            continue
        move = later[0]
        key = (move['entity_id'], data['kind'], data['currency'])
        # One most recent estimate per observed move/kind/currency, not repeated snapshots.
        previous = paired.get(key)
        if previous is None or (data['effective_date'], value['entity_id']) > (
                previous[0]['data']['effective_date'], previous[0]['entity_id']):
            paired[key] = (value, move)
    rows = []
    for value, move in paired.values():
        data, transfer = value['data'], move['data']
        if transfer['fee_amount'] is None:
            excluded.append(dict(id=value['entity_id'], transfer=evidence(move), reason='undisclosed_fee'))
            continue
        if transfer['currency'] != data['currency']:
            excluded.append(dict(id=value['entity_id'], transfer=evidence(move), reason='currency_mismatch'))
            continue
        low, high = data['low_amount'], data['high_amount']
        center = data['drivers_json'].get('central_estimate')
        center = (low + high) / 2 if center is None else center
        if type(center) not in (int, float) or not math.isfinite(center) or center < 0:
            raise DataError('Valuation central estimate must be finite and nonnegative')
        observed = transfer['fee_amount']
        rows.append(dict(valuation=evidence(value), transfer=evidence(move), player_id=data['player_id'],
                         kind=data['kind'], currency=data['currency'], observed_fee=observed,
                         low_amount=low, high_amount=high, estimate=center, absolute_error=abs(center - observed),
                         signed_error=center - observed, within_range=int(low <= observed <= high),
                         retrospective=(value['first_known_at'] or value['observed_at'])[:10] > data['effective_date']))
    groups = {}
    for kind, currency in sorted({(row['kind'], row['currency']) for row in rows}):
        group = [row for row in rows if (row['kind'], row['currency']) == (kind, currency)]
        groups[kind + ':' + currency] = dict(sample_size=len(group),
            mean_absolute_error=sum(row['absolute_error'] for row in group) / len(group),
            mean_signed_error=sum(row['signed_error'] for row in group) / len(group),
            range_coverage=sum(row['within_range'] for row in group) / len(group))
    exclusion_counts = {}
    for row in excluded:
        exclusion_counts[row['reason']] = exclusion_counts.get(row['reason'], 0) + 1
    return dict(evaluated_at=cutoff, horizon_days=horizon_days, sample_size=len(rows), rows=rows,
                metrics=groups, exclusions=excluded, flags=[] if rows else ['valuation_evaluation_unavailable'],
                selection_audit=dict(paired_moves=len(paired), scored_moves=len(rows),
                                     exclusion_counts=exclusion_counts,
                                     fee_disclosure_rate=sum(move['data']['fee_amount'] is not None for _, move in paired.values()) / len(paired) if paired else None),
                limitations=['observed fees are conditional on completed and disclosed moves',
                             'market values and negotiated fees measure different concepts',
                             'undisclosed fees are missing, never zero or inferred observations',
                             'non-transferred players and private negotiations are absent',
                             'published estimates may be influenced by transfer reporting',
                             'add-ons, loan obligations, taxes and wage costs may differ by source'])


def main():
    import argparse
    import json
    from backend.canonical import CanonicalStore
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--evaluated-at', required=True)
    parser.add_argument('--recorded-at')
    args = parser.parse_args()
    with CanonicalStore(args.database) as store:
        result = dict(fit=evaluate_fit(store, args.evaluated_at, args.recorded_at),
                      transfers=evaluate_transfers(store, args.evaluated_at, args.recorded_at),
                      valuations=evaluate_valuations(store, args.evaluated_at, args.recorded_at))
        print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
