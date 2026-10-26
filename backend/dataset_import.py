"""Import configured league histories and publish provenance and coverage reports."""

import argparse
import csv
import hashlib
import json
import sys
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backend.config import ConfigError, DEFAULT_SETTINGS, load_config
from backend.coverage import build_coverage, coverage_markdown
from backend.parsers import PARSER_VERSION, parse_csv, parse_text
from backend.sources import SourceStore, timestamp, write_json


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def club_identity(config, country, name):
    name = unicodedata.normalize('NFC', ' '.join(name.split()))
    lookup = {unicodedata.normalize('NFC', ' '.join(alias.split())).casefold(): canonical
              for alias, canonical in config.club_aliases.get(country, {}).items()}
    canonical = lookup.get(name.casefold(), name)
    return 'club-' + _digest([country, canonical.casefold()])[:20], canonical


def merge_records(records):
    """Whole-record precedence; preserve every observation, conflict, and source."""
    grouped = defaultdict(list)
    for record in records:
        key = (record['competition_id'], record['season_start'], record['date'],
               record['home_club_id'], record['away_club_id'])
        grouped[key].append(record)
    merged, conflicts = [], []
    values = ('home_goals', 'away_goals', 'home_half_time_goals', 'away_half_time_goals', 'kickoff_local',
              'extra_home_goals', 'extra_away_goals', 'penalty_home_goals', 'penalty_away_goals', 'result_status')
    for key in sorted(grouped):
        observations = sorted(grouped[key], key=lambda row: (
            row['provider_priority'], row['provider'], row['source'], row['source_row'], _digest(row)))
        selected = dict(observations[0])
        selected['match_id'] = 'match-' + _digest(key)[:24]
        selected['provenance'] = [
            {name: observation[name] for name in ('provider', 'source', 'source_row', 'sha256',
                                                 'retrieved_at', 'parser_version')}
            for observation in observations]
        differing = [name for name in values if len({row.get(name) for row in observations}) > 1]
        if differing:
            conflicts.append({'match_id': selected['match_id'], 'fields': differing,
                              'selected_provider': selected['provider'],
                              'selected_source': selected['source'], 'observations': observations})
        merged.append(selected)
    return merged, conflicts


def membership_history(config, matches, seasons):
    groups = {}
    for match in matches:
        competition = config.competitions[match['competition_id']]
        if competition.competition_type != 'league':
            continue
        for side in ('home', 'away'):
            key = (match[side + '_club_id'], match['season_start'], competition.id)
            if key not in groups:
                groups[key] = {'club_id': key[0], 'club_name': match[side + '_team'],
                               'country': competition.country, 'season_start': key[1],
                               'competition_id': competition.id, 'division': competition.division,
                               'first_observed_date': match['date'], 'last_observed_date': match['date'],
                               'match_count': 0, 'opponents': set()}
            member = groups[key]
            member['first_observed_date'] = min(member['first_observed_date'], match['date'])
            member['last_observed_date'] = max(member['last_observed_date'], match['date'])
            member['match_count'] += 1
            member['opponents'].add(match[('away' if side == 'home' else 'home') + '_club_id'])
    memberships = []
    for key in sorted(groups):
        member = groups[key]
        member['opponents'] = sorted(member['opponents'])
        memberships.append(member)
    tracked = []
    for country, name in config.tracked_clubs:
        club_id, canonical = club_identity(config, country, name)
        history = sorted((member for member in memberships if member['club_id'] == club_id),
                         key=lambda member: (member['season_start'], member['competition_id']))
        by_season = defaultdict(list)
        for member in history:
            by_season[member['season_start']].append(member)
        transitions = []
        for season in sorted(by_season):
            previous = by_season.get(season - 1, [])
            current = by_season[season]
            if len(previous) == len(current) == 1:
                old, new = previous[0], current[0]
                if old['division'] != new['division']:
                    transitions.append({'season_start': season,
                                        'from_competition': old['competition_id'],
                                        'to_competition': new['competition_id'],
                                        'direction': 'promotion' if new['division'] < old['division'] else 'relegation',
                                        'basis': 'observed league appearances in consecutive seasons'})
        tracked.append({'club_id': club_id, 'club_name': canonical, 'history': history,
                        'transitions': transitions,
                        'ambiguous_seasons': sorted(season for season, members in by_season.items() if len(members) > 1),
                        'missing_seasons': sorted({season for identifier, requested in seasons.items()
                                                  if config.competitions[identifier].country == country
                                                  and config.competitions[identifier].competition_type == 'league'
                                                  for season in requested} - set(by_season)),
                        'status': 'observed' if history else 'not_observed'})
    return memberships, tracked


