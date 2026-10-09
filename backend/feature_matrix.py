"""Stable numeric feature groups and missing indicators for fitted models."""
from backend.temporal import DataError
import math

VERSION = 'context-matrix-v1'
GROUPS = ('results', 'tactical', 'rating', 'condition')


def numeric_features(context, groups=GROUPS):
    if set(groups) - set(GROUPS):
        raise DataError('Unsupported feature group')
    features = {}
    for side in ('home', 'away'):
        block = context['clubs'][side]
        if 'results' in groups:
            r = context['results']['clubs'][side]
            for name, value in dict(ppg=r['form']['form_points_per_game'],
                                    gf=r['goals']['goals_for_per_game'], ga=r['goals']['goals_against_per_game'],
                                    opponent_ppg=r['opposition']['target_opponent']['form']['form_points_per_game']).items():
                features[f'results.{side}.{name}'] = value
        if 'rating' in groups:
            for name in ('full_squad', 'starting_xi', 'available_squad'):
                features[f'rating.{side}.{name}'] = block['ratings'][name]['value']
        if 'condition' in groups:
            for name, value in dict(absences=block['availability']['absence_count'], rotation=block['rotation']['changes'],
                                    rest=block['rest']['calendar_days'], travel_km=block['travel']['distance_km'],
                                    lineup_confirmed=int(block['lineup']['status'] == 'confirmed') if block['lineup']['valid'] else None).items():
                features[f'condition.{side}.{name}'] = value
            for window, data in block['congestion'].items():
                features[f'condition.{side}.congestion_{window}'] = data['count']
            for position in ('GK','CB','FB','DM','CM','AM','W','ST'):
                counts = block['balance']['counts']
                features[f'condition.{side}.position_{position}'] = counts[position] if counts else None
    if 'tactical' in groups:
        features.update({'tactical.' + k: v for k, v in context['tactical']['values'].items()})
    if 'condition' in groups:
        features.update({'condition.neutral': context['venue']['neutral'],
                         'condition.local_hour': context['kickoff']['local_hour'],
                         'condition.weekday': context['kickoff']['weekday'],
                         'condition.season_phase': context['season_phase']['fraction'],
                         'condition.division': context['competition_context']['division']})
        for category in ('league', 'domestic_cup', 'continental', 'friendly'):
            features['condition.type.' + category] = int(context['competition_context']['type'] == category)
        for category, block in context['environment'].items():
            features.update({f'condition.{category}.{k}': v for k, v in block['values'].items()})
    for key, value in list(features.items()):
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
            raise DataError('Features must be finite numbers or null')
        features[key + '.missing'] = int(value is None)
    return dict(sorted(features.items()))
