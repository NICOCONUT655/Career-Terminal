import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import decisions  # noqa: E402
from geo import category, clean_location  # noqa: E402
from relevance import TIERS, assess, level, stars  # noqa: E402


class TestTri(unittest.TestCase):
    def tmp(self, suffix):
        path = ROOT / f'{uuid4().hex}{suffix}'
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def test_levels_and_no_manager_jobs(self):
        cfg = {'graduation_year': 2028}
        self.assertEqual(level('VIE - Trader Singapore'), 'VIE')
        self.assertEqual(level('Alternance - Gestion d’actifs'), 'Alternance')
        self.assertEqual(level('Summer Analyst 2027'), 'Stage')
        self.assertEqual(level('Graduate Programme 2028'), 'Graduate')
        self.assertEqual(level('Junior Analyst'), 'Entry level')
        for title in ('Trading Manager', 'Senior Analyst', 'Vice President, Rates', 'Head of Sales Intern'):
            self.assertEqual(assess({'title': title}, cfg, ['trading'], ['London'])[0], 4, title)
        self.assertEqual(assess({'title': 'Rates Trading Intern 2027'}, cfg, ['trading'], ['London'])[0], 1)
        self.assertEqual(assess({'title': 'Software Engineer Intern'}, cfg, [], ['London'])[0], 3)  # 🟢 Ouvert
        self.assertEqual(assess({'title': 'Trading Intern 2031'}, cfg, ['trading'], ['London'])[0], 4)  # année hors cycle
        self.assertEqual(len(TIERS), 4)
        self.assertEqual(stars(100), '★★★★★')
        self.assertEqual(stars(0), '★☆☆☆☆')

    def test_score_uses_the_whole_scale(self):
        best = assess({'title': '2028 Rates Trading Summer Internship'}, {'graduation_year': 2028}, ['trading'], ['Paris'])
        self.assertEqual(best[1], 100)

    def test_locations_are_merged_with_flags(self):
        variants = ['New York, NY, United States', 'New York, New York, United States of America', 'NEW YORK', 'New York, NY, US, 10019']
        self.assertEqual({clean_location(v)[0] for v in variants}, {'🇺🇸 New York'})
        self.assertEqual(clean_location('Madison Ave Corp', 'IB Summer Analyst – New York')[1], 'New York')
        self.assertEqual(clean_location('3 Locations', 'Analyst - London')[0], '🇬🇧 London +2')
        self.assertEqual(clean_location('Bucharest, Rumänien')[0], '🇷🇴 Bucarest')
        self.assertEqual(category('Debt Capital Markets Analyst'), 'M&A / Advisory')

    def test_actions_roundtrip_from_excel(self):
        import xlsxwriter
        book = self.tmp('.xlsx')
        with xlsxwriter.Workbook(str(book)) as wb:
            ws = wb.add_worksheet('CIBLES')
            for row in [['Action', 'Entreprise', 'Poste', 'ID'], ['🗑 Poubelle', '🏦 Bank A', 'Intern', 'a'],
                        ['✅ Postulé', '📈 Desk B', 'Graduate', 'b'], ['', 'Bank C', 'Intern', 'c'],
                        ['🚫 Masquer l’entreprise', '🏦 Bank D', 'Analyst', 'd']]:
                ws.write_row(ws.dim_rowmax + 1 if ws.dim_rowmax is not None else 0, 0, row)
        actions = decisions.read_actions(book)
        self.assertEqual([(a[0], a[1], a[3]) for a in actions],
                         [('a', 'Bank A', '🗑 Poubelle'), ('b', 'Desk B', '✅ Postulé'), ('d', 'Bank D', '🚫 Masquer l’entreprise')])
        store = self.tmp('.csv')
        self.assertEqual(decisions.merge(actions, store, dt.date(2026, 12, 10)), 3)
        self.assertEqual(decisions.merge(actions, store, dt.date(2026, 12, 11)), 0)
        offers, hidden = decisions.read(store)
        self.assertEqual(offers, {'a': ('Poubelle', '2026-12-10'), 'b': ('Postulé', '2026-12-10')})
        self.assertEqual(hidden, {'Bank D': '2026-12-10'})
        decisions.merge([('a', 'Bank A', 'Intern', '↩ Rétablir'), ('x', 'Bank D', '', '↩ Rétablir')], store)
        self.assertEqual(decisions.read(store), ({'b': ('Postulé', '2026-12-10')}, {}))

    def test_employer_rename_merges_copies_and_keeps_decisions(self):
        from offers import rename_companies, store_offers
        from report import export
        db = self.tmp('.db')
        old = {'id': 'wd_1', 'company': 'Santander CIB', 'title': 'Rates Trading Intern', 'url': 'https://e.com/job/1',
               'first_seen': '2026-12-01', 'last_seen': '2026-12-09'}
        store_offers(db, [old])
        store_offers(db, [dict(old, company='Banco Santander', last_seen='2026-12-10', first_seen='2026-12-10')])
        self.assertEqual(rename_companies(db, {'Santander CIB': 'Banco Santander'}), 1)
        rows, redirects = store_offers(db, [dict(old, company='Banco Santander', last_seen='2026-12-11', first_seen='2026-12-11')])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['company'], rows[0]['first_seen']), ('Banco Santander', '2026-12-01'))
        self.assertEqual(rename_companies(db, {'Santander CIB': 'Banco Santander'}), 0)
        store = self.tmp('.csv')
        for loser, keep in redirects.items():
            decisions.merge([(loser, 'Banco Santander', '', '✅ Postulé')], store)
        cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        mine = export(rows, dict(cfg, companies=['Banco Santander']), [], self.tmp('.xlsx'), set(), {}, redirects, {},
                      decisions_path=store)[5]
        self.assertEqual([r[0] for r in mine['applied']], [rows[0]['id']] if redirects else [])

    def test_report_applies_decisions(self):
        from report import export
        cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        today = dt.date.today()
        base = {'company': 'Bank', 'location': 'London', 'first_seen': today.isoformat(), 'last_seen': today.isoformat()}
        rows = [dict(base, id='keep', title='Rates Trading Intern', url='https://e.com/1'),
                dict(base, id='trash', title='FX Trading Intern', url='https://e.com/2'),
                dict(base, id='applied', title='Credit Trading Intern', url='https://e.com/3',
                     deadline=(today + dt.timedelta(days=5)).isoformat()),
                dict(base, id='late', title='Sales Trading Intern', url='https://e.com/4',
                     deadline=(today - dt.timedelta(days=1)).isoformat()),
                dict(base, id='boss', title='Trading Manager', url='https://e.com/5'),
                dict(base, id='hidden', company='Other', title='Trading Intern', url='https://e.com/6')]
        cfg = dict(cfg, companies=['Bank', 'Other'], location_keywords=['London'], role_keywords=['trading'])
        store = self.tmp('.csv')
        decisions.merge([('trash', 'Bank', '', '🗑 Poubelle'), ('applied', 'Bank', '', '✅ Postulé'),
                         ('', 'Other', '', '🚫 Masquer l’entreprise')], store)
        report = self.tmp('.xlsx')
        result = export(rows, cfg, [], report, set(), {}, {}, {}, decisions_path=store)
        targets, mine = result[3], result[5]
        self.assertEqual([r[0] for r in targets], ['keep'])
        self.assertEqual([r[0] for r in mine['applied']], ['applied'])
        self.assertNotIn('boss', [r[0] for r in mine['active']])
        with ZipFile(report) as book:
            self.assertIn('POSTULÉES', book.read('xl/workbook.xml').decode())


if __name__ == '__main__':
    unittest.main()
