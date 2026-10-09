"""Dated sporting ratings and explicit arithmetic squad averages."""

from backend.profiles import player_profile, position_attributes
from backend.temporal import DataError


METHODOLOGY = 'sporting-peer-rating-v1'
MIN_MINUTES = 450
MIN_SAMPLES = 3


def player_rating(store, player_id, effective_date, known_at, recorded_at=None):
    profile = player_profile(store, player_id, effective_date, known_at, recorded_at)
    weights = position_attributes(profile['position']) if profile['position'] else {}
    missing = sorted(set(weights) - set(profile['attributes']))
    supported = bool(weights) and not missing and profile['minutes'] >= MIN_MINUTES and profile['sample_size'] >= MIN_SAMPLES
    value = sum(profile['attributes'][key] * weight for key, weight in weights.items()) if supported else None
    return dict(subject_kind='player', subject_id=player_id, effective_date=profile['effective_date'],
                data_cutoff=profile['data_cutoff'], methodology_version=METHODOLOGY,
                value=value, confidence=profile['confidence'] if supported else 0,
                components=dict(profile=profile, weights=weights, missing_attributes=missing,
                                minimum_minutes=MIN_MINUTES, minimum_samples=MIN_SAMPLES),
                status='available' if supported else 'unavailable', basis='sporting heuristic; unrelated to market value')
