"""Your sorting decisions (trash, applied, favourite, hidden employer), shared by the PC and the cloud.

The Excel report has an « Action » drop-down in column A. `trier.py` reads it back, merges it here
(decisions.csv, versioned in the private repository) and the next report applies it everywhere.
"""
import csv
import datetime as dt
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATH = ROOT / 'decisions.csv'
COLUMNS = ['id', 'entreprise', 'decision', 'date', 'poste']
ACTIONS = {'✅ Postulé': 'Postulé', '⭐ Favori': 'Favori', '🗑 Poubelle': 'Poubelle',
           '🚫 Masquer l’entreprise': 'Masquer entreprise', '↩ Rétablir': 'Rétablir'}
LABELS = {v: k for k, v in ACTIONS.items() if v != 'Rétablir'}
NS = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}


def read(path=PATH):
    """Return ({offer id: (decision, date)}, {employer: date})."""
    offers, companies = {}, {}
    if not path.exists():
        return offers, companies
    with path.open(encoding='utf-8-sig', newline='') as stream:
        for row in csv.DictReader(stream):
            if row.get('decision') == 'Masquer entreprise' and not row.get('id'):
                companies[row['entreprise']] = row.get('date', '')
            elif row.get('id') and row.get('decision') in LABELS:
                offers[row['id']] = (row['decision'], row.get('date', ''))
    return offers, companies


def merge(actions, path=PATH, today=None):
    """actions: [(id, employer, title, action label)] -> number of changes written."""
    today = (today or dt.date.today()).isoformat()
    rows = {}
    if path.exists():
        with path.open(encoding='utf-8-sig', newline='') as stream:
            for row in csv.DictReader(stream):
                rows[(row['id'], row['entreprise'] if not row['id'] else '')] = row
    changes = 0
    for job_id, company, title, label in actions:
        decision = ACTIONS.get(label.strip())
        if not decision:
            continue
        if decision == 'Rétablir':
            changes += rows.pop((job_id, ''), None) is not None
            changes += rows.pop(('', company), None) is not None
            continue
        key = ('', company) if decision == 'Masquer entreprise' else (job_id, '')
        if rows.get(key, {}).get('decision') == decision:
            continue
        rows[key] = {'id': key[0], 'entreprise': company, 'decision': decision, 'date': today, 'poste': title if key[0] else ''}
        changes += 1
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, COLUMNS)
        writer.writeheader()
        writer.writerows(sorted(rows.values(), key=lambda r: (r['decision'], r['entreprise'], r['id'])))
    return changes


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
