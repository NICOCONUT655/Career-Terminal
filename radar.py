"""Source-backed recruitment dates and calendar snapshot."""
import calendar
import csv
import datetime as dt
import hashlib
from collections import defaultdict

from offers import normalized_url, text_key

COLUMNS = ['company', 'programme', 'region', 'cycle', 'status', 'opening_date', 'window_start',
           'window_end', 'deadline', 'rolling', 'verified_on', 'source_url', 'notes']


def program_key(row):
    return tuple(text_key(row[key]) for key in ('company', 'programme', 'region'))


def read_radar(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        observations = list(csv.DictReader(stream))
    by_cycle = {}
    for row in observations:
        if not normalized_url(row['source_url']) or row['status'] not in {'watch', 'announced', 'open', 'historical'}:
            raise ValueError(f'Source ou statut radar invalide : {row["programme"]}')
        for field in ('opening_date', 'deadline', 'verified_on'):
            if row[field]:
                row[field] = dt.date.fromisoformat(row[field])
        key = (*program_key(row), int(row['cycle']))
        previous = by_cycle.get(key)
        if previous is None or (row['verified_on'] or dt.date.min) >= (previous['verified_on'] or dt.date.min):
            by_cycle[key] = row
    history = defaultdict(dict)
    for row in observations:
        if row['status'] == 'historical' and row['opening_date']:
            history[program_key(row)][int(row['cycle'])] = row
    result = []
    for key, row in by_cycle.items():
        row = dict(row)
        past = sorted((cycle, other) for cycle, other in history[key[:3]].items() if cycle < key[3])
        if row['status'] == 'watch' and not row['opening_date'] and len(past) >= 2:
            projected = []
            for cycle, other in past[-3:]:
                previous = other['opening_date']
                year = previous.year + key[3] - cycle
                projected.append(dt.date(year, previous.month, min(previous.day, calendar.monthrange(year, previous.month)[1])))
            if (max(projected) - min(projected)).days <= 60:
                row['status'] = 'estimated'
                row['window_start'] = min(projected)
                row['window_end'] = max(projected)
                row['notes'] = 'Estimation sur dates officielles historiques : ' + ', '.join(
                    f'{other["opening_date"]} ({other["source_url"]})' for _, other in past[-3:])
        result.append(row)
    return result


def event_uid(identity, kind):
    return hashlib.sha256(f'{identity}|{kind}'.encode()).hexdigest() + '@career-terminal.local'


def calendar_snapshot(path, programmes, jobs, today):
    events = {}
    for row in programmes:
        if row['status'] == 'historical':
            continue
        identity = (*program_key(row), row['cycle'])
        description = row['source_url']
        name = f'{row["company"]} — {row["programme"]} {row["cycle"]}'
        for kind, field in [('Ouverture', 'opening_date'), ('Deadline', 'deadline'), ('Estimation', 'window_start')]:
            day = row[field]
            if isinstance(day, dt.date) and day >= today:
                end = row['window_end'] if kind == 'Estimation' else day
                events[event_uid(identity, 'Ouverture' if kind == 'Estimation' else kind)] = (kind, name, day, end, description)
    for row in jobs:
        day = row[10]
        if day and day >= today:
            events[event_uid(row[0], 'Deadline')] = ('Deadline', f'{row[1]} — {row[2]}', day, day, row[15])
    stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    def escape(value):
        return str(value or '').replace('\\', '\\\\').replace('\r', '').replace('\n', '\\n').replace(',', '\\,').replace(';', '\\;')

    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Career Terminal//FR', 'CALSCALE:GREGORIAN']
    for uid, (kind, name, day, end, description) in sorted(events.items()):
        lines += ['BEGIN:VEVENT', f'UID:{uid}', f'DTSTAMP:{stamp}', f'DTSTART;VALUE=DATE:{day:%Y%m%d}',
                  f'DTEND;VALUE=DATE:{end + dt.timedelta(days=1):%Y%m%d}',
                  f'SUMMARY:{escape(kind + " — " + name)}', f'DESCRIPTION:{escape(description)}']
        for days in ((7, 1) if kind == 'Deadline' else (30, 14, 7, 1)):
            if (day - today).days >= days:
                lines += ['BEGIN:VALARM', 'ACTION:DISPLAY', f'TRIGGER:-P{days}D', f'DESCRIPTION:{escape(kind + " — " + name)}', 'END:VALARM']
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    with path.open('wb') as stream:
        for line in lines:
            segment = ''
            width = 0
            for character in line:
                size = len(character.encode())
                if width + size > 75:
                    stream.write((segment + '\r\n').encode())
                    segment, width = ' ', 1
                segment += character
                width += size
            stream.write((segment + '\r\n').encode())
