"""Date-bounded queries over eligible immutable canonical revisions."""

import json

from backend.temporal import iso_date, utc_timestamp


def snapshots(store, kind, known_at=None, recorded_at=None, **filters):
    """Filter historical payloads rather than today's entity projections."""
    if hasattr(store, 'iter_snapshots'):
        yield from store.iter_snapshots(kind, known_at, recorded_at, **filters)
        return
    if known_at is not None:
        known_at = utc_timestamp(known_at)
    if recorded_at is not None:
        recorded_at = utc_timestamp(recorded_at)
    clauses, values = ['entity_kind=?'], [kind]
    store._table(kind)
    if known_at:
        clauses.append('COALESCE(first_known_at,observed_at)<=?')
        values.append(known_at)
    if recorded_at:
        clauses.append('recorded_at<=?')
        values.append(recorded_at)
    sql = ('SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY entity_id ORDER BY version DESC) AS choice '
           'FROM revisions WHERE ' + ' AND '.join(clauses) + ') WHERE choice=1 ORDER BY entity_id')
    for row in store.connection.execute(sql, values):
        record = dict(row)
        record.pop('choice')
        record['data'] = json.loads(record.pop('payload_json'))
        record['provenance'] = json.loads(record.pop('provenance_json'))
        if all(record['data'].get(key) == value for key, value in filters.items()):
            yield record


def matches_as_of(store, effective_date, competition_id=None, season_id=None, known_at=None, recorded_at=None):
    day = iso_date(effective_date)
    if hasattr(store, 'match_history') and known_at is None and recorded_at == store.recorded_at:
        return store.match_history(day, competition_id, season_id)
    filters = {key: value for key, value in (('competition_id', competition_id), ('season_id', season_id))
               if value is not None}
    results = {row['data']['fixture_id']: row for row in snapshots(store, 'result', known_at, recorded_at)}
    matches, missing = [], []
    for fixture in snapshots(store, 'fixture', known_at, recorded_at, **filters):
        data = fixture['data']
        result = results.get(data['id'])
        awarded = result and result['data']['result_status'] == 'awarded'
        date = data['scheduled_date'] if awarded else data['actual_date']
        if data['status'] != 'completed' or date is None or date > day:
            continue
        if result is None:
            missing.append(data['id'])
        matches.append({'fixture': fixture, 'result': result})
    flags = []
    if missing:
        flags.append('results_unavailable')
    if not matches:
        flags.append('matches_unavailable_at_cutoff')
    return {'effective_date': day, 'known_at': known_at, 'recorded_at': recorded_at,
            'knowledge_mode': 'contemporary' if known_at else 'retrospective',
            'matches': matches, 'missing_results': missing, 'flags': flags}


def relations_as_of(store, kind, effective_date, known_at=None, recorded_at=None, **filters):
    day = iso_date(effective_date)
    return [row for row in snapshots(store, kind, known_at, recorded_at, **filters)
            if (not row['data'].get('effective_from') or row['data']['effective_from'] <= day)
            and (not row['data'].get('effective_to') or day < row['data']['effective_to'])]


def club_as_of(store, club_id, effective_date, known_at=None, recorded_at=None):
    day = iso_date(effective_date)
    club = store.get('club', club_id, known_at=known_at, recorded_at=recorded_at)
    if club is None:
        return {'club': None, 'effective_date': day, 'memberships': [], 'squad': [], 'managers': [],
                'flags': ['club_unavailable_at_cutoff']}
    memberships = relations_as_of(store, 'club_membership', day, known_at, recorded_at, club_id=club_id)
    registrations = relations_as_of(store, 'squad_membership', day, known_at, recorded_at, club_id=club_id)
    out = {row['data']['player_id'] for row in registrations if row['data']['kind'] == 'loan_out'}
    squad = []
    for row in registrations:
        if row['data']['kind'] != 'loan_out' and row['data']['player_id'] not in out:
            player = store.get('player', row['data']['player_id'], known_at=known_at, recorded_at=recorded_at)
            squad.append({'registration': row, 'player': player})
    tenures = relations_as_of(store, 'manager_tenure', day, known_at, recorded_at, club_id=club_id)
    managers = [{'tenure': row, 'manager': store.get('manager', row['data']['manager_id'],
                known_at=known_at, recorded_at=recorded_at)} for row in tenures]
    flags = [name for name, rows in (('membership_unavailable', memberships), ('squad_unavailable', squad),
                                    ('manager_unavailable', managers)) if not rows]
    if any(row['player'] is None for row in squad):
        flags.append('player_identity_unavailable')
    if any(row['manager'] is None for row in managers):
        flags.append('manager_identity_unavailable')
    if any(row['data']['boundary_precision'] == 'observed' for row in memberships):
        flags.append('membership_boundaries_observed')
    return {'club': club, 'effective_date': day, 'known_at': known_at, 'recorded_at': recorded_at,
            'knowledge_mode': 'contemporary' if known_at else 'retrospective',
            'memberships': memberships, 'squad': squad, 'managers': managers, 'flags': flags}
