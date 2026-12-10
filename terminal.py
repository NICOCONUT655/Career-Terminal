"""Career Terminal pilot. No AI, no automatic applications, no paid API."""
import argparse
from collections import Counter
import datetime as dt
import hashlib
import json
import re
import sqlite3
from contextlib import closing
import subprocess
import sys
import unicodedata
from pathlib import Path

from control import WEIGHTS, apply_control, create_control, read_control
from offers import normalized_url, rename_companies, store_offers, text_key
from radar import calendar_snapshot
from sources import read_import
from coverage import COVERAGE, read_coverage
from radar_watch import load_state, observed_openings, projections

ROOT = Path(__file__).resolve().parent
UPSTREAM = ROOT / 'vendor' / 'jobfeed'
STATE = ROOT / 'state'
OUT = ROOT / 'output'
DB = STATE / 'jobs.db'
SEEN = STATE / 'exported_ids.json'
CONTROL = ROOT / 'Career_Terminal_Controle.xlsx'


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').casefold()) if not unicodedata.combining(c))


def hits(text, keywords):
    text = normalize(text)
    return [k for k in keywords if re.search(r'(?<!\w)' + re.escape(normalize(k)) + (r'\w*' if k == 'intern' else r'(?!\w)'), text)]


def rank(row, cfg):
    roles = hits(' '.join(str(row.get(k) or '') for k in ('title','area','desk')), cfg['role_keywords'])
    places = hits(' '.join(str(row.get(k) or '') for k in ('location','loc_city','loc_country','title')), cfg['location_keywords'])
    contracts = hits(' '.join(str(row.get(k) or '') for k in ('title','job_type','seniority')), cfg['contract_keywords'])
    weights = cfg.get('weights', WEIGHTS)
    score = weights['role'] * bool(roles) + weights['location'] * bool(places) + weights['contract'] * bool(contracts)
    score += weights['favorite'] * (row.get('company') in cfg.get('favorites', []))
    score += weights['eligibility'] * (row.get('eligibility') == 'confirmed')
    return score, roles, places, contracts


def parse_date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (ValueError, TypeError):
        return None


def availability(row, today):
    if row.get('delisted_at'):
        return 'À vérifier (ancienneté)' if row.get('delisted_by_age') else 'Retirée selon Jobfeed'
    deadline = parse_date(row.get('deadline'))
    if deadline and deadline < today:
        return 'Deadline passée'
    return 'Présumée ouverte — vérifier'


SUMMARY = re.compile(r'^scan: (\d+) new roles stored, (\d+) firms checked, (\d+) errors$', re.M)


def connector_result(section, returncode):
    summaries = SUMMARY.findall(section)
    if returncode not in (0, None) or (summaries and int(summaries[-1][2])):
        return 'Erreur', 'Jobfeed signale un echec. Voir scan.log.'
    if not summaries or int(summaries[-1][1]) != 1:
        return 'Non concluant', 'Collecte non confirmee. Voir scan.log.'
    new = int(summaries[-1][0])
    if re.search(r'delist: skipping \d+ empty', section):
        return 'Source vide à vérifier', 'La réponse ne contenait aucune offre. Les observations précédentes restent disponibles.'
    if re.search(r'delist: skipping \d+ collapsed', section):
        return 'Couverture incertaine', f'{new} nouvelles lignes stockées. Volume dégradé.'
    return 'Collecte terminee', f'{new} nouvelles lignes stockees. Perimetre Jobfeed.'


def scan_health(companies, path):
    contents = path.read_text(encoding='utf-8', errors='replace') if path.exists() else ''
    sections = re.split(r'^--- (.*?) \| (.*?) ---\r?$', contents, flags=re.M)
    latest = {}
    for timestamp, company, section in zip(sections[1::3], sections[2::3], sections[3::3]):
        marker = re.search(r'^career-terminal: (.*)$', section, re.M)
        if marker:
            status, code, detail = json.loads(marker[1])
        else:
            status, detail = connector_result(section, None)
            code = ''
            if not section.strip():
                status, detail = 'Sans resultat final', 'Demarrage consigne. Issue du scan inconnue.'
        latest[company] = [company, timestamp, status, code, detail]
    return [latest.get(c, [c, '', 'Non execute', '', 'Aucun scan dans le journal']) for c in companies]


def coverage_rows():
    return read_coverage(COVERAGE) if COVERAGE.exists() else []


