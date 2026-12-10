"""Public job boards run by governments, used to find employers that are not in the list.

- Germany: Bundesagentur für Arbeit, Jobsuche API (public, documented at bund.dev, public client id).
- Singapore: MyCareersFuture (Workforce Singapore), public jobs API used by the official site.
Only finance / markets searches for early-career roles, a few hundred results each, once a day.
Each offer keeps the board's official posting page; offers already collected from the employer's own
career site are dropped (same employer + title + city), so the employer's link always wins.
Free, no account, no secret. Results go to state/boards.json (kept on the « etat » branch).
"""
import datetime as dt
import json
import re
import sys
import time
import unicodedata
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state' / 'boards.json'
USER_AGENT = 'Mozilla/5.0 (compatible; CareerTerminal/1.0; personal job tracker)'
KEEP_DAYS = 21  # an offer not seen for 3 weeks on a board that answered is considered closed
BA_URL = 'https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs'
BA_KEY = 'jobboerse-jobsuche'  # public client id published by the Bundesagentur (not a secret)
BA_SEARCHES = [  # (keywords, offer type 34 = internship / trainee, 1 = job)
    ('Praktikum Investment Banking', 34), ('Praktikum Asset Management', 34), ('Praktikum Trading', 34),
    ('Praktikum Kapitalmarkt', 34), ('Praktikum Treasury', 34), ('Praktikum Private Equity', 34),
    ('Praktikum M&A', 34), ('Praktikum Portfoliomanagement', 34), ('Praktikum Research Finance', 34),
    ('Praktikum Energiehandel', 34), ('Werkstudent Kapitalmarkt', 1), ('Werkstudent Asset Management', 1),
    ('Werkstudent Investment', 1), ('Trainee Bank', 34), ('Trainee Kapitalmarkt', 34), ('Trainee Asset Management', 34),
    ('Graduate Programme Finance', 34), ('Junior Trader', 1), ('Junior Analyst Investment', 1),
    ('Junior Portfolio Manager', 1), ('Energy Trader', 1), ('Sales Trader', 1), ('Investment Analyst', 1),
]
MCF_URL = 'https://api.mycareersfuture.gov.sg/v2/jobs'
MCF_SEARCHES = ['trading intern', 'trader', 'investment banking intern', 'global markets', 'asset management intern',
                'investment analyst', 'portfolio management', 'equity research', 'treasury analyst', 'sales trading',
                'structured products', 'commodities', 'private equity intern', 'fixed income', 'quantitative analyst',
                'graduate programme finance', 'management associate bank', 'risk analyst intern', 'credit analyst']
AGENCY = re.compile(r'recruit|personnel|staffing|adecco|persol|randstad|manpower|hays\b|michael page|robert walters|'
                    r'kelly services|headhunt|talent|executive search|job ?creations|personalberatung|personaldienst|'
                    r'zeitarbeit|arbeitnehmerüberlassung|consulting gmbh$', re.I)
LEGAL = re.compile(r'\b(ag|sa|se|nv|n v|bv|b v|gmbh|mbh|kg|kgaa|co|& co|ltd|limited|plc|llc|llp|lp|inc|corp|corporation|pte|'
                   r'pte ltd|private limited|group|holding|holdings|s a|s p a|spa|sarl|sas|asa|ab|oy|bhd|the)\b')


def company_key(name):
    text = unicodedata.normalize('NFKD', str(name or '').casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r'[^a-z0-9& ]+', ' ', text)
    return ' '.join(LEGAL.sub(' ', text).split())


def title_key(title):
    text = unicodedata.normalize('NFKD', str(title or '').casefold())
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r'\((?:[mwfdx]|all|gn)(?:\s*/\s*(?:[mwfdx]|all|gn))*\)|\b[mwfd]/[mwfd](?:/[mwfd])?\b', ' ', text)
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text).split())


def _session():
    session = requests.Session()
    session.headers.update({'User-Agent': USER_AGENT, 'Accept': 'application/json'})
    return session


def fetch_ba(session, pages=2, size=100):
    """Bundesagentur für Arbeit -> offers (raises when the board does not answer)."""
    found = {}
    for words, kind in BA_SEARCHES:
        for page in range(1, pages + 1):
            response = session.get(BA_URL, headers={'X-API-Key': BA_KEY}, timeout=30,
                                   params={'was': words, 'angebotsart': kind, 'page': page, 'size': size,
                                           'veroeffentlichtseit': 60})
            response.raise_for_status()
            items = response.json().get('ergebnisliste') or []
            for item in items:
                ref = item.get('referenznummer') or item.get('refnr')
                if not ref or not item.get('firma'):
                    continue
                place = (item.get('stellenlokationen') or [{}])[0].get('adresse', {}) or item.get('arbeitsort', {})
                found[f'ba_{ref}'] = {
                    'id': f'ba_{ref}', 'company': item['firma'].strip(), 'title': (item.get('stellenangebotsTitel') or item.get('titel') or '').strip(),
                    'url': item.get('externeUrl') or f'https://www.arbeitsagentur.de/jobsuche/jobdetail/{ref}',
                    'location': ', '.join(x for x in (place.get('ort'), 'Deutschland') if x),
                    'posted': item.get('datumErsteVeroeffentlichung') or (item.get('veroeffentlichungszeitraum') or {}).get('von'),
                    'start_date': (item.get('eintrittszeitraum') or {}).get('von'),
                    'job_type': 'Praktikum' if item.get('stellenangebotsart') == 'PRAKTIKUM_TRAINEE' else '',
                    'source': 'board:arbeitsagentur', 'official_id': ref}
            if len(items) < size:
                break
            time.sleep(0.5)
    return found


