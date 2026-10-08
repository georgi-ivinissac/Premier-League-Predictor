"""Observed coverage, never a promise of complete historical provider data."""

from collections import defaultdict


UNSUPPORTED_TYPES = ('fixtures', 'match_statistics', 'squads', 'lineups', 'player_statistics',
                     'manager_tenures', 'transfers', 'contracts', 'injuries', 'valuations')


def build_coverage(config, requests, matches, seasons, selected):
    grouped = defaultdict(list)
    for match in matches:
        grouped[(match['competition_id'], match['season_start'])].append(match)
    attempts = defaultdict(list)
    for request in requests:
        attempts[(request['competition_id'], request['season_start'])].append(request)
    rows = []
    for competition_id in sorted(selected):
        for season in seasons[competition_id]:
            key = (competition_id, season)
            records = grouped[key]
            sources = attempts[key]
            count = len(records)
            unavailable = {source['status'] for source in sources}
            if records:
                status = 'observed'  # Observed is deliberately not labelled "complete".
            elif 'parse_error' in unavailable or any(source.get('rejected_rows') for source in sources):
                status = 'parse_error'
            elif 'ok' in unavailable:
                status = 'no_results_in_range'
            elif unavailable and unavailable <= {'missing_source'}:
                status = 'source_not_found'
            elif 'offline_missing' in unavailable:
                status = 'offline_missing'
            else:
                status = 'retrieval_failed' if sources else 'unmapped'
            base = {'competition_id': competition_id, 'season_start': season,
                    'season': f'{season}-{(season + 1) % 100:02d}',
                    'earliest_date': min((match['date'] for match in records), default=None),
                    'latest_date': max((match['date'] for match in records), default=None),
                    'result_count': count, 'source_statuses': sorted(unavailable),
                    'rejected_rows': sum(source.get('rejected_rows', 0) for source in sources),
                    'stale_cache': any(source.get('stale', False) for source in sources)}
            rows.append({**base, 'data_type': 'results', 'status': status, 'populated_count': count})
            for data_type, field in (('halftime_scores', 'home_half_time_goals'),
                                     ('kickoff_times', 'kickoff_local')):
                populated = sum(match[field] is not None for match in records)
                field_status = 'observed' if count and populated == count else (
                    'partial' if populated else 'missing')
                rows.append({**base, 'data_type': data_type, 'status': field_status,
                             'populated_count': populated})
            for data_type in UNSUPPORTED_TYPES:
                rows.append({**base, 'data_type': data_type, 'status': 'not_imported',
                             'populated_count': 0})
    return {'rows': rows, 'scope_gaps': [
        'Domestic cups, continental competitions, and friendlies have no enabled result mappings.',
        'Observed counts do not establish full-season completeness.',
        'Kickoff times are explicit source local times; UTC and timezone verification are pending.',
        'No player/manager coverage is implied by a populated league result file.',
        'Missing source files are observed gaps at retrieval time, not proof that no other source exists.',
        'Club membership describes observed league appearances, not exact registration dates.',
    ]}


def coverage_markdown(config, coverage, run):
    result_rows = [row for row in coverage['rows'] if row['data_type'] == 'results']
    lines = ['# Historical import coverage', '',
             f"Generated: {run['generated_at']}. Run: `{run['run_id']}`.", '',
             f"Imported **{run['match_count']}** distinct results. Offline: `{run['offline']}`.", '',
             'Coverage is measured from this run; observed files are not certified complete seasons.', '',
             '| Competition | Earliest result | Latest result | Results | Seasons with results / attempted |',
             '| --- | --- | --- | ---: | ---: |']
    for identifier in sorted({row['competition_id'] for row in result_rows}):
        rows = [row for row in result_rows if row['competition_id'] == identifier]
        dates = [row['earliest_date'] for row in rows if row['earliest_date']]
        latest = [row['latest_date'] for row in rows if row['latest_date']]
        lines.append(f"| {config.competitions[identifier].name} | {min(dates) if dates else 'Unavailable'} | "
                     f"{max(latest) if latest else 'Unavailable'} | {sum(row['result_count'] for row in rows)} | "
                     f"{sum(bool(row['result_count']) for row in rows)} / {len(rows)} |")
    lines += ['', '## Gaps and unsupported data', '']
    lines.extend('- ' + gap for gap in coverage['scope_gaps'])
    lines += ['', 'Player, manager, squad, lineup, contract, injury, transfer, valuation, detailed match-statistics, '
              'and structured fixture datasets are not imported. Requirements are documented in '
              '`docs/provider-audit.md`.', '', '## Coverage by competition and season', '',
              'The JSON report adds separate rows for every data type, including missing fields and unsupported imports.', '',
              '| Competition ID | Season | Results | Status | Rejected source rows | Stale cache |',
              '| --- | --- | ---: | --- | ---: | --- |']
    for row in result_rows:
        lines.append(f"| {row['competition_id']} | {row['season']} | {row['result_count']} | {row['status']} | "
                     f"{row['rejected_rows']} | {row['stale_cache']} |")
    lines += ['', '## Field coverage', '',
              '| Data type | Populated / imported results | Interpretation |',
              '| --- | ---: | --- |']
    for data_type in ('halftime_scores', 'kickoff_times'):
        rows = [row for row in coverage['rows'] if row['data_type'] == data_type]
        lines.append(f"| {data_type} | {sum(row['populated_count'] for row in rows)} / {run['match_count']} | "
                     'Observed fields only; missing values remain explicit. |')
    return '\n'.join(lines) + '\n'
