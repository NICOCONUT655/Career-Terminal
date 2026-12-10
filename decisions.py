"""Your personal follow-up (favourite, hidden, application status, notes), shared by the PC, the site and the cloud.

One row per offer (id) or per employer (id empty). Favourite, hidden and application status coexist.
Writers: the Excel « Action » column (trier.py), the site buttons (apply_actions.py through a GitHub issue).
The scanner never writes this file: it lives on the main branch, the collected data on the « etat » branch.
"""
import csv
import datetime as dt
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATH = ROOT / 'decisions.csv'
COLUMNS = ['id', 'entreprise', 'poste', 'lieu', 'url', 'favori', 'masque', 'statut', 'date_candidature', 'semestre', 'etape_refus',
           'prochaine_action', 'relance', 'contact', 'note', 'maj']
EDITABLE = {'favori', 'masque', 'statut', 'date_candidature', 'semestre', 'etape_refus', 'prochaine_action', 'relance', 'contact', 'note'}
INFO = {'entreprise', 'poste', 'lieu', 'url'}
STATUSES = ['À postuler', 'Postulé', 'Online Assessment', 'HireVue', 'Entretien', 'Offre reçue', 'Refusé', 'Retiré']
SUBMITTED = set(STATUSES) - {'À postuler'}
ACTIONS = {'✅ Postulé': 'Postulé', '⭐ Favori': 'Favori', '🗑 Poubelle': 'Poubelle',
           '🚫 Masquer l’entreprise': 'Masquer entreprise', '↩ Rétablir': 'Rétablir'}
LABELS = {v: k for k, v in ACTIONS.items() if v != 'Rétablir'}
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
LEGACY = {'Postulé': {'statut': 'Postulé'}, 'Favori': {'favori': '1'}, 'Poubelle': {'masque': '1'},
          'Masquer entreprise': {'masque': '1'}}


def load(path=PATH):
    """Return ({offer id: row}, {employer: row}). Reads the old one-decision format too."""
    offers, companies = {}, {}
    if not path.exists():
        return offers, companies
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for raw in csv.DictReader(stream):
            row = {column: (raw.get(column) or '').strip() for column in COLUMNS}
            if raw.get('decision') in LEGACY:  # format of the first version
                row.update(LEGACY[raw['decision']], maj=raw.get('date', ''))
                if raw['decision'] == 'Postulé':
                    row['date_candidature'] = raw.get('date', '')
            if row['id']:
                offers[row['id']] = row
            elif row['entreprise']:
                companies[row['entreprise']] = row
    return offers, companies


def is_empty(row):
    return not any(row.get(column) for column in EDITABLE)


def label(row):
    """The single label shown in the Excel « Action » column."""
    if row.get('masque'):
        return 'Poubelle'
    if row.get('statut') in SUBMITTED:
        return 'Postulé'
    return 'Favori' if row.get('favori') else ''


def read(path=PATH):
    """Compatibility view: ({offer id: (label, date)}, {hidden employer: date})."""
    offers, companies = load(path)
    return ({k: (label(v), v['maj']) for k, v in offers.items() if label(v)},
            {k: v['maj'] for k, v in companies.items() if v.get('masque')})


def save(offers, companies, path=PATH):
    rows = [r for r in list(offers.values()) + list(companies.values()) if not is_empty(r)]
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r['id'] == '', r['entreprise'].casefold(), r['id'])))
    tmp.replace(path)


