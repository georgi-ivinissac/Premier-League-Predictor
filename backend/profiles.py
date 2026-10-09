"""Evidence-bearing, position-aware styles from dated canonical observations."""

from collections import defaultdict
from datetime import date, timedelta
import math

from backend.canonical import stable_id
from backend.historical import snapshots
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
