"""Static site (GitHub Pages): same data as the Excel report, plus your follow-up from decisions.csv.

site_build.py data   -> writes <out>/data.json from the report records (called by terminal.py export)
site_build.py suivi  -> writes <out>/suivi.json from decisions.csv (fast, used after each button save)
site_build.py assets -> copies web/ (HTML, CSS, JS) into <out>
Nothing secret is written: the site only reads public JSON; saving goes through a GitHub issue you submit.
"""
import argparse
import datetime as dt
import json
import os
import shutil
import sys
from pathlib import Path

import decisions
import semesters

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'web'
OUT = ROOT / 'output' / 'site'


def _date(value):
    return value.isoformat() if isinstance(value, (dt.date, dt.datetime)) else (value or None)


def offer_payload(r):
    from report import (CATEGORY, COMPANY, COUNTRY, DAYS, DEADLINE, LEVEL, NEW, PALIER, PLACE, POSTED, SCORE, STATUS,
                        TIER, TITLE, URL, WHY, ID, FIRST, DISPLAY, LINK, CAREER, SEMESTER)
    icon = r[DISPLAY].split(' ', 1)[0] if ' ' in r[DISPLAY] else ''
    return [r[ID], r[COMPANY], r[TITLE], r[LEVEL], r[PLACE], r[COUNTRY], r[CATEGORY], r[TIER], r[SCORE],
            _date(r[DEADLINE]), r[DAYS], 1 if r[NEW] else 0, _date(r[POSTED]), r[URL], r[WHY], r[STATUS], r[PALIER],
            _date(r[FIRST]), icon, r[LINK], r[CAREER], r[SEMESTER]]


OFFER_FIELDS = ['id', 'company', 'title', 'level', 'place', 'country', 'category', 'tier', 'score', 'deadline', 'days',
                'new', 'posted', 'url', 'why', 'status', 'palier', 'first_seen', 'icon', 'link', 'career', 'semester']


def write_data(out, records, coverage, targets, radar_auto, health, cfg, summary=None):
    """Offers worth showing (open, not senior/out of cycle) + every offer you follow, companies, radar, health."""
    import links
    from report import COMPANY, FOLLOW, LINK, STATUS, TIER
    out.mkdir(parents=True, exist_ok=True)
    from report import CLOSED as closed
    shown = [r for r in records if (r[TIER] <= 3 and r[STATUS] not in closed) or r[FOLLOW]]
    open_count, match_count = {}, {}
    for r in records:
        if r[STATUS] not in closed:
            open_count[r[COMPANY]] = open_count.get(r[COMPANY], 0) + 1
            if r[TIER] <= 2:
                match_count[r[COMPANY]] = match_count.get(r[COMPANY], 0) + 1
    worst = {h[0]: h for h in health}
    companies = []
    for row in coverage:
        name = row['entreprise']
        if any(c['name'] == name for c in companies):
            continue
        target = targets.get(row.get('cible_jobfeed')) or targets.get(name) or {}
        status = worst.get(name, ['', '', '', '', ''])
        pages = links.career_links(name, target, row)
        companies.append({'name': name, 'family': row.get('famille', ''), 'mode': row.get('mode', ''),
                          'palier': row.get('palier', ''), 'ats': row.get('ats', ''),
                          'career': pages['career'], 'students': pages['students'], 'graduate': pages['graduate'],
                          'open': open_count.get(name, 0),
                          'match': match_count.get(name, 0), 'health': status[2], 'checked': status[1],
                          'detail': (status[4] or '')[:160]})
    open_records = [r for r in records if r[STATUS] not in closed and r[TIER] <= 3]
    link_stats = {state: sum(1 for r in open_records if r[LINK] == state)
                  for state in (links.VERIFIED, links.DIRECT, links.EXPIRED, links.MISSING)}
    link_stats['expirées'] = sum(1 for r in records if r[STATUS] == 'Lien expiré')
    link_stats['total'] = len(open_records)
    useful = [r for r in open_records if r[TIER] <= 2]
    link_stats['pertinentes'] = len(useful)
    link_stats['pertinentes_vérifiées'] = sum(1 for r in useful if r[LINK] == links.VERIFIED)
    data = {'meta': {'links': link_stats, 'generated': dt.datetime.now(dt.timezone.utc).isoformat(timespec='minutes'),
                     'graduation': cfg.get('graduation_year'), 'statuses': decisions.STATUSES,
                     'semesters': semesters.TARGETS, 'semester_extra': [semesters.FULL_TIME, semesters.UNKNOWN],
                     'refusal_stages': semesters.REFUSAL_STAGES, 'silence_days': semesters.SILENCE_DAYS,
                     'fields': OFFER_FIELDS, 'repo': os.environ.get('GITHUB_REPOSITORY', '')},
            'offers': [offer_payload(r) for r in shown],
            'companies': companies,
            'radar': [[x[3], x[0], x[1], x[2], _date(x[4]), _date(x[5]), _date(x[6]), x[7], x[8]] for x in radar_auto],
            'health': [[h[0], h[1], h[2], h[5] if len(h) > 5 else '', (h[4] or '')[:200]] for h in health]}
    (out / 'data.json').write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    return len(shown)


def write_suivi(out, path=decisions.PATH):
    out.mkdir(parents=True, exist_ok=True)
    offers, companies = decisions.load(path)
    (out / 'suivi.json').write_text(json.dumps({'offers': offers, 'companies': companies,
                                                'updated': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')},
                                               ensure_ascii=False), encoding='utf-8')


def copy_assets(out):
    out.mkdir(parents=True, exist_ok=True)
    for item in WEB.iterdir():
        if item.is_file():
            shutil.copyfile(item, out / item.name)
    (out / '.nojekyll').write_text('', encoding='utf-8')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['suivi', 'assets'])
    parser.add_argument('--out', type=Path, default=OUT)
    args = parser.parse_args()
    write_suivi(args.out) if args.action == 'suivi' else copy_assets(args.out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
