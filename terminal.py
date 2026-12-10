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
from offers import normalized_url, store_offers, text_key
from radar import COLUMNS as RADAR_COLUMNS, calendar_snapshot, read_radar
from sources import read_import
from coverage import COVERAGE, read_coverage
from radar_watch import load_state, observed_openings, projections

ROOT = Path(__file__).resolve().parent
UPSTREAM = ROOT / 'jobfeed-upstream' if (ROOT / 'jobfeed-upstream' / 'targets.json').exists() else ROOT / 'vendor' / 'jobfeed'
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
    places = hits(' '.join(str(row.get(k) or '') for k in ('location','loc_city','loc_country')), cfg['location_keywords'])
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
            item = [name, entry.get('attempt', ''), entry.get('status', ''), '', entry.get('detail', '')]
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


def export(rows, cfg, health, path, previous, applications, redirects, targets, radar_auto=(), page_watch=None, duplicates=()):
    page_watch = page_watch or {}
    import xlsxwriter
    today = dt.date.today()
    records = []
    evidence = {}
    for job_id, (_, _, status, checked) in applications.items():
        canonical_id = redirects.get(job_id, job_id)
        if checked and checked >= evidence.get(canonical_id, ('', ''))[0]:
            old_date, old_status = evidence.get(canonical_id, ('', ''))
            evidence[canonical_id] = (checked, 'Invérifiable' if checked == old_date and status != old_status else status)
    closed_statuses = {'Fermée confirmée', 'Retirée selon Jobfeed', 'Deadline passée'}
    def in_scope(record):
        return record[1] in cfg['companies']

    for r in rows:
        score, roles, places, contracts = rank(r, cfg)
        checked, manual_status = evidence.get(r['id'], ('', ''))
        status = availability(r, today)
        if r.get('missing_from_feed') and status.startswith('Présumée'):
            status = 'Invérifiable'
        last_seen = parse_date(r.get('last_seen'))
        if (status.startswith('Présumée') and r['company'] in cfg.get('manual_companies', ()) and last_seen
                and (today - last_seen).days > 14):
            status = 'Invérifiable'
        if checked and checked >= str(r.get('last_seen') or '')[:10]:
            if manual_status != 'Ouverte confirmée' or (today - parse_date(checked)).days <= 7:
                status = manual_status
        if status == 'Ouverte confirmée' and parse_date(r.get('deadline')) and parse_date(r['deadline']) < today:
            status = 'Deadline passée'
        deadline = parse_date(r.get('deadline'))
        days = (deadline-today).days if deadline else None
        records.append([r['id'],r['company'],r['title'],r.get('location'),score,', '.join(roles),', '.join(places),', '.join(contracts),parse_date(r.get('posted')),parse_date(r.get('start_date')),deadline,days,parse_date(r.get('first_seen')),parse_date(r.get('last_seen')),status,r.get('url'),r.get('id') not in previous if previous is not None else False, parse_date(checked), bool(roles and places and contracts), r.get('source') or 'Jobfeed', r.get('job_type')])
    records.sort(key=lambda r:(-r[4],str(r[1]),str(r[2])))
    opened = [r for r in records if in_scope(r) and (r[14].startswith('Présumée') or r[14] == 'Ouverte confirmée')]
    matches = [r for r in opened if r[18]]
    similar_keys = [(text_key(r[1]), text_key(r[2]), text_key(r[3])) for r in records]
    similar_counts = Counter(similar_keys)
    similar = [record for record, key in zip(records, similar_keys) if all(key) and similar_counts[key] > 1]
    closed = [r for r in records if r[14] in closed_statuses]
    unverified = [r for r in records if r[14] in {'Invérifiable', 'À vérifier (ancienneté)'}]
    discovery = [r for r in records if r[5] and r[7] and (not in_scope(r) or not r[6]) and r[14] not in closed_statuses]
    new = [r for r in opened if r[16]]
    deadlines = sorted([r for r in opened if r[11] is not None and 0 <= r[11] <= 14],key=lambda r:r[11])
    cols = ['ID','Entreprise','Poste','Lieu','Score /100','Métiers détectés','Lieu cible','Contrat détecté','Publication','Début (si disponible)','Deadline','Jours restants','Première détection','Dernière observation','Statut source','Lien officiel','Nouvelle depuis export','Dernier contrôle manuel','Métier + lieu + contrat','Source', 'Contrat source']
    with xlsxwriter.Workbook(str(path), {'strings_to_formulas':False,'strings_to_urls':False,'in_memory':True}) as wb:
        header = wb.add_format({'bold':True,'bg_color':'#17365D','font_color':'white','text_wrap':True,'valign':'vcenter'})
        title = wb.add_format({'bold':True,'font_size':20,'font_color':'#17365D'})
        number = wb.add_format({'bold':True,'font_size':18,'font_color':'#146C50'})
        date_format = wb.add_format({'num_format':'dd/mm/yyyy'})
        wrapped = wb.add_format({'text_wrap': True, 'valign': 'top'})
        link = wb.add_format({'font_color':'#0563C1','underline':1})
        dash = wb.add_worksheet('DASHBOARD'); dash.set_column('A:A',42); dash.set_column('B:B',78)
        dash.write('A1','CAREER TERMINAL',title)
        for i,(label,val) in enumerate([('Entreprises configurées',len(cfg['companies'])),('Ouvertes ou présumées ouvertes',len(opened)),('Métier + lieu + contrat',len(matches)),('Nouvelles depuis export précédent',len(new)),('Deadlines dans 14 jours',len(deadlines))],3):
            dash.write(i,0,label); dash.write(i,1,val,number)
        dash.write('A11','Attention'); dash.write('B11','Premier export = inventaire initial. Les statuts ne sont pas une validation des liens en temps réel.')
        dash.write('A12','Données manquantes'); dash.write('B12','Date vide = inconnue ; aucun filtre maximal d’année ; aucune convention déduite.')
        dash.write('A15', 'Collecte (voir SYSTEM HEALTH)', header)
        for index, (status, count) in enumerate(Counter(row[2] for row in health).most_common(), 15):
            dash.write(index, 0, status)
            dash.write(index, 1, count)
        if duplicates:
            dash.write(index + 2, 0, 'DOUBLONS DÉTECTÉS')
            dash.write(index + 2, 1, len(duplicates))
        dash.write('A13','Suivi personnel')
        dash.write('B13','Modifier Career_Terminal_Controle.xlsx puis actualiser le rapport.')
        dash.write('A14','Éligibilité')
        dash.write('B14','Score fondé sur les critères disponibles. Vérifier la diplomation et le visa dans la source.')
        counts = wb.add_worksheet('STATISTIQUES')
        counts.set_column('A:A', 30)
        counts.write_row('A1', ['Entreprise', 'Ouvertes ou présumées', 'Correspondances'], header)
        grouped = list(dict.fromkeys(r[1] for r in records))
        for index, company in enumerate(grouped, 1):
            counts.write_row(index, 0, [company, sum(r[1] == company for r in opened), sum(r[1] == company for r in matches)])
        if grouped:
            chart = wb.add_chart({'type': 'bar'})
            for column, color in [(1, '#17365D'), (2, '#63A58B')]:
                chart.add_series({'name': ['STATISTIQUES', 0, column],
                                  'categories': ['STATISTIQUES', 1, 0, len(grouped), 0],
                                  'values': ['STATISTIQUES', 1, column, len(grouped), column],
                                  'fill': {'color': color}})
            chart.set_title({'name': 'Annonces par entreprise'})
            counts.insert_chart('E2', chart)
        def sheet(name, headers, data, widths=None):
            ws = wb.add_worksheet(name); ws.freeze_panes(1,2 if headers == cols else 0); ws.set_row(0,30)
            for i,h in enumerate(headers): ws.write(0,i,h,header)
            for i,h in enumerate(headers): ws.set_column(i,i,(widths or {}).get(i, min(30,max(16,len(h)+2))))
            for i,rec in enumerate(data,1):
                for j,v in enumerate(rec):
                    if v is None: continue
                    if isinstance(v,str) and j < len(headers) and ('Lien' in headers[j] or headers[j]=='source_url') and safe_url(v):
                        try: ws.write_url(i,j,v,link,'Ouvrir la source')
                        except ValueError: ws.write_string(i,j,v[:32767])
                    elif name == 'APPLICATIONS' and j == 5:
                        ws.write_string(i,j,v[:32767],wrapped)
                    elif isinstance(v, dt.date):
                        ws.write_datetime(i,j,v,date_format)
                    else: ws.write(i,j,v if not isinstance(v,str) else v[:32767])
            if data: ws.autofilter(0,0,len(data),len(headers)-1)
            return ws
        widths={0:20,1:25,2:65,3:28,5:36,6:26,7:28,14:35,15:24}
        for name,data in [('ALL JOBS',opened),('MATCHES',matches),('NEW JOBS',new),('DEADLINES',deadlines),('FERMÉES',closed),('À VÉRIFIER',unverified),('DISCOVERY',discovery),('OFFRES SIMILAIRES',similar),('HISTORY',records)]:
            ws=sheet(name,cols,data,widths)
            if data:
                ws.conditional_format(1,4,len(data),4,{'type':'data_bar','bar_color':'#63A58B'})
                deadline_style = wb.add_format({'bg_color': '#FFE0B2', 'font_color': '#733C00'})
                ws.conditional_format(1,11,len(data),11,{'type':'formula','criteria':'=AND(ISNUMBER(L2),L2>=0,L2<=7)','format':deadline_style})
        sheet('VIE', cols, [r for r in opened if r[19] == 'business-france' or hits(f'{r[2]} {r[20]}', ['vie','v.i.e','volontariat international'])], widths)
        programmes = read_radar(ROOT / 'radar.csv')
        radar_labels = ['Entreprise', 'Programme', 'Région', 'Cycle', 'État', 'Ouverture officielle',
                        'Fenêtre à partir du', 'Fenêtre jusqu’au', 'Deadline', 'Rolling', 'Vérifié le',
                        'Lien source', 'Notes']
        radar_status = {'watch': 'À surveiller', 'announced': 'Annoncée', 'open': 'Ouverture observée',
                        'historical': 'Historique', 'estimated': 'Estimation'}
        radar_rows = [[radar_status[row[key]] if key == 'status' else row[key] for key in RADAR_COLUMNS] for row in programmes]
        sheet('UPCOMING', radar_labels, radar_rows, {1:35, 11:24, 12:70})
        sheet('RADAR', ['Entreprise', 'Programme', 'Cycle', 'Type', 'Ouverture observée', 'Surveiller à partir du',
                        'Jusqu’au', 'Base', 'Lien source'], radar_auto, {0:28, 1:20, 3:22, 7:70, 8:24})
        sheet('VEILLE PAGES', ['Entreprise', 'Programme', 'État', 'Signaux', 'Dernier changement', 'Contrôlée le',
                               'Commentaire', 'Lien source'],
              [[e.get('company'), e.get('programme'), e.get('status'), e.get('signals', ''), parse_date(e.get('changed')),
                parse_date(e.get('checked')), e.get('detail', ''), url] for url, e in page_watch.items()],
              {0:22, 1:28, 2:16, 6:50, 7:24})
        by_id = {r[0]: r for r in records}
        tracked = {}
        for original_id, (status, notes, verification, checked) in applications.items():
            canonical_id = redirects.get(original_id, original_id)
            r = by_id.get(canonical_id)
            item = tracked.setdefault(canonical_id, [[], r, [], [], [], []])
            item[0].append(original_id)
            for column, value in [(2, status), (3, notes), (4, verification), (5, checked)]:
                if value and value not in item[column]:
                    item[column].append(value)
        tracking_rows = [
            [canonical_id, ', '.join(original_ids), r[1] if r else None, r[2] if r else None,
             ' / '.join(statuses), '\n'.join(notes), ' / '.join(verifications),
             parse_date(max(dates)) if dates else None, r[15] if r else None]
            for canonical_id, (original_ids, r, statuses, notes, verifications, dates) in tracked.items()
        ]
        sheet('APPLICATIONS', ['ID offre', 'ID saisi', 'Entreprise', 'Poste', 'Candidature', 'Notes personnelles',
                               'Contrôle', 'Date du contrôle', 'Lien officiel'], tracking_rows, {3:54,5:62})
        details = cfg.get('company_details', {})
        sheet('COMPANIES', ['Entreprise','Dernier résultat','Lien carrière','Lien Graduate'],
              [[row[0], row[2], *details.get(row[0], [False, '', ''])[1:]] for row in health], {0:30,1:46})
        sheet('CATALOGUE', ['Entreprise', 'Famille', 'ATS Jobfeed', 'Lien carrière', 'Lien Graduate', 'État'],
              company_catalog(targets), {0:30,1:32,3:24,4:24,5:28})
        sheet('SETTINGS',['Paramètre','Valeur'],[[k,json.dumps(v,ensure_ascii=False)] for k,v in cfg.items()],{0:32,1:90})
        sheet('SYSTEM HEALTH',['Entreprise','Heure UTC','Résultat technique','Code','Commentaire'],health,{0:25,1:32,2:45,4:72})
    return {r[0] for r in records}, [r[0] for r in new], programmes, matches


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
    registry = args.db.with_name(args.db.stem + '-canonical.db')
    rows, redirects = store_offers(registry, raw_rows)
    duplicates = duplicate_groups(rows)
    print(f'{len(raw_rows)} lignes source, {len(rows)} offres canoniques, {len(duplicates)} doublon(s).', flush=True)
    radar_auto = projections(observed_openings(rows), dt.date.today())
    page_watch = load_state(STATE / 'radar_watch.json')
    previous=set(json.loads(SEEN.read_text())) if SEEN.exists() else None
    if previous is not None:
        previous = {redirects.get(job_id, job_id) for job_id in previous}
    dest = args.output
    tmp = dest.with_suffix('.tmp.xlsx')
    ids, new_ids, programmes, matches = export(rows,cfg,health,tmp,previous,applications,redirects,targets,radar_auto,page_watch,duplicates)
    try:
        tmp.replace(dest)
    except PermissionError:
        print(f'Classeur indisponible : {dest}. Rapport de secours : {tmp}', file=sys.stderr)
        return 2
    estimated = [{'company': r[0], 'programme': r[1], 'region': '', 'cycle': r[2], 'status': 'estimated',
                  'opening_date': None, 'deadline': None, 'window_start': r[5], 'window_end': r[6], 'source_url': r[8]}
                 for r in radar_auto if r[5]]
    calendar_snapshot(OUT / 'Career_Terminal.ics', programmes + estimated, matches, dt.date.today())
    summary = {'sha256': hashlib.sha256(dest.read_bytes()).hexdigest(), 'new_ids': new_ids,
               'new_matches': [r[0] for r in matches if r[16]], 'matches': len(matches), 'offers': len(rows),
               'new_match_rows': [[r[1], r[2], r[3], r[15], r[10].isoformat() if r[10] else ''] for r in matches if r[16]],
               'deadline_rows': [[r[1], r[2], r[15], r[10].isoformat()] for r in sorted(matches, key=lambda r: r[11] if r[11] is not None else 999)
                                 if r[11] is not None and 0 <= r[11] <= 14],
               'new_by_company': Counter(r[1] for r in records_new(new_ids, rows)),
               'duplicates': len(duplicates),
               'health': Counter(row[2] for row in health),
               'radar_changes': [[e.get('company'), e.get('programme'), url] for url, e in page_watch.items()
                                 if e.get('changed') == dt.date.today().isoformat()],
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
