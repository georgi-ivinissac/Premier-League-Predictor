"""Evidence-bearing, position-aware styles from dated canonical observations."""

from collections import defaultdict
from datetime import date, timedelta
import math

from backend.canonical import stable_id
from backend.historical import snapshots, relations_as_of
from backend.temporal import DataError, iso_date, utc_timestamp


METHODOLOGY = 'personnel-style-v1'
ATTRIBUTES = {
    'passing': 'passes_completed', 'creation': 'chances_created', 'finishing': 'goals',
    'progression': 'progressive_actions', 'pressing': 'pressures', 'defending': 'tackles',
    'aerial': 'aerial_wins', 'movement': 'box_entries', 'goalkeeping': 'saves',
}
POSITION_WEIGHTS = {
    'GK': {'goalkeeping': 0.7, 'passing': 0.3},
    'CB': {'defending': 0.45, 'aerial': 0.35, 'passing': 0.2},
    'FB': {'defending': 0.3, 'progression': 0.3, 'passing': 0.2, 'pressing': 0.2},
    'DM': {'defending': 0.3, 'passing': 0.3, 'pressing': 0.2, 'progression': 0.2},
    'CM': {'passing': 0.3, 'creation': 0.25, 'progression': 0.25, 'pressing': 0.2},
    'AM': {'creation': 0.4, 'progression': 0.3, 'movement': 0.15, 'finishing': 0.15},
    'W': {'progression': 0.3, 'creation': 0.3, 'movement': 0.2, 'finishing': 0.2},
    'ST': {'finishing': 0.45, 'movement': 0.3, 'aerial': 0.15, 'pressing': 0.1},
}


def position_attributes(position):
    if position not in POSITION_WEIGHTS:
        raise DataError('Unsupported position; map provider positions explicitly')
    return dict(POSITION_WEIGHTS[position])


ROLES = {
    'distributor': ('passing', 'progression'), 'creator': ('creation', 'passing'),
    'ball_winner': ('defending', 'pressing'), 'target_forward': ('aerial', 'finishing'),
    'runner': ('movement', 'progression'), 'shot_stopper': ('goalkeeping',),
}


def tactical_roles(attributes, position):
    supported = position_attributes(position)
    return {role: sum(attributes[key] for key in keys) / len(keys)
            for role, keys in ROLES.items() if all(key in attributes and key in supported for key in keys)}


def eligible_inputs(store, effective_date, known_at, recorded_at=None, window_days=365):
    day = iso_date(effective_date)
    cutoff = utc_timestamp(known_at)
    if cutoff[:10] > day:
        raise DataError('Knowledge cutoff cannot follow the effective date')
    if type(window_days) is not int or window_days <= 0:
        raise DataError('Profile window must be a positive number of days')
    start = (date.fromisoformat(day) - timedelta(days=window_days)).isoformat()
    return [row for row in snapshots(store, 'profile_input', cutoff, recorded_at)
            if start <= row['data']['effective_date'] < day]


def fit_normalizer(rows):
    """Fit per-position/competition/decade/definition peer rates using eligible rows only."""
    totals = defaultdict(lambda: [0.0, 0.0])
    for row in rows:
        data = row['data']
        group = (data['competition_id'], int(data['effective_date'][:4]) // 10,
                 data['position'], data['definition_version'], data['subject_kind'])
        strength = data.get('opposition_strength')
        if strength is not None and not 0.5 <= strength <= 2:
            raise DataError('Opposition strength must be a supported relative factor in [0.5,2]')
        for metric, count in data['metrics_json'].items():
            key = (group, data['subject_id'], metric)
            totals[key][0] += count * (strength if strength is not None else 1)
            totals[key][1] += data['minutes']
    rates = {key: count * 90 / minutes for key, (count, minutes) in totals.items()}
    peers = defaultdict(list)
    for (group, subject, metric), rate in rates.items():
        peers[(group, metric)].append(rate)
    evidence = [{'id': row['entity_id'], 'revision': row['version'], 'hash': row['content_hash']}
                for row in sorted(rows, key=lambda row: row['entity_id'])]
    return {'rates': rates, 'peers': dict(peers), 'evidence': evidence,
            'id': stable_id('normalizer', METHODOLOGY, evidence)}


