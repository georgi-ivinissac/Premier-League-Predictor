"""Dated sporting ratings and explicit arithmetic squad averages."""

from backend.canonical import stable_id
from backend.historical import snapshots, relations_as_of
from backend.profiles import player_profile, position_attributes, POSITION_WEIGHTS
from backend.temporal import DataError, iso_date, utc_timestamp
from datetime import date
import math


METHODOLOGY = 'sporting-peer-rating-v1'
MIN_MINUTES = 450
MIN_SAMPLES = 3


def player_rating(store, player_id, effective_date, known_at, recorded_at=None):
    profile = player_profile(store, player_id, effective_date, known_at, recorded_at)
    weights = position_attributes(profile['position']) if profile['position'] in POSITION_WEIGHTS else {}
    missing = sorted(set(weights) - set(profile['attributes']))
    sparse = sorted(key for key in weights if profile['attribute_evidence'][key]['minutes'] < MIN_MINUTES
                    or profile['attribute_evidence'][key]['sample_size'] < MIN_SAMPLES)
    supported = bool(weights) and not missing and not sparse
    value = sum(profile['attributes'][key] * weight for key, weight in weights.items()) if supported else None
    return dict(subject_kind='player', subject_id=player_id, effective_date=profile['effective_date'],
                data_cutoff=profile['data_cutoff'], methodology_version=METHODOLOGY,
                value=value, confidence=min(profile['attribute_evidence'][key]['confidence'] for key in weights) if supported else 0,
                components=dict(profile=profile, weights=weights, missing_attributes=missing,
                                sparse_attributes=sparse,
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


def active_squad(store, club_id, effective_date, known_at, recorded_at=None):
    day = iso_date(effective_date)
    cutoff = utc_timestamp(known_at)
    if cutoff[:10] > day:
        raise DataError('Knowledge cutoff cannot follow squad date')
    rows = relations_as_of(store, 'squad_membership', day, cutoff, recorded_at, club_id=club_id)
    out = {row['data']['player_id'] for row in rows if row['data']['kind'] == 'loan_out'}
    members = {}
    flags = []
    for row in rows:
        data = row['data']
        if data['kind'] == 'loan_out' or data['player_id'] in out:
            continue
        if data['first_team'] is None:
            flags.append('first_team_designation_unknown')
        if data['first_team'] == 1:
            members.setdefault(data['player_id'], []).append(dict(id=row['entity_id'], revision=row['version']))
            if store.get('player', data['player_id'], known_at=cutoff, recorded_at=recorded_at) is None:
                flags.append('player_identity_unavailable')
    coverage = relations_as_of(store, 'personnel_coverage', day, cutoff, recorded_at,
                               club_id=club_id, data_type='squads')
    complete = bool(coverage) and all(row['data']['complete'] == 1 for row in coverage)
    if not complete:
        flags.append('squad_coverage_incomplete')
    return dict(player_ids=sorted(members), registrations=members,
                coverage=[dict(id=row['entity_id'], revision=row['version']) for row in coverage],
                complete=complete and not flags, flags=sorted(set(flags)))


def resolve_rating(store, player_id, day, known_at, recorded_at=None):
    saved = dated_rating(store, player_id, day, known_at, recorded_at)
    if saved and saved['data']['value'] is not None:
        return dict(player_id=player_id, value=saved['data']['value'], confidence=saved['data']['confidence'],
                    basis='dated_rating', rating_id=saved['entity_id'], revision=saved['version'], estimate=False)
    calculated = player_rating(store, player_id, day, known_at, recorded_at)
    if calculated['value'] is None:
        estimate = fallback_rating(store, player_id, day, known_at, recorded_at)
        if estimate:
            return estimate
    return dict(player_id=player_id, value=calculated['value'], confidence=calculated['confidence'],
                basis='recomputed_from_eligible_evidence', rating=calculated, estimate=False)


def fallback_rating(store, player_id, effective_date, known_at, recorded_at=None):
    day, cutoff = iso_date(effective_date), utc_timestamp(known_at)
    eligible = []
    for row in snapshots(store, 'rating', cutoff, recorded_at, subject_kind='player',
                         subject_id=player_id, methodology_version=METHODOLOGY):
        data = row['data']
        age = (date.fromisoformat(day) - date.fromisoformat(data['effective_date'])).days
        if (0 < age <= 180 and data['value'] is not None and data['confidence'] is not None
                and data['data_cutoff'] and data['data_cutoff'] <= cutoff):
            confidence = data['confidence'] * 0.5 * math.exp(-age / 180)
            if confidence >= 0.2:
                eligible.append((data['effective_date'], row['entity_id'], row, age, confidence))
    if not eligible:
        return None
    _, _, row, age, confidence = max(eligible, key=lambda item: item[:2])
    return dict(player_id=player_id, value=row['data']['value'], confidence=confidence,
                basis='carried_prior_rating', rating_id=row['entity_id'], revision=row['version'],
                source_effective_date=row['data']['effective_date'], age_days=age, estimate=True,
                fallback_methodology='prior-180d-confidence-decay-v1')


def arithmetic_average(members, complete=True, flags=None):
    missing = [member['player_id'] for member in members if member['value'] is None]
    available = complete and bool(members) and not missing
    flags = list(flags or [])
    if missing:
        flags.append('unrated_players_without_supported_fallback')
    if not members:
        flags.append('empty_membership')
    return dict(value=sum(member['value'] for member in members) / len(members) if available else None,
                confidence=min(member['confidence'] or 0 for member in members) if available else 0,
                status='available' if available else 'unavailable', member_count=len(members),
                members=members, missing_player_ids=missing, flags=sorted(set(flags)),
                estimated_player_ids=[member['player_id'] for member in members if member['estimate']],
                aggregation='unweighted arithmetic mean')


def starting_xi_average(store, club_id, day, known_at, squad, fixture_id=None, recorded_at=None):
    if fixture_id is None:
        return arithmetic_average([], False, ['fixture_not_selected'])
    lineups = [row for row in snapshots(store, 'lineup', known_at, recorded_at,
               club_id=club_id, fixture_id=fixture_id) if row['data']['effective_date'] == day]
    confirmed = [row for row in lineups if row['data']['status'] == 'confirmed']
    chosen = confirmed or [row for row in lineups if row['data']['status'] == 'likely']
    if len(chosen) != 1:
        return arithmetic_average([], False, ['lineup_unavailable_or_ambiguous'])
    lineup = chosen[0]
    players = lineup['data']['player_ids_json']
    valid = (isinstance(players, list) and len(players) == 11 and len(set(players)) == 11
             and set(players) <= set(squad['player_ids']))
    members = [resolve_rating(store, player, day, known_at, recorded_at) for player in sorted(set(players))]
    result = arithmetic_average(members, valid, [] if valid else ['lineup_membership_invalid'])
    result.update(lineup_id=lineup['entity_id'], revision=lineup['version'],
                  lineup_status=lineup['data']['status'], fixture_id=fixture_id)
    return result


def available_squad_average(store, club_id, day, known_at, squad, recorded_at=None):
    coverage = relations_as_of(store, 'personnel_coverage', day, known_at, recorded_at,
                               club_id=club_id, data_type='availability')
    complete = squad['complete'] and bool(coverage) and all(row['data']['complete'] == 1 for row in coverage)
    states = relations_as_of(store, 'availability', day, known_at, recorded_at, club_id=club_id)
    excluded = {row['data']['player_id'] for row in states if row['data']['reason'] in ('injury', 'suspension')}
    fit = {row['data']['player_id'] for row in states if row['data']['reason'] == 'available'}
    flags = [] if complete else ['availability_or_squad_coverage_incomplete']
    if fit & excluded:
        complete = False
        flags.append('availability_conflicting')
    members = [resolve_rating(store, player, day, known_at, recorded_at)
               for player in squad['player_ids'] if player not in excluded]
    result = arithmetic_average(members, complete, flags)
    result.update(excluded_player_ids=sorted(excluded & set(squad['player_ids'])),
                  availability_revisions={row['entity_id']: row['version'] for row in states},
                  coverage_revisions={row['entity_id']: row['version'] for row in coverage})
    return result


def team_rating(store, club_id, effective_date, known_at, recorded_at=None, fixture_id=None):
    day = iso_date(effective_date)
    squad = active_squad(store, club_id, day, known_at, recorded_at)
    members = [resolve_rating(store, player, day, known_at, recorded_at) for player in squad['player_ids']]
    return dict(club_id=club_id, effective_date=day, data_cutoff=utc_timestamp(known_at),
                methodology_version=METHODOLOGY, squad=squad,
                full_squad=arithmetic_average(members, squad['complete'], squad['flags']),
                starting_xi=starting_xi_average(store, club_id, day, known_at, squad, fixture_id, recorded_at),
                available_squad=available_squad_average(store, club_id, day, known_at, squad, recorded_at))


def save_team_rating(store, result):
    identifier = stable_id('team-rating', result['club_id'], result['effective_date'], METHODOLOGY)
    store.put('rating', dict(id=identifier, subject_kind='club', subject_id=result['club_id'],
              effective_date=result['effective_date'], methodology_version=METHODOLOGY,
              data_cutoff=result['data_cutoff'], value=result['full_squad']['value'],
              confidence=result['full_squad']['confidence'], components_json=result),
              {'provider': 'derived', 'source': 'backend.ratings:team:' + METHODOLOGY})
    return identifier


def main():
    import argparse
    import json
    from backend.canonical import CanonicalStore
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--kind', choices=['player', 'club'], required=True)
    parser.add_argument('--subject', required=True)
    parser.add_argument('--as-of', required=True)
    parser.add_argument('--known-at', required=True)
    parser.add_argument('--recorded-at')
    parser.add_argument('--fixture')
    parser.add_argument('--save', action='store_true')
    args = parser.parse_args()
    with CanonicalStore(args.database) as store:
        if args.kind == 'player':
            result = player_rating(store, args.subject, args.as_of, args.known_at, args.recorded_at)
            identifier = save_rating(store, result) if args.save else None
        else:
            result = team_rating(store, args.subject, args.as_of, args.known_at, args.recorded_at, args.fixture)
            identifier = save_team_rating(store, result) if args.save else None
        print(json.dumps({'id': identifier, 'rating': result}, indent=2))


if __name__ == '__main__':
    main()
