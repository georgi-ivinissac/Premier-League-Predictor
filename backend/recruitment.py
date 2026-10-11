"""Dated, explainable manager fit and recruitment heuristics (not transfer news)."""

from backend.canonical import canonical_json, stable_id, currency_code
from backend.historical import relations_as_of, snapshots
from backend.profiles import ATTRIBUTES, ROLES, POSITION_WEIGHTS, player_profile, manager_profile
from backend.ratings import active_squad, resolve_rating
from datetime import date
import math
from backend.temporal import DataError, iso_date, utc_timestamp

METHODOLOGY = 'manager-fit-v1'


def bounds(day, known_at):
    day, cutoff = iso_date(day), utc_timestamp(known_at)
    if cutoff[:10] > day:
        raise DataError('Knowledge cutoff cannot follow analysis date')
    return day, cutoff


def validate_input(store, data):
    details = data.get('details_json')
    canonical_json(details)
    if not isinstance(details, dict) or details.get('reviewed') is not True:
        raise DataError('Recruitment inputs require reviewed evidence')
    kind = data.get('kind')
    subject_kind = {'manager_requirements': 'manager', 'candidate': 'player',
                    'club_constraints': 'club'}.get(kind)
    if subject_kind is None or store.current(subject_kind, data.get('subject_id')) is None:
        raise DataError('Recruitment input requires a canonical subject')
    for key in ('budget', 'annual_wage_budget', 'annual_wage'):
        if key in details and (type(details[key]) not in (int, float)
                               or not math.isfinite(details[key]) or details[key] < 0):
            raise DataError('Money inputs must be finite and nonnegative')
    if 'currency' in details or any(key in details for key in ('budget', 'annual_wage_budget', 'annual_wage')):
        currency_code(details.get('currency'))
    for key in ('available', 'loan_release_allowed'):
        if key in details and type(details[key]) is not bool:
            raise DataError('Availability and loan permission must be explicit booleans')
    if 'eligibility' in details and (not isinstance(details['eligibility'], dict)
            or any(type(value) is not bool for value in details['eligibility'].values())):
        raise DataError('Eligibility must be reviewed per destination club')
    if 'age_range' in details and (not isinstance(details['age_range'], list)
            or len(details['age_range']) != 2
            or any(type(value) is not int or value < 0 for value in details['age_range'])
            or details['age_range'][0] > details['age_range'][1]):
        raise DataError('Age range must have ordered nonnegative integer bounds')
    if kind == 'manager_requirements':
        roles = details.get('roles')
        if not isinstance(roles, dict) or not roles:
            raise DataError('Manager requirements need named roles')
        for role, spec in roles.items():
            if role not in ROLES or not isinstance(spec, dict):
                raise DataError('Unsupported tactical role')
            positions, targets = spec.get('positions'), spec.get('targets')
            if (not isinstance(positions, list) or not positions
                    or any(position not in POSITION_WEIGHTS for position in positions)
                    or not isinstance(targets, dict) or not targets
                    or any(key not in ATTRIBUTES or type(value) not in (int, float)
                           or not 0 <= value <= 100 for key, value in targets.items())):
                raise DataError('Role requires supported positions and 0-100 attribute targets')
            if any(not set(targets) <= set(POSITION_WEIGHTS[position]) for position in positions):
                raise DataError('Role targets must be supported for every allowed position')
            if type(spec.get('depth')) is not int or spec['depth'] <= 0:
                raise DataError('Role depth must be a positive integer')
        if not isinstance(details.get('system'), str) or not details['system'].strip():
            raise DataError('Manager requirements need an explicit system')


def input_as_of(store, kind, subject, day, cutoff, recorded_at=None):
    rows = [row for row in relations_as_of(store, 'recruitment_input', day, cutoff, recorded_at,
                                           subject_id=subject) if row['data']['kind'] == kind]
    if len(rows) != 1:
        return None
    validate_input(store, rows[0]['data'])
    return rows[0]


def evidence(row):
    return dict(id=row['entity_id'], revision=row['version'], hash=row['content_hash'],
                source=row['provenance']['source'],
                known_at=row['first_known_at'] or row['observed_at'])


