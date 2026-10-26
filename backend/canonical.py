"""Canonical SQLite records with immutable, provenance-bearing revisions."""

import hashlib
import json
import math
import re
import sqlite3
import unicodedata
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from backend.temporal import (DataError, event_timestamp, iso_date, normalize_kickoff,
                              timezone_data_version, utc_timestamp)


SCHEMA_VERSION = 1
ENTITY_TABLES = {
    'exchange_rate': 'exchange_rates',
    'recruitment_input': 'recruitment_inputs',
    'condition_observation': 'condition_observations',
    'competition': 'competitions', 'season': 'seasons', 'club': 'clubs',
    'player': 'players', 'manager': 'managers', 'venue': 'venues',
    'fixture': 'fixtures', 'result': 'results', 'match_statistic': 'match_statistics',
    'club_membership': 'club_memberships', 'squad_membership': 'squad_memberships',
    'manager_tenure': 'manager_tenures', 'contract': 'contracts', 'transfer': 'transfers',
    'rating': 'ratings', 'valuation': 'valuations', 'prediction': 'predictions',
    'event': 'events', 'fixture_schedule_change': 'fixture_schedule_changes',
    'alias': 'aliases', 'provider_mapping': 'provider_mappings',
    'profile_input': 'profile_inputs', 'personnel_coverage': 'personnel_coverage',
    'lineup': 'lineups', 'availability': 'availability', 'style_profile': 'style_profiles',
}
DATE_FIELDS = {'effective_from', 'effective_to', 'effective_date', 'birth_date',
               'founded_on', 'dissolved_on', 'scheduled_date', 'actual_date',
               'occurred_date', 'old_date', 'new_date', 'exchange_rate_date'}
TIMESTAMP_FIELDS = {'scheduled_utc', 'actual_utc', 'forecast_at', 'data_cutoff',
                    'occurred_at', 'old_utc', 'new_utc', 'valid_from', 'valid_until'}
BOOLEAN_FIELDS = {'neutral_site', 'first_team'}


def canonical_json(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(',', ':'))
    except (TypeError, ValueError) as exc:
        raise DataError('Records and provenance must contain finite JSON values') from exc


def stable_id(prefix, *parts):
    return prefix + '-' + hashlib.sha256(canonical_json(parts).encode('utf-8')).hexdigest()[:24]


def currency_code(value):
    if not isinstance(value, str) or re.fullmatch(r'[A-Z]{3}', value) is None:
        raise DataError('Currency requires an explicit uppercase three-letter code')
    return value


def normalized_name(name):
    if not isinstance(name, str) or not name.strip():
        raise DataError('Identity names must be nonempty strings')
    return unicodedata.normalize('NFC', ' '.join(name.split())).casefold()


class AmbiguousIdentity(DataError):
    pass


