"""Results-only features from eligible matches strictly before a forecast."""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from backend.canonical import CanonicalStore
from backend.config import DEFAULT_SETTINGS, load_config
from backend.historical import matches_as_of
from backend.standings import KNOCKOUT
from backend.temporal import DataError, utc_timestamp


VERSION = 'results-features-v1'


def _recent(history, club_id, window, venue=None, exclude_opponent=None):
    selected = []
    for match in history:
        fixture = match['fixture']['data']
        home = fixture['home_club_id'] == club_id
        away = fixture['away_club_id'] == club_id
        if not (home or away):
            continue
        opponent = fixture['away_club_id'] if home else fixture['home_club_id']
        if opponent == exclude_opponent:
            continue
        if venue is not None and (fixture['neutral_site'] == 1 or (venue == 'home') != home):
            continue
        selected.append(match)
    return selected[-window:]


def _form(matches, club_id, window):
    outcomes, evidence = [], []
    for match in matches:
        fixture, result = match['fixture'], match['result']
        score = result['data']
        home = fixture['data']['home_club_id'] == club_id
        gf = score['regular_home_goals' if home else 'regular_away_goals']
        ga = score['regular_away_goals' if home else 'regular_home_goals']
        outcomes.append('W' if gf > ga else 'L' if gf < ga else 'D')
        evidence.append({'fixture_id': fixture['entity_id'], 'fixture_version': fixture['version'],
                         'result_id': result['entity_id'], 'result_version': result['version'],
                         'played_date': fixture['data']['actual_date']})
    count = len(outcomes)
    wins, draws, losses = (outcomes.count(value) for value in ('W', 'D', 'L'))
    points = 3 * wins + draws
    flags = ['history_unavailable'] if not count else ['short_window'] if count < window else []
    days = [row['played_date'] for row in evidence]
    if len(set(days)) != len(days):
        flags.append('same_day_order_unverified')
    return {'sample_size': count, 'requested_window': window, 'outcomes_oldest_first': ''.join(outcomes),
            'wins': wins, 'draws': draws, 'losses': losses, 'win_rate': wins / count if count else None,
            'draw_rate': draws / count if count else None, 'loss_rate': losses / count if count else None,
            'form_points_3_1_0': points, 'form_points_per_game': points / count if count else None,
            'evidence': evidence, 'flags': flags}


def _venue_features(history, club_id, window):
    home = _recent(history, club_id, window, venue='home')
    away = _recent(history, club_id, window, venue='away')
    neutral_count = sum(match['fixture']['data']['neutral_site'] == 1 for match in history
                        if club_id in (match['fixture']['data']['home_club_id'], match['fixture']['data']['away_club_id']))
    flags = ['neutral_matches_excluded'] if neutral_count else []
    if any(match['fixture']['data']['neutral_site'] is None for match in home + away):
        flags.append('neutral_site_unverified')
    home_block, away_block = _form(home, club_id, window), _form(away, club_id, window)
    home_block['goals'] = _goals(home, club_id, window)
    away_block['goals'] = _goals(away, club_id, window)
    return {'home': home_block, 'away': away_block,
            'basis': 'fixture_designation', 'neutral_matches_excluded': neutral_count, 'flags': flags}


