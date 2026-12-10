"""Radar of future recruitment openings.

1. Observed openings: the earliest dated offer of each (employer, programme, cycle) found
   in the collected offers. An offer only counts when its date is reliable: an ATS
   publication date earlier than the first observation, or a first observation made after
   the employer's initial inventory.
2. Projection for the next cycles, without any year limit: same day of year as the
   observed openings, « Estimation » from two consistent cycles, « Indicatif » from one.
3. Page watch: daily fingerprint of the official student pages listed in radar.csv,
   robots.txt respected, to flag a change (opening, new deadline) to check by hand.
"""
import calendar
import datetime as dt
import hashlib
import html
import json
import re
import urllib.robotparser
from collections import defaultdict
from html.parser import HTMLParser
from urllib.parse import urlsplit

import requests

from offers import text_key

USER_AGENT = 'CareerTerminal/1.1 (veille personnelle; une requete par page et par jour)'
PROGRAMMES = [
    ('VIE', r'\bv\.?\s?i\.?\s?e\b|volontariat international'),
    ('Off-cycle', r'off[\s-]?cycle'),
    ('Summer', r'summer|été|estival'),
    ('Graduate', r'graduate|new analyst|analyst program|full[\s-]?time analyst|jeune diplômé'),
    ('Stage / Internship', r'intern(ship)?|stage|stagiaire|placement|working student|werkstudent'),
]
YEAR = re.compile(r'(?<!\d)(20[2-9]\d)(?!\d)')
OPEN_WORDS = re.compile(r'applications? (are )?(now )?open|now accepting|apply now|candidatures? (sont )?ouvertes|postulez', re.I)
CLOSED_WORDS = re.compile(r'applications? (are )?(now )?closed|closed for|candidatures? (sont )?fermées|no longer accepting', re.I)


def programme_of(title):
    for name, pattern in PROGRAMMES:
        if re.search(pattern, title or '', re.I):
            return name
    return None


def day(value):
    try:
        return dt.date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def observed_openings(rows):
    """{(company, programme, cycle): (date, offer title, url)} from reliable dates only."""
    inventory = {}
    for row in rows:
        first = day(row.get('first_seen'))
        if first:
            company = row.get('company')
            inventory[company] = min(first, inventory.get(company, first))
    result = {}
    for row in rows:
        programme = programme_of(row.get('title'))
        years = [int(y) for y in YEAR.findall(row.get('title') or '')]
        if not programme or not years:
            continue
        first, posted = day(row.get('first_seen')), day(row.get('posted'))
        if posted and first and posted < first:
            opened = posted
        elif first and first > inventory.get(row.get('company'), first):
            opened = first
        else:
            continue
        key = (row.get('company'), programme, max(years))
        if key not in result or opened < result[key][0]:
            result[key] = (opened, row.get('title'), row.get('url'))
    return result


def shifted(date, years):
    year = date.year + years
    return dt.date(year, date.month, min(date.day, calendar.monthrange(year, date.month)[1]))


def projections(observed, today):
    """Rows for the UPCOMING sheet: observed openings and the next expected window."""
    history = defaultdict(dict)
    for (company, programme, cycle), value in observed.items():
        history[(company, programme)][cycle] = value
    rows = []
    for (company, programme), cycles in sorted(history.items(), key=lambda item: str(item[0])):
        for cycle, (opened, title, url) in sorted(cycles.items()):
            rows.append([company, programme, cycle, 'Ouverture observée', opened, None, None, title, url])
        last = max(cycles)
        target = last + 1
        while shifted(cycles[last][0], target - last) < today - dt.timedelta(days=30):
            target += 1
        projected = [shifted(opened, target - cycle) for cycle, (opened, _, _) in cycles.items()]
        spread = (max(projected) - min(projected)).days
        status = 'Estimation' if len(cycles) >= 2 and spread <= 60 else 'Indicatif (1 cycle)' if len(cycles) == 1 else None
        if status:
            start = min(projected) - dt.timedelta(days=14)
            rows.append([company, programme, target, status, None, start, max(projected) + dt.timedelta(days=14),
                         'Projection sur ' + ', '.join(f'{c}: {o[0].isoformat()}' for c, o in sorted(cycles.items())),
                         cycles[last][2]])
    return rows


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ('script', 'style', 'noscript', 'svg')

    def handle_endtag(self, tag):
        self.skip -= tag in ('script', 'style', 'noscript', 'svg') and self.skip > 0

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def visible_text(markup):
    parser = _Text()
    parser.feed(markup)
    return ' '.join(html.unescape(' '.join(parser.parts)).split())


def allowed(url, session, cache):
    parts = urlsplit(url)
    root = f'{parts.scheme}://{parts.netloc}'
    if root not in cache:
        robots = urllib.robotparser.RobotFileParser()
        try:
            response = session.get(root + '/robots.txt', timeout=20)
            robots.parse(response.text.splitlines() if response.status_code == 200 else [])
            if response.status_code in (401, 403):
                robots.disallow_all = True
        except requests.RequestException:
            robots.disallow_all = True
        cache[root] = robots
    return cache[root].can_fetch(USER_AGENT, url)


def watch_pages(pages, previous, today, excluded_companies=(), fetch=None):
    """pages: [(company, programme, url)]. Returns the new state {url: {...}}."""
    session = requests.Session()
    session.headers['User-Agent'] = USER_AGENT
    robots_cache = {}
    state = dict(previous)
    for company, programme, url in pages:
        entry = dict(state.get(url, {}), company=company, programme=programme, checked=today.isoformat())
        if company in excluded_companies:
            entry.update(status='Non surveillée', detail='Conditions d’utilisation : contrôle manuel.')
        elif fetch is None and not allowed(url, session, robots_cache):
            entry.update(status='Non surveillée', detail='robots.txt ne permet pas la lecture automatique.')
        else:
            try:
                if fetch:
                    markup = fetch(url)
                else:
                    response = session.get(url, timeout=30)
                    if response.status_code != 200:
                        raise RuntimeError(f'HTTP {response.status_code}')
                    markup = response.text
                text = visible_text(markup)
                digest = hashlib.sha256(text_key(text).encode()).hexdigest()
                signals = ('ouverture' if OPEN_WORDS.search(text) else '') + (' fermeture' if CLOSED_WORDS.search(text) else '')
                changed = entry.get('digest') not in (None, digest)
                if changed or 'digest' not in entry:
                    entry['changed'] = today.isoformat() if changed else entry.get('changed', '')
                entry.update(digest=digest, signals=signals.strip(), status='Modifiée' if changed else 'Surveillée',
                             detail='Changement détecté : vérifier la page.' if changed else 'Aucun changement.')
            except Exception as error:  # network errors never stop the report
                entry.update(status='Erreur', detail=str(error)[:150])
        state[url] = entry
    return state


def load_state(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save_state(path, state):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1, sort_keys=True), encoding='utf-8')
    tmp.replace(path)


if __name__ == '__main__':
    import csv
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent
    state_path = root / 'state' / 'radar_watch.json'
    with (root / 'radar.csv').open(encoding='utf-8-sig', newline='') as stream:
        pages = list(dict.fromkeys((r['company'], r['programme'], r['source_url'])
                                   for r in csv.DictReader(stream) if r['status'] in ('watch', 'open', 'announced')))
    from coverage import RESTRICTED
    new = watch_pages(pages, load_state(state_path), dt.date.today(), set(RESTRICTED))
    save_state(state_path, new)
    for url, entry in new.items():
        print(f"{entry['status']:<15} {entry['company']} — {entry['programme']} {entry.get('signals', '')}")
    sys.exit(0)
