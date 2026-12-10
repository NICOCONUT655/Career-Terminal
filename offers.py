"""Persistent offer identities shared by report and delivery integrations."""
import hashlib
import json
import re
import sqlite3
import unicodedata
from contextlib import closing
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING = {'source', 'ref', 'referrer', 'gclid', 'fbclid', 'trid', 'jr_source'}
OFFICIAL = {
    'higher.gs.com': r'/roles/([^/]+)',
    'portal.careers.hsbc.com': r'/careers/job/([^/]+)',
    'hsbc.eightfold.ai': r'/careers/job/([^/]+)',
    'jpmc.fa.oraclecloud.com': r'/hcmUI/CandidateExperience/[^/]+/sites/[^/]+/job/([^/]+)',
}


def normalized_url(value):
    try:
        parts = urlsplit(str(value or '').strip())
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
            return ''
        port = parts.port
    except ValueError:
        return ''
    host = parts.hostname.lower()
    if ':' in host:
        host = f'[{host}]'
    if port and (parts.scheme, port) not in (('https', 443), ('http', 80)):
        host = f'{host}:{port}'
    query = [(key, val) for key, val in parse_qsl(parts.query, keep_blank_values=True)
             if not key.lower().startswith('utm_') and key.lower() not in TRACKING]
    return urlunsplit((parts.scheme, host, parts.path.rstrip('/') or '/', urlencode(query), parts.fragment))


def text_key(value):
    clean = unicodedata.normalize('NFKD', str(value or '').casefold())
    return ' '.join(''.join(c for c in clean if not unicodedata.combining(c)).split())


def identity_keys(row):
    company = text_key(row.get('company'))
    source = text_key(row.get('source') or 'jobfeed')
    keys = [(company, f'source:{source}', str(row['id']))]
    url = normalized_url(row.get('url'))
    if url:
        keys.append((company, 'url', url))
        parts = urlsplit(url)
        pattern = OFFICIAL.get(parts.hostname)
        official = re.fullmatch(pattern, parts.path, re.I) if pattern else None
        if official:
            keys.append((company, 'official', official[1]))
    if row.get('official_id'):
        kind = 'business-france-id' if source == 'business-france' else 'official'
        keys.append((company, kind, str(row['official_id']).strip()))
    return keys


def store_offers(path, rows):
    """Update canonical rows transactionally and retain every observed alias."""
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('CREATE TABLE IF NOT EXISTS offers (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
        db.execute('''CREATE TABLE IF NOT EXISTS aliases (
            company TEXT, kind TEXT, value TEXT, offer_id TEXT NOT NULL,
            PRIMARY KEY (company, kind, value))''')
        db.execute('CREATE INDEX IF NOT EXISTS aliases_offer_idx ON aliases(offer_id)')
        db.execute('CREATE TABLE IF NOT EXISTS redirects (old_id TEXT PRIMARY KEY, offer_id TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS observations (offer_id TEXT, digest TEXT, payload TEXT NOT NULL, PRIMARY KEY (offer_id, digest))')
        observed = set()
        for row in rows:
            keys = identity_keys(row)
            found = set()
            for key in keys:
                match = db.execute('SELECT offer_id FROM aliases WHERE company=? AND kind=? AND value=?', key).fetchone()
                if match:
                    found.add(match[0])
            # Preserve the ID originally displayed in Excel where possible.
            source_id = str(row['id'])
            fallback = hashlib.sha256(json.dumps(keys[0]).encode()).hexdigest()[:24]
            free_id = not db.execute('SELECT 1 FROM offers WHERE id=? UNION SELECT 1 FROM redirects WHERE old_id=?',
                                     (source_id, source_id)).fetchone()
            offer_id = min(found, key=lambda item: db.execute('SELECT rowid FROM offers WHERE id=?', (item,)).fetchone()[0]) if found else (source_id if free_id else fallback)
            candidates = [row]
            for existing_id in found:
                data = db.execute('SELECT payload FROM offers WHERE id=?', (existing_id,)).fetchone()[0]
                candidates.append(json.loads(data))
                if existing_id != offer_id:
                    db.execute('UPDATE aliases SET offer_id=? WHERE offer_id=?', (offer_id, existing_id))
                    db.execute('UPDATE redirects SET offer_id=? WHERE offer_id=?', (offer_id, existing_id))
                    db.execute('INSERT INTO redirects VALUES (?, ?)', (existing_id, offer_id))
                    db.execute('DELETE FROM offers WHERE id=?', (existing_id,))
                    if existing_id in observed:
                        observed.add(offer_id)
                        observed.discard(existing_id)
            newest = max(candidates, key=lambda item: str(item.get('last_seen') or ''))
            first_seen = min((item['first_seen'] for item in candidates if item.get('first_seen')), default=None)
            payload = dict(newest, id=offer_id, first_seen=first_seen)
            db.execute('INSERT INTO offers VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                       (offer_id, json.dumps(payload, ensure_ascii=False)))
            observation = {key: value for key, value in row.items() if key not in ('first_seen', 'last_seen')}
            serialized = json.dumps(observation, ensure_ascii=False, sort_keys=True)
            digest = hashlib.sha256(serialized.encode()).hexdigest()
            db.execute('INSERT OR IGNORE INTO observations VALUES (?, ?, ?)', (offer_id, digest, serialized))
            db.executemany('INSERT OR REPLACE INTO aliases VALUES (?, ?, ?, ?)',
                           [(*key, offer_id) for key in keys])
            observed.add(offer_id)
        redirects = dict(db.execute('SELECT old_id, offer_id FROM redirects'))
        result = []
        for offer_id, payload in db.execute('SELECT id, payload FROM offers'):
            result.append(dict(json.loads(payload), missing_from_feed=offer_id not in observed))
        return result, redirects