def display_names(coverage):
    """Jobfeed target name -> employer name shown in the report (Campus boards merged)."""
    return {row['cible_jobfeed']: row['entreprise'] for row in coverage if row['cible_jobfeed']}


def link_candidates(rows, cfg, redirects):
    """Offers worth a link check, most useful first: followed ones, then 🔴, 🟠, 🟢 still open, newest first."""
    import decisions
    from relevance import assess
    followed = {redirects.get(k, k) for k in decisions.load()[0]}
    today = dt.date.today()
    ranked = []
    for r in rows:
        if r['id'] in followed:
            ranked.append((0, r))
            continue
        if not availability(r, today).startswith('Présumée'):
            continue
        _, roles, places, _ = rank(r, cfg)
        tier = assess(r, cfg, roles, places)[0]
        if tier <= 3:
            ranked.append((tier, r))
    ranked.sort(key=lambda item: str(item[1].get('first_seen') or ''), reverse=True)  # newest first
    ranked.sort(key=lambda item: item[0])  # stable: followed, then 🔴, 🟠, 🟢
    return [(r['id'], r.get('url'), r.get('title')) for _, r in ranked]


def mail_link(r):
    """Direct posting URL for the e-mail, or the career site with the reason (records from report.build_records)."""
    from report import CAREER, LINK, URL
    import links
    if r[URL] and r[LINK] != links.EXPIRED:
        return r[URL]
    return {'career': r[CAREER], 'why': '⛔ lien expiré' if r[LINK] == links.EXPIRED else '⚠️ lien direct indisponible'}


def collection_health(companies, coverage, scan_state, legacy_log):
    """One row per employer. Several boards of one employer: the least favourable result wins."""
    legacy = {row[0]: row for row in scan_health(companies, legacy_log)}
    order = ['Erreur', 'Timeout', 'Non concluant', 'Couverture incertaine', 'Source vide à vérifier',
             'Collecte terminee', 'En attente', 'Veille manuelle']
    result = {}
    for row in coverage:
        name = row['entreprise']
        entry = scan_state.get(row['cible_jobfeed'])
        if row['mode'] != 'auto':
            item = [name, '', 'Veille manuelle', '', row['raison']]
        elif entry:
            item = [name, entry.get('attempt', ''), entry.get('status', ''), '', entry.get('detail', ''),
                    entry.get('fail_since', '')[:10]]
        elif legacy.get(name, [0, 0, 'Non execute'])[2] != 'Non execute':
            item = legacy[name]
        else:
            item = [name, '', 'En attente', '', 'Pas encore collectée par le scan quotidien.']
        current = result.get(name)
        rank_of = lambda status: order.index(status) if status in order else 0
        if current is None or rank_of(item[2]) < rank_of(current[2]):
            result[name] = item
    for name in companies:
        result.setdefault(name, legacy[name])
    return list(result.values())


def records_new(new_ids, rows):
    wanted = set(new_ids)
    return [[row['id'], row['company']] for row in rows if row['id'] in wanted]


def duplicate_groups(rows):
    """Canonical rows sharing an ID or the same official link: must always be empty."""
    seen, groups = {}, []
    for row in rows:
        keys = [('id', row['id'])]
        url = normalized_url(row.get('url'))
        if url:
            keys.append(('url', text_key(row.get('company')), url))
        for key in keys:
            if key in seen:
                groups.append((seen[key], row['id']))
            seen[key] = row['id']
    return groups


def load_rows(path):
    if not path.is_file():
        raise RuntimeError(f'Base absente : {path}. Aucun résultat ne peut être confirmé.')
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as con, con:
        con.row_factory = sqlite3.Row
        cols = {r[1] for r in con.execute('PRAGMA table_info(seen_jobs)')}
        required = {'id','company','title','url','first_seen','last_seen','delisted_at'}
        if not required <= cols:
            raise RuntimeError('Schéma Jobfeed incompatible : ' + ', '.join(sorted(required-cols)))
        return [dict(r) for r in con.execute('SELECT * FROM seen_jobs')]


def safe_url(value):
    return bool(normalized_url(value))


def company_catalog(targets):
    group = ''
    rows = []
    lookup = {text_key(name): target for name, target in targets.items()}
    for line in (ROOT / 'companies.txt').read_text(encoding='utf-8-sig').splitlines():
        if line.startswith('[') and line.endswith(']'):
            group = line[1:-1]
        elif line.strip():
            for company in map(str.strip, line.split(',')):
                target = lookup.get(text_key(company), {})
                ats = target.get('ats', '')
                rows.append([company, group, ats, target.get('career_url'), target.get('grad_scheme_url'),
                             'Source à examiner' if ats else 'ATS à identifier'])
    return rows