def player_fit(store, manager_id, player_id, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    requirements = input_as_of(store, 'manager_requirements', manager_id, day, cutoff, recorded_at)
    profile = player_profile(store, player_id, day, cutoff, recorded_at)
    manager = manager_profile(store, manager_id, day, cutoff, recorded_at)
    roles = {}
    if requirements:
        for role, spec in requirements['data']['details_json']['roles'].items():
            compatible = profile['position'] in spec['positions']
            missing = sorted(set(spec['targets']) - set(profile['attributes']))
            supported = compatible and not missing
            deltas = {key: profile['attributes'][key] - target for key, target in spec['targets'].items()
                      if key in profile['attributes']}
            # Mean target attainment caps surplus; high unrelated attributes cannot mask a gap.
            score = sum(100 - max(0, -delta) for delta in deltas.values()) / len(deltas) if supported else None
            roles[role] = dict(score=score, compatible_position=compatible, missing_attributes=missing,
                               strengths={key: value for key, value in deltas.items() if value >= 0},
                               gaps={key: -value for key, value in deltas.items() if value < 0},
                               confidence=min((profile['attribute_evidence'][key]['confidence']
                                               for key in spec['targets']), default=0) if supported else 0)
    return dict(player_id=player_id, manager_id=manager_id, effective_date=day, data_cutoff=cutoff,
                recorded_at=recorded_at, methodology_version=METHODOLOGY, roles=roles,
                system=requirements['data']['details_json']['system'] if requirements else None,
                requirements_evidence=evidence(requirements) if requirements else None,
                player_profile=profile, manager_profile=manager,
                flags=[] if requirements else ['manager_requirements_unavailable_or_ambiguous'],
                confidence_semantics='evidence heuristic; not probability of success')


def squad_fit(store, club_id, manager_id, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    squad = active_squad(store, club_id, day, cutoff, recorded_at)
    return dict(club_id=club_id, squad=squad,
                players=[player_fit(store, manager_id, player, day, cutoff, recorded_at)
                         for player in squad['player_ids']])


def external_fit(store, club_id, manager_id, player_ids, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    squad = active_squad(store, club_id, day, cutoff, recorded_at)
    players = sorted(set(player_ids) - set(squad['player_ids']))
    return dict(club_id=club_id, squad=squad,
                players=[player_fit(store, manager_id, player, day, cutoff, recorded_at) for player in players],
                flags=['candidate_pool_is_supplied_not_exhaustive'])


def rank_roles(store, club_id, manager_id, player_ids, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    squad = squad_fit(store, club_id, manager_id, day, cutoff, recorded_at)
    external = external_fit(store, club_id, manager_id, player_ids, day, cutoff, recorded_at)
    requirements = input_as_of(store, 'manager_requirements', manager_id, day, cutoff, recorded_at)
    roles = {}
    if requirements:
        for role, spec in requirements['data']['details_json']['roles'].items():
            current = [row for row in squad['players'] if row['roles'][role]['score'] is not None]
            suitable = sum(not row['roles'][role]['gaps'] for row in current)
            entries = [dict(player_id=row['player_id'], current_squad=is_current, **row['roles'][role])
                       for is_current, rows in [(True, squad['players']), (False, external['players'])]
                       for row in rows]
            entries.sort(key=lambda row: (row['score'] is None, -(row['score'] or 0), row['player_id']))
            roles[role] = dict(required_depth=spec['depth'], observed_suitable_depth=suitable,
                               depth_gap=max(0, spec['depth'] - suitable) if squad['squad']['complete'] else None,
                               balance_basis='independent role counts; players may cover multiple roles',
                               squad_coverage_complete=squad['squad']['complete'], players=entries)
    return dict(club_id=club_id, manager_id=manager_id, effective_date=day, data_cutoff=cutoff,
                roles=roles, squad=squad['squad'], methodology_version=METHODOLOGY)


def dated_value(store, player_id, kind, day, cutoff, recorded_at=None, currency=None):
    rows = [row for row in snapshots(store, 'valuation', cutoff, recorded_at, player_id=player_id)
            if row['data']['kind'] == kind and row['data']['effective_date'] <= day
            and utc_timestamp(row['data']['drivers_json'].get('data_cutoff', cutoff)) <= cutoff
            and (currency is None or row['data']['currency'] == currency)]
    if not rows:
        return None
    latest = max(row['data']['effective_date'] for row in rows)
    rows = [row for row in rows if row['data']['effective_date'] == latest]
    return rows[0] if len(rows) == 1 else None


def rank_transfers(store, club_id, manager_id, player_ids, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    role_view = rank_roles(store, club_id, manager_id, player_ids, day, cutoff, recorded_at)
    constraint = input_as_of(store, 'club_constraints', club_id, day, cutoff, recorded_at)
    policy = constraint['data']['details_json'] if constraint else {}
    pool = external_fit(store, club_id, manager_id, player_ids, day, cutoff, recorded_at)
    candidates = []
    for fit in pool['players']:
        player_id = fit['player_id']
        facts_row = input_as_of(store, 'candidate', player_id, day, cutoff, recorded_at)
        facts = facts_row['data']['details_json'] if facts_row else {}
        player = store.get('player', player_id, known_at=cutoff, recorded_at=recorded_at)
        birth = player['data']['birth_date'] if player else None
        age = ((date.fromisoformat(day) - date.fromisoformat(birth)).days / 365.2425) if birth and birth <= day else None
        contracts = relations_as_of(store, 'contract', day, cutoff, recorded_at, player_id=player_id)
        registrations = relations_as_of(store, 'squad_membership', day, cutoff, recorded_at, player_id=player_id)
        loans = [row for row in registrations if row['data']['kind'] in ('loan_in', 'loan_out')]
        availability = relations_as_of(store, 'availability', day, cutoff, recorded_at, player_id=player_id)
        fee = dated_value(store, player_id, 'expected_fee', day, cutoff, recorded_at, policy.get('currency'))
        rating = resolve_rating(store, player_id, day, cutoff, recorded_at)
        supported = [(role, item) for role, item in fit['roles'].items() if item['score'] is not None]
        best = max(supported, key=lambda item: (item[1]['score'], item[0])) if supported else None
        unknown, blocked = [], []
        if not best:
            unknown.append('fit_unavailable')
        if rating['value'] is None:
            unknown.append('contribution_unavailable')
        if age is None or 'age_range' not in policy:
            unknown.append('age_or_development_policy_unavailable')
        elif not policy['age_range'][0] <= age <= policy['age_range'][1]:
            blocked.append('outside_age_policy')
        for key, label in [('available', 'transfer_availability'), ('eligibility', 'eligibility')]:
            value = facts.get(key) if key == 'available' else facts.get(key, {}).get(club_id)
            if value is None:
                unknown.append(label + '_unknown')
            elif not value:
                blocked.append(label + '_blocked')
        if not availability:
            unknown.append('physical_availability_unknown')
        elif any(row['data']['reason'] != 'available' for row in availability):
            blocked.append('injury_or_suspension')
        if len(contracts) != 1:
            unknown.append('contract_unavailable_or_ambiguous')
        if loans and facts.get('loan_release_allowed') is not True:
            (blocked if facts.get('loan_release_allowed') is False else unknown).append('loan_release_unconfirmed')
        fee_data = fee['data'] if fee and fee['data']['status'] == 'available' else {}
        if not fee_data or 'budget' not in policy:
            unknown.append('fee_or_budget_unavailable')
        elif fee_data['currency'] != policy.get('currency'):
            unknown.append('fee_currency_mismatch')
        elif fee_data['high_amount'] > policy['budget']:
            blocked.append('fee_above_budget')
        wage = facts.get('annual_wage')
        wage_currency = facts.get('currency')
        if wage is None and len(contracts) == 1 and contracts[0]['data']['wage_period'] == 'year':
            wage = contracts[0]['data']['wage_amount']
            wage_currency = contracts[0]['data']['currency']
        if wage is None or 'annual_wage_budget' not in policy:
            unknown.append('wage_or_wage_budget_unavailable')
        elif wage_currency != policy.get('currency'):
            unknown.append('wage_currency_mismatch')
        elif wage > policy['annual_wage_budget']:
            blocked.append('wage_above_budget')
        depth = role_view['roles'][best[0]]['depth_gap'] if best else None
        if depth is None:
            unknown.append('squad_need_unknown')
        # Contribution is sporting quality, not predicted causal improvement.
        score = 0.7 * best[1]['score'] + 0.3 * rating['value'] if best and rating['value'] is not None else None
        status = 'infeasible' if blocked else 'unknown' if unknown else 'feasible'
        candidates.append(dict(player_id=player_id, role=best[0] if best else None, score=score,
                               feasibility=status, unknown=unknown, blockers=blocked,
                               age=age, depth_gap=depth, fit=fit, contribution=rating,
                               expected_fee=fee_data or None, annual_wage=wage, wage_currency=wage_currency,
                               evidence=[evidence(row) for row in [facts_row, constraint, fee, player, *contracts,
                                         *registrations, *availability] if row]))
    order = {'feasible': 0, 'unknown': 1, 'infeasible': 2}
    candidates.sort(key=lambda row: (order[row['feasibility']], row['score'] is None,
                                    -(row['depth_gap'] or 0), -(row['score'] or 0), row['player_id']))
    return dict(club_id=club_id, manager_id=manager_id, effective_date=day, data_cutoff=cutoff,
                recorded_at=recorded_at, methodology_version='transfer-ranking-v1', candidates=candidates,
                role_view=role_view, flags=pool['flags'],
                budget_semantics='individual candidate affordability; not an aggregate transfer portfolio')


def save_recommendation(store, result):
    identifier = stable_id('recruitment', result)
    if store.current('event', identifier):
        return identifier
    created_at = utc_timestamp(store.clock())
    store.put('event', dict(id=identifier, club_id=result['club_id'],
              event_type='recruitment_recommendation', occurred_at=created_at,
              occurred_date=created_at[:10], timestamp_precision='instant', details_json=result),
              dict(provider='derived', source='backend.recruitment:transfer-ranking-v1'),
              first_known_at=created_at)
    return identifier


def save_fit(store, result):
    identifier = stable_id('manager-fit', result)
    if store.current('event', identifier):
        return identifier
    created_at = utc_timestamp(store.clock())
    store.put('event', dict(id=identifier, player_id=result['player_id'],
              event_type='recruitment_fit', occurred_at=created_at, occurred_date=created_at[:10],
              timestamp_precision='instant', details_json=result),
              dict(provider='derived', source='backend.recruitment:' + METHODOLOGY), first_known_at=created_at)
    return identifier


def transfer_activity(store, club_id, day, known_at, recorded_at=None):
    day, cutoff = bounds(day, known_at)
    recommendations = [dict(label='recommendation', timestamp=row['data']['occurred_at'],
                            uncertainty='model suggestion; not confirmed interest', evidence=evidence(row),
                            data=row['data']['details_json'])
                       for row in snapshots(store, 'event', cutoff, recorded_at, club_id=club_id,
                                            event_type='recruitment_recommendation')
                       if row['data']['details_json']['effective_date'] <= day]
    transfers = []
    for row in snapshots(store, 'transfer', cutoff, recorded_at):
        data = row['data']
        if club_id not in (data['from_club_id'], data['to_club_id']):
            continue
        if data['status'] == 'completed' and data['effective_date'] > day:
            continue
        label = {'reported': 'sourced_report', 'completed': 'completed_transfer',
                 'cancelled': 'cancelled_report'}[data['status']]
        transfers.append(dict(label=label, timestamp=row['first_known_at'] or row['observed_at'],
                              uncertainty='source claim; not completion' if data['status'] != 'completed'
                              else 'completed per cited source; fee may be undisclosed',
                              evidence=evidence(row), data=data))
    return dict(recommendations=recommendations, transfers=transfers)


def main():
    import argparse
    import json
    from backend.canonical import CanonicalStore
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--club', required=True)
    parser.add_argument('--manager', required=True)
    parser.add_argument('--candidates', nargs='*', default=[])
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--known-at', required=True)
    parser.add_argument('--recorded-at')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    with CanonicalStore(args.database) as store:
        result = rank_transfers(store, args.club, args.manager, args.candidates,
                                args.as_of, args.known_at, args.recorded_at)
        if args.save:
            result = dict(id=save_recommendation(store, result), recommendation=result)
        print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
