"""Evidence-bearing, position-aware styles from dated canonical observations."""

from backend.temporal import DataError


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
