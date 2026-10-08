"""Explicit dates and UTC conversion without inventing missing clock times."""

from datetime import date, datetime, timedelta, timezone
from importlib.metadata import PackageNotFoundError, version
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class DataError(ValueError):
    """A canonical record violates its storage contract."""


def iso_date(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
        raise DataError('Dates must use YYYY-MM-DD')
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise DataError('Invalid calendar date') from exc


def utc_timestamp(value):
    if not isinstance(value, str):
        raise DataError('Timestamps must be ISO strings with an explicit UTC offset')
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('Missing timezone offset')
        return parsed.astimezone(timezone.utc).isoformat(timespec='microseconds')
    except ValueError as exc:
        raise DataError('Timestamps require a valid date, time, and explicit offset') from exc


def event_timestamp(value):
    return iso_date(value) if isinstance(value, str) and len(value) == 10 else utc_timestamp(value)


def timezone_data_version():
    try:
        return 'tzdata-' + version('tzdata')
    except PackageNotFoundError:
        return 'system-IANA'


def _zone(name):
    if name == 'UTC':
        return timezone.utc
    if re.fullmatch(r'[+-]\d{2}:\d{2}', name):
        hours, minutes = int(name[1:3]), int(name[4:])
        if hours > 23 or minutes > 59:
            raise DataError('Invalid fixed timezone offset')
        return timezone((1 if name[0] == '+' else -1) * timedelta(hours=hours, minutes=minutes))
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise DataError('Unknown IANA timezone or missing timezone data; install requirements.txt') from exc


def normalize_kickoff(local_date=None, local_time=None, source_timezone=None, fold=None, utc=None):
    if fold is not None and (type(fold) is not int or fold not in (0, 1)):
        raise DataError('DST fold must be 0 or 1')
    if source_timezone is not None and (not isinstance(source_timezone, str) or not source_timezone):
        raise DataError('Source timezone must be a nonempty name or offset')
    if local_date is not None:
        local_date = iso_date(local_date)
    supplied_utc = utc_timestamp(utc) if utc is not None else None
    if local_time is None:
        if supplied_utc and local_date:
            raise DataError('Date-only records cannot be assigned a clock time')
        return {'date': local_date, 'time': None, 'utc': supplied_utc,
                'precision': 'instant' if supplied_utc else ('date_only' if local_date else 'unknown'),
                'source_timezone': source_timezone, 'fold': fold}
    if local_date is None or not isinstance(local_time, str):
        raise DataError('A local kickoff time requires a date and a time string')
    try:
        if not re.fullmatch(r'\d{2}:\d{2}(?::\d{2})?', local_time):
            raise ValueError('Invalid time format')
        naive = datetime.fromisoformat(local_date + 'T' + local_time)
    except ValueError as exc:
        raise DataError('Invalid local kickoff time') from exc
    if source_timezone is None:
        return {'date': local_date, 'time': local_time, 'utc': supplied_utc,
                'precision': 'instant' if supplied_utc else 'local_time_unresolved',
                'source_timezone': None, 'fold': fold}
    zone = _zone(source_timezone)
    candidates = {}
    for candidate_fold in (0, 1):
        aware = naive.replace(tzinfo=zone, fold=candidate_fold)
        converted = aware.astimezone(timezone.utc)
        if converted.astimezone(zone).replace(tzinfo=None) == naive:
            candidates[candidate_fold] = converted.isoformat(timespec='microseconds')
    if not candidates:
        raise DataError('Local kickoff falls in a nonexistent DST time')
    ambiguous = len(set(candidates.values())) > 1
    if ambiguous and fold is None:
        raise DataError('Ambiguous local kickoff requires an explicit DST fold')
    chosen = candidates.get(fold if fold is not None else 0)
    if chosen is None or (supplied_utc is not None and supplied_utc != chosen):
        raise DataError('Supplied UTC kickoff conflicts with the local time and timezone')
    return {'date': local_date, 'time': local_time, 'utc': chosen,
            'precision': 'second' if len(local_time) == 8 else 'minute',
            'source_timezone': source_timezone, 'fold': fold}