class CanonicalStore:
    def __init__(self, database, clock=None, *, check_same_thread=True):
        self.path = Path(database)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock or (lambda: datetime.now(timezone.utc).isoformat())
        self.connection = sqlite3.connect(str(self.path), isolation_level=None,
                                           check_same_thread=check_same_thread)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys = ON')
        # Provider IDs and observation hashes scatter writes across the indexes.
        # Bound the page cache at 64 MiB for full historical imports and replay.
        self.connection.execute('PRAGMA cache_size = -65536')
        current = self.connection.execute('PRAGMA user_version').fetchone()[0]
        if current not in (0, SCHEMA_VERSION):
            self.connection.close()
            raise DataError('Unsupported canonical database schema version')
        self.connection.executescript((Path(__file__).with_name('schema.sql')).read_text(encoding='utf-8'))
        self.connection.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
        self.columns = {kind: {row['name']: row['type'] for row in self.connection.execute(
            f'PRAGMA table_info({table})')} for kind, table in ENTITY_TABLES.items()}
        self._savepoint = 0

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    @contextmanager
    def transaction(self):
        nested = self.connection.in_transaction
        self._savepoint += 1
        name = f'canonical_{self._savepoint}'
        self.connection.execute(f'SAVEPOINT {name}' if nested else 'BEGIN IMMEDIATE')
        try:
            yield
            self.connection.execute(f'RELEASE {name}' if nested else 'COMMIT')
        except Exception:
            if nested:
                self.connection.execute(f'ROLLBACK TO {name}')
                self.connection.execute(f'RELEASE {name}')
            else:
                self.connection.execute('ROLLBACK')
            raise

    def _table(self, kind):
        if kind not in ENTITY_TABLES:
            raise DataError('Unknown canonical entity kind')
        return ENTITY_TABLES[kind]

    def current(self, kind, identifier):
        row = self.connection.execute(f'SELECT * FROM {self._table(kind)} WHERE id = ?',
                                      (identifier,)).fetchone()
        if row is None:
            return None
        return {key: json.loads(row[key]) if key.endswith('_json') else row[key] for key in row.keys()}

    def _prepare(self, kind, data):
        self._table(kind)
        if not isinstance(data, dict) or not isinstance(data.get('id'), str) or not data['id'].strip():
            raise DataError('Canonical records require a nonempty id')
        if data.keys() - self.columns[kind].keys():
            raise DataError('Canonical record contains unknown fields')
        data = dict(data)
        existing = self.current(kind, data['id']) or {}
        if kind == 'fixture':
            combined = {**existing, **data}
            for prefix in ('scheduled', 'actual'):
                local_fields = {prefix + '_date', prefix + '_time', prefix + '_fold', 'source_timezone'}
                supplied_utc = combined.get(prefix + '_utc')
                if data.keys() & local_fields and prefix + '_utc' not in data:
                    supplied_utc = None
                kickoff = normalize_kickoff(combined.get(prefix + '_date'), combined.get(prefix + '_time'),
                                            combined.get('source_timezone'), combined.get(prefix + '_fold'),
                                            supplied_utc)
                for field in ('date', 'time', 'utc', 'precision', 'fold'):
                    data[prefix + '_' + field] = kickoff[field]
            data['tzdata_version'] = timezone_data_version()
            season = self.current('season', combined.get('season_id'))
            if season and season['competition_id'] != combined.get('competition_id'):
                raise DataError('Fixture season belongs to another competition')
        if kind == 'club_membership':
            combined = {**existing, **data}
            season = self.current('season', combined.get('season_id'))
            if season and season['competition_id'] != combined.get('competition_id'):
                raise DataError('Membership season belongs to another competition')
        if kind == 'alias':
            combined = {**existing, **data}
            data['normalized_name'] = normalized_name(combined.get('name'))
            if existing and any(data.get(key, existing[key]) != existing[key]
                                for key in ('entity_kind', 'scope', 'normalized_name', 'entity_id')):
                raise DataError('Alias identity cannot be silently reassigned')
        if kind == 'provider_mapping' and existing:
            if any(data.get(key, existing[key]) != existing[key]
                   for key in ('provider', 'entity_kind', 'provider_id', 'entity_id', 'identifier_kind')):
                raise DataError('Provider identity cannot be silently reassigned')
        # SQLite checks required columns before resolving an INSERT conflict.
        # Include the existing values so partial corrections remain valid.
        data = {**existing, **data}
        prepared = {}
        for key, value in data.items():
            sql_type = self.columns[kind][key]
            if value is None:
                prepared[key] = None
                continue
            if key.endswith('_json'):
                if isinstance(value, str):
                    try:
                        value = json.loads(value)
                    except ValueError as exc:
                        raise DataError('Invalid JSON field') from exc
                prepared[key] = canonical_json(value)
            elif sql_type == 'INTEGER':
                if key in BOOLEAN_FIELDS and type(value) is bool:
                    value = int(value)
                if type(value) is not int:
                    raise DataError('Integer fields require integers')
                prepared[key] = value
            elif sql_type == 'REAL':
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise DataError('Numeric fields require finite numbers')
                prepared[key] = float(value)
            else:
                if not isinstance(value, str) or not value.strip():
                    raise DataError('Text fields require nonempty strings or explicit null')
                prepared[key] = (currency_code(value) if key in ('currency', 'base_currency', 'quote_currency') else
                                 iso_date(value) if key in DATE_FIELDS else
                                 utc_timestamp(value) if key in TIMESTAMP_FIELDS else value)
        return prepared

    def put(self, kind, data, provenance, event_at=None, first_known_at=None,
            observed_at=None, recorded_at=None):
        """Upsert supplied fields; snapshots retain the complete resulting record."""
        if not isinstance(provenance, dict) or not all(
            isinstance(provenance.get(key), str) and provenance[key].strip() for key in ('provider', 'source')):
            raise DataError('Provenance requires provider and source references')
        provenance_json = canonical_json(provenance)
        recorded = utc_timestamp(recorded_at or self.clock())
        observed = utc_timestamp(observed_at or provenance.get('retrieved_at') or recorded)
        known = utc_timestamp(first_known_at) if first_known_at is not None else None
        event = event_timestamp(event_at) if event_at is not None else None
        if observed > recorded or (known is not None and known > observed):
            raise DataError('First-known, observation, and recording times are inconsistent')
        try:
            with self.transaction():
                prepared = self._prepare(kind, data)
                identifier = prepared['id']
                table = self._table(kind)
                previous = self.connection.execute('SELECT * FROM revisions WHERE entity_kind=? AND entity_id=? '
                                                   'ORDER BY version DESC LIMIT 1', (kind, identifier)).fetchone()
                payload = canonical_json({key: json.loads(value) if key.endswith('_json') and value is not None
                                          else value for key, value in prepared.items()})
                content_hash = hashlib.sha256(payload.encode('utf-8')).hexdigest()
                # Replays need observations, but unchanged projections need no
                # disk writes. New rows must still receive SQLite defaults.
                if previous is None or previous['content_hash'] != content_hash:
                    keys = list(prepared)
                    self.connection.execute('INSERT OR IGNORE INTO entity_keys VALUES (?, ?)', (kind, identifier))
                    updates = ','.join(f'{key}=excluded.{key}' for key in keys if key != 'id')
                    conflict = 'DO UPDATE SET ' + updates if updates else 'DO NOTHING'
                    self.connection.execute(f"INSERT INTO {table} ({','.join(keys)}) VALUES "
                                            f"({','.join('?' for _ in keys)}) ON CONFLICT(id) {conflict}",
                                            [prepared[key] for key in keys])
                    payload = canonical_json(self.current(kind, identifier))
                    content_hash = hashlib.sha256(payload.encode('utf-8')).hexdigest()
                changed = (previous is None or previous['content_hash'] != content_hash
                           or previous['event_at'] != event or previous['first_known_at'] != known)
                revision = 1 if previous is None else previous['version'] + int(changed)
                if previous and recorded < previous['recorded_at']:
                    raise DataError('Revision recording times cannot move backwards')
                if changed:
                    self.connection.execute('INSERT INTO revisions VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                        (kind, identifier, revision, SCHEMA_VERSION, content_hash, payload,
                         event, known, observed, recorded, provenance_json))
                observation_id = stable_id('observation', kind, identifier, revision, observed, known, provenance)
                self.connection.execute('INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?,?)',
                                        (observation_id, kind, identifier, revision, observed, recorded, known, provenance_json))
                return revision
        except sqlite3.IntegrityError as exc:
            raise DataError(f'Canonical constraint failed: {exc}') from exc

    def get(self, kind, identifier, known_at=None, recorded_at=None, revision=None):
        self._table(kind)
        clauses, parameters = ['entity_kind=?', 'entity_id=?'], [kind, identifier]
        if known_at is not None:
            clauses.append('COALESCE(first_known_at, observed_at) <= ?')
            parameters.append(utc_timestamp(known_at))
        if recorded_at is not None:
            clauses.append('recorded_at <= ?')
            parameters.append(utc_timestamp(recorded_at))
        if revision is not None:
            clauses.append('version = ?')
            parameters.append(revision)
        row = self.connection.execute('SELECT * FROM revisions WHERE ' + ' AND '.join(clauses)
                                      + ' ORDER BY version DESC LIMIT 1', parameters).fetchone()
        if row is None:
            return None
        value = dict(row)
        value['data'] = json.loads(value.pop('payload_json'))
        value['provenance'] = json.loads(value.pop('provenance_json'))
        return value

    def history(self, kind, identifier):
        return [self.get(kind, identifier, revision=row['version']) for row in self.connection.execute(
            'SELECT version FROM revisions WHERE entity_kind=? AND entity_id=? ORDER BY version', (kind, identifier))]

    def records_at(self, kind, effective_date, known_at=None, **filters):
        day = iso_date(effective_date)
        results = []
        for row in self.connection.execute(f'SELECT id FROM {self._table(kind)} ORDER BY id'):
            record = self.get(kind, row['id'], known_at=known_at)
            if record is None:
                continue
            data = record['data']
            if any(data.get(key) != value for key, value in filters.items()):
                continue
            if data.get('effective_from') and data['effective_from'] > day:
                continue
            if data.get('effective_to') and data['effective_to'] <= day:
                continue
            results.append(record)
        return results

    def map_provider(self, provider, kind, provider_id, entity_id, provenance, identifier_kind='native', **times):
        self._table(kind)
        identifier = stable_id('mapping', provider, kind, provider_id)
        self.put('provider_mapping', {'id': identifier, 'provider': provider, 'entity_kind': kind,
                 'provider_id': provider_id, 'entity_id': entity_id, 'identifier_kind': identifier_kind}, provenance, **times)
        return identifier

    def resolve_provider(self, provider, kind, provider_id, known_at=None):
        record = self.get('provider_mapping', stable_id('mapping', provider, kind, provider_id), known_at=known_at)
        return record['data']['entity_id'] if record else None

    def add_alias(self, kind, scope, name, entity_id, provenance, effective_from=None, effective_to=None, **times):
        self._table(kind)
        identifier = stable_id('alias', kind, scope, normalized_name(name), entity_id, effective_from)
        self.put('alias', {'id': identifier, 'entity_kind': kind, 'entity_id': entity_id,
                 'scope': scope, 'name': ' '.join(name.split()), 'normalized_name': normalized_name(name),
                 'effective_from': effective_from, 'effective_to': effective_to}, provenance, **times)
        return identifier

    def resolve_alias(self, kind, scope, name, effective_date, known_at=None):
        matches = self.records_at('alias', effective_date, known_at, entity_kind=kind,
                                  scope=scope, normalized_name=normalized_name(name))
        identifiers = {record['data']['entity_id'] for record in matches}
        if len(identifiers) > 1:
            raise AmbiguousIdentity('Alias matches multiple entities; use provider IDs or explicit disambiguation')
        return next(iter(identifiers)) if identifiers else None

    def register_loan(self, player_id, owner_club, borrowing_club, start, end, provenance, **times):
        if owner_club == borrowing_club:
            raise DataError('A loan must involve different clubs')
        with self.transaction():
            for kind, club, parent in (('loan_out', owner_club, None), ('loan_in', borrowing_club, owner_club)):
                self.put('squad_membership', {'id': stable_id('loan', player_id, club, kind, start),
                         'player_id': player_id, 'club_id': club, 'parent_club_id': parent,
                         'kind': kind, 'effective_from': start, 'effective_to': end}, provenance, **times)

    def squad_at(self, club_id, effective_date, known_at=None):
        memberships = self.records_at('squad_membership', effective_date, known_at, club_id=club_id)
        loaned_out = {row['data']['player_id'] for row in memberships if row['data']['kind'] == 'loan_out'}
        return [row for row in memberships if row['data']['kind'] != 'loan_out'
                and row['data']['player_id'] not in loaned_out]

    def reschedule(self, fixture_id, new_date, new_time, provenance, reason,
                   status='scheduled', source_timezone=None, fold=None, occurred_at=None, **times):
        old = self.current('fixture', fixture_id)
        if old is None:
            raise DataError('Cannot reschedule an unknown fixture')
        if old['status'] in ('completed', 'cancelled'):
            raise DataError('Completed or cancelled fixtures require a correction, not a postponement')
        with self.transaction():
            patch = {'id': fixture_id, 'scheduled_date': new_date, 'scheduled_time': new_time,
                     'scheduled_fold': fold, 'source_timezone': source_timezone or old['source_timezone'],
                     'status': status}
            revision = self.put('fixture', patch, provenance, event_at=occurred_at, **times)
            new = self.current('fixture', fixture_id)
            change = {'id': stable_id('schedule', fixture_id, revision), 'fixture_id': fixture_id,
                      'old_status': old['status'], 'new_status': new['status'], 'reason': reason,
                      'occurred_at': occurred_at}
            for label, record in (('old', old), ('new', new)):
                for suffix in ('date', 'time', 'utc', 'precision'):
                    change[label + '_' + suffix] = record['scheduled_' + suffix]
                change[label + '_timezone'] = record['source_timezone']
            self.put('fixture_schedule_change', change, provenance, event_at=occurred_at, **times)
            return change['id']
