"""Promote an existing historical import into canonical, versioned SQLite storage."""

import argparse
import hashlib
import json
import sqlite3
from dataclasses import asdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from backend.canonical import CanonicalStore, stable_id
from backend.config import ConfigError, DEFAULT_SETTINGS, PROJECT_ROOT, load_config
from backend.parsers import PARSER_VERSION, decode, parse_csv, parse_text
from backend.sources import write_json
from backend.validation import InvalidRecord, quarantine_entry, validate_match
from backend.temporal import DataError


CONVERTER_VERSION = 'canonical-v2'


def load_timezone_mapping(path):
    """Optional explicit provider/competition timezone declarations with evidence."""
    if path is None:
        return {}
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise DataError('Cannot read timezone declaration JSON') from exc
    if not isinstance(value, dict):
        raise DataError('Timezone declarations must be indexed by provider')
    for provider, competitions in value.items():
        if not isinstance(competitions, dict):
            raise DataError('Timezone declarations must be indexed by competition')
        for competition, declaration in competitions.items():
            if (not isinstance(declaration, dict) or set(declaration) != {'timezone', 'reference'}
                    or any(not isinstance(declaration[key], str) or not declaration[key].strip()
                           for key in declaration)):
                raise DataError('Timezone declarations require a timezone and evidence reference')
    return value


