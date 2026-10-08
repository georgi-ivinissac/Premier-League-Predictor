"""Validate staged records against retained source rows before canonical writes."""

import hashlib
import json
import re
from datetime import date

from backend.canonical import canonical_json
from backend.dataset_import import club_identity, _digest
from backend.parsers import PARSER_VERSION
from backend.temporal import DataError, iso_date, utc_timestamp


class InvalidRecord(DataError):
    def __init__(self, code, message):
        self.code = code
        super().__init__(message)


def require(condition, code, message):
    if not condition:
        raise InvalidRecord(code, message)


def validate_match(config, match, sources, source_rows, run):
    require(isinstance(match, dict), 'record_shape', 'Match must be a JSON object')
    canonical_json(match)
    required = {'match_id', 'competition_id', 'season_start', 'date', 'provider', 'source', 'sha256',
                'source_row', 'parser_version', 'provenance', 'kickoff_local', 'result_status', 'retrieved_at'}
    for side in ('home', 'away'):
        required.update({side + suffix for suffix in ('_team', '_source_name', '_club_id', '_goals',
                       '_half_time_goals')})
    require(not required - match.keys(), 'missing_fields', 'Missing match fields: ' + ', '.join(sorted(required - match.keys())))
    for key in ('match_id', 'competition_id', 'provider', 'source', 'sha256'):
        require(isinstance(match[key], str) and bool(match[key].strip()), 'field_type', key + ' must be text')
    competition = config.competitions.get(match['competition_id'])
    require(competition is not None, 'competition_unknown', 'Competition is not registered')
    provider = config.providers.get(match['provider'])
    require(provider is not None and provider.enabled and provider.access_policy in ('public_domain', 'licensed'),
            'provider_policy', 'Provider is unknown, disabled, or not allowed')
    require(match['competition_id'] in provider.mappings, 'provider_mapping', 'Provider does not map this competition')
    require(type(match['season_start']) is int, 'season_type', 'Season start must be an integer')
    require(match['season_start'] in run['seasons'].get(match['competition_id'], []),
            'season_scope', 'Season is outside the staged import scope')
    match_date = date.fromisoformat(iso_date(match['date']))
    require(match_date.year in (match['season_start'], match['season_start'] + 1),
            'season_date', 'Match date is outside its season')
    require(config.historical.contains(match_date), 'historical_range', 'Match date is outside configured historical bounds')
    require(type(match['source_row']) is int and match['source_row'] > 0, 'source_row', 'Source row must be a positive integer')
    require(bool(re.fullmatch(r'[a-f0-9]{64}', match['sha256'])), 'source_hash', 'Invalid SHA-256')
    require(match['parser_version'] == PARSER_VERSION, 'parser_version', 'Match uses an outdated parser')
    key = (match['provider'], match['source'], match['sha256'])
    source = sources.get(key)
    require(source is not None and source['status'] == 'ok', 'source_missing', 'No successful provenance record matches this source')
    require(source['competition_id'] == match['competition_id'] and source['season_start'] == match['season_start'],
            'source_scope', 'Source belongs to another competition or season')
    original = source_rows.get(key, {}).get(match['source_row'])
    require(original is not None, 'source_row_missing', 'Retained row does not parse as a supported result')
    require(utc_timestamp(match['retrieved_at']) == utc_timestamp(source['retrieved_at']),
            'retrieval_time', 'Record retrieval timestamp does not match source provenance')
    for side in ('home', 'away'):
        name = original[side + '_team']
        identifier, canonical = club_identity(config, competition.country, name)
        require(match[side + '_source_name'] == name and match[side + '_team'] == canonical
                and match[side + '_club_id'] == identifier, 'identity_mismatch',
                side + ' identity does not match the retained row and configured aliases')
    require(match['home_club_id'] != match['away_club_id'], 'self_fixture', 'Both opponents resolve to one club')
    for field in ('date', 'kickoff_local', 'result_status', 'home_goals', 'away_goals', 'home_half_time_goals',
                  'away_half_time_goals', 'extra_home_goals', 'extra_away_goals', 'penalty_home_goals', 'penalty_away_goals'):
        require(match.get(field) == original.get(field), 'source_value_mismatch', field + ' differs from the retained row')
    for field in ('home_goals', 'away_goals', 'home_half_time_goals', 'away_half_time_goals',
                  'extra_home_goals', 'extra_away_goals', 'penalty_home_goals', 'penalty_away_goals'):
        value = match.get(field)
        require(value is None or (type(value) is int and value >= 0), 'score_type', field + ' must be a nonnegative integer or null')
    key_parts = (match['competition_id'], match['season_start'], match['date'], match['home_club_id'], match['away_club_id'])
    require(match['match_id'] == 'match-' + _digest(key_parts)[:24], 'fixture_identity', 'Derived match ID does not match identity fields')
    observations = match['provenance']
    require(isinstance(observations, list) and bool(observations), 'observations', 'Source observations must be a nonempty list')
    require(any(isinstance(row, dict) and all(row.get(field) == match[field]
                for field in ('provider', 'source', 'sha256', 'source_row', 'parser_version')) for row in observations),
            'observations', 'Selected source observation is missing')
    for observation in observations:
        require(isinstance(observation, dict), 'observations', 'Observation must be an object')
        key = tuple(observation.get(field) for field in ('provider', 'source', 'sha256'))
        require(all(isinstance(value, str) for value in key), 'observations', 'Invalid observation source')
        evidence = sources.get(key)
        require(evidence is not None and evidence['status'] == 'ok'
                and evidence['competition_id'] == match['competition_id']
                and evidence['season_start'] == match['season_start'], 'observations', 'Observation source is unavailable or outside scope')
        require(type(observation.get('source_row')) is int
                and observation['source_row'] in source_rows.get(key, {}), 'observations', 'Observation row is unavailable')
        require(observation.get('parser_version') == PARSER_VERSION, 'observations', 'Observation parser is outdated')
    return source


def quarantine_entry(record, code, reason, line_number=None, raw_text=None):
    try:
        encoded = canonical_json(record)
    except DataError:
        record = raw_text if raw_text is not None else repr(record)
        encoded = canonical_json(record)
    return {'record_hash': hashlib.sha256(encoded.encode('utf-8')).hexdigest(),
            'code': code, 'reason': reason, 'line_number': line_number, 'record': record}
