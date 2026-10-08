"""Reproducible dated league tables with explicitly scoped competition rules."""

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from backend.canonical import CanonicalStore, canonical_json
from backend.config import DEFAULT_SETTINGS, PROJECT_ROOT, load_config
from backend.historical import matches_as_of, snapshots
from backend.sources import write_json
from backend.temporal import DataError, iso_date


VERSION = 'standings-v1'
DEFAULT_RULES = PROJECT_ROOT / 'config' / 'standings-rules.json'
CRITERIA = {'goal_difference', 'goals_for', 'away_goals', 'h2h_points', 'h2h_goal_difference',
            'h2h_goals_for', 'h2h_away_goals', 'fair_play'}
KNOCKOUT = re.compile(r'play.?off|semi.?final|\bfinal\b|relegation|promotion|aufstieg|barrage|spareggio', re.I)


def validate_rules(profile):
    if not isinstance(profile, dict):
        raise DataError('A standings rule profile must be an object')
    if not isinstance(profile.get('id'), str) or not profile['id']:
        raise DataError('A standings rule profile needs an ID')
    if set(profile.get('points', {})) != {'win', 'draw', 'loss'} or any(
            type(value) is not int or value < 0 for value in profile['points'].values()):
        raise DataError('Rules need integer win, draw, and loss points')
    for key in ('criteria', 'two_club_criteria'):
        values = profile.get(key, profile.get('criteria'))
        if not isinstance(values, list) or not values or any(value not in CRITERIA for value in values):
            raise DataError('Unsupported standings tiebreak criteria')
    if profile.get('incomplete_h2h', 'stop') not in ('skip', 'stop'):
        raise DataError('Unknown incomplete head-to-head policy')
    if type(profile.get('teams')) is not int or profile['teams'] < 2:
        raise DataError('Rules must declare the regular-season team count')
    if not isinstance(profile.get('references'), list) or not profile['references'] or any(
            not isinstance(value, str) or not value.strip() for value in profile['references']):
        raise DataError('Rules need evidence references')
    for key in ('conditional_h2h', 'restart_ties'):
        if key in profile and type(profile[key]) is not bool:
            raise DataError(key + ' must be boolean')
    for key in ('decision_boundaries', 'points_playoff_boundaries'):
        if key in profile and (not isinstance(profile[key], list) or any(
                type(value) is not int or not 1 <= value < profile['teams'] for value in profile[key])):
            raise DataError('Invalid decision boundary')
    canonical_json(profile)
    return profile


def load_rules(path, competition_id, season_start):
    document = json.loads(Path(path).read_text(encoding='utf-8'))
    selected = [profile for profile in document['profiles'] if competition_id in profile['competitions']
                and season_start in profile['seasons']]
    if len(selected) > 1:
        raise DataError('Overlapping standings rule profiles')
    return validate_rules(selected[0]) if selected else None


def _row(identifier, name):
    return {'club_id': identifier, 'club': name, 'played': 0, 'wins': 0, 'draws': 0, 'losses': 0,
            'goals_for': 0, 'goals_against': 0, 'goal_difference': 0, 'away_goals': 0,
            'earned_points': 0, 'points_adjustment': 0, 'points': 0, 'home_points': 0, 'away_points': 0,
            'halftime': {'played': 0, 'wins': 0, 'draws': 0, 'losses': 0, 'goals_for': 0,
                         'goals_against': 0, 'goal_difference': 0, 'points': 0}, 'flags': []}


def _add(row, gf, ga, away, points):
    outcome = 'wins' if gf > ga else 'losses' if gf < ga else 'draws'
    row['played'] += 1
    row[outcome] += 1
    row['goals_for'] += gf
    row['goals_against'] += ga
    row['goal_difference'] = row['goals_for'] - row['goals_against']
    if 'away_goals' in row:
        row['away_goals'] += gf if away else 0
    awarded = points[{'wins': 'win', 'losses': 'loss', 'draws': 'draw'}[outcome]]
    row['points'] += awarded
    if 'home_points' in row:
        row['away_points' if away else 'home_points'] += awarded


def _complete(group, games):
    counts = Counter((home, away) for home, away, _, _ in games if home in group and away in group)
    return all(counts[(home, away)] == 1 for home in group for away in group if home != away)


