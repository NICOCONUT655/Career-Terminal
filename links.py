"""Direct links to job postings: official URL, generic-page detection, light online verification.

Rules: only the employer's official posting (or its ATS page) is used; a URL is rebuilt from the official id only
when the ATS publishes a documented public pattern (SmartRecruiters); nothing is ever guessed. When no direct link
exists the offer says « Lien direct indisponible » and points to the employer's career site instead.

Verification (cloud, after each scan): a plain GET of the public posting page, a few hundred per day, a couple of
requests at a time per site. 404/410 or a redirect to a generic page = « expiré ». 403/429/5xx/timeouts prove
nothing: the link keeps its previous state. No CAPTCHA, login or protection is ever bypassed.
"""
import datetime as dt
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

ROOT = Path(__file__).resolve().parent
STATE = ROOT / 'state' / 'link_state.json'
USER_AGENT = 'Mozilla/5.0 (compatible; CareerTerminal/1.0; personal job tracker)'
DIRECT, VERIFIED, EXPIRED, MISSING = 'direct', 'vérifié', 'expiré', 'indisponible'
LABELS = {VERIFIED: '✅ Lien vérifié', DIRECT: '🔗 Lien direct', EXPIRED: '⛔ Lien expiré', MISSING: '⚠️ Lien direct indisponible'}
GENERIC_SEGMENTS = {
    '', 'career', 'careers', 'job', 'jobs', 'vacancies', 'vacancy', 'current-vacancies', 'open-positions', 'positions',
    'openings', 'job-search', 'jobsearch', 'search', 'search-jobs', 'search-results', 'offres', 'offres-emploi',
    'nos-offres', 'emplois', 'join-us', 'joinus', 'work-with-us', 'opportunities', 'students', 'graduates',
    'early-careers', 'stellenangebote', 'stellenmarkt', 'karriere', 'jobboerse', 'open-jobs', 'home', 'index',
    'accueil', 'accueil.aspx', 'default.aspx', 'index.html', 'en', 'fr', 'de', 'it', 'es', 'nl', 'en_us', 'en-us',
    'en-gb', 'en_gb', 'global', 'us', 'uk', 'external', 'ux', 'ats', 'careersite'}
SR_API = re.compile(r'https?://api\.smartrecruiters\.com/v1/companies/([^/?#]+)/postings/([^/?#]+)', re.I)
TOKEN = re.compile(r'\d{3,}|[0-9a-f]{8}-[0-9a-f]{4}-|[a-z]+[-_]?\d{2,}', re.I)


WD_SITE = re.compile(r'(https?://wd\d+\.myworkdaysite\.com)/(?!recruiting/|[a-z]{2}-[A-Z]{2}/recruiting/)(.+)')


def official_url(url, job_id=''):
    """The human page of the posting (API addresses are rebuilt with the ATS's public pattern)."""
    url = (url or '').strip()
    site = WD_SITE.match(url)
    tenant = re.match(r'wd_([^_]+)_', str(job_id or ''))
    if site and tenant:  # myworkdaysite pages live under /recruiting/<tenant>/
        url = f'{site[1]}/recruiting/{tenant[1]}/{site[2]}'
    match = SR_API.match(url)
    if match:
        return f'https://jobs.smartrecruiters.com/{match[1]}/{match[2]}'
    # « (w/m/d) » copied raw from a title splits the path: encode slashes found inside parentheses
    return re.sub(r'\([^()?#]*\)', lambda m: m[0].replace('/', '%2F'), url) if '(' in url else url


def _bare(url):
    parts = urlsplit(url or '')
    return (parts.netloc.lower().removeprefix('www.') + parts.path.rstrip('/')).lower()


def id_token(job_id):
    tail = str(job_id or '').rsplit('_', 1)[-1]
    return tail.lower() if len(tail) >= 3 else ''


def is_generic(url, job_id='', known_pages=()):
    """True when the URL cannot identify one posting (listing, home page, career site)."""
    if not url or not url.startswith(('http://', 'https://')):
        return True
    parts = urlsplit(url)
    token = id_token(job_id)
    if (token and token in url.lower()) or TOKEN.search(parts.query) or TOKEN.search(parts.fragment):
        return False  # the official id is in the address
    if _bare(url) in known_pages:
        return True  # exactly the employer's career / student page
    segments = [s for s in parts.path.lower().split('/') if s]
    return not segments or segments[-1] in GENERIC_SEGMENTS


def origin(url):
    """Employer site root of a posting URL (a real page, used only as the « site carrière » fallback)."""
    parts = urlsplit(url or '')
    return f'{parts.scheme}://{parts.netloc}/' if parts.scheme in ('http', 'https') and parts.netloc else ''


ID_KEY = re.compile(r'(job|req|requisition|posting|vacancy|opening|position|ad|project)?[_-]?id|jobs?|g?h?_?jid'
                    r'|jobreq|career_job_req_id|jobopeningid', re.I)


