"""Revision-aware tactical and condition features at a pre-match cutoff."""

from datetime import date, timedelta, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import math

from backend.historical import matches_as_of, relations_as_of, snapshots
from backend.profiles import team_profile
from backend.ratings import team_rating
from backend.temporal import DataError, utc_timestamp
from backend.features import build_fixture_features

VERSION = 'context-features-v1'
SUPPORTED_TYPES = {'league', 'domestic_cup', 'continental', 'friendly'}


def tactical_matchup(home, away):
    """Comparable observed rates only; missing styles never become zero strength."""
    pairs = {'pressing_vs_buildup': ('pressing', 'buildup'),
             'transitions_vs_line': ('transitions', 'defensive_line')}
    values = {}
    for side, own, other in (('home', home, away), ('away', away, home)):
        for name, (attack, defence) in pairs.items():
            a, b = own['attributes'].get(attack), other['attributes'].get(defence)
            supported = a and b and a['definition_version'] == b['definition_version']
            values[f'{side}_{name}'] = a['value'] / (1 + b['value']) if supported else None
    return {'values': values, 'profiles': {'home': home, 'away': away},
            'confidence': min(home['confidence'], away['confidence']),
            'basis': 'observed-rate interaction; predictive benefit requires evaluation'}


def build_context_features(store, fixture_id, forecast_at, *, retrospective=False, recorded_at=None):
    if type(retrospective) is not bool:
        raise DataError('Retrospective mode must be boolean')
    at = utc_timestamp(forecast_at)
    known = None if retrospective else at
    target = store.get('fixture', fixture_id, known_at=known, recorded_at=recorded_at)
    if target is None:
        raise DataError('Target unavailable at forecast cutoff')
    f = target['data']
    if (not f['scheduled_date'] or at[:10] > f['scheduled_date']
            or (f['scheduled_utc'] and at >= f['scheduled_utc'])):
        raise DataError('Forecast must precede target kickoff/date')
    if f['status'] in ('cancelled', 'abandoned', 'in_progress') or (f['status'] == 'completed' and not retrospective):
        raise DataError('Target is no longer eligible for a pre-match forecast')
    competition = store.get('competition', f['competition_id'], known_at=known, recorded_at=recorded_at)
    if not competition or competition['data']['competition_type'] not in SUPPORTED_TYPES:
        raise DataError('Unsupported competition context')
    through = (date.fromisoformat(at[:10]) - timedelta(days=1)).isoformat()
    history = [m for m in matches_as_of(store, through, known_at=known, recorded_at=recorded_at)['matches']
               if m['result'] and m['result']['data']['result_status'] == 'played'
               and (not m['fixture']['data']['actual_utc'] or m['fixture']['data']['actual_utc'] < at)
               and m['fixture']['entity_id'] != fixture_id]
    history.sort(key=lambda m: (m['fixture']['data']['actual_date'], m['fixture']['entity_id']))
    # Reconstructed personnel inputs still enforce their first-known timestamps.
    profiles = {side: team_profile(store, f[side + '_club_id'], at[:10], at, recorded_at)
                for side in ('home', 'away')}
    result = dict(version=VERSION, fixture_id=fixture_id, fixture_version=target['version'],
                  competition_id=f['competition_id'], competition_version=competition['version'],
                  season_id=f['season_id'], forecast_at=at, history_through=through,
                  competition_context=dict(type=competition['data']['competition_type'],
                      division=competition['data']['division'], target='regular_time',
                      pooling_policy='fit within competition; no unvalidated cross-competition weights'),
                  known_at=known, recorded_at=recorded_at,
                  knowledge_mode='retrospective' if retrospective else 'contemporary',
                  tactical=tactical_matchup(profiles['home'], profiles['away']), clubs={},
                  flags=['retrospective_sources_not_contemporary_evidence'] if retrospective else [])
    for extractor in EXTRACTORS:
        extractor(store, result, f, competition['data'], history, at, recorded_at)
    return result


def rating_features(store, result, fixture, competition, history, at, recorded):
    for side in ('home', 'away'):
        club = fixture[side + '_club_id']
        result['clubs'].setdefault(side, dict(club_id=club))['ratings'] = team_rating(
            store, club, fixture['scheduled_date'], at, recorded, fixture['id'])