def _rank(group, rows, games, rules, fair_play, final, decisive, flags):
    criteria = rules.get('two_club_criteria', rules['criteria']) if len(group) == 2 else rules['criteria']
    mini = {club: _row(club, club) for club in group}
    for home, away, hg, ag in games:
        if home in mini and away in mini:
            _add(mini[home], hg, ag, False, rules['points'])
            _add(mini[away], ag, hg, True, rules['points'])
    complete = _complete(group, games)

    def resolve(subgroup, index):
        if len(subgroup) == 1:
            return [subgroup]
        if index == len(criteria):
            flags.add('unresolved_tie:' + rules.get('unresolved', 'shared_position'))
            return [sorted(subgroup)]
        criterion = criteria[index]
        if criterion.startswith('h2h_'):
            if rules.get('conditional_h2h') and not (final and decisive):
                if final:
                    flags.add('qualification_boundaries_unconfigured')
                return [sorted(subgroup)]  # Premier League C.7 joint positions.
            if not complete:
                flags.add('head_to_head_incomplete')
                if rules.get('incomplete_h2h', 'stop') == 'stop':
                    return [sorted(subgroup)]
                return resolve(subgroup, index + 1)
            values = {club: mini[club][{'h2h_points': 'points', 'h2h_goal_difference': 'goal_difference',
                      'h2h_goals_for': 'goals_for', 'h2h_away_goals': 'away_goals'}[criterion]] for club in subgroup}
        elif criterion == 'fair_play':
            if any(club not in fair_play for club in subgroup):
                flags.add('fair_play_unavailable')
                return [sorted(subgroup)]
            values = {club: -fair_play[club] for club in subgroup}
        else:
            values = {club: rows[club][criterion] for club in subgroup}
        partitions = defaultdict(list)
        for club in subgroup:
            partitions[values[club]].append(club)
        groups = [partitions[value] for value in sorted(partitions, reverse=True)]
        ranked = []
        for remaining in groups:
            if len(groups) > 1 and len(remaining) > 1 and rules.get('restart_ties'):
                ranked.extend(_rank(remaining, rows, games, rules, fair_play, final, decisive, flags))
            else:
                ranked.extend(resolve(remaining, index + 1))
        return ranked
    return resolve(group, 0)


