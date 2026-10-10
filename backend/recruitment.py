"""Dated, explainable manager fit and recruitment heuristics (not transfer news)."""

from backend.canonical import canonical_json, stable_id
from backend.historical import relations_as_of
from backend.profiles import ATTRIBUTES, ROLES, POSITION_WEIGHTS, player_profile, manager_profile
from backend.ratings import active_squad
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
