"""Result parsers retain date precision and report rejected rows explicitly."""

import csv
import io
import re
from datetime import date, datetime


PARSER_VERSION = 'results-v4'
MONTHS = {name: index for index, name in enumerate(
    ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'), 1)}
DATE_HEADER = re.compile(r'^\s*(?:\[)?(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+'
                         r'(?P<month>[A-Za-z]{3})\s+(?P<day>\d{1,2})'
                         r'(?:\s+(?P<year>\d{4}))?\s*(?:\])?\s*$')
SCORE = r'(?P<hg>\d+)-(?P<ag>\d+)(?:\s+\((?P<hh>\d+)-(?P<ah>\d+)\))?'
MODERN = re.compile(r'^(?P<home>.+?)\s+v\s+(?P<away>.+?)\s+' + SCORE + r'\s*$')
CLASSIC = re.compile(r'^(?P<home>.+?)\s+' + SCORE + r'\s+(?P<away>.+?)\s*$')
TIME = re.compile(r'^(\d{1,2}:\d{2})\s+')
EXTENDED = re.compile(r'^(?P<home>.+?)\s+v\s+(?P<away>.+?)\s+(?P<score>\d+-\d+.*)$')
PERIODS = re.compile(r'^(?:(?P<ph>\d+)-(?P<pa>\d+)\s+pen\.?\s+)?'
                     r'(?P<eh>\d+)-(?P<ea>\d+)\s+(?:a\.e\.t\.|aet)\s*'
                     r'\((?P<rh>\d+)-(?P<ra>\d+)(?:,\s*(?P<hh>\d+)-(?P<ha>\d+))?\)'
                     r'(?:\s+(?P<qh>\d+)-(?P<qa>\d+)\s+pen\.?)?$')
CLASSIC_EXTENDED = re.compile(r'^(?P<home>.+?)\s+(?P<score>' + PERIODS.pattern[1:-1]
                              + r')\s+(?P<away>.+)$')


def decode(data):
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp1252')


def _match(home, away, hg, ag, hh, ah, match_date, kickoff=None):
    home, away = home.strip(), away.strip()
    if not home or not away or home == away:
        raise ValueError('Invalid home/away team names')
    goals = [int(hg), int(ag)]
    if any(goal < 0 for goal in goals):
        raise ValueError('Negative score')
    halves = [int(value) if value not in (None, '') else None for value in (hh, ah)]
    if (halves[0] is None) != (halves[1] is None):
        raise ValueError('Incomplete halftime score')
    if any(half is not None and (half < 0 or half > full) for half, full in zip(halves, goals)):
        raise ValueError('Halftime score exceeds full-time score')
    if kickoff:
        datetime.strptime(kickoff, '%H:%M')
        kickoff = ':'.join(part.zfill(2) for part in kickoff.split(':'))
    return {'date': match_date.isoformat(), 'home_team': home, 'away_team': away,
            'home_goals': goals[0], 'away_goals': goals[1],
            'home_half_time_goals': halves[0], 'away_half_time_goals': halves[1],
            'kickoff_local': kickoff, 'kickoff_utc': None,
            'extra_home_goals': None, 'extra_away_goals': None,
            'penalty_home_goals': None, 'penalty_away_goals': None, 'result_status': 'played',
            'timestamp_precision': 'local_time_unverified_timezone' if kickoff else 'date_only'}


def parse_csv(data, season_start):
    reader = csv.DictReader(io.StringIO(decode(data)))
    required = {'Date', 'HomeTeam', 'AwayTeam', 'FTHG', 'FTAG'}
    if not required.issubset(reader.fieldnames or []):
        raise ValueError('CSV is missing required result columns')
    records, rejected, pending = [], [], 0
    for number, row in enumerate(reader, 2):
        if not any(value for key, value in row.items() if key is not None):
            continue
        if not row.get('FTHG') and not row.get('FTAG'):
            pending += 1
            continue
        try:
            match_date = None
            for fmt in ('%d/%m/%Y', '%d/%m/%y', '%Y-%m-%d'):
                try:
                    match_date = datetime.strptime(row['Date'].strip(), fmt).date()
                    break
                except ValueError:
                    pass
            if match_date is None or match_date.year not in (season_start, season_start + 1):
                raise ValueError('Missing or out-of-season match date')
            record = _match(row['HomeTeam'], row['AwayTeam'], row['FTHG'], row['FTAG'],
                            row.get('HTHG'), row.get('HTAG'), match_date, row.get('Time') or None)
            record['source_row'] = number
            records.append(record)
        except (ValueError, TypeError, AttributeError) as exc:
            rejected.append({'source_row': number, 'reason': str(exc)})
    return records, rejected, pending, tuple(reader.fieldnames)


def parse_text(data, season_start):
    text = decode(data)
    if text.lstrip().startswith('<') or not text.lstrip().startswith('='):
        raise ValueError('Source is not a Football.TXT document')
    records, rejected, pending = [], [], 0
    match_date = None
    first_month = None
    summary = re.search(r'^# Date\s+(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\s+'
                        r'([A-Za-z]{3})\s+\d{1,2}\s+(\d{4})', text, re.MULTILINE)
    if summary and int(summary[2]) == season_start:
        first_month = MONTHS.get(summary[1])
    for number, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        header = DATE_HEADER.fullmatch(line)
        if header:
            try:
                month = MONTHS[header['month']]
                if first_month is None:
                    first_month = month if month >= 7 else 7
                year = int(header['year']) if header['year'] else season_start + (month < first_month)
                # COVID-delayed seasons can continue in July/August of the
                # following year. Do not reset to the season's starting year.
                if (not header['year'] and match_date and match_date.year == season_start + 1
                        and month >= first_month and month >= match_date.month):
                    year = season_start + 1
                if year not in (season_start, season_start + 1):
                    raise ValueError('Out-of-season date header')
                match_date = date(year, month, int(header['day']))
            except (KeyError, ValueError):
                match_date = None
                rejected.append({'source_row': number, 'reason': 'Invalid date header'})
            continue
        if not line or line.startswith(('#', '=', '▪', '*')):
            continue
        # A malformed date header must not let following matches inherit an old date.
        if re.match(r'^(?:\[)?(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b', line):
            match_date = None
            rejected.append({'source_row': number, 'reason': 'Unsupported date header'})
            continue
        kickoff = TIME.match(line)
        if kickoff:
            line = line[kickoff.end():]
        awarded = line.endswith('[awarded]')
        if awarded:
            line = line[:-len('[awarded]')].rstrip()
        extended = EXTENDED.fullmatch(line) or (CLASSIC_EXTENDED.fullmatch(line) if ' v ' not in line else None)
        periods = PERIODS.fullmatch(extended['score']) if extended else None
        # A modern row with unsupported annotations must never be reinterpreted
        # as classic score-between-teams syntax.
        matched = MODERN.fullmatch(line) or (CLASSIC.fullmatch(line) if ' v ' not in line else None)
        if not periods and re.search(r'(?:a\.e\.t\.|\baet\b|\bpen\.)', line):
            matched = None
        if periods:
            try:
                if match_date is None:
                    raise ValueError('Result has no supported date header')
                record = _match(extended['home'], extended['away'], periods['rh'], periods['ra'],
                                periods['hh'], periods['ha'], match_date, kickoff[1] if kickoff else None)
                extra = [int(periods['eh']) - int(periods['rh']), int(periods['ea']) - int(periods['ra'])]
                if any(value < 0 for value in extra):
                    raise ValueError('After-extra-time score is below regular-time score')
                if periods['ph'] is not None and periods['qh'] is not None:
                    raise ValueError('Duplicate penalty scores')
                penalty = (periods['ph'], periods['pa']) if periods['ph'] is not None else (periods['qh'], periods['qa'])
                record.update(extra_home_goals=extra[0], extra_away_goals=extra[1],
                              penalty_home_goals=int(penalty[0]) if penalty[0] is not None else None,
                              penalty_away_goals=int(penalty[1]) if penalty[1] is not None else None,
                              source_row=number)
                records.append(record)
            except ValueError as exc:
                rejected.append({'source_row': number, 'reason': str(exc)})
            continue
        if matched:
            try:
                if match_date is None:
                    raise ValueError('Result has no supported date header')
                record = _match(matched['home'], matched['away'], matched['hg'], matched['ag'],
                                matched['hh'], matched['ah'], match_date,
                                kickoff[1] if kickoff else None)
                record['source_row'] = number
                record['result_status'] = 'awarded' if awarded else 'played'
                records.append(record)
            except ValueError as exc:
                rejected.append({'source_row': number, 'reason': str(exc)})
        elif ' v ' in line and not re.search(r'\d+-\d+', line):
            pending += 1
        elif re.search(r'\d+-\d+', line) or ' v ' in line:
            rejected.append({'source_row': number, 'reason': 'Unsupported result format'})
    return records, rejected, pending, ('date', 'home_team', 'away_team', 'home_goals',
                                      'away_goals', 'halftime', 'kickoff_local')