def calculate_standings(store, competition_id, season_start, effective_date, *, rules=None,
                        rules_path=DEFAULT_RULES, known_at=None, recorded_at=None, final=False,
                        decisive_positions=()):
    day = iso_date(effective_date)
    season_id = f'{competition_id}:{season_start}'
    competition = store.get('competition', competition_id, known_at=known_at, recorded_at=recorded_at)
    season = store.get('season', season_id, known_at=known_at, recorded_at=recorded_at)
    if competition is None or season is None:
        return {'competition_id': competition_id, 'season_id': season_id, 'effective_date': day,
                'known_at': known_at, 'recorded_at': recorded_at, 'rows': [],
                'flags': ['competition_or_season_unavailable_at_cutoff'], 'version': VERSION}
    if competition['data']['competition_type'] != 'league':
        raise DataError('Standings require a league competition')
    rules = validate_rules(rules) if rules is not None else load_rules(rules_path, competition_id, season_start)
    if rules and any(type(position) is not int or not 1 <= position < rules['teams'] for position in decisive_positions):
        raise DataError('Invalid additional qualification boundary')
    context = matches_as_of(store, day, competition_id, season_id, known_at, recorded_at)
    flags, rows, games, evidence, excluded = set(context['flags']), {}, [], [], []
    observed_clubs, knockout_clubs = set(), set()
    for kind, record in (('competition', competition), ('season', season)):
        evidence.append({'kind': kind, 'id': record['entity_id'], 'version': record['version']})
    if rules is None:
        flags.add('competition_rules_unavailable')
    points = rules['points'] if rules else {'win': 0, 'draw': 0, 'loss': 0}
    clubs = {row['entity_id']: row for row in snapshots(store, 'club', known_at, recorded_at)}

    def ensure(club):
        if club not in rows:
            name = clubs[club]['data']['name'] if club in clubs else club
            rows[club] = _row(club, name)
            if club in clubs:
                evidence.append({'kind': 'club', 'id': club, 'version': clubs[club]['version']})
            if club not in clubs:
                rows[club]['flags'].append('club_identity_unavailable')
        return rows[club]

    for member in snapshots(store, 'club_membership', known_at, recorded_at, season_id=season_id):
        if member['data']['effective_from'] <= day:
            ensure(member['data']['club_id'])  # Retain the season cohort after observed appearance ends.
            evidence.append({'kind': 'club_membership', 'id': member['entity_id'], 'version': member['version']})
            if member['data']['boundary_precision'] == 'observed':
                observed_clubs.add(member['data']['club_id'])
                flags.add('membership_boundaries_observed')
    for match in context['matches']:
        fixture, result = match['fixture'], match['result']
        data = fixture['data']
        if KNOCKOUT.search(data.get('round') or ''):
            excluded.append(data['id'])
            knockout_clubs.update((data['home_club_id'], data['away_club_id']))
            continue
        if result is None:
            continue
        score = result['data']
        if score['extra_home_goals'] is not None or score['penalty_home_goals'] is not None:
            flags.add('nonleague_score_periods_excluded')
            excluded.append(data['id'])
            continue
        home, away = data['home_club_id'], data['away_club_id']
        hg, ag = score['regular_home_goals'], score['regular_away_goals']
        games.append((home, away, hg, ag))
        for club, gf, ga, is_away, half_gf, half_ga in (
                (home, hg, ag, False, score['halftime_home_goals'], score['halftime_away_goals']),
                (away, ag, hg, True, score['halftime_away_goals'], score['halftime_home_goals'])):
            row = ensure(club)
            _add(row, gf, ga, is_away, points)
            if half_gf is not None:
                _add(row['halftime'], half_gf, half_ga, is_away, points)
        for kind, record in (('fixture', fixture), ('result', result)):
            evidence.append({'kind': kind, 'id': record['entity_id'], 'version': record['version']})

    regular_clubs = {club for home, away, _, _ in games for club in (home, away)}
    for club in observed_clubs & knockout_clubs - regular_clubs:
        rows.pop(club, None)  # Playoff visitors are not regular-season league members.

    fair_play, reviewed = {}, False
    for event in snapshots(store, 'event', known_at, recorded_at):
        data = event['data']
        if data['event_type'] not in ('standings_review', 'points_adjustment', 'fair_play_score'):
            continue
        detail = data['details_json']
        if not isinstance(detail, dict):
            raise DataError('Standings event details must be an object')
        if (detail.get('competition_id') != competition_id or detail.get('season_id') != season_id
                or data['occurred_date'] is None or data['occurred_date'] > day):
            continue
        if data['event_type'] == 'standings_review':
            reviewed |= day <= detail.get('covers_through', '')
        elif data['event_type'] == 'points_adjustment':
            if type(detail.get('points')) is not int or not data['club_id']:
                raise DataError('Points adjustment needs a club and integer delta')
            ensure(data['club_id'])['points_adjustment'] += detail['points']
        elif data['event_type'] == 'fair_play_score':
            if type(detail.get('penalty')) is not int or detail['penalty'] < 0 or not data['club_id']:
                raise DataError('Fair-play score needs a club and nonnegative integer penalty')
            # A cumulative score is valid only for its declared snapshot date.
            if detail.get('covers_through') == day:
                fair_play[data['club_id']] = detail['penalty']
        else:
            continue
        evidence.append({'kind': 'event', 'id': event['entity_id'], 'version': event['version']})
    if not reviewed:
        flags.add('points_adjustments_unverified')
    complete = bool(rules and len(rows) == rules['teams'] and _complete(rows, games))
    if final and not complete:
        flags.add('final_table_incomplete')
    final = bool(final and complete)
    totals = defaultdict(list)
    for club, row in rows.items():
        row['earned_points'] = row['points']
        row['points'] += row['points_adjustment']
        if row['halftime']['played'] != row['played']:
            row['halftime'] = None
            row['flags'].append('halftime_unavailable')
        if rules is None:
            row['points'] = row['earned_points'] = None
            row['home_points'] = row['away_points'] = None
            if row['halftime']:
                row['halftime']['points'] = None
        row['home_goals'] = row['goals_for'] - row['away_goals']
        row['goals_before_halftime'] = row['halftime']['goals_for'] if row['halftime'] else None
        row['goals_after_halftime'] = (row['goals_for'] - row['halftime']['goals_for']) if row['halftime'] else None
        row['conceded_before_halftime'] = row['halftime']['goals_against'] if row['halftime'] else None
        row['conceded_after_halftime'] = (row['goals_against'] - row['halftime']['goals_against']) if row['halftime'] else None
        row['points_per_game'] = row['points'] / row['played'] if row['played'] and rules else None
        row['goals_for_per_game'] = row['goals_for'] / row['played'] if row['played'] else None
        row['goals_against_per_game'] = row['goals_against'] / row['played'] if row['played'] else None
        totals[row['points']].append(club)
    ordered, position = [], 1
    for total in sorted(totals, reverse=True) if rules else list(totals):
        group = totals[total]
        boundaries = set(rules.get('decision_boundaries', [])) | set(decisive_positions) if rules else set()
        decisive = any(position <= boundary < position + len(group) - 1 for boundary in boundaries)
        playoff = bool(rules and final and any(position <= boundary < position + len(group) - 1
                       for boundary in rules.get('points_playoff_boundaries', [])))
        ranked = _rank(group, rows, games, rules, fair_play, final, decisive, flags) if rules else [sorted(group)]
        if playoff:
            flags.add('points_tie_playoff_required')
        for tied in ranked:
            for club in sorted(tied):
                row = rows[club]
                row['seeding_position'] = position if rules else None
                row['position'] = position if rules and not playoff else None
                if rules and len(tied) > 1:
                    row['flags'].append('shared_position')
                if playoff:
                    row['flags'].append('playoff_outcome_unavailable')
                ordered.append(row)
            position += len(tied)
    return {'version': VERSION, 'competition_id': competition_id, 'season_id': season_id,
            'effective_date': day, 'known_at': known_at, 'recorded_at': recorded_at,
            'knowledge_mode': context['knowledge_mode'], 'final': final, 'rules': rules,
            'rules_hash': hashlib.sha256(canonical_json(rules).encode()).hexdigest() if rules else None,
            'matches_counted': len(games), 'excluded_fixtures': excluded,
            'rows': ordered, 'flags': sorted(flags), 'evidence': evidence,
            'decisive_positions': sorted(decisive_positions)}