def fetch_mcf(session, pages=2, size=100):
    """MyCareersFuture (Singapore) -> banking/finance offers for fresh / entry-level candidates and interns."""
    found = {}
    for words in MCF_SEARCHES:
        for page in range(pages):
            response = session.get(MCF_URL, params={'search': words, 'limit': size, 'page': page}, timeout=30)
            response.raise_for_status()
            items = response.json().get('results') or []
            for item in items:
                levels = {p.get('position') for p in item.get('positionLevels') or []}
                kinds = {e.get('employmentType') for e in item.get('employmentTypes') or []}
                categories = {c.get('category') for c in item.get('categories') or []}
                if not ({'Fresh/entry level', 'Junior Executive'} & levels or 'Internship/Attachment' in kinds):
                    continue
                if categories and not categories & {'Banking and Finance', 'Accounting / Auditing / Taxation',
                                                    'Consulting', 'Insurance', 'Risk Management', 'Others'}:
                    continue
                meta = item.get('metadata') or {}
                company = ((item.get('hiringCompany') or {}).get('name') or (item.get('postedCompany') or {}).get('name') or '').strip()
                if not company or not meta.get('jobDetailsUrl'):
                    continue
                found[f"mcf_{item['uuid']}"] = {
                    'id': f"mcf_{item['uuid']}", 'company': company.title() if company.isupper() else company,
                    'title': (item.get('title') or '').strip(), 'url': meta['jobDetailsUrl'], 'location': 'Singapore',
                    'posted': meta.get('newPostingDate'), 'deadline': meta.get('expiryDate'),
                    'job_type': 'Internship' if 'Internship/Attachment' in kinds else 'Entry level',
                    'source': 'board:mycareersfuture', 'official_id': item['uuid']}
            if len(items) < size:
                break
            time.sleep(0.5)
    return found


def update(path=STATE, today=None, fetchers=None):
    """Merge today's results into the saved board offers; a board that fails keeps its offers untouched."""
    today = (today or dt.date.today()).isoformat()
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        saved = {'offers': {}, 'health': {}}
    session = _session()
    fetchers = fetchers or {'Bundesagentur für Arbeit': fetch_ba, 'MyCareersFuture': fetch_mcf}
    for board, fetch in fetchers.items():
        try:
            found = fetch(session)
        except Exception as error:  # the board did not answer: nothing is closed
            saved['health'][board] = {'checked': today, 'status': 'Erreur', 'detail': str(error)[:200]}
            print(f'{board} : erreur ({error})', file=sys.stderr)
            continue
        source = next(iter(found.values()))['source'] if found else None
        for job_id, row in found.items():
            old = saved['offers'].get(job_id, {})
            saved['offers'][job_id] = {**row, 'first_seen': old.get('first_seen', today), 'last_seen': today, 'delisted_at': None}
        if source:
            for job_id, row in saved['offers'].items():
                if row['source'] == source and job_id not in found and not row.get('delisted_at'):
                    # searches return a limited number of results: only a week of absence closes an offer
                    if (dt.date.fromisoformat(today) - dt.date.fromisoformat(row['last_seen'])).days >= 7:
                        row['delisted_at'] = today
        saved['health'][board] = {'checked': today, 'status': 'Collecte terminee', 'detail': f'{len(found)} offres'}
        print(f'{board} : {len(found)} offres')
    cutoff = dt.date.fromisoformat(today) - dt.timedelta(days=KEEP_DAYS)
    saved['offers'] = {k: v for k, v in saved['offers'].items()
                       if not v.get('delisted_at') or dt.date.fromisoformat(v['delisted_at']) >= cutoff}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(saved, ensure_ascii=False), encoding='utf-8')
    tmp.replace(path)
    return saved


def board_rows(path, existing, names):
    """Board offers not already collected from the employer itself. names: {company key: display name}."""
    try:
        saved = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    from geo import clean_location
    known = {}  # company key -> [(title words, city)]

    def same(key, title, city):
        words = set(title_key(title).split())
        for other, other_city in known.get(key, ()):
            if city and other_city and city != other_city:
                continue
            if words and len(words & other) / len(words | other) >= 0.8:
                return True
        return False

    for row in existing:
        _, city, _ = clean_location(row.get('location'), row.get('title'))
        known.setdefault(company_key(row.get('company')), []).append((set(title_key(row.get('title')).split()), city))
    rows = []
    for row in saved.get('offers', {}).values():
        if AGENCY.search(row['company']) or row.get('delisted_at'):
            continue  # recruitment agencies are not employers
        key = company_key(row['company'])
        row = dict(row, company=names.get(key, row['company']))
        _, city, _ = clean_location(row.get('location'), row.get('title'))
        if same(key, row['title'], city):
            continue  # the employer's own posting (or the same board posting) is already there
        known.setdefault(key, []).append((set(title_key(row['title']).split()), city))
        rows.append(row)
    return rows


if __name__ == '__main__':
    update()