def main():
    STATE.mkdir(exist_ok=True)
    with closing(sqlite3.connect(STATE / 'terminal-lock.db', timeout=0)) as lock:
        try:
            lock.execute('BEGIN EXCLUSIVE')
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode != sqlite3.SQLITE_BUSY:
                raise
            print('Career Terminal est deja en cours.', file=sys.stderr)
            return 2
        return run()


def run():
    p = argparse.ArgumentParser()
    p.add_argument('action', choices=['scan', 'export', 'settings'])
    p.add_argument('--db', type=Path, default=DB)
    p.add_argument('--sans-controle', action='store_true', help='Utiliser config.json sans importer les données personnelles')
    p.add_argument('--output', type=Path, default=OUT / 'Career_Terminal.xlsx')
    p.add_argument('--verifier-liens', type=int, default=0, metavar='N',
                   help='Vérifier en ligne jusqu’à N liens d’offres pertinentes avant le rapport (cloud)')
    args = p.parse_args()
    if args.action == 'scan' and args.db != DB:
        p.error('--db est reserve a export')
    OUT.mkdir(exist_ok=True)
    cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    applications = {}
    targets_file = UPSTREAM / 'targets.json'
    targets = {item['name']: item for item in json.loads(targets_file.read_text(encoding='utf-8'))} if targets_file.exists() else {}
    if not args.sans_controle:
        create_control(CONTROL, cfg, targets)
        cfg, applications = apply_control(cfg, read_control(CONTROL))
    if args.action == 'settings':
        path = OUT / 'config-cloud.json'
        public_keys = ['companies', 'role_keywords', 'location_keywords', 'contract_keywords',
                       'favorites', 'weights', 'graduation_year', 'scan_timeout_seconds',
                       'deadline_reminder_days', 'source_review', 'approved_connectors']
        path.write_text(json.dumps({key: cfg[key] for key in public_keys if key in cfg}, ensure_ascii=False, indent=2),
                        encoding='utf-8')
        print(f'Configuration cloud sans notes : {path}')
        return 0
    coverage = coverage_rows()
    cfg['companies'] = list(dict.fromkeys(cfg['companies'] + [row['entreprise'] for row in coverage]))
    automatic = {row['entreprise'] for row in coverage if row['mode'] == 'auto'}
    cfg['manual_companies'] = sorted({row['entreprise'] for row in coverage} - automatic)
    if args.action == 'scan':
        subprocess.run([sys.executable, str(ROOT / 'cloud_scan.py')], cwd=ROOT, check=False)
    scan_state = load_state(STATE / 'scan_state.json')
    health = collection_health(cfg['companies'], coverage, scan_state, OUT / 'scan.log')
    raw_rows = load_rows(args.db)
    names = display_names(coverage)
    for row in raw_rows:
        row['company'] = names.get(row['company'], row['company'])
    imports = read_import(STATE / 'import_officiel.csv', dt.date.today()) if not args.sans_controle else []
    raw_rows.extend(imports)
    import public_boards
    board_names = {public_boards.company_key(name): name for name in cfg['companies']}
    boards = public_boards.board_rows(STATE / 'boards.json', raw_rows, board_names)
    if boards:
        print(f'Sites d’emploi publics : {len(boards)} offre(s) en plus (doublons avec les sites employeurs retirés).', flush=True)
    raw_rows.extend(boards)
    registry = args.db.with_name(args.db.stem + '-canonical.db')
    merged = rename_companies(registry, names)
    if merged:
        print(f'{merged} doublon(s) issus d’un renommage d’employeur fusionné(s).', flush=True)
    rows, redirects = store_offers(registry, raw_rows)
    duplicates = duplicate_groups(rows)
    print(f'{len(raw_rows)} lignes source, {len(rows)} offres canoniques, {len(duplicates)} doublon(s).', flush=True)
    if args.verifier_liens:
        import links
        checked, counts = links.verify(link_candidates(rows, cfg, redirects), budget=args.verifier_liens,
                                       known_pages=links.known_pages(targets, coverage))
        print(f'Liens vérifiés : {checked} ({counts})', flush=True)
    radar_auto = projections(observed_openings(rows), dt.date.today())
    page_watch = load_state(STATE / 'radar_watch.json')
    previous=set(json.loads(SEEN.read_text())) if SEEN.exists() else None
    if previous is not None:
        previous = {redirects.get(job_id, job_id) for job_id in previous}
    dest = args.output
    tmp = dest.with_suffix('.tmp.xlsx')
    from report import export
    ids, new_ids, programmes, matches, records, mine = export(rows, cfg, health, tmp, previous, applications, redirects, targets,
                                                        radar_auto, page_watch, duplicates, coverage, scan_state)
    try:
        tmp.replace(dest)
    except PermissionError:
        print(f'Classeur indisponible : {dest}. Rapport de secours : {tmp}', file=sys.stderr)
        return 2
    import site_build
    site = OUT / 'site'
    shown = site_build.write_data(site, records, coverage, targets, radar_auto, health, cfg)
    site_build.write_suivi(site)
    site_build.copy_assets(site)
    print(f'Site : {site} ({shown} offres)')
    estimated = [{'company': r[0], 'programme': r[1], 'region': '', 'cycle': r[2], 'status': 'estimated',
                  'opening_date': None, 'deadline': None, 'window_start': r[5], 'window_end': r[6], 'source_url': r[8]}
                 for r in radar_auto if r[5]]
    calendar_snapshot(OUT / 'Career_Terminal.ics', programmes + estimated, matches, dt.date.today())
    summary = {'sha256': hashlib.sha256(dest.read_bytes()).hexdigest(), 'new_ids': new_ids,
               'new_matches': [r[0] for r in matches if r[16]], 'matches': len(matches), 'offers': len(rows),
               'new_match_rows': [[r[1], r[2], r[3], mail_link(r), r[10].isoformat() if r[10] else '', r[4]] for r in matches if r[16]],
               'new_close': sum(1 for r in mine['active'] if r[16] and r[21] == 2),
               'new_open': sum(1 for r in mine['active'] if r[16] and r[21] == 3),
               'applied': len(mine['applied']),
               'selection_deadlines': [[r[1], r[2], mail_link(r), r[10].isoformat(), 'Postulé' if r[32].get('statut') else 'Favori']
                                       for r in sorted({x[0]: x for x in mine['applied'] + mine['favourites']}.values(),
                                                       key=lambda r: r[11] if r[11] is not None else 999)
                                       if r[11] is not None and 0 <= r[11] <= 21],
               'top_targets': [[r[1], r[2], r[3], mail_link(r), r[10].isoformat() if r[10] else '', r[4]] for r in matches[:25]],
               'failing_since': [[h[0], h[5], h[4][:120]] for h in health if len(h) > 5 and h[5]
                                 and (dt.date.today() - dt.date.fromisoformat(h[5])).days >= 3],
               'deadline_rows': [[r[1], r[2], mail_link(r), r[10].isoformat()] for r in sorted(matches, key=lambda r: r[11] if r[11] is not None else 999)
                                 if r[11] is not None and 0 <= r[11] <= 14],
               'new_by_company': Counter(r[1] for r in records_new(new_ids, rows)),
               'duplicates': len(duplicates),
               'health': Counter(row[2] for row in health),
               'radar_changes': [[e.get('company'), e.get('programme'), url] for url, e in page_watch.items()
                                 if e.get('changed') == dt.date.today().isoformat()],
               'semesters': mine.get('semesters', []),
               'blockers': mine.get('blockers', {}),
               'radar_soon': [[r[0], r[1], r[2], r[3], r[5].isoformat()] for r in radar_auto
                              if r[5] and 0 <= (r[5] - dt.date.today()).days <= 30]}
    summary_tmp = OUT / 'briefing.tmp.json'
    summary_tmp.write_text(json.dumps(summary), encoding='utf-8')
    summary_tmp.replace(OUT / 'briefing.json')
    seen_tmp = SEEN.with_suffix('.tmp')
    seen_tmp.write_text(json.dumps(sorted((previous or set()) | ids)), encoding='utf-8')
    seen_tmp.replace(SEEN)
    print(f'Excel : {dest}')
    if duplicates:
        print(f'ATTENTION : {len(duplicates)} doublon(s) canonique(s) : {duplicates[:5]}', file=sys.stderr)
        return 3
    return 0


if __name__=='__main__':
    sys.exit(main())