def promote_import(config, import_directory, database, timezone_mapping=None):
    directory = Path(import_directory)
    run = json.loads((directory / 'run.json').read_text(encoding='utf-8'))
    if run.get('parser_version') != PARSER_VERSION:
        raise DataError('Re-import retained sources offline with the current parser before canonical promotion')
    source_provenance = json.loads((directory / 'provenance.json').read_text(encoding='utf-8'))
    timezone_mapping = timezone_mapping or {}
    for provider, competitions in timezone_mapping.items():
        if provider not in config.providers or any(key not in config.competitions for key in competitions):
            raise DataError('Timezone declaration references an unknown provider or competition')
    source_by_key = {(row['provider'], row['source'], row.get('sha256')): row for row in source_provenance}
    rounds, parsed_sources = {}, {}
    for row in source_provenance:
        if row['status'] != 'ok':
            continue
        digest = row['sha256']
        # Resolve retained content using the current configured raw root, not an
        # absolute path from a machine that may have generated the import file.
        path = config.raw_directory / row['provider'] / (digest + '.raw')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise DataError('Retained raw content failed hash verification')
        provider = config.providers.get(row['provider'])
        if provider is None or not provider.enabled or provider.access_policy not in ('public_domain', 'licensed'):
            continue
        parser = parse_csv if provider.kind == 'http_csv' else parse_text
        parsed, _, _, _ = parser(raw, row['season_start'])
        parsed_sources[(row['provider'], row['source'], digest)] = {record['source_row']: record for record in parsed}
        context, heading = {}, None
        for number, line in enumerate(decode(raw).splitlines(), 1):
            if line.strip().startswith('▪'):
                heading = line.strip()[1:].strip()
            context[number] = heading
        rounds[digest] = context
    configuration = {'summary': config.summary(),
                     'competitions': [asdict(value) for value in config.competitions.values()],
                     'mappings': {key: {identifier: asdict(mapping) for identifier, mapping in provider.mappings.items()}
                                  for key, provider in config.providers.items()}}
    configuration_hash = hashlib.sha256(json.dumps(configuration, sort_keys=True).encode('utf-8')).hexdigest()
    config_source = {'provider': 'configuration', 'source': 'configuration:' + configuration_hash,
                     'sha256': configuration_hash, 'configuration': configuration,
                     'converter_version': CONVERTER_VERSION}
    count = 0
    with CanonicalStore(database) as store, store.transaction():
        before = store.connection.execute('SELECT count(*) FROM revisions').fetchone()[0]
        for competition in config.competitions.values():
            store.put('competition', {'id': competition.id, 'name': competition.name, 'country': competition.country,
                      'division': competition.division, 'competition_type': competition.competition_type,
                      'season_format': competition.season_format, 'historical_names_json': competition.historical_names,
                      'promotion_to_json': competition.promotion_to, 'relegation_to_json': competition.relegation_to}, config_source)
            store.add_alias('competition', competition.country, competition.name, competition.id, config_source)
            for alias in competition.historical_names:
                store.add_alias('competition', competition.country, alias, competition.id, config_source)
            for provider in config.providers.values():
                mapping = provider.mappings.get(competition.id)
                if mapping:
                    keys = [mapping.code] if mapping.code else list(mapping.paths or mapping.filenames)
                    for provider_key in keys:
                        store.map_provider(provider.id, 'competition', provider_key, competition.id, config_source,
                                           identifier_kind='native' if mapping.code else 'derived_source_key')
        for identifier, years in run['seasons'].items():
            for year in years:
                label = (str(year) if config.competitions[identifier].season_format == 'calendar_year'
                         else f'{year}-{(year + 1) % 100:02d}')
                store.put('season', {'id': f'{identifier}:{year}', 'competition_id': identifier,
                          'start_year': year, 'label': label}, config_source)
        club_names, alias_sources, mapping_sources = {}, set(), set()
        accepted_ids, quarantine, memberships = set(), [], {}
        with (directory / 'matches.jsonl').open(encoding='utf-8') as stream:
            for line_number, line in enumerate(stream, 1):
                match = line.rstrip('\n')
                try:
                    match = json.loads(line)
                    source = validate_match(config, match, source_by_key, parsed_sources, run)
                    if match['match_id'] in accepted_ids:
                        raise InvalidRecord('duplicate_fixture', 'Duplicate match ID in staged import')
                    evidence = {key: source[key] for key in ('provider', 'source', 'sha256', 'retrieved_at',
                                                           'terms_reference', 'parser_version')}
                    evidence.update(source_row=match['source_row'], converter_version=CONVERTER_VERSION,
                                    import_run_id=run['run_id'], source_observations=match['provenance'])
                    with store.transaction():
                        _write_match(store, config, match, evidence, rounds, timezone_mapping,
                                     club_names, alias_sources, mapping_sources)
                    accepted_ids.add(match['match_id'])
                    count += 1
                    for side in ('home', 'away'):
                        key = (match[side + '_club_id'], match['competition_id'], match['season_start'])
                        if key not in memberships:
                            memberships[key] = {'club_id': key[0], 'competition_id': key[1], 'season_start': key[2],
                                                'first_observed_date': match['date'], 'last_observed_date': match['date']}
                        member = memberships[key]
                        member['first_observed_date'] = min(member['first_observed_date'], match['date'])
                        member['last_observed_date'] = max(member['last_observed_date'], match['date'])
                except (DataError, ValueError, TypeError, KeyError) as exc:
                    quarantine.append(quarantine_entry(match, getattr(exc, 'code', 'canonical_constraint'),
                                                       str(exc), line_number, raw_text=line.rstrip('\n')))
                    club_names.clear()
                    alias_sources.clear()
                    mapping_sources.clear()
        for member in memberships.values():
            evidence = {'provider': 'derived-import', 'source': str(directory / 'matches.jsonl'),
                        'import_run_id': run['run_id'], 'converter_version': CONVERTER_VERSION,
                        'basis': member['competition_id'] + ':' + str(member['season_start']),
                        'retrieved_at': run['generated_at']}
            # These boundaries represent observed appearances, not invented
            # registration dates or an assumed July-to-June season calendar.
            store.put('club_membership', {'id': stable_id('membership', member['club_id'], member['competition_id'],
                      member['season_start']), 'club_id': member['club_id'], 'competition_id': member['competition_id'],
                      'season_id': f"{member['competition_id']}:{member['season_start']}",
                      'effective_from': member['first_observed_date'],
                      'effective_to': (date.fromisoformat(member['last_observed_date']) + timedelta(days=1)).isoformat(),
                      'boundary_precision': 'observed', 'basis': 'observed_matches'}, evidence,
                      event_at=member['first_observed_date'])
        after = store.connection.execute('SELECT count(*) FROM revisions').fetchone()[0]
        summary = {'fixtures': count, 'quarantined': len(quarantine), 'new_revisions': after - before,
                   'schema_version': 1, 'converter_version': CONVERTER_VERSION,
                   'database': str(Path(database).resolve()), 'import_run_id': run['run_id']}
    report_directory = config.reports_directory / 'canonical' / run['run_id'] / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    write_json(report_directory / 'quarantine.json', quarantine)
    write_json(report_directory / 'validation.json', summary)
    summary['validation_report'] = str(report_directory / 'validation.json')
    return summary