def normalized_attributes(normalizer, subject_id, position):
    output = {}
    for attribute in position_attributes(position):
        metric = ATTRIBUTES[attribute]
        estimates = []
        for (group, subject, name), rate in normalizer['rates'].items():
            peers = normalizer['peers'][(group, name)]
            if subject == subject_id and name == metric and group[2] == position and len(peers) >= 3:
                percentile = 100 * (sum(peer < rate for peer in peers)
                                    + 0.5 * sum(peer == rate for peer in peers)) / len(peers)
                estimates.append(percentile)
        if estimates:
            output[attribute] = sum(estimates) / len(estimates)
    return output


def evidence_summary(rows, day):
    minutes = sum(row['data']['minutes'] for row in rows)
    latest = max((row['data']['effective_date'] for row in rows), default=None)
    age = (date.fromisoformat(day) - date.fromisoformat(latest)).days if latest else None
    confidence = min(1, minutes / 900) * min(1, len(rows) / 5) * (math.exp(-age / 180) if age else 0)
    return dict(sample_size=len(rows), minutes=minutes, latest_evidence_date=latest,
                recency_days=age, confidence=confidence,
                confidence_semantics='evidence-volume-and-recency heuristic; not a probability',
                evidence=[dict(id=row['entity_id'], revision=row['version'], hash=row['content_hash']) for row in rows])


def player_profile(store, player_id, effective_date, known_at, recorded_at=None):
    day = iso_date(effective_date)
    rows = eligible_inputs(store, day, known_at, recorded_at)
    own = [row for row in rows if row['data']['subject_kind'] == 'player' and row['data']['subject_id'] == player_id]
    player = store.get('player', player_id, known_at=known_at, recorded_at=recorded_at)
    position = player['data']['position'] if player else None
    normalizer = fit_normalizer([row for row in rows if row['data']['subject_kind'] == 'player'])
    attributes = normalized_attributes(normalizer, player_id, position) if position in POSITION_WEIGHTS else {}
    flags = []
    if position not in POSITION_WEIGHTS:
        flags.append('position_unavailable')
    if not attributes:
        flags.append('supported_peer_statistics_unavailable')
    if any(row['data']['opposition_strength'] is None for row in own):
        flags.append('opposition_unadjusted')
    summary = evidence_summary(own, day)
    attribute_evidence = {}
    if position in POSITION_WEIGHTS:
        for attribute in POSITION_WEIGHTS[position]:
            supported = [row for row in own if row['data']['position'] == position
                         and ATTRIBUTES[attribute] in row['data']['metrics_json']]
            attribute_evidence[attribute] = evidence_summary(supported, day)
    summary['confidence'] *= len(attributes) / len(POSITION_WEIGHTS[position]) if position in POSITION_WEIGHTS else 0
    return dict(subject_kind='player', subject_id=player_id, effective_date=day,
                data_cutoff=utc_timestamp(known_at), recorded_at=recorded_at, methodology_version=METHODOLOGY,
                position=position, attributes=attributes, attribute_evidence=attribute_evidence,
                roles=tactical_roles(attributes, position) if attributes else {},
                attribute_basis='inferred peer percentiles from observed counts',
                normalization=normalizer['id'], normalization_evidence=normalizer['evidence'], flags=flags, **summary)


def save_profile(store, profile):
    identifier = stable_id('profile', profile)
    store.put('style_profile', dict(id=identifier, subject_kind=profile['subject_kind'],
              subject_id=profile['subject_id'], effective_date=profile['effective_date'],
              data_cutoff=profile['data_cutoff'], methodology_version=profile['methodology_version'],
              profile_json=profile), {'provider': 'derived', 'source': 'backend.profiles:' + METHODOLOGY})
    return identifier


STYLE_METRICS = {'possession': 'possession_seconds', 'tempo': 'passes_completed',
                 'pressing': 'pressures', 'defensive_line': 'high_regains',
                 'transitions': 'transition_shots', 'width': 'wide_entries',
                 'buildup': 'build_up_passes', 'set_pieces': 'set_piece_shots'}


def observed_style(rows):
    output = {}
    for attribute, metric in STYLE_METRICS.items():
        supported = [row['data'] for row in rows if metric in row['data']['metrics_json']]
        if not supported or len({row['definition_version'] for row in supported}) != 1:
            continue
        minutes = sum(row['minutes'] for row in supported)
        count = sum(row['metrics_json'][metric] for row in supported)
        divisor = minutes * 60 if attribute == 'possession' else minutes / 90
        output[attribute] = dict(value=count / divisor, sample_size=len(supported), minutes=minutes,
                                 definition_version=supported[0]['definition_version'],
                                 basis='observed share' if attribute == 'possession' else 'observed count per 90')
    return output


