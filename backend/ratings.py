"""Dated sporting ratings and explicit arithmetic squad averages."""

from backend.canonical import stable_id
from backend.historical import snapshots
from backend.profiles import player_profile, position_attributes, POSITION_WEIGHTS
from backend.temporal import DataError, iso_date, utc_timestamp


METHODOLOGY = 'sporting-peer-rating-v1'
MIN_MINUTES = 450
MIN_SAMPLES = 3


def player_rating(store, player_id, effective_date, known_at, recorded_at=None):
    profile = player_profile(store, player_id, effective_date, known_at, recorded_at)
    weights = position_attributes(profile['position']) if profile['position'] in POSITION_WEIGHTS else {}
    missing = sorted(set(weights) - set(profile['attributes']))
    supported = bool(weights) and not missing and profile['minutes'] >= MIN_MINUTES and profile['sample_size'] >= MIN_SAMPLES
    value = sum(profile['attributes'][key] * weight for key, weight in weights.items()) if supported else None
    return dict(subject_kind='player', subject_id=player_id, effective_date=profile['effective_date'],
                data_cutoff=profile['data_cutoff'], methodology_version=METHODOLOGY,
                value=value, confidence=profile['confidence'] if supported else 0,
                components=dict(profile=profile, weights=weights, missing_attributes=missing,
                                minimum_minutes=MIN_MINUTES, minimum_samples=MIN_SAMPLES),
                status='available' if supported else 'unavailable', basis='sporting heuristic; unrelated to market value')


def save_rating(store, rating):
    identifier = stable_id('rating', rating['subject_id'], rating['effective_date'], rating['methodology_version'])
    store.put('rating', dict(id=identifier, subject_kind='player', subject_id=rating['subject_id'],
              effective_date=rating['effective_date'], methodology_version=rating['methodology_version'],
              data_cutoff=rating['data_cutoff'], value=rating['value'], confidence=rating['confidence'],
              components_json=rating['components']), {'provider': 'derived', 'source': 'backend.ratings:' + METHODOLOGY})
    return identifier


def dated_rating(store, player_id, effective_date, known_at, recorded_at=None):
    day, cutoff = iso_date(effective_date), utc_timestamp(known_at)
    if cutoff[:10] > day:
        raise DataError('Knowledge cutoff cannot follow rating date')
    eligible = [row for row in snapshots(store, 'rating', cutoff, recorded_at,
                subject_kind='player', subject_id=player_id, methodology_version=METHODOLOGY)
                if row['data']['effective_date'] == day and row['data']['data_cutoff']
                and row['data']['data_cutoff'] <= cutoff]
    if len(eligible) > 1:
        raise DataError('Ambiguous ratings for player/date/methodology')
    return eligible[0] if eligible else None
