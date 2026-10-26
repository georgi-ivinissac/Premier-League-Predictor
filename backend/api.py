"""Read-only application API for the browser service."""

import json
import re
from datetime import date, datetime, timezone

from backend.analytics import rating_changes
from backend.historical import relations_as_of, snapshots
from backend.profiles import manager_profile, player_profile, team_profile
from backend.ratings import active_squad, player_rating, team_rating
from backend.recruitment import player_fit, rank_transfers
from backend.standings import calculate_standings
from backend.temporal import DataError, iso_date, utc_timestamp
from backend.valuations import player_values


DEFAULT_LIMIT = 100
MAX_LIMIT = 500


class NotFoundError(Exception):
    """The requested API resource is not present in the selected data view."""


def _rows(store, kind, known_at=None, recorded_at=None, **filters):
    if known_at is not None or recorded_at is not None:
        return list(snapshots(store, kind, known_at, recorded_at, **filters))
    table = store._table(kind)
    if any(key not in store.columns[kind] for key in filters):
        raise DataError('Unsupported canonical query filter')
    where = ' WHERE ' + ' AND '.join(f'{key}=?' for key in filters) if filters else ''
    rows = store.connection.execute(
        f'SELECT * FROM {table}{where} ORDER BY id', tuple(filters.values()))
    output = []
    for row in rows:
        data = {key: json.loads(value) if key.endswith('_json') and value is not None else value
                for key, value in dict(row).items()}
        output.append({'entity_kind': kind, 'entity_id': data['id'], 'data': data})
    return output


def _date(params):
    return iso_date(params.get('as_of') or date.today().isoformat())


def _cutoff(params, day):
    cutoff = utc_timestamp(params.get('known_at') or
                           datetime.now(timezone.utc).isoformat())
    if cutoff[:10] > day:
        raise DataError('Knowledge cutoff cannot follow the requested date')
    return cutoff


