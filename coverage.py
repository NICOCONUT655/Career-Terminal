"""Build coverage.csv: up to 200 employers, each mapped to a Jobfeed target or kept manual.

Collection policy (README, « Politique de collecte ») :
- only connectors that read the public job feed with plain HTTP requests;
- no browser automation, TLS/JA3 impersonation, crawler user-agent, cookie replay or
  session rotation: the connectors below are excluded from automatic runs;
- employers whose terms were judged restrictive stay manual (official alerts).

Usage : python coverage.py [--target 200]
"""
import argparse
import csv
import json
from pathlib import Path

from offers import text_key

ROOT = Path(__file__).resolve().parent
TARGETS = ROOT / 'vendor' / 'jobfeed' / 'targets.json'
COVERAGE = ROOT / 'coverage.csv'
COLUMNS = ['entreprise', 'cible_jobfeed', 'famille', 'ats', 'palier', 'mode', 'raison', 'site']
PERSO = ROOT / 'entreprises_perso.csv'

# Connectors whose upstream code uses browser automation, TLS impersonation, a crawler
# user-agent, cookie replay or session rotation, plus non-automatable entries.
DENIED_ATS = {
    'azimut', 'bnpparibas_paced', 'bpce', 'citadel', 'eploy', 'erste_btp', 'generic',
    'guidecom', 'koch_avature', 'kpmg_us', 'mckinsey', 'orsted', 'recsolu', 'sitemap_jobs',
    'teamio', 'workday_playwright', 'wp_job', 'talentview', 'ukg', 'manual', 'unknown',
}
# Terms judged restrictive during the 2026-12-09 audit (README).
RESTRICTED = {
    'Goldman Sachs': 'Conditions d’utilisation restrictives : alertes officielles uniquement.',
    'BNP Paribas': 'Connecteur amont fondé sur une rotation de sessions après HTTP 403.',
}
# Names in companies.txt -> exact Jobfeed target names.
ALIASES = {
    'Citi': ['Citigroup'], 'ING': ['ING Wholesale Banking'], 'Macquarie': ['Macquarie Group'],
    'Mizuho': ['Mizuho (EMEA)', 'Mizuho (Americas)'], 'RBC': ['RBC Capital Markets', 'RBC Capital Markets (Campus)'],
    'Scotiabank': ['Scotiabank Global Banking and Markets'], 'ODDO BHF': ['ODDO BHF Asset Management'],
    'IMC': ['IMC Trading'], 'SIG': ['SIG (Susquehanna)'], 'Tower Research': ['Tower Research Capital'],
    'Gunvor': ['Gunvor Group'], 'Mercuria': ['Mercuria Energy Group'], 'TotalEnergies': ['TotalEnergies Trading'],
    'Shell': ['Shell Trading & Supply'], 'BP': ['BP Supply & Trading', 'BP Supply & Trading (Early Careers)'],
    'ENGIE': ['Engie Global Markets'], 'Axpo': ['Axpo Group'], 'RWE': ['RWE Supply & Trading'],
    'Fidelity': ['Fidelity International'], 'Man Group': ['Man Group / Man AHL'],
    'Point72': ['Point72 Asset Management'], 'Millennium': ['Millennium Management', 'Millennium Management (Campus)'],
    'Balyasny': ['Balyasny Asset Management'],
    'CDPQ': ['CDPQ', 'CDPQ (Campus)'], 'BMO Capital Markets': ['BMO Capital Markets', 'BMO Capital Markets (Campus)'],
    'CIBC Capital Markets': ['CIBC Capital Markets', 'CIBC Capital Markets (Campus)'],
    'Arrowstreet Capital': ['Arrowstreet Capital', 'Arrowstreet Capital (Campus)'],
    'Guggenheim Partners': ['Guggenheim Partners', 'Guggenheim Partners (Campus)'],
    'Julius Baer': ['Julius Baer', 'Julius Baer (Graduates)', 'Julius Baer (Internships)'],
}
CATEGORY_ORDER = [
    'Global Investment Banks', 'European & Regional Banks', 'Prop Trading & Market Makers',
    'Physical Commodity Merchants', 'Energy Utilities w/ Trading', 'Systematic HFs & Quant AMs',
    'Discretionary Macro HFs', 'Traditional Asset Managers', 'Private Equity & Private Markets',
    'Market Infrastructure & Fintech', 'MDBs, Central Banks & IFIs',
    'Pensions, Insurance & Sovereign Investors', 'Consulting & Advisory',
]


