"""Read and create the permanent, locally edited Excel control workbook."""
import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import xlsxwriter

NS = {'x': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
FIELDS = {
    'METIERS': 'role_keywords',
    'VILLES': 'location_keywords',
    'CONTRATS': 'contract_keywords',
}
COMPANY_HEADERS = ['Entreprise', 'Favori (Oui/Non)', 'Site carrière', 'Page Graduate']
APPLICATION_HEADERS = ['ID offre', 'Statut candidature', 'Notes personnelles', 'Vérification manuelle', 'Vérifié le (AAAA-MM-JJ)']
APPLICATION_STATES = ['À préparer', 'Prête', 'Envoyée', 'Entretien', 'Offre reçue', 'Refus', 'Retirée']
EVIDENCE_STATES = ['Ouverte confirmée', 'Fermée confirmée', 'Invérifiable']
WEIGHTS = {'role': 40, 'favorite': 20, 'location': 15, 'contract': 15, 'eligibility': 10}


def create_control(path, cfg, targets):
    if path.exists():
        return
    temporary = path.with_suffix('.tmp.xlsx')
    options = {'strings_to_formulas': False, 'strings_to_urls': False, 'in_memory': True}
    with xlsxwriter.Workbook(temporary, options) as book:
        header = book.add_format({'bold': True, 'bg_color': '#17365D', 'font_color': '#FFFFFF'})
        def table(name, headers, rows, widths):
            sheet = book.add_worksheet(name)
            sheet.freeze_panes(1, 0)
            sheet.write_row(0, 0, headers, header)
            for column, width in enumerate(widths):
                sheet.set_column(column, column, width)
            for index, row in enumerate(rows, 1):
                sheet.write_row(index, 0, row)
            return sheet

        table('GUIDE', ['Classeur permanent'], [
            ['Modifiez les listes sous leurs en-têtes puis enregistrez avant l’actualisation.'],
            ['Copiez l’ID texte depuis le rapport pour suivre une candidature. Une ligne par ID.'],
            ['Une vérification manuelle exige une date AAAA-MM-JJ saisie en texte.'],
            ['Les sources ajoutées servent à la veille manuelle jusqu’à validation de leur accès.'],
            ['Conservez ce classeur localement. Le rapport est un fichier séparé.'],
        ], [95])
        table('ENTREPRISES', COMPANY_HEADERS, [
            [name, 'Non', targets.get(name, {}).get('career_url'), targets.get(name, {}).get('grad_scheme_url')]
            for name in cfg['companies']
        ], [32, 23, 65, 65]).data_validation('B2:B5000', {'validate': 'list', 'source': ['Oui', 'Non']})
        for sheet_name, key in FIELDS.items():
            table(sheet_name, ['Critère'], [[value] for value in cfg[key]], [52])
        table('SCORE', ['Critère', 'Points'], WEIGHTS.items(), [25, 16])
        sheet = table('CANDIDATURES', APPLICATION_HEADERS, [], [28, 25, 75, 24, 28])
        sheet.set_column('A:A', 28, book.add_format({'num_format': '@'}))
        sheet.set_column('E:E', 28, book.add_format({'num_format': '@'}))
        sheet.data_validation('B2:B5000', {'validate': 'list', 'source': APPLICATION_STATES})
        sheet.data_validation('D2:D5000', {'validate': 'list', 'source': EVIDENCE_STATES})
    temporary.replace(path)


def read_control(path):
    def read_xml(book, name):
        if book.getinfo(name).file_size > 16_000_000:
            raise ValueError(f'Classeur de contrôle trop volumineux : {name}')
        return ET.fromstring(book.read(name))

    with ZipFile(path) as book:
        shared = []
        if 'xl/sharedStrings.xml' in book.namelist():
            shared = [''.join(t.text or '' for t in entry.findall('.//x:t', NS))
                      for entry in read_xml(book, 'xl/sharedStrings.xml')]
        relationships = {item.attrib['Id']: item.attrib['Target']
                         for item in read_xml(book, 'xl/_rels/workbook.xml.rels')}
        sheets = {}
        for element in read_xml(book, 'xl/workbook.xml').findall('x:sheets/x:sheet', NS):
            target = relationships[element.attrib[REL + 'id']]
            xml_path = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
            name = element.attrib['name']
            rows = []
            for row in read_xml(book, xml_path).findall('x:sheetData/x:row', NS):
                if row.attrib.get('r') == '1':
                    continue
                values = {}
                for cell in row:
                    if cell.find('x:f', NS) is not None:
                        raise ValueError(f'Formule dans {name}, cellule {cell.attrib["r"]}. Saisissez une valeur.')
                    value = cell.findtext('x:v', '', NS)
                    kind = cell.get('t')
                    if kind == 's':
                        value = shared[int(value)]
                    elif kind == 'inlineStr':
                        value = ''.join(t.text or '' for t in cell.findall('.//x:t', NS))
                    values[re.sub(r'\d+', '', cell.attrib['r'])] = value.strip()
                if any(values.values()):
                    rows.append(values)
            sheets[name] = rows
    return sheets


def apply_control(cfg, sheets):
    cfg = dict(cfg)
    companies = {}
    for row in sheets['ENTREPRISES']:
        name = row.get('A', '')
        if name:
            companies[name] = [row.get('B') == 'Oui', row.get('C', ''), row.get('D', '')]
    cfg['companies'] = list(companies)
    cfg['company_details'] = companies
    cfg['favorites'] = [name for name, details in companies.items() if details[0]]
    for sheet_name, key in FIELDS.items():
        cfg[key] = list(dict.fromkeys(row['A'] for row in sheets[sheet_name] if row.get('A')))
    weights = {row.get('A'): int(row['B']) for row in sheets['SCORE'] if row.get('A')}
    if weights.keys() != WEIGHTS.keys() or min(weights.values()) < 0 or sum(weights.values()) != 100:
        raise ValueError('Les cinq pondérations du classeur doivent totaliser 100 points.')
    cfg['weights'] = weights
    applications = {}
    for row in sheets['CANDIDATURES']:
        job_id = row.get('A', '')
        if not job_id or job_id in applications:
            raise ValueError('Chaque candidature doit avoir un ID texte unique.')
        evidence, date = row.get('D', ''), row.get('E', '')
        if evidence or date:
            from datetime import date as iso_date
            if evidence not in EVIDENCE_STATES or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', date) or iso_date.fromisoformat(date) > iso_date.today():
                raise ValueError(f'Verifiez le statut et la date de verification de {job_id}.')
        applications[job_id] = [row.get(key, '') for key in 'BCDE']
    return cfg, applications