def availability_features(store, result, fixture, competition, history, at, recorded):
    for side, block in result['clubs'].items():
        states = relations_as_of(store, 'availability', fixture['scheduled_date'], at, recorded, club_id=block['club_id'])
        average = block['ratings']['available_squad']
        block['availability'] = dict(known_absences=len(average['excluded_player_ids']),
            absence_count=len(average['excluded_player_ids']) if average['status'] == 'available' else None,
            states=states, flags=average['flags'])


def lineup_features(store, result, fixture, competition, history, at, recorded):
    for side, block in result['clubs'].items():
        average = block['ratings']['starting_xi']
        rows = [r for r in snapshots(store, 'lineup', at, recorded, club_id=block['club_id'], fixture_id=fixture['id'])
                if r['data']['effective_date'] == fixture['scheduled_date']]
        chosen = [r for r in rows if r['data']['status'] == 'confirmed'] or rows
        block['lineup'] = dict(status=chosen[0]['data']['status'] if len(chosen) == 1 else 'unavailable',
            player_ids=chosen[0]['data']['player_ids_json'] if len(chosen) == 1 else [],
            evidence=chosen, average=average,
            valid=len(chosen) == 1 and len(set(chosen[0]['data']['player_ids_json'])) == 11
                  and set(chosen[0]['data']['player_ids_json']) <= set(block['ratings']['squad']['player_ids']))


def rotation_features(store, result, fixture, competition, history, at, recorded):
    prior_ids = {m['fixture']['entity_id'] for m in history}
    for side, block in result['clubs'].items():
        rows = [r for r in snapshots(store, 'lineup', at, recorded, club_id=block['club_id'], status='confirmed')
                if r['data']['fixture_id'] in prior_ids and r['data']['effective_date'] < at[:10]
                and len(set(r['data']['player_ids_json'])) == 11]
        rows.sort(key=lambda r: (r['data']['effective_date'], r['entity_id']))
        latest_day = max((m['fixture']['data']['actual_date'] for m in history
                         if block['club_id'] in (m['fixture']['data']['home_club_id'], m['fixture']['data']['away_club_id'])), default=None)
        latest = [r for r in rows if r['data']['effective_date'] == latest_day]
        supported = block['lineup']['valid'] and len(latest) == 1
        block['rotation'] = dict(changes=11 - len(set(block['lineup']['player_ids']) &
            set(latest[0]['data']['player_ids_json'])) if supported else None,
            previous_lineup=latest[0] if len(latest) == 1 else None,
            flags=[] if supported else ['consecutive_lineups_unavailable'])


def balance_features(store, result, fixture, competition, history, at, recorded):
    for block in result['clubs'].values():
        players = [store.get('player', p, known_at=at, recorded_at=recorded)
                   for p in block['lineup']['player_ids']]
        positions = [p['data']['position'] if p else None for p in players]
        complete = block['lineup']['valid'] and all(p in {'GK','CB','FB','DM','CM','AM','W','ST'} for p in positions)
        block['balance'] = dict(counts={name: positions.count(name) for name in ('GK','CB','FB','DM','CM','AM','W','ST')}
                                if complete else None, player_revisions=players,
                                flags=[] if complete else ['lineup_positions_unavailable'])


def rest_features(store, result, fixture, competition, history, at, recorded):
    for block in result['clubs'].values():
        games = [m for m in history if block['club_id'] in
                 (m['fixture']['data']['home_club_id'], m['fixture']['data']['away_club_id'])]
        latest = games[-1]['fixture'] if games else None
        block['rest'] = dict(calendar_days=(date.fromisoformat(fixture['scheduled_date']) -
            date.fromisoformat(latest['data']['actual_date'])).days if latest else None,
            previous_fixture=latest, basis='calendar days; elapsed hours unavailable without kickoff timestamps',
            coverage='observed imported fixtures; unimported commitments may reduce rest')


def congestion_features(store, result, fixture, competition, history, at, recorded):
    for block in result['clubs'].values():
        games = [m['fixture'] for m in history if block['club_id'] in
                 (m['fixture']['data']['home_club_id'], m['fixture']['data']['away_club_id'])]
        block['congestion'] = {str(window): dict(count=sum(
            0 < (date.fromisoformat(at[:10]) - date.fromisoformat(g['data']['actual_date'])).days <= window for g in games),
            coverage='observed imported fixtures') for window in (7, 14, 28)}


def observation(store, fixture, category, at, recorded, club=None):
    if not fixture['scheduled_utc']:
        return None
    rows = [r for r in snapshots(store, 'condition_observation', at, recorded,
                                fixture_id=fixture['id'], category=category, club_id=club)
            if r['data']['reliability'] == 'reviewed' and
            r['data']['valid_from'] <= fixture['scheduled_utc'] < r['data']['valid_until']]
    return rows[0] if len(rows) == 1 else None