def apply(changes, path=PATH, today=None):
    """changes: [{'id': .., 'entreprise': .., 'set': {field: value}, + optional poste/lieu/url}] -> number applied.

    Unknown fields or statuses are refused (ValueError) so a malformed request changes nothing."""
    today = (today or dt.date.today()).isoformat()
    offers, companies = load(path)
    count = 0
    for change in changes:
        values = change.get('set') or {}
        bad = set(values) - EDITABLE
        if bad or (values.get('statut') and values['statut'] not in STATUSES):
            raise ValueError(f'Action refusée : {sorted(bad) or values.get("statut")}')
        for field in ('date_candidature', 'relance'):
            if values.get(field) and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', values[field]):
                raise ValueError(f'Date invalide : {values[field]}')
        if values.get('semestre'):
            from semesters import VALID
            if not VALID.fullmatch(str(values['semestre'])):
                raise ValueError(f'Semestre invalide : {values["semestre"]}')
        if values.get('etape_refus'):
            from semesters import REFUSAL_STAGES
            if values['etape_refus'] not in REFUSAL_STAGES:
                raise ValueError(f'Étape de refus invalide : {values["etape_refus"]}')
        job_id, company = str(change.get('id') or '').strip(), str(change.get('entreprise') or '').strip()
        if not job_id and not company:
            raise ValueError('Action sans offre ni entreprise.')
        table, key = (offers, job_id) if job_id else (companies, company)
        row = table.setdefault(key, {column: '' for column in COLUMNS} | {'id': job_id, 'entreprise': company})
        before = dict(row)
        for field in INFO:
            if change.get(field) and not row[field]:
                row[field] = str(change[field])[:300]
        for field, value in values.items():
            value = '' if value in (None, False, '0') else ('1' if value is True else str(value).strip()[:2000])
            row[field] = value
        if values.get('statut') in SUBMITTED and not row['date_candidature']:
            row['date_candidature'] = today
        if row != before:
            row['maj'] = today
            count += 1
    save(offers, companies, path)
    return count


def merge(actions, path=PATH, today=None):
    """Excel actions: [(id, employer, title, action label)] -> number of changes written."""
    changes = []
    for job_id, company, title, text in actions:
        decision = ACTIONS.get(text.strip())
        if decision == 'Rétablir':
            changes.append({'id': job_id, 'entreprise': company, 'set': {'masque': '', 'favori': '', 'statut': ''}})
            changes.append({'id': '', 'entreprise': company, 'set': {'masque': ''}})
        elif decision == 'Masquer entreprise':
            changes.append({'id': '', 'entreprise': company, 'set': {'masque': '1'}})
        elif decision:
            changes.append({'id': job_id, 'entreprise': company, 'poste': title, 'set': dict(LEGACY[decision])})
    return apply(changes, path, today) if changes else 0


def _cell_text(cell, shared):
    kind = cell.get('t')
    if kind == 'inlineStr':
        return ''.join(t.text or '' for t in cell.iter(f"{{{NS['m']}}}t"))
    value = cell.find('m:v', NS)
    if value is None:
        return ''
    return shared[int(value.text)] if kind == 's' else (value.text or '')


def _column(ref):
    letters = re.match(r'[A-Z]+', ref)[0]
    number = 0
    for char in letters:
        number = number * 26 + ord(char) - 64
    return number - 1


def read_actions(xlsx):
    """Read every sheet that has both an « Action » and an « ID » header (standard library only)."""
    found = []
    with zipfile.ZipFile(xlsx) as book:
        names = set(book.namelist())
        shared = []
        if 'xl/sharedStrings.xml' in names:
            root = ET.fromstring(book.read('xl/sharedStrings.xml'))
            shared = [''.join(t.text or '' for t in si.iter(f"{{{NS['m']}}}t")) for si in root.findall('m:si', NS)]
        for sheet in sorted(n for n in names if re.fullmatch(r'xl/worksheets/sheet\d+\.xml', n)):
            header = None
            for row in ET.fromstring(book.read(sheet)).iter(f"{{{NS['m']}}}row"):
                values = {_column(c.get('r')): _cell_text(c, shared) for c in row.findall('m:c', NS)}
                if header is None:
                    labels = {v: k for k, v in values.items()}
                    if {'Action', 'ID', 'Entreprise', 'Poste'} <= set(labels):
                        header = labels
                    continue
                action = values.get(header['Action'], '').strip()
                if action in ACTIONS:
                    company = values.get(header['Entreprise'], '')
                    company = company.split(' ', 1)[1] if company[:1] and not company[:1].isalnum() and ' ' in company else company
                    found.append((values.get(header['ID'], ''), company, values.get(header['Poste'], ''), action))
    return found
