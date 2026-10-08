"""Repeat the real-data milestone acceptance checks using retained canonical data."""

import argparse
import json
from pathlib import Path

from backend.canonical import CanonicalStore
from backend.config import DEFAULT_SETTINGS, PROJECT_ROOT, load_config
from backend.dataset_import import club_identity
from backend.historical import club_as_of, matches_as_of
from backend.sources import write_json
from backend.standings import calculate_standings, import_adjustments, publish_standings
from backend.temporal import DataError


def verify(config, database, adjustments=None):
    evidence = {'tables': [], 'club_history': [], 'checks': {}}
    expected = json.loads((PROJECT_ROOT / 'tests' / 'fixtures' / 'epl-2023-final.json').read_text())
    with CanonicalStore(database) as store:
        if adjustments:
            import_adjustments(store, adjustments)
        for competition, cutoff, count, clubs in (
                ('eng-premier-league', '2024-05-20', 380, 20),
                ('ger-bundesliga', '2024-05-20', 306, 18),
                ('esp-la-liga', '2024-05-27', 380, 20),
                ('fra-ligue-one', '2024-05-20', 306, 18),
                ('ita-serie-a', '2024-06-03', 380, 20)):
            table = calculate_standings(store, competition, 2023, cutoff, final=True)
            if table['matches_counted'] != count or len(table['rows']) != clubs or not table['final']:
                raise DataError('Incomplete or unexpected 2023/24 regular-season table: ' + competition)
            if competition == 'eng-premier-league':
                if [row['points'] for row in table['rows']] != expected['points_by_position']:
                    raise DataError('Premier League final points differ from official reference')
                for row, name in zip(table['rows'], expected['clubs_by_position']):
                    if row['club'] not in (name, name + ' FC'):
                        raise DataError('Premier League order differs from official reference: ' + row['club'])
                if 'points_adjustments_unverified' in table['flags']:
                    raise DataError('Premier League adjustment review is unavailable')
                evidence['checks']['epl_official_final_order_and_points'] = True
            published = publish_standings(config, table)
            evidence['tables'].append({'competition_id': competition, 'as_of': cutoff,
                      'matches': count, 'clubs': clubs, 'leader': table['rows'][0]['club'],
                      'leader_points': table['rows'][0]['points'], **published})
        leicester = club_identity(config, 'GB', 'Leicester City')[0]
        for day, competition in [('2009-04-25', 'eng-league-one'), ('2023-05-01', 'eng-premier-league'),
                                 ('2024-05-01', 'eng-championship')]:
            context = club_as_of(store, leicester, day)
            memberships = [row['data']['competition_id'] for row in context['memberships']]
            if competition not in memberships:
                raise DataError('Leicester historical membership does not match observed division')
            if context['squad'] or context['managers'] or not {'squad_unavailable', 'manager_unavailable'} <= set(context['flags']):
                raise DataError('Results-only personnel coverage should remain explicitly unavailable')
            evidence['club_history'].append({'club_id': leicester, 'as_of': day,
                                             'competitions': memberships, 'flags': context['flags']})
        retrospective = matches_as_of(store, '2023-09-01', 'eng-premier-league', 'eng-premier-league:2023')
        contemporary = matches_as_of(store, '2023-09-01', 'eng-premier-league', 'eng-premier-league:2023',
                                     known_at='2023-09-01T23:59:59Z')
        if not retrospective['matches'] or contemporary['matches']:
            raise DataError('Retrospective/current-source and contemporary availability checks failed')
        evidence['checks']['historical_matches'] = {'retrospective_count': len(retrospective['matches']),
                            'contemporary_count': len(contemporary['matches']), 'flags': contemporary['flags']}
        evidence['checks']['foreign_keys'] = [list(row) for row in store.connection.execute('PRAGMA foreign_key_check')]
        if evidence['checks']['foreign_keys']:
            raise DataError('Canonical foreign-key violations')
        evidence['checks']['entity_counts'] = {table: store.connection.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                              for table in ('fixtures', 'results', 'club_memberships', 'players', 'managers')}
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, default=DEFAULT_SETTINGS)
    parser.add_argument('--database', type=Path)
    parser.add_argument('--adjustments', type=Path, help='Explicitly import sourced standings events before verification')
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        report = verify(config, args.database or config.canonical_directory / 'football.sqlite', args.adjustments)
        path = config.reports_directory / 'milestone2-verification.json'
        write_json(path, report)
        print(json.dumps({'report': str(path), 'checks': report['checks'], 'tables': report['tables']}, indent=2))
    except (ValueError, OSError, KeyError) as exc:
        parser.exit(2, f'Milestone verification error: {exc}\n')


if __name__ == '__main__':
    main()