def travel_distance(metrics):
    coordinates = [metrics.get(k) for k in ('origin_lat', 'origin_lon', 'destination_lat', 'destination_lon')]
    if any(type(v) not in (int, float) or not math.isfinite(v) for v in coordinates):
        return None
    if any(abs(v) > bound for v, bound in zip(coordinates, (90, 180, 90, 180))):
        return None
    lat1, lon1, lat2, lon2 = map(math.radians, coordinates)
    a = math.sin((lat2-lat1)/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin((lon2-lon1)/2)**2
    return 6371.0088 * 2 * math.asin(min(1, math.sqrt(a)))


def travel_features(store, result, fixture, competition, history, at, recorded):
    for block in result['clubs'].values():
        row = observation(store, fixture, 'travel', at, recorded, block['club_id'])
        block['travel'] = dict(distance_km=travel_distance(row['data']['metrics_json']) if row else None,
                              evidence=row, basis='great-circle origin-to-venue estimate; not an itinerary')


def venue_features(store, result, fixture, competition, history, at, recorded):
    known = result['known_at']
    venue = store.get('venue', fixture['venue_id'], known_at=known, recorded_at=recorded) if fixture['venue_id'] else None
    result['venue'] = dict(venue=venue, neutral=fixture['neutral_site'],
                          designation_basis='fixture home and away designation',
                          flags=[] if fixture['neutral_site'] is not None else ['neutrality_unknown'])


def kickoff_features(store, result, fixture, competition, history, at, recorded):
    venue = result['venue']['venue']
    zone = fixture['venue_timezone'] or (venue['data']['timezone'] if venue else None)
    local = None
    if zone and fixture['scheduled_utc']:
        try:
            local = datetime.fromisoformat(fixture['scheduled_utc'].replace('Z', '+00:00')).astimezone(ZoneInfo(zone))
        except ZoneInfoNotFoundError:
            pass
    result['kickoff'] = dict(local_hour=local.hour + local.minute / 60 if local else None,
                            weekday=local.weekday() if local else None,
                            timezone=zone, local_iso=local.isoformat() if local else None,
                            flags=[] if local else ['local_kickoff_unavailable'])


def phase_features(store, result, fixture, competition, history, at, recorded):
    season = store.get('season', fixture['season_id'], known_at=result['known_at'], recorded_at=recorded)
    s = season['data'] if season else {}
    phase = None
    if s.get('boundary_precision') == 'exact' and s.get('effective_from') and s.get('effective_to'):
        start, end, day = map(date.fromisoformat, (s['effective_from'], s['effective_to'], fixture['scheduled_date']))
        if start <= day < end:
            phase = (day-start).days / (end-start).days
    result['season_phase'] = dict(fraction=phase, season=season,
                                 flags=[] if phase is not None else ['exact_season_boundaries_unavailable'])


def environment_features(store, result, fixture, competition, history, at, recorded):
    result['environment'] = {}
    for category, definition, fields in (
            ('weather', 'weather-si-v1', {'temperature_c': (-80, 60), 'wind_mps': (0, 120), 'rain_mm': (0, 1000)}),
            ('pitch', 'pitch-v1', {'quality_0_1': (0, 1)})):
        row = observation(store, fixture, category, at, recorded)
        metrics = row['data']['metrics_json'] if row and row['data']['definition_version'] == definition else {}
        values = {key: metrics.get(key) if type(metrics.get(key)) in (int, float)
                  and math.isfinite(metrics[key]) and low <= metrics[key] <= high else None
                  for key, (low, high) in fields.items()}
        result['environment'][category] = dict(values=values, evidence=row,
            flags=[] if all(v is not None for v in values.values()) else ['reviewed_' + category + '_unavailable'])


def fallback_features(store, result, fixture, competition, history, at, recorded):
    result['results'] = build_fixture_features(store, fixture['id'], at,
        retrospective=result['knowledge_mode'] == 'retrospective', recorded_at=recorded, include_context=True)
    result['fallback_policy'] = 'results history retained independently of tactical and timing coverage'


EXTRACTORS = [rating_features, availability_features, lineup_features, rotation_features, balance_features, rest_features, congestion_features, travel_features, venue_features, kickoff_features, phase_features, environment_features, fallback_features]