def _write_match(store, config, match, evidence, rounds, timezone_mapping, club_names, alias_sources, mapping_sources):
    country = config.competitions[match['competition_id']].country
    for side in ('home', 'away'):
        club_id = match[side + '_club_id']
        name = match[side + '_team']
        if club_id not in club_names:
            store.put('club', {'id': club_id, 'name': name, 'country': country}, evidence)
            club_names[club_id] = name
        for alias in {name, match[side + '_source_name']}:
            key = (match['provider'], match['sha256'], country, alias, club_id)
            if key not in alias_sources:
                store.add_alias('club', country, alias, club_id, evidence)
                alias_sources.add(key)
        key = (match['provider'], match['sha256'], country, match[side + '_source_name'], club_id)
        if key not in mapping_sources:
            store.map_provider(match['provider'], 'club', country + ':' + match[side + '_source_name'],
                               club_id, evidence, identifier_kind='source_name')
            mapping_sources.add(key)
    declaration = timezone_mapping.get(match['provider'], {}).get(match['competition_id'])
    if declaration:
        evidence['timezone_reference'] = declaration['reference']
    fixture_id = match['match_id']
    store.put('fixture', {'id': fixture_id, 'competition_id': match['competition_id'],
              'season_id': f"{match['competition_id']}:{match['season_start']}",
              'home_club_id': match['home_club_id'], 'away_club_id': match['away_club_id'],
              'scheduled_date': match['date'], 'scheduled_time': match['kickoff_local'],
              'actual_date': match['date'] if match.get('result_status', 'played') == 'played' else None,
              'actual_time': None, 'status': 'completed',
              'source_timezone': declaration['timezone'] if declaration else None,
              'round': rounds.get(match['sha256'], {}).get(match['source_row']),
              'neutral_site': None}, evidence, event_at=match['date'])
    source_key = '|'.join(str(match[key]) for key in ('competition_id', 'season_start', 'date',
                                                    'home_club_id', 'away_club_id'))
    store.map_provider(match['provider'], 'fixture', source_key, fixture_id, evidence,
                       identifier_kind='derived_source_key')
    store.put('result', {'id': fixture_id + ':result', 'fixture_id': fixture_id,
              'result_status': match.get('result_status', 'played'),
              'regular_home_goals': match['home_goals'], 'regular_away_goals': match['away_goals'],
              'halftime_home_goals': match['home_half_time_goals'],
              'halftime_away_goals': match['away_half_time_goals'],
              'extra_home_goals': match.get('extra_home_goals'),
              'extra_away_goals': match.get('extra_away_goals'),
              'penalty_home_goals': match.get('penalty_home_goals'),
              'penalty_away_goals': match.get('penalty_away_goals')}, evidence, event_at=match['date'])


def main():
    parser = argparse.ArgumentParser(description='Promote retained historical results into canonical SQLite records')
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--import-directory', type=Path)
    parser.add_argument('--database', type=Path, help='Override the configured canonical database')
    parser.add_argument('--timezones', type=Path, help='Verified provider/competition timezone declarations')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        directory = args.import_directory
        if directory is None:
            directory = Path(json.loads((config.output_directory / 'latest.json').read_text(encoding='utf-8'))['directory'])
        summary = promote_import(config, directory, args.database or config.canonical_directory / 'football.sqlite',
                                 load_timezone_mapping(args.timezones))
        print(json.dumps(summary, indent=2))
        if summary['quarantined'] or not summary['fixtures']:
            parser.exit(1, 'Promotion requires review; see the validation and quarantine reports.\n')
    except (ConfigError, DataError, OSError, KeyError, ValueError, sqlite3.Error) as exc:
        parser.exit(2, f'Canonical import error: {exc}\n')


if __name__ == '__main__':
    main()