class FootballApi:
    """Query canonical and derived records without mutating the data store."""

    def __init__(self, store):
        self.store = store

    @staticmethod
    def _limit(params):
        try:
            limit = int(params.get('limit', DEFAULT_LIMIT))
        except (TypeError, ValueError) as exc:
            raise DataError('limit must be an integer') from exc
        if not 1 <= limit <= MAX_LIMIT:
            raise DataError(f'limit must be between 1 and {MAX_LIMIT}')
        return limit

    def competitions(self, params):
        records = _rows(self.store, 'competition', params.get('known_at'),
                        params.get('recorded_at'))
        return [row['data'] for row in records]

    def browser_catalog(self, params):
        return {
            'competitions': self.competitions(params),
            'competition_coverage': self.competition_coverage(params),
            'clubs': self.clubs(params),
            'players': self.players(params),
            'managers': self.managers(params),
        }

    def competition_coverage(self, params):
        competitions = self.competitions(params)
        seasons = _rows(self.store, 'season', params.get('known_at'), params.get('recorded_at'))
        fixtures = _rows(self.store, 'fixture', params.get('known_at'), params.get('recorded_at'))
        personnel = _rows(self.store, 'personnel_coverage', params.get('known_at'),
                          params.get('recorded_at'))
        season_by_id = {row['data']['id']: row['data'] for row in seasons}
        output = []
        for competition in competitions:
            records = [row['data'] for row in fixtures
                       if row['data']['competition_id'] == competition['id']]
            years = sorted(season_by_id[row['season_id']]['start_year'] for row in records
                           if row['season_id'] in season_by_id)
            covered_personnel = [row['data'] for row in personnel
                                 if row['data']['competition_id'] == competition['id']]
            output.append({
                'competition_id': competition['id'],
                'season_count': len(set(years)),
                'first_season_start': min(years) if years else None,
                'last_season_start': max(years) if years else None,
                'fixture_count': len(records),
                'first_fixture_date': min(
                    (row.get('actual_date') or row.get('scheduled_date') for row in records
                     if row.get('actual_date') or row.get('scheduled_date')), default=None),
                'last_fixture_date': max(
                    (row.get('actual_date') or row.get('scheduled_date') for row in records
                     if row.get('actual_date') or row.get('scheduled_date')), default=None),
                'personnel_coverage': covered_personnel,
                'coverage_limit_semantics': 'Observed canonical data only; configured provider capability is not inferred.',
            })
        return output

    def seasons(self, params):
        filters = {}
        if params.get('competition_id'):
            filters['competition_id'] = params['competition_id']
        return [row['data'] for row in _rows(
            self.store, 'season', params.get('known_at'), params.get('recorded_at'), **filters)]

    def clubs(self, params):
        return [row['data'] for row in _rows(
            self.store, 'club', params.get('known_at'), params.get('recorded_at'))]

    def players(self, params):
        return [row['data'] for row in _rows(
            self.store, 'player', params.get('known_at'), params.get('recorded_at'))]

    def managers(self, params):
        return [row['data'] for row in _rows(
            self.store, 'manager', params.get('known_at'), params.get('recorded_at'))]

    def manager_tenures(self, params):
        filters = {}
        if params.get('manager_id'):
            filters['manager_id'] = params['manager_id']
        if params.get('club_id'):
            filters['club_id'] = params['club_id']
        rows = _rows(self.store, 'manager_tenure', params.get('known_at'),
                     params.get('recorded_at'), **filters)
        rows.sort(key=lambda row: (row['data']['effective_from'], row['data']['id']))
        return [row['data'] for row in rows]

    def fixtures(self, params):
        filters = {}
        if params.get('status') and params['status'] not in (
                'scheduled', 'postponed', 'in_progress', 'completed', 'cancelled',
                'abandoned', 'upcoming', 'historical'):
            raise DataError('Unsupported fixture status')
        for name in ('competition_id', 'season_id', 'status'):
            if params.get(name):
                if name != 'status' or params[name] not in ('upcoming', 'historical'):
                    filters[name] = params[name]
        all_fixtures = _rows(self.store, 'fixture', params.get('known_at'),
                             params.get('recorded_at'), **filters)
        results = {row['data']['fixture_id']: row['data'] for row in _rows(
            self.store, 'result', params.get('known_at'), params.get('recorded_at'))}
        forecasts = {}
        for row in _rows(self.store, 'prediction', params.get('known_at'), params.get('recorded_at')):
            data = row['data']
            previous = forecasts.get(data['fixture_id'])
            if previous is None or data['forecast_at'] > previous['forecast_at']:
                forecasts[data['fixture_id']] = data
        tenures = _rows(self.store, 'manager_tenure', params.get('known_at'),
                        params.get('recorded_at')) if params.get('manager_id') or params.get('tenure_id') else []
        conditions = _rows(self.store, 'condition_observation', params.get('known_at'),
                           params.get('recorded_at')) if params.get('condition') else []
        condition_fixtures = {
            row['data']['fixture_id'] for row in conditions
            if row['data']['category'] == params.get('condition')
        }

        limit = self._limit(params)
        items = []
        for row in all_fixtures:
            fixture = row['data']
            day = fixture.get('actual_date') or fixture.get('scheduled_date')
            if params.get('from') and (day is None or day < iso_date(params['from'])):
                continue
            if params.get('to') and (day is None or day > iso_date(params['to'])):
                continue
            if params.get('club_id') and params['club_id'] not in (
                    fixture['home_club_id'], fixture['away_club_id']):
                continue
            if params.get('manager_id') or params.get('tenure_id'):
                manager_matches = []
                for tenure_row in tenures:
                    tenure = tenure_row['data']
                    if params.get('manager_id') and tenure['manager_id'] != params['manager_id']:
                        continue
                    if params.get('tenure_id') and tenure['id'] != params['tenure_id']:
                        continue
                    if tenure['club_id'] not in (fixture['home_club_id'], fixture['away_club_id']):
                        continue
                    if not day or tenure['effective_from'] > day:
                        continue
                    if tenure['effective_to'] and day >= tenure['effective_to']:
                        continue
                    manager_matches.append(tenure)
                if not manager_matches:
                    continue
            if params.get('condition') and fixture['id'] not in condition_fixtures:
                continue
            if params.get('status') == 'upcoming' and fixture['status'] not in ('scheduled', 'postponed'):
                continue
            if params.get('status') == 'historical' and fixture['status'] != 'completed':
                continue
            competition = self.store.get('competition', fixture['competition_id'],
                                         known_at=params.get('known_at'),
                                         recorded_at=params.get('recorded_at'))
            season = self.store.get('season', fixture['season_id'],
                                    known_at=params.get('known_at'),
                                    recorded_at=params.get('recorded_at'))
            home = self.store.get('club', fixture['home_club_id'],
                                  known_at=params.get('known_at'), recorded_at=params.get('recorded_at'))
            away = self.store.get('club', fixture['away_club_id'],
                                  known_at=params.get('known_at'), recorded_at=params.get('recorded_at'))
            items.append({
                'fixture': fixture,
                'kickoff': self._kickoff(fixture),
                'competition': competition['data'] if competition else None,
                'season': season['data'] if season else None,
                'home': home['data'] if home else None,
                'away': away['data'] if away else None,
                'result': results.get(fixture['id']),
                'forecast': forecasts.get(fixture['id']),
            })
        items.sort(key=lambda item: (
            item['fixture'].get('scheduled_utc') or item['fixture'].get('actual_utc')
            or item['fixture'].get('scheduled_date') or item['fixture'].get('actual_date') or '',
            item['fixture']['id']))
        if params.get('status') == 'historical':
            items.reverse()
        items = items[:limit]
        for item in items:
            fixture_id = item['fixture']['id']
            source_records = [('fixture', fixture_id)]
            if item['result']:
                source_records.append(('result', item['result']['id']))
            if item['forecast']:
                source_records.append(('prediction', item['forecast']['id']))
            sources = []
            for kind, identifier in source_records:
                record = self.store.get(kind, identifier, known_at=params.get('known_at'),
                                        recorded_at=params.get('recorded_at'))
                if record:
                    sources.append(self._source_metadata(kind, record))
            forecast = item['forecast']
            explanation = forecast.get('explanation_json', {}) if forecast else {}
            semantics = (explanation.get('confidence_method')
                         or explanation.get('context', {}).get('confidence_method')
                         or 'Forecast confidence semantics unavailable')
            coverage_flags = []
            if not forecast:
                coverage_flags.append('saved_forecast_unavailable')
            if not item['result']:
                coverage_flags.append('result_unavailable')
            item['evidence'] = {
                'sources': sources,
                'confidence': {'value': forecast.get('confidence'), 'semantics': semantics}
                if forecast else None,
                'coverage': {'status': 'partial' if coverage_flags else 'available',
                             'flags': coverage_flags},
            }
        return items

    @staticmethod
    def _source_metadata(kind, record):
        provenance = record.get('provenance', {})
        return {
            'record_kind': kind,
            'record_id': record['entity_id'],
            'revision': record.get('version'),
            'provider': provenance.get('provider'),
            'source': provenance.get('source'),
            'observed_at': record.get('observed_at'),
            'first_known_at': record.get('first_known_at') or record.get('observed_at'),
            'recorded_at': record.get('recorded_at'),
            'retrieved_at': provenance.get('retrieved_at'),
            'content_hash': record.get('content_hash'),
        }

    @staticmethod
    def _kickoff(fixture):
        prefix = 'actual' if fixture['status'] == 'completed' and fixture.get('actual_date') else 'scheduled'
        day = fixture.get(prefix + '_date')
        instant = fixture.get(prefix + '_utc')
        precision = fixture.get(prefix + '_precision')
        if instant:
            return {'status': 'known', 'instant_utc': instant, 'date': day,
                    'precision': precision}
        if day and precision == 'date_only':
            return {'status': 'date_only', 'date': day, 'precision': precision,
                    'flag': 'kickoff_time_unavailable'}
        return {'status': 'unknown', 'date': day, 'precision': precision,
                'flag': 'kickoff_time_not_verified'}

    def forecasts(self, params):
        fixtures = {row['data']['id']: row['data'] for row in _rows(
            self.store, 'fixture', params.get('known_at'), params.get('recorded_at'))}
        results = {row['data']['fixture_id']: row['data'] for row in _rows(
            self.store, 'result', params.get('known_at'), params.get('recorded_at'))}
        forecasts = _rows(self.store, 'prediction', params.get('known_at'), params.get('recorded_at'))
        if params.get('fixture_id'):
            forecasts = [row for row in forecasts if row['data']['fixture_id'] == params['fixture_id']]
        rows = []
        for row in forecasts:
            data = row['data']
            fixture = fixtures.get(data['fixture_id'])
            rows.append({'forecast': data, 'fixture': fixture,
                         'result': results.get(data['fixture_id'])})
        rows.sort(key=lambda item: (item['forecast']['forecast_at'], item['forecast']['id']), reverse=True)
        return rows[:self._limit(params)]

    def standings(self, params):
        if not params.get('competition_id') or not params.get('season_start'):
            raise DataError('competition_id and season_start are required')
        try:
            season_start = int(params['season_start'])
        except ValueError as exc:
            raise DataError('season_start must be an integer') from exc
        day = _date(params)
        cutoff = _cutoff(params, day)
        return calculate_standings(
            self.store, params['competition_id'], season_start, day,
            known_at=cutoff, recorded_at=params.get('recorded_at'),
            final=params.get('final') == 'true')

    def club(self, club_id, view, params):
        day = _date(params)
        cutoff = _cutoff(params, day)
        known, recorded = cutoff, params.get('recorded_at')
        club = self.store.get('club', club_id, known_at=known, recorded_at=recorded)
        if club is None:
            raise NotFoundError(f'Unknown club: {club_id}')
        if view == 'history':
            memberships = [row for row in _rows(
                self.store, 'club_membership', known, recorded, club_id=club_id)
                if row['data']['effective_from'] <= day]
            memberships.sort(key=lambda row: (row['data']['effective_from'],
                                               row['data']['competition_id']))
            fixtures = self.fixtures(dict(params, club_id=club_id, limit=str(MAX_LIMIT)))
            return {'club': club['data'], 'memberships': [row['data'] for row in memberships],
                    'fixtures': fixtures,
                    'flags': ([] if memberships else ['competition_membership_unavailable'])
                    + (['fixture_history_limited'] if len(fixtures) == MAX_LIMIT else [])}
        if view == 'squad':
            squad = active_squad(self.store, club_id, day, known, recorded)
            average = team_rating(self.store, club_id, day, known, recorded)
            ratings_by_player = {item['player_id']: item
                                 for item in average['full_squad']['members']}
            members = []
            for player_id in squad['player_ids']:
                player = self.store.get('player', player_id, known_at=known, recorded_at=recorded)
                members.append({'player': player['data'] if player else None,
                                'rating': ratings_by_player.get(player_id)})
            return {'club': club['data'], 'squad': squad, 'members': members, 'ratings': average}
        if view == 'manager-history':
            tenures = _rows(self.store, 'manager_tenure', known, recorded, club_id=club_id)
            tenures = [row for row in tenures if row['data']['effective_from'] <= day]
            history = []
            for row in tenures:
                tenure = row['data']
                manager = self.store.get('manager', tenure['manager_id'], known_at=known,
                                         recorded_at=recorded)
                history.append({'tenure': tenure, 'manager': manager['data'] if manager else None})
            history.sort(key=lambda item: item['tenure']['effective_from'])
            active = [item for item in history
                      if item['tenure']['effective_from'] <= day
                      and (not item['tenure']['effective_to'] or day < item['tenure']['effective_to'])]
            profiles = [manager_profile(self.store, item['tenure']['manager_id'], day, known, recorded)
                        for item in active if item['tenure']['role'] == 'manager']
            return {'club': club['data'], 'manager_history': history, 'current_styles': profiles,
                    'flags': [] if history else ['manager_tenure_unavailable']}
        if view == 'conditions':
            return self._club_conditions(club_id, day, known, recorded)
        if view == 'tactical-matchup':
            opponent = params.get('opponent_id')
            if not opponent:
                raise DataError('opponent_id is required')
            opponent_record = self.store.get('club', opponent, known_at=known, recorded_at=recorded)
            if opponent_record is None:
                raise NotFoundError(f'Unknown opponent club: {opponent}')
            own_profile = team_profile(self.store, club_id, day, known, recorded)
            opposition_profile = team_profile(self.store, opponent, day, known, recorded)
            attributes = {}
            for name in sorted(set(own_profile['attributes']) | set(opposition_profile['attributes'])):
                own = own_profile['attributes'].get(name)
                other = opposition_profile['attributes'].get(name)
                attributes[name] = {'club': own, 'opponent': other,
                                     'difference': own - other if own is not None and other is not None else None}
            return {'club': club['data'], 'opponent': opponent_record['data'],
                    'effective_date': day, 'club_profile': own_profile,
                    'opponent_profile': opposition_profile, 'matchup': attributes,
                    'flags': sorted(set(own_profile['flags'] + opposition_profile['flags']))}
        if view == 'transfers':
            manager_id = params.get('manager_id')
            if not manager_id:
                active = relations_as_of(self.store, 'manager_tenure', day, known, recorded,
                                         club_id=club_id, role='manager')
                if len(active) != 1:
                    raise DataError('Supply manager_id when the club has no unique active manager')
                manager_id = active[0]['data']['manager_id']
            candidates = [value for value in params.get('candidate_ids', '').split(',') if value]
            if not candidates:
                candidates = sorted({row['data']['subject_id'] for row in _rows(
                    self.store, 'recruitment_input', known, recorded, kind='candidate')})
            if not candidates:
                return {'club_id': club_id, 'manager_id': manager_id, 'candidates': [],
                        'flags': ['candidate_pool_unavailable']}
            result = rank_transfers(self.store, club_id, manager_id, candidates, day, known, recorded)
            return result
        raise NotFoundError('Unknown club view')

    def _club_conditions(self, club_id, day, known, recorded):
        from backend.conditions import condition_statistics

        fixture_rows = _rows(self.store, 'fixture', known, recorded)
        result_by_fixture = {row['data']['fixture_id']: row['data'] for row in _rows(
            self.store, 'result', known, recorded)}
        observations = {}
        for row in _rows(self.store, 'condition_observation', known, recorded):
            observations.setdefault(row['data']['fixture_id'], []).append(row['data'])
        rows = []
        for fixture_row in fixture_rows:
            fixture = fixture_row['data']
            fixture_day = fixture.get('actual_date') or fixture.get('scheduled_date')
            result = result_by_fixture.get(fixture['id'])
            if (fixture['status'] != 'completed' or not result or not fixture_day
                    or fixture_day > day or club_id not in (fixture['home_club_id'], fixture['away_club_id'])):
                continue
            condition_values = {}
            for item in observations.get(fixture['id'], []):
                condition_values[item['category']] = item['metrics_json']
            rows.append({'fixture_id': fixture['id'], 'date': fixture_day,
                         'home': fixture['home_club_id'], 'away': fixture['away_club_id'],
                         'home_goals': result['regular_home_goals'],
                         'away_goals': result['regular_away_goals'],
                         'conditions': condition_values})
        overall = condition_statistics(rows, club_id=club_id)
        reports = {}
        condition_keys = sorted({key for row in rows for key in row['conditions']})
        for key in condition_keys:
            observed_values = sorted({str(row['conditions'][key]) for row in rows if key in row['conditions']})
            reports[key] = {'observed_values': observed_values,
                            'statistics': {value: condition_statistics(
                                rows, club_id=club_id, conditions={key: next(
                                    row['conditions'][key] for row in rows if key in row['conditions']
                                    and str(row['conditions'][key]) == value)})
                                for value in observed_values}}
        return {'club_id': club_id, 'through': day, 'overall': overall, 'by_condition': reports,
                'flags': ['condition_observations_unavailable'] if not condition_keys else []}

    def player(self, player_id, view, params):
        day = _date(params)
        cutoff = _cutoff(params, day)
        known, recorded = cutoff, params.get('recorded_at')
        player = self.store.get('player', player_id, known_at=known, recorded_at=recorded)
        if player is None:
            raise NotFoundError(f'Unknown player: {player_id}')
        if view == 'profile':
            return {'player': player['data'],
                    'profile': player_profile(self.store, player_id, day, known, recorded)}
        if view == 'ratings':
            ratings = [row for row in _rows(
                self.store, 'rating', known, recorded, subject_kind='player', subject_id=player_id)
                if row['data']['effective_date'] <= day]
            ratings.sort(key=lambda row: (row['data']['effective_date'], row['data']['methodology_version']))
            return {'player': player['data'], 'history': [row['data'] for row in ratings],
                    'flags': [] if ratings else ['rating_history_unavailable']}
        if view == 'suitability':
            manager_id = params.get('manager_id')
            if not manager_id:
                raise DataError('manager_id is required')
            manager = self.store.get('manager', manager_id, known_at=known, recorded_at=recorded)
            if manager is None:
                raise NotFoundError(f'Unknown manager: {manager_id}')
            return {'player': player['data'],
                    'suitability': player_fit(self.store, manager_id, player_id, day, known, recorded)}
        if view == 'history':
            registrations = [row for row in _rows(
                self.store, 'squad_membership', known, recorded, player_id=player_id)
                if row['data']['effective_from'] <= day]
            transfers = [row for row in _rows(
                self.store, 'transfer', known, recorded, player_id=player_id)
                if row['data']['effective_date'] <= day]
            clubs = {row['data']['id']: row['data'] for row in _rows(
                self.store, 'club', known, recorded)}
            memberships = [{'membership': row['data'],
                            'club': clubs.get(row['data']['club_id'])}
                           for row in registrations]
            memberships.sort(key=lambda row: row['membership']['effective_from'])
            transfer_rows = sorted((row['data'] for row in transfers),
                                   key=lambda row: row['effective_date'])
            return {'player': player['data'], 'club_history': memberships, 'transfers': transfer_rows,
                    'flags': [] if memberships or transfers else ['club_history_unavailable']}
        if view == 'valuations':
            values = player_values(self.store, player_id, day, known, recorded)
            history = [row['data'] for row in _rows(
                self.store, 'valuation', known, recorded, player_id=player_id)
                if row['data']['effective_date'] <= day]
            history.sort(key=lambda row: (row['effective_date'], row['kind']))
            return {'player': player['data'], 'values': values, 'history': history,
                    'flags': [] if history else ['valuation_history_unavailable']}
        raise NotFoundError('Unknown player view')

    def analytics(self, params):
        kind = params.get('kind')
        day = _date(params)
        cutoff = _cutoff(params, day)
        if kind == 'ratings':
            return rating_changes(self.store, day, known_at=cutoff,
                                  recorded_at=params.get('recorded_at'))
        if kind == 'standings':
            return self.standings(params)
        if kind == 'coverage':
            coverage = [row['data'] for row in _rows(
                self.store, 'personnel_coverage', cutoff, params.get('recorded_at'))
                if row['data']['effective_from'] <= day < row['data']['effective_to']]
            return {'as_of': day, 'personnel_coverage': coverage,
                    'flags': [] if coverage else ['personnel_coverage_unavailable']}
        raise DataError('analytics kind must be standings, ratings, or coverage')

    def profile(self, params):
        kind, subject_id = params.get('kind'), params.get('subject_id')
        if kind not in ('player', 'club', 'manager') or not subject_id:
            raise DataError('kind and subject_id are required; kind must be player, club, or manager')
        day = _date(params)
        cutoff = _cutoff(params, day)
        functions = {'player': player_profile, 'club': team_profile, 'manager': manager_profile}
        record = self.store.get(kind, subject_id, known_at=cutoff, recorded_at=params.get('recorded_at'))
        if record is None:
            raise NotFoundError(f'Unknown {kind}: {subject_id}')
        return {'subject': record['data'],
                'profile': functions[kind](self.store, subject_id, day, cutoff,
                                           params.get('recorded_at'))}

    def ratings(self, params):
        kind, subject_id = params.get('kind'), params.get('subject_id')
        if kind not in ('player', 'club') or not subject_id:
            raise DataError('kind and subject_id are required; kind must be player or club')
        day = _date(params)
        cutoff = _cutoff(params, day)
        if kind == 'club':
            return team_rating(self.store, subject_id, day, cutoff, params.get('recorded_at'))
        record = self.store.get('player', subject_id, known_at=cutoff, recorded_at=params.get('recorded_at'))
        if record is None:
            raise NotFoundError(f'Unknown player: {subject_id}')
        history = [row['data'] for row in _rows(
            self.store, 'rating', cutoff, params.get('recorded_at'),
            subject_kind='player', subject_id=subject_id)
            if row['data']['effective_date'] <= day]
        history.sort(key=lambda row: (row['effective_date'], row['methodology_version']))
        current = player_rating(self.store, subject_id, day, cutoff, params.get('recorded_at'))
        return {'player': record['data'], 'current': current, 'history': history,
                'flags': [] if history else ['saved_rating_history_unavailable']}

    def recruitment(self, params):
        club_id = params.get('club_id')
        if not club_id:
            raise DataError('club_id is required')
        return self.club(club_id, 'transfers', params)

    def valuations(self, params):
        player_id = params.get('player_id')
        if not player_id:
            raise DataError('player_id is required')
        day = _date(params)
        cutoff = _cutoff(params, day)
        player = self.store.get('player', player_id, known_at=cutoff, recorded_at=params.get('recorded_at'))
        if player is None:
            raise NotFoundError(f'Unknown player: {player_id}')
        return {'player': player['data'],
                'values': player_values(self.store, player_id, day, cutoff,
                                        params.get('recorded_at')),
                'history': [row['data'] for row in _rows(
                    self.store, 'valuation', cutoff, params.get('recorded_at'),
                    player_id=player_id) if row['data']['effective_date'] <= day]}

    def get(self, path, params):
        if path == '/api/browser-catalog':
            return self.browser_catalog(params)
        if path == '/api/competitions':
            return self.competitions(params)
        if path == '/api/competition-coverage':
            return self.competition_coverage(params)
        if path == '/api/seasons':
            return self.seasons(params)
        if path == '/api/clubs':
            return self.clubs(params)
        if path == '/api/players':
            return self.players(params)
        if path == '/api/managers':
            return self.managers(params)
        if path == '/api/manager-tenures':
            return self.manager_tenures(params)
        if path == '/api/fixtures':
            return self.fixtures(params)
        if path == '/api/forecasts':
            return self.forecasts(params)
        if path == '/api/standings':
            return self.standings(params)
        if path == '/api/analytics':
            return self.analytics(params)
        if path == '/api/profiles':
            return self.profile(params)
        if path == '/api/ratings':
            return self.ratings(params)
        if path == '/api/recruitment':
            return self.recruitment(params)
        if path == '/api/valuations':
            return self.valuations(params)
        match = re.fullmatch(r'/api/clubs/([^/]+)/(history|squad|manager-history|conditions|tactical-matchup|transfers)', path)
        if match:
            return self.club(match.group(1), match.group(2), params)
        match = re.fullmatch(r'/api/players/([^/]+)/(profile|ratings|suitability|history|valuations)', path)
        if match:
            return self.player(match.group(1), match.group(2), params)
        raise NotFoundError('API endpoint not found')