def import_seasons(config, selected, today, season_starts=None, incremental=False):
    selections = {}
    for identifier in selected:
        competition = config.competitions[identifier]
        available = config.historical.season_start_years(competition, today=today)
        if incremental:
            latest = today.year if competition.season_format == 'calendar_year' or today.month >= 7 \
                else today.year - 1
            if config.historical.end_year is not None:
                latest = min(latest, config.historical.end_year)
            available = (year for year in available if year == latest)
        if season_starts is not None:
            requested = set(season_starts)
            available = (year for year in available if year in requested)
        selections[identifier] = sorted(set(available))
    return selections


def run_import(config, competition_ids=None, season_starts=None, offline=None, store=None, progress=None,
               incremental=False):
    selected = tuple(config.enabled_competitions if competition_ids is None else competition_ids)
    if not selected or any(identifier not in config.enabled_competitions for identifier in selected):
        raise ConfigError('Import selection must contain enabled competition IDs')
    if season_starts is not None and any(type(year) is not int or not 1 <= year <= 9998 for year in season_starts):
        raise ConfigError('Season start years must be integers from 1 to 9998')
    store = store or SourceStore(config, offline=offline)
    today = date.today()
    seasons = import_seasons(config, selected, today, season_starts, incremental)
    if not any(seasons.values()):
        raise ConfigError('Selected seasons do not overlap the configured historical range')
    observations, requests, quarantine = [], [], []
    providers = sorted((provider for provider in config.providers.values() if provider.enabled),
                       key=lambda provider: (provider.priority, provider.id))
    for identifier in sorted(selected):
        competition = config.competitions[identifier]
        for season in seasons[identifier]:
            for provider in providers:
                if identifier not in provider.mappings:
                    continue
                # Aliases are candidate files; import all existing candidates to
                # preserve disagreements rather than hiding them behind a fallback.
                for source in provider.result_locations(identifier, season):
                    result = store.retrieve(provider, source)
                    metadata = dict(result.metadata, competition_id=identifier, season_start=season,
                                    parser_version=PARSER_VERSION, parsed_rows=0, imported_rows=0,
                                    rejected_rows=0, pending_rows=0, filtered_rows=0)
                    if metadata['status'] == 'ok':
                        parser = parse_csv if provider.kind == 'http_csv' else parse_text
                        try:
                            parsed, rejected, pending, fields = parser(result.data, season)
                            metadata.update(parsed_rows=len(parsed), rejected_rows=len(rejected),
                                            pending_rows=pending, source_fields=list(fields),
                                            field_coverage={
                                                'dated_results': len(parsed),
                                                'halftime_scores': sum(row['home_half_time_goals'] is not None
                                                                       for row in parsed),
                                                'explicit_local_kickoff': sum(row['kickoff_local'] is not None
                                                                             for row in parsed),
                                                'verified_utc_kickoff': 0})
                            for invalid in rejected:
                                quarantine.append({**invalid, 'provider': provider.id, 'source': source,
                                                   'sha256': metadata['sha256'], 'competition_id': identifier,
                                                   'season_start': season})
                            for record in parsed:
                                if not config.historical.contains(date.fromisoformat(record['date']), today=today):
                                    metadata['filtered_rows'] += 1
                                    continue
                                for side in ('home', 'away'):
                                    club_id, name = club_identity(config, competition.country, record[side + '_team'])
                                    record[side + '_club_id'] = club_id
                                    record[side + '_source_name'] = record[side + '_team']
                                    record[side + '_team'] = name
                                if record['home_club_id'] == record['away_club_id']:
                                    metadata['rejected_rows'] += 1
                                    quarantine.append({'reason': 'Aliases resolve both opponents to the same club',
                                                       'source': source, 'source_row': record['source_row']})
                                    continue
                                record.update(competition_id=identifier, season_start=season,
                                              provider=provider.id, provider_priority=provider.priority,
                                              source=source, sha256=metadata['sha256'],
                                              retrieved_at=metadata['retrieved_at'], parser_version=PARSER_VERSION)
                                observations.append(record)
                                metadata['imported_rows'] += 1
                        except (ValueError, UnicodeError, csv.Error) as exc:
                            metadata.update(status='parse_error', reason=str(exc))
                    requests.append(metadata)
                if progress:
                    progress(identifier, season, len(observations))
    matches, conflicts = merge_records(observations)
    memberships, tracked = membership_history(config, matches, seasons)
    coverage = build_coverage(config, requests, matches, seasons, selected)
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run = {'run_id': run_id, 'generated_at': timestamp(store.clock()),
           'parser_version': PARSER_VERSION, 'offline': store.offline,
           'match_count': len(matches), 'observation_count': len(observations),
           'conflict_count': len(conflicts), 'quarantined_row_count': len(quarantine),
           'competition_ids': list(sorted(selected)), 'seasons': seasons,
           'provider_precedence': [provider.id for provider in providers],
           'configuration': config.summary()}
    output = config.output_directory / 'runs' / run_id
    output.mkdir(parents=True, exist_ok=True)
    with (output / 'matches.jsonl').open('w', encoding='utf-8') as stream:
        for match in matches:
            stream.write(json.dumps(match, sort_keys=True, ensure_ascii=False) + '\n')
    for name, value in (('run', run), ('provenance', requests), ('conflicts', conflicts),
                        ('quarantine', quarantine), ('memberships', memberships),
                        ('tracked_clubs', tracked), ('coverage', coverage)):
        write_json(output / (name + '.json'), value)
    (output / 'coverage.md').write_text(coverage_markdown(config, coverage, run), encoding='utf-8')
    reports = config.reports_directory / 'imports' / run_id
    for name, value in (('run', run), ('coverage', coverage), ('conflicts', conflicts),
                        ('quarantine', quarantine), ('tracked_clubs', tracked)):
        write_json(reports / (name + '.json'), value)
    (reports / 'coverage.md').write_text(coverage_markdown(config, coverage, run), encoding='utf-8')
    write_json(config.output_directory / 'latest.json', {'run_id': run_id, 'directory': str(output)})
    return {'run': run, 'directory': output, 'reports_directory': reports, 'matches': matches, 'coverage': coverage,
            'conflicts': conflicts, 'tracked_clubs': tracked, 'provenance': requests}


def main():
    parser = argparse.ArgumentParser(description='Import historical league results with coverage and provenance')
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--offline', action='store_true', default=None)
    parser.add_argument('--competitions', nargs='+', help='Enabled stable competition IDs')
    parser.add_argument('--seasons', nargs='+', type=int, help='Season start years, e.g. 1999 2023')
    parser.add_argument('--incremental', action='store_true',
                        help='import only the latest currently active season for each competition')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        result = run_import(config, args.competitions, args.seasons, offline=args.offline,
                            incremental=args.incremental,
                            progress=lambda competition, season, count: print(
                                f'{competition} {season}: {count} observations so far', flush=True))
    except (ConfigError, OSError) as exc:
        parser.exit(2, f'Import error: {exc}\n')
    print(f"Imported {result['run']['match_count']} results; staged: {result['directory']}; reports: {result['reports_directory']}")
    return 0 if result['run']['match_count'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