def publish_standings(config, table):
    identifier = hashlib.sha256(canonical_json(table).encode()).hexdigest()[:24]
    derived = config.derived_directory / 'standings' / (identifier + '.json')
    output = config.reports_directory / 'standings' / identifier
    write_json(derived, table)
    output.mkdir(parents=True, exist_ok=True)
    columns = ['position', 'club', 'played', 'wins', 'draws', 'losses', 'goals_for', 'goals_against',
               'goal_difference', 'goals_before_halftime', 'goals_after_halftime', 'conceded_before_halftime',
               'conceded_after_halftime', 'home_goals', 'away_goals', 'earned_points', 'points_adjustment', 'points',
               'home_points', 'away_points', 'points_per_game', 'goals_for_per_game', 'goals_against_per_game']
    with (output / 'standings.csv').open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(table['rows'])
    write_json(output / 'metadata.json', {'snapshot': str(derived), 'snapshot_id': identifier,
               'flags': table['flags'], 'effective_date': table['effective_date']})
    return {'snapshot': str(derived), 'csv': str(output / 'standings.csv'), 'flags': table['flags']}


def import_adjustments(store, path):
    """Promote reviewed declarations as dated, versioned canonical events."""
    raw = Path(path).read_bytes()
    document = json.loads(raw)
    with store.transaction():
        for row in document['events']:
            reference = row['reference']
            if not isinstance(reference, str) or not reference.startswith('https://'):
                raise DataError('Adjustment declarations require a source URL')
            if row['event_type'] not in ('points_adjustment', 'standings_review', 'fair_play_score'):
                raise DataError('Unsupported standings event')
            details = row['details']
            if not isinstance(details, dict) or not details.get('competition_id') or not details.get('season_id'):
                raise DataError('Standings events require competition and season IDs')
            season = store.current('season', details['season_id'])
            if season is None or season['competition_id'] != details['competition_id']:
                raise DataError('Standings event season is unavailable')
            if row['event_type'] == 'points_adjustment' and (type(details.get('points')) is not int or not row.get('club_id')):
                raise DataError('Point adjustments must have a club and integer delta')
            if row['event_type'] == 'fair_play_score' and (type(details.get('penalty')) is not int
                    or details['penalty'] < 0 or not row.get('club_id')):
                raise DataError('Fair-play scores must have a club and nonnegative integer penalty')
            if row['event_type'] in ('standings_review', 'fair_play_score'):
                iso_date(details.get('covers_through'))
            store.put('event', {'id': row['id'], 'club_id': row.get('club_id'), 'event_type': row['event_type'],
                      'occurred_date': row['effective_date'], 'timestamp_precision': 'date_only', 'details_json': details},
                      {'provider': 'reviewed-rules', 'source': reference,
                       'sha256': hashlib.sha256(raw).hexdigest(), 'declaration': str(Path(path).resolve())},
                      event_at=row['effective_date'], first_known_at=row.get('first_known_at'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--competition', required=True)
    parser.add_argument('--season', type=int, required=True, help='Season start year')
    parser.add_argument('--as-of', required=True, help='Inclusive match/event date cutoff')
    parser.add_argument('--known-at', help='Information availability cutoff (UTC timestamp)')
    parser.add_argument('--recorded-at', help='Canonical recording cutoff (UTC timestamp)')
    parser.add_argument('--rules', type=Path, default=DEFAULT_RULES)
    parser.add_argument('--final', action='store_true')
    parser.add_argument('--decisive-position', type=int, action='append', default=[], help='Additional final qualification boundary')
    parser.add_argument('--adjustments', type=Path, help='Explicitly import reviewed points/fair-play events')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            if args.adjustments:
                import_adjustments(store, args.adjustments)
            table = calculate_standings(store, args.competition, args.season, args.as_of,
                    rules_path=args.rules, known_at=args.known_at, recorded_at=args.recorded_at,
                    final=args.final, decisive_positions=args.decisive_position)
        print(json.dumps(publish_standings(config, table), indent=2))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f'Standings error: {exc}\n')


if __name__ == '__main__':
    main()