def identifies_posting(url):
    """True when the address itself carries a posting identifier (path token or an id-like parameter)."""
    parts = urlsplit(url or '')
    if any(TOKEN.search(segment) for segment in parts.path.split('/') if segment.lower() not in GENERIC_SEGMENTS):
        return True
    params = parse_qsl(parts.query) + parse_qsl(parts.fragment.replace(',', '&'))
    return any(ID_KEY.fullmatch(key) and TOKEN.search(value) for key, value in params)


def load(path=STATE):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def save(state, path=STATE):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(state, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(path)


def status(job_id, url, state, known_pages=()):
    """(link state, best url) for one offer; url is '' when no direct link is available."""
    url = official_url(url, job_id)
    if is_generic(url, job_id, known_pages):
        return MISSING, ''
    entry = state.get(job_id) or {}
    if entry.get('url') == url and entry.get('s') in (VERIFIED, EXPIRED):
        return entry['s'], url
    return DIRECT, url


def check(job_id, url, title, session, known_pages=()):
    """One GET of the public page -> state entry, or None when the answer proves nothing."""
    try:
        response = session.get(url, timeout=20, allow_redirects=True, stream=True)
        body = response.raw.read(400_000, decode_content=True).decode(response.encoding or 'utf-8', 'replace')
        response.close()
    except Exception:  # network trouble proves nothing about the posting
        return None
    code, final = response.status_code, response.url
    if code in (404, 410):
        return {'s': EXPIRED, 'code': code}
    if code != 200:
        return None
    token = id_token(job_id)
    words = [w.lower() for w in re.findall(r'[^\W\d_]{4,}', title or '')][:6]
    seen = sum(w in body.lower() for w in words)
    strong = bool(words) and seen >= max(2, round(len(words) * 0.6)) if len(words) > 1 else seen == 1
    if final != url and not (token and token in final.lower()) and (
            not identifies_posting(final) or _bare(final) in known_pages) and not strong:
        return {'s': EXPIRED, 'code': code, 'final': final[:300]}  # sent back to a listing / home page
    if (token and token in final.lower()) or (words and seen >= max(1, len(words) // 2)):
        return {'s': VERIFIED, 'code': code}
    return None


def verify(candidates, path=STATE, budget=600, recheck_days=3, today=None, known_pages=()):
    """candidates: [(id, url, title)] in priority order. Checks the most useful ones, returns counts."""
    import requests
    today = today or dt.date.today()
    state = load(path)
    due = []
    for job_id, url, title in candidates:
        url = official_url(url, job_id)
        if is_generic(url, job_id, known_pages):
            continue
        entry = state.get(job_id) or {}
        last = entry.get('d', '')
        if entry.get('url') == url and last and (today - dt.date.fromisoformat(last)).days < recheck_days:
            continue
        due.append((job_id, url, title))
        if len(due) >= budget:
            break
    session = requests.Session()
    session.headers.update({'User-Agent': USER_AGENT, 'Accept-Language': 'en,fr;q=0.8'})
    adapter = requests.adapters.HTTPAdapter(pool_connections=64, pool_maxsize=64)
    session.mount('https://', adapter)
    session.mount('http://', adapter)
    hosts, lock = {}, threading.Lock()

    def run(item):
        job_id, url, title = item
        host = urlsplit(url).netloc
        with lock:
            gate = hosts.setdefault(host, threading.Semaphore(2))  # polite: at most 2 requests at once per site
        with gate:
            return item, check(job_id, url, title, session, known_pages)

    counts = {VERIFIED: 0, EXPIRED: 0, 'sans réponse': 0}
    with ThreadPoolExecutor(max_workers=12) as pool:
        for (job_id, url, _), result in pool.map(run, due):
            if result is None:
                counts['sans réponse'] += 1
                previous = state.get(job_id) or {}
                state[job_id] = {**previous, 'url': url, 'd': today.isoformat(), 's': previous.get('s', DIRECT)
                                 if previous.get('url') == url else DIRECT}
            else:
                counts[result['s']] += 1
                state[job_id] = {**result, 'url': url, 'd': today.isoformat()}
    save(state, path)
    return len(due), counts


def known_pages(targets, coverage=()):
    """Career / student pages of every employer: a posting link equal to one of them is generic."""
    pages = set()
    for target in targets.values():
        for key in ('career_url', 'grad_scheme_url', 'board_url', 'search_url'):
            if target.get(key):
                pages.add(_bare(target[key]))
    for row in coverage:
        if row.get('site'):
            pages.add(_bare(row['site']))
    return pages


def career_links(name, target, row=None):
    """Separate official pages: career site, students/internships, graduate programmes (only those that exist)."""
    row = row or {}
    career = row.get('site') or target.get('career_url') or target.get('board_url') or ''
    scheme = target.get('grad_scheme_url') or ''
    students = graduate = ''
    if scheme:
        if re.search(r'graduate|analyst-program|programme', scheme, re.I):
            graduate = scheme
        else:
            students = scheme
    if not career and target.get('workday'):
        wd = target['workday']
        if wd.get('tenant') and wd.get('site'):
            career = f"https://{wd['tenant']}.{wd.get('wd', 'wd1')}.myworkdayjobs.com/{wd['site']}"
    return {'career': career, 'students': students, 'graduate': graduate}