def perso_rows(path=PERSO):
    """Your own list (entreprises_perso.csv): employers already covered by a parent are skipped."""
    if not path.exists():
        return []
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return [r for r in csv.DictReader(stream) if r.get('entreprise')]


def personal_list(path):
    group, result = '', []
    for line in path.read_text(encoding='utf-8-sig').splitlines():
        line = line.strip()
        if line.startswith('[') and line.endswith(']'):
            group = line[1:-1]
        elif line:
            result += [(name.strip(), group) for name in line.split(',') if name.strip()]
    if path.name == 'companies.txt':
        known = {text_key(name) for name, _ in result}
        for row in perso_rows():
            if not row.get('couvert_par') and text_key(row['entreprise']) not in known:
                if row.get('cible_jobfeed'):
                    ALIASES.setdefault(row['entreprise'], row['cible_jobfeed'].split(';'))
                result.append((row['entreprise'], 'Ma liste · ' + row.get('type', '')))
                known.add(text_key(row['entreprise']))
    return result


def mode_for(target, display):
    if display in RESTRICTED:
        return 'manuel', RESTRICTED[display]
    if target is None:
        return 'manuel', 'Aucun connecteur Jobfeed : veille via alertes officielles ou import.'
    ats = target.get('ats', 'unknown')
    if ats in DENIED_ATS:
        return 'manuel', f'Connecteur {ats} exclu (accès non standard ou manuel).'
    if not target.get('verified'):
        return 'manuel', 'Connecteur non vérifié en amont.'
    return 'auto', 'Flux public, requêtes HTTP simples.'


def build(targets, personal, limit):
    sites = {row['entreprise']: row.get('site', '') for row in perso_rows()}
    sites.update({row['couvert_par']: sites.get(row['couvert_par']) or row.get('site', '') for row in perso_rows() if row.get('couvert_par')})
    by_key = {text_key(t['name']): t for t in targets}
    rows, used = [], set()
    for display, group in personal:
        names = ALIASES.get(display) or [display]
        matched = [by_key[text_key(n)] for n in names if text_key(n) in by_key]
        for target in matched or [None]:
            mode, reason = mode_for(target, display)
            name = target['name'] if target else ''
            used.add(name)
            rows.append([display, name, group, target.get('ats', '') if target else '', 1, mode, reason,
                         (target or {}).get('career_url') or sites.get(display, '')])
    ordered = sorted(targets, key=lambda t: (CATEGORY_ORDER.index(t['category']) if t.get('category') in CATEGORY_ORDER
                                              else len(CATEGORY_ORDER), t['name']))
    count = len({r[0] for r in rows if r[5] == 'auto'})
    for target in ordered:
        if target['name'] in used:
            continue
        mode, reason = mode_for(target, target['name'])
        if mode != 'auto':
            continue
        display = target['name'].replace(' (Campus)', '').replace(' (Early Careers)', '')
        rows.append([display, target['name'], target.get('category', ''), target['ats'], 2 if count < limit else 3, mode,
                     reason if count < limit else 'Découverte : employeur hors liste, flux public.', target.get('career_url', '')])
        used.add(target['name'])
        count = len({r[0] for r in rows if r[5] == 'auto'})
    return rows


def read_coverage(path=COVERAGE):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--target', type=int, default=230)
    args = parser.parse_args()
    targets = json.loads(TARGETS.read_text(encoding='utf-8'))
    rows = build(targets, personal_list(ROOT / 'companies.txt'), args.target)
    with COVERAGE.open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(COLUMNS)
        writer.writerows(rows)
    auto = {r[0] for r in rows if r[5] == 'auto'}
    print(f'{len({r[0] for r in rows})} entreprises, {len(auto)} en collecte automatique -> {COVERAGE.name}')


if __name__ == '__main__':
    main()