def manager_profile(store, manager_id, effective_date, known_at, recorded_at=None):
    day = iso_date(effective_date)
    rows = eligible_inputs(store, day, known_at, recorded_at)
    evidence, tenures = [], {}
    for row in rows:
        data = row['data']
        if data['subject_kind'] != 'club':
            continue
        eligible = relations_as_of(store, 'manager_tenure', data['effective_date'], known_at, recorded_at,
                                    club_id=data['club_id'], role='manager')
        # Ambiguous simultaneous appointments cannot support attribution.
        if len(eligible) == 1 and eligible[0]['data']['manager_id'] == manager_id:
            evidence.append(row)
            tenures[eligible[0]['entity_id']] = eligible[0]['version']
    attributes = observed_style(evidence)
    formations, lineup_evidence = defaultdict(int), []
    start = (date.fromisoformat(day) - timedelta(days=365)).isoformat()
    for row in snapshots(store, 'lineup', known_at, recorded_at, status='confirmed'):
        data = row['data']
        if not start <= data['effective_date'] < day or not data['formation']:
            continue
        appointments = relations_as_of(store, 'manager_tenure', data['effective_date'], known_at,
                                       recorded_at, club_id=data['club_id'], role='manager')
        if len(appointments) == 1 and appointments[0]['data']['manager_id'] == manager_id:
            formations[data['formation']] += 1
            lineup_evidence.append(dict(id=row['entity_id'], revision=row['version']))
            tenures[appointments[0]['entity_id']] = appointments[0]['version']
    return dict(subject_kind='manager', subject_id=manager_id, effective_date=day,
                data_cutoff=utc_timestamp(known_at), recorded_at=recorded_at, methodology_version=METHODOLOGY,
                attributes=attributes, tenure_revisions=tenures, formations=dict(formations), lineup_evidence=lineup_evidence,
                flags=[] if attributes else ['manager_style_evidence_unavailable'], **evidence_summary(evidence, day))


def team_profile(store, club_id, effective_date, known_at, recorded_at=None):
    day = iso_date(effective_date)
    rows = eligible_inputs(store, day, known_at, recorded_at)
    tenures = relations_as_of(store, 'manager_tenure', day, known_at, recorded_at, club_id=club_id, role='manager')
    window_start = (date.fromisoformat(day) - timedelta(days=365)).isoformat()
    start = max(tenures[0]['data']['effective_from'], window_start) if len(tenures) == 1 else day
    evidence = [row for row in rows if row['data']['subject_kind'] == 'club'
                and row['data']['club_id'] == club_id and row['data']['effective_date'] >= start]
    formations = defaultdict(int)
    lineup_evidence = []
    for row in snapshots(store, 'lineup', known_at, recorded_at, club_id=club_id, status='confirmed'):
        if start <= row['data']['effective_date'] < day and row['data']['formation']:
            formations[row['data']['formation']] += 1
            lineup_evidence.append(dict(id=row['entity_id'], revision=row['version']))
    roster = relations_as_of(store, 'squad_membership', day, known_at, recorded_at, club_id=club_id)
    attributes = observed_style(evidence)
    flags = [] if attributes else ['team_style_evidence_unavailable']
    if len(tenures) != 1:
        flags.append('manager_tenure_unavailable_or_ambiguous')
    return dict(subject_kind='club', subject_id=club_id, effective_date=day,
                data_cutoff=utc_timestamp(known_at), recorded_at=recorded_at, methodology_version=METHODOLOGY,
                attributes=attributes, formations=dict(formations), lineup_evidence=lineup_evidence,
                tenure_revisions={row['entity_id']: row['version'] for row in tenures},
                roster_revisions={row['entity_id']: row['version'] for row in roster},
                flags=flags, **evidence_summary(evidence, day))


def main():
    import argparse
    import json
    from backend.canonical import CanonicalStore
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--kind', choices=['player', 'manager', 'club'], required=True)
    parser.add_argument('--subject', required=True)
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--known-at', required=True)
    parser.add_argument('--recorded-at')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    with CanonicalStore(args.database) as store:
        profile = {'player': player_profile, 'manager': manager_profile, 'club': team_profile}[args.kind](
            store, args.subject, args.as_of, args.known_at, args.recorded_at)
        if args.save:
            profile_id = save_profile(store, profile)
            print(json.dumps({'id': profile_id, 'profile': profile}, indent=2))
        else:
            print(json.dumps(profile, indent=2))


if __name__ == '__main__':
    main()
