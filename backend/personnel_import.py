"""Import explicitly licensed, local personnel exports; never fetch unreviewed feeds."""

import argparse
import hashlib
import json
from pathlib import Path

from backend.canonical import CanonicalStore, canonical_json, stable_id
from backend.temporal import DataError


CAPABILITIES = {'player_statistics': {'profile_input'}}
CAPABILITIES['squads'] = {'squad_membership'}
CAPABILITIES['lineups'] = {'lineup'}
CAPABILITIES['availability'] = {'availability'}
CAPABILITIES['manager_tenures'] = {'manager_tenure'}
CAPABILITIES['club_statistics'] = {'profile_input'}
CAPABILITIES['recruitment'] = {'recruitment_input', 'contract', 'transfer', 'valuation', 'exchange_rate', 'event'}
CAPABILITIES['transfers'] = {'transfer'}
CAPABILITIES['contracts'] = {'contract'}
CAPABILITIES['valuations'] = {'valuation', 'exchange_rate'}
IDENTITIES = {'competition', 'season', 'club', 'player', 'manager', 'fixture', 'provider_mapping'}
PARSER_VERSION = 'personnel-export-v1'


def import_export(store, path, raw_directory):
    """Atomic import of canonical-ID records and explicit coverage declarations.

    Export envelope: provider, source, terms_reference, rights_confirmed,
    retrieved_at, data_type, coverage[], records[{kind,data,first_known_at?}].
    Missing publication timestamps retain conservative observation-time semantics.
    """
    payload = Path(path).read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    try:
        export = json.loads(payload.decode('utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise DataError('Personnel export must be UTF-8 JSON') from exc
    if not isinstance(export, dict) or export.get('rights_confirmed') is not True:
        raise DataError('Local export requires an explicit rights confirmation')
    for field in ('provider', 'source', 'terms_reference', 'retrieved_at'):
        if not isinstance(export.get(field), str) or not export[field].strip():
            raise DataError(f'Personnel export requires {field}')
    data_type = export.get('data_type')
    if data_type not in CAPABILITIES:
        raise DataError('Unsupported personnel data type')
    if not isinstance(export.get('coverage'), list) or not export['coverage']:
        raise DataError('Export requires dated coverage, including explicit gaps')
    if not isinstance(export.get('records'), list) or any(not isinstance(row, dict)
            or not isinstance(row.get('data'), dict) for row in export['records']):
        raise DataError('Export records must be objects with canonical data objects')
    if any(not isinstance(row, dict) for row in export['coverage']):
        raise DataError('Coverage declarations must be objects')
    provenance = {key: export[key] for key in ('provider', 'source', 'terms_reference', 'retrieved_at')}
    provenance.update(content_hash=digest, parser_version=PARSER_VERSION)
    raw = Path(raw_directory) / (digest + '.json')
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(payload)
    counts = {}
    with store.transaction():
        for record in export.get('records', []):
            if record.get('kind') not in IDENTITIES | CAPABILITIES[data_type]:
                raise DataError('Record kind does not match export capability')
            kind, data = record['kind'], record['data']
            if kind == 'profile_input' and data.get('subject_kind') != ('club' if data_type == 'club_statistics' else 'player'):
                raise DataError('Statistic subject must match export capability')
            validate_personnel(store, kind, data)
            store.put(kind, data, provenance, first_known_at=record.get('first_known_at'),
                      event_at=data.get('effective_date') or data.get('effective_from'))
            counts[kind] = counts.get(kind, 0) + 1
        for coverage in export['coverage']:
            data = dict(coverage, data_type=data_type)
            data['id'] = stable_id('coverage', export['provider'], data_type,
                                   data['competition_id'], data.get('club_id'), data['effective_from'])
            store.put('personnel_coverage', data, provenance)
    return {'content_hash': digest, 'parser_version': PARSER_VERSION, 'rows': counts,
            'coverage': export['coverage'], 'raw_path': str(raw)}


def validate_personnel(store, kind, data):
    if kind == 'event':
        from backend.recruitment_evaluation import validate_observation
        validate_observation(data)
    if kind == 'recruitment_input':
        from backend.recruitment import validate_input
        validate_input(store, data)
    if kind == 'lineup':
        players = data.get('player_ids_json')
        if (not isinstance(players, list) or any(not isinstance(player, str) for player in players)
                or len(players) != 11 or len(set(players)) != 11):
            raise DataError('Starting lineups require eleven distinct player IDs')
        if any(store.current('player', player) is None for player in players):
            raise DataError('Lineup contains unknown players')
        fixture = store.current('fixture', data.get('fixture_id'))
        if not fixture or data.get('club_id') not in (fixture['home_club_id'], fixture['away_club_id']):
            raise DataError('Lineup club must participate in the fixture')
        if data.get('effective_date') != (fixture['actual_date'] or fixture['scheduled_date']):
            raise DataError('Lineup date must match fixture date')
    if kind == 'profile_input':
        metrics = data.get('metrics_json')
        if not isinstance(metrics, dict) or not metrics:
            raise DataError('Statistics require named metric values')
        canonical_json(metrics)
        if any(type(value) not in (int, float) or value < 0 for value in metrics.values()):
            raise DataError('Statistic values must be nonnegative finite numbers')
        if data.get('subject_kind') not in ('player', 'club'):
            raise DataError('Statistics require player or club subjects')
        if data.get('subject_kind') == 'club' and data.get('subject_id') != data.get('club_id'):
            raise DataError('Club statistic subject must match its club')
        if 'possession_seconds' in metrics and metrics['possession_seconds'] > data.get('minutes', 0) * 60:
            raise DataError('Possession cannot exceed observed minutes')
        if data.get('fixture_id'):
            fixture = store.current('fixture', data['fixture_id'])
            if (not fixture or fixture['competition_id'] != data.get('competition_id')
                    or data.get('club_id') not in (fixture['home_club_id'], fixture['away_club_id'])
                    or data.get('effective_date') != fixture['actual_date']):
                raise DataError('Match statistics must match fixture competition, club and actual date')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', required=True)
    parser.add_argument('--export', required=True)
    parser.add_argument('--raw-directory', default='data/raw/personnel')
    args = parser.parse_args()
    with CanonicalStore(args.database) as store:
        print(json.dumps(import_export(store, args.export, args.raw_directory), indent=2))


if __name__ == '__main__':
    main()