def _goals(matches, club_id, window):
    goals, halves = [], []
    for match in matches:
        home = match['fixture']['data']['home_club_id'] == club_id
        score = match['result']['data']
        own, other = ('home', 'away') if home else ('away', 'home')
        gf, ga = score['regular_' + own + '_goals'], score['regular_' + other + '_goals']
        goals.append((gf, ga))
        hf, ha = score['halftime_' + own + '_goals'], score['halftime_' + other + '_goals']
        if hf is not None and ha is not None:
            halves.append((hf, ha, gf - hf, ga - ha))
    count = len(goals)
    gf, ga = sum(row[0] for row in goals), sum(row[1] for row in goals)
    form = _form(matches, club_id, window)
    flags = list(form['flags'])
    if len(halves) < count:
        flags.append('halftime_unavailable')
    complete_half = bool(count and len(halves) == count)
    return {'sample_size': count, 'requested_window': window, 'goals_for': gf, 'goals_against': ga,
            'goal_difference': gf - ga, 'goals_for_per_game': gf / count if count else None,
            'goals_against_per_game': ga / count if count else None,
            'goal_difference_per_game': (gf - ga) / count if count else None,
            'clean_sheet_rate': sum(against == 0 for _, against in goals) / count if count else None,
            'failed_to_score_rate': sum(scored == 0 for scored, _ in goals) / count if count else None,
            'both_teams_scored_rate': sum(scored > 0 and against > 0 for scored, against in goals) / count if count else None,
            'over_2_5_goals_rate': sum(scored + against > 2 for scored, against in goals) / count if count else None,
            'halftime_sample_size': len(halves),
            'first_half_goals_for_per_game': sum(row[0] for row in halves) / count if complete_half else None,
            'first_half_goals_against_per_game': sum(row[1] for row in halves) / count if complete_half else None,
            'second_half_goals_for_per_game': sum(row[2] for row in halves) / count if complete_half else None,
            'second_half_goals_against_per_game': sum(row[3] for row in halves) / count if complete_half else None,
            'evidence': form['evidence'], 'flags': flags}


def _opposition(history, recent, club_id, target_opponent, window):
    """Strength proxies at this forecast cutoff, excluding subject-club games."""
    opponents, meetings = {}, {}
    for match in recent:
        fixture = match['fixture']['data']
        opponent = fixture['away_club_id'] if fixture['home_club_id'] == club_id else fixture['home_club_id']
        meetings[opponent] = meetings.get(opponent, 0) + 1
    for opponent in sorted(set(meetings) | {target_opponent}):
        matches = _recent(history, opponent, window, exclude_opponent=club_id)
        opponents[opponent] = {'club_id': opponent, 'excluded_opponent': club_id,
                               'form': _form(matches, opponent, window), 'goals': _goals(matches, opponent, window)}
    count = len(recent)
    covered = sum(meetings[opponent] for opponent in meetings if opponents[opponent]['form']['sample_size'])
    complete = bool(count and covered == count)
    ppg = (sum(opponents[opponent]['form']['form_points_per_game'] * meetings[opponent]
               for opponent in meetings) / count) if complete else None
    gd = (sum(opponents[opponent]['goals']['goal_difference_per_game'] * meetings[opponent]
              for opponent in meetings) / count) if complete else None
    target_ppg = opponents[target_opponent]['form']['form_points_per_game']
    flags = []
    if not count:
        flags.append('recent_opposition_unavailable')
    elif covered != count:
        flags.append('recent_opposition_coverage_incomplete')
    if target_ppg is None:
        flags.append('target_opponent_history_unavailable')
    if any(0 < opponent['form']['sample_size'] < window for opponent in opponents.values()):
        flags.append('short_opponent_window')
    return {'method': 'prior_league_form_excluding_subject_v1', 'strength_as_of': 'forecast_cutoff',
            'target_opponent': opponents[target_opponent],
            'recent_opponents': [{**opponents[opponent], 'meetings_in_form_window': meetings[opponent]}
                                 for opponent in sorted(meetings)],
            'recent_encounters': count, 'covered_encounters': covered,
            'coverage_ratio': covered / count if count else None,
            'mean_recent_opponent_form_ppg': ppg, 'mean_recent_opponent_goal_difference_per_game': gd,
            'target_vs_recent_opposition_ppg_delta': target_ppg - ppg if target_ppg is not None and ppg is not None else None,
            'flags': flags}


def build_fixture_features(store, fixture_id, forecast_at, *, window=5, retrospective=False, recorded_at=None,
                           include_context=False):
    """Never include the target result, same-day results, or later matches."""
    if type(window) is not int or window < 1:
        raise DataError('Feature window must be a positive integer')
    if type(retrospective) is not bool:
        raise DataError('Retrospective mode must be boolean')
    forecast = utc_timestamp(forecast_at)
    recorded = utc_timestamp(recorded_at) if recorded_at is not None else None
    known = None if retrospective else forecast
    target = store.get('fixture', fixture_id, known_at=known, recorded_at=recorded)
    if target is None:
        raise DataError('Target fixture unavailable at the information cutoff; retrospective reconstruction must be explicit')
    fixture = target['data']
    competition = store.get('competition', fixture['competition_id'], known_at=known, recorded_at=recorded)
    if competition is None or (not include_context and competition['data']['competition_type'] != 'league'):
        raise DataError('Results features require an eligible league competition')
    scheduled = fixture['scheduled_date']
    if scheduled is None:
        raise DataError('Target fixture needs an eligible scheduled date')
    if forecast[:10] > scheduled or (fixture['scheduled_utc'] and forecast >= fixture['scheduled_utc']):
        raise DataError('Forecast must precede the target kickoff/date')
    boundary = min(forecast[:10], scheduled)
    through = (date.fromisoformat(boundary) - timedelta(days=1)).isoformat()
    context = matches_as_of(store, through, competition_id=fixture['competition_id'], known_at=known, recorded_at=recorded)
    history, excluded = [], {}
    for match in context['matches']:
        data, score = match['fixture']['data'], match['result']
        reason = None
        if data['id'] == fixture_id:
            reason = 'target_fixture'
        elif score is None:
            reason = 'result_unavailable'
        elif score['data']['result_status'] != 'played':
            reason = 'awarded_result'
        elif not include_context and KNOCKOUT.search(data['round'] or ''):
            reason = 'knockout_round'
        elif not include_context and (score['data']['extra_home_goals'] is not None or score['data']['penalty_home_goals'] is not None):
            reason = 'nonleague_score_periods'
        elif data['actual_utc'] and data['actual_utc'] >= forecast:
            reason = 'kickoff_after_forecast'
        if reason:
            excluded[data['id']] = reason
        else:
            history.append(match)
    history.sort(key=lambda match: (match['fixture']['data']['actual_date'],
                                   match['fixture']['data']['actual_utc'] or '', match['fixture']['entity_id']))
    flags = set(context['flags'])
    if retrospective:
        flags.add('retrospective_sources_not_contemporary_evidence')
    if not fixture['scheduled_utc']:
        flags.add('target_kickoff_unverified')
    clubs = {}
    for side in ('home', 'away'):
        club_id = fixture[side + '_club_id']
        target_opponent = fixture['away_club_id' if side == 'home' else 'home_club_id']
        recent = _recent(history, club_id, window)
        clubs[side] = {'club_id': club_id, 'form': _form(recent, club_id, window),
                       'goals': _goals(recent, club_id, window),
                       'opposition': _opposition(history, recent, club_id, target_opponent, window),
                       'venue': _venue_features(history, club_id, window)}
    return {'version': VERSION, 'fixture_id': fixture_id, 'fixture_version': target['version'],
            'competition_id': fixture['competition_id'], 'competition_version': competition['version'],
            'season_id': fixture['season_id'],
            'forecast_at': forecast, 'known_at': known, 'recorded_at': recorded,
            'knowledge_mode': 'retrospective' if retrospective else 'contemporary',
            'history_through': through, 'same_day_policy': 'exclude', 'window': window,
            'clubs': clubs, 'excluded_fixtures': excluded, 'flags': sorted(flags)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--fixture', required=True)
    parser.add_argument('--forecast-at', required=True, help='Pre-match timestamp with UTC offset')
    parser.add_argument('--window', type=int, default=5)
    parser.add_argument('--retrospective', action='store_true', help='Explicitly use currently available historical sources')
    parser.add_argument('--recorded-at', help='Independent canonical recording cutoff')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        with CanonicalStore(args.database or config.canonical_directory / 'football.sqlite') as store:
            features = build_fixture_features(store, args.fixture, args.forecast_at, window=args.window,
                        retrospective=args.retrospective, recorded_at=args.recorded_at)
        print(json.dumps(features, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Feature error: {exc}\n')


if __name__ == '__main__':
    main()
