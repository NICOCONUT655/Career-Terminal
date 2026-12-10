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


    def test_direct_links(self):
        import links
        from notify_github import posting
        self.assertEqual(links.official_url('https://api.smartrecruiters.com/v1/companies/Vitol/postings/7440001'),
                         'https://jobs.smartrecruiters.com/Vitol/7440001')
        self.assertEqual(links.official_url('https://careers.uniper.energy/job/Landshut-Werkstudent-(w/m/d)/89697'),
                         'https://careers.uniper.energy/job/Landshut-Werkstudent-(w%2Fm%2Fd)/89697')
        self.assertEqual(links.official_url('https://wd1.myworkdaysite.com/Careers/job/EUR-London/IB-Analyst_R2026807',
                                            'wd_baird_IB-Analyst_R2026807'),
                         'https://wd1.myworkdaysite.com/recruiting/baird/Careers/job/EUR-London/IB-Analyst_R2026807')
        self.assertEqual(links.official_url('https://jobs.citi.com/job/new-york/analyst/287/1021'),
                         'https://jobs.citi.com/job/new-york/analyst/287/1021')
        pages = links.known_pages({'X': {'career_url': 'https://x.com/careers/'}})
        self.assertTrue(links.is_generic('https://www.learlab.com/careers/vacancies/', 'lear_944b'))
        self.assertTrue(links.is_generic('https://x.com/careers', 'x_1', pages))
        self.assertFalse(links.is_generic('https://jobs.commerzbank.com/index.php?ac=jobad&id=63365', 'beesite_cb_63365'))
        self.assertFalse(links.is_generic('https://www.alpiq.com/career/open-jobs/your-application/17', 'alpiq_R-10113'))
        self.assertFalse(links.is_generic('https://ms.wd5.myworkdayjobs.com/External/job/NY/Analyst_JR047605', 'wd_ms_JR047605'))
        state = {'a': {'s': links.EXPIRED, 'url': 'https://e.com/job/1', 'd': '2026-12-10'}}
        self.assertEqual(links.status('a', 'https://e.com/job/1', state), (links.EXPIRED, 'https://e.com/job/1'))
        self.assertEqual(links.status('a', 'https://e.com/job/2', state)[0], links.DIRECT)  # new URL = new check
        self.assertEqual(links.status('b', 'https://x.com/careers/', {}, pages), (links.MISSING, ''))
        self.assertEqual(links.career_links('X', {'grad_scheme_url': 'https://x.com/graduate-programme'})['graduate'],
                         'https://x.com/graduate-programme')

        class Page:
            def __init__(self, code, url, text=''):
                self.status_code, self.url, self.encoding = code, url, 'utf-8'
                self.raw = type('R', (), {'read': lambda _s, *a, **k: text.encode()})()

            def close(self):
                pass

        def session(page):
            return type('S', (), {'get': lambda _s, *a, **k: page})()

        url = 'https://boards.greenhouse.io/virtu/jobs/123456'
        self.assertEqual(links.check('gh_123456', url, 'Trader', session(Page(404, url)))['s'], links.EXPIRED)
        self.assertEqual(links.check('gh_123456', url, 'Trader', session(Page(200, 'https://boards.greenhouse.io/virtu')))['s'],
                         links.EXPIRED)  # redirected to the generic board
        self.assertEqual(links.check('gh_123456', url, 'Rates Trader', session(Page(200, url, 'Rates Trader London')))['s'],
                         links.VERIFIED)
        self.assertIsNone(links.check('gh_123456', url, 'Trader', session(Page(403, url))))  # proves nothing
        moved = Page(200, 'https://www.ckw.ch/jobs/fachspezialist-energiemanagement', 'Fachspezialist Energiemanagement Projekte')
        self.assertEqual(links.check('teamtailor_8850941', 'https://ckw.teamtailor.com/jobs/8850941-fachspezialist',
                                     'Fachspezialist Energiemanagement Projekte', session(moved))['s'], links.VERIFIED)
        self.assertIn('site carrière', posting('Trader', {'career': 'https://x.com/careers', 'why': '⚠️ lien direct indisponible'}))
        self.assertEqual(posting('Trader', 'https://e.com/job/1'), '[Trader](https://e.com/job/1)')

    def test_semesters(self):
        import semesters as sm
        today = dt.date(2026, 12, 10)
        self.assertEqual(sm.guess('2027 Summer Analyst - Sales & Trading', today=today), 'Summer 2027')
        self.assertEqual(sm.guess('Stage Été 2027 - Structuration', today=today), 'Summer 2027')
        self.assertEqual(sm.guess('Fall 2027 Co-op Trading', today=today), 'Fall 2027')
        self.assertEqual(sm.guess('Off-cycle intern', '2027-01-15', today=today), 'Winter 2027')
        self.assertEqual(sm.guess('Summer Analyst Program', today=today), 'Summer 2027')
        self.assertEqual(sm.guess('Off-Cycle Internship', today=today), sm.UNKNOWN)
        rows = {r[0]: r for r in sm.board([('Summer 2027', 'Postulé')] * 12 + [('Summer 2027', 'Refusé'), ('Fall 2027', 'Entretien'),
                                           ('Winter 2027', 'Offre reçue')], {'Summer 2027': 85}, today)}
        self.assertEqual(list(rows)[:6], sm.TARGETS)
        self.assertEqual(rows['Summer 2027'][3], 13)
        self.assertTrue(rows['Summer 2027'][12].startswith('🔴'))
        self.assertTrue(rows['Fall 2027'][12].startswith('🟡'))
        self.assertTrue(rows['Winter 2027'][12].startswith('✅'))
        stages = sm.REFUSAL_STAGES
        block = sm.blockers([('Summer 2027', 'Refusé', stages[2], None)] * 3 + [('Summer 2027', 'Refusé', stages[0], None),
                             ('Summer 2027', 'Postulé', '', '2026-12-01'), ('Summer 2027', 'Refusé', '', None)], today)
        self.assertEqual((block['where'], block['lost_interview'], block['lost_cv'], block['unknown']), ('Entretiens', 3, 1, 1))
        self.assertEqual(sm.blockers([('Summer 2027', 'Refusé', stages[0], None)], today)['where'], '—')  # too few answers
        self.assertEqual(sm.blockers([('S', 'Postulé', '', '2026-10-01')] * 3, today)['where'], 'CV / premier tri')  # silences
        path = self.tmp('.csv')
        decisions.apply([{'id': 'x1', 'entreprise': 'A', 'set': {'statut': 'Postulé', 'semestre': 'Summer 2027'}}], path)
        self.assertEqual(decisions.load(path)[0]['x1']['semestre'], 'Summer 2027')
        with self.assertRaises(ValueError):
            decisions.apply([{'id': 'x1', 'entreprise': 'A', 'set': {'semestre': 'Printemps'}}], path)
        decisions.apply([{'id': 'x1', 'entreprise': 'A', 'set': {'statut': 'Refusé', 'etape_refus': stages[1]}}], path)
        self.assertEqual(decisions.load(path)[0]['x1']['etape_refus'], stages[1])
        with self.assertRaises(ValueError):
            decisions.apply([{'id': 'x1', 'entreprise': 'A', 'set': {'etape_refus': 'Au hasard'}}], path)

    def test_public_boards_never_duplicate_employer_postings(self):
        import public_boards as pb
        store = self.tmp('.json')
        store.write_text(json.dumps({'offers': {
            'ba_1': {'id': 'ba_1', 'company': 'Deutsche Bank AG', 'title': 'Praktikum Global Markets (m/w/d)',
                     'location': 'Frankfurt am Main, Deutschland', 'source': 'board:arbeitsagentur', 'url': 'https://a/1'},
            'ba_2': {'id': 'ba_2', 'company': 'Hays AG', 'title': 'Junior Trader', 'location': 'Frankfurt',
                     'source': 'board:arbeitsagentur', 'url': 'https://a/2'},
            'mcf_1': {'id': 'mcf_1', 'company': 'Virtu Financial Singapore Pte. Ltd.', 'title': 'Quantitative Trader',
                      'location': 'Singapore', 'source': 'board:mycareersfuture', 'url': 'https://m/1'},
            'mcf_2': {'id': 'mcf_2', 'company': 'Virtu Financial Singapore Pte. Ltd.', 'title': 'Quantitative Trader',
                      'location': 'Singapore', 'source': 'board:mycareersfuture', 'url': 'https://m/2'}}}), encoding='utf-8')
        existing = [{'company': 'Deutsche Bank', 'title': 'Praktikum Global Markets', 'location': 'Frankfurt'}]
        rows = pb.board_rows(store, existing, {pb.company_key('Deutsche Bank'): 'Deutsche Bank'})
        self.assertEqual([r['id'] for r in rows], ['mcf_1'])
        self.assertEqual(pb.company_key('United Overseas Bank Limited'), pb.company_key('United Overseas Bank'))

    def test_site_actions_survive_rescan_and_regeneration(self):
        """Scénario V2 : postulé, masqué, favori (+ favori ET postulé), rescan, régénération site + Excel."""
        import apply_actions
        import site_build
        from offers import store_offers
        from report import export
        today = dt.date.today().isoformat()
        cfg = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        cfg = dict(cfg, companies=['Bank'], location_keywords=['London'], role_keywords=['trading'])
        base = {'company': 'Bank', 'location': 'London', 'first_seen': today, 'last_seen': today}
        scan = [dict(base, id=f'j{i}', title=f'{desk} Trading Intern', url=f'https://e.com/{i}')
                for i, desk in enumerate(['Rates', 'FX', 'Credit', 'Equity'])]
        db, store = self.tmp('.db'), self.tmp('.csv')
        rows, redirects = store_offers(db, scan)
        # 1-3 : actions envoyées depuis le site (corps du ticket GitHub pré-rempli)
        body = 'texte\n```json\n' + json.dumps([
            {'id': 'j0', 'entreprise': 'Bank', 'poste': 'Rates Trading Intern', 'set': {'statut': 'Postulé'}},
            {'id': 'j1', 'set': {'masque': '1'}},
            {'id': 'j2', 'set': {'favori': '1'}},
            {'id': 'j0', 'set': {'favori': '1', 'note': 'OA reçu', 'relance': '2027-01-05'}}]) + '\n```\n' + apply_actions.MARKER
        self.assertEqual(decisions.apply(apply_actions.parse(body), store), 4)
        with self.assertRaises(ValueError):  # une demande malformée ne change rien
            decisions.apply([{'id': 'j3', 'set': {'statut': 'Embauché'}}], store)
        with self.assertRaises(ValueError):
            decisions.apply([{'id': 'j3', 'set': {'url': 'https://evil'}}], store)
        before = store.read_bytes()
        # 4 : nouveau scan (mêmes offres revues le lendemain + une nouvelle)
        later = (dt.date.today() + dt.timedelta(days=1)).isoformat()
        rescan = [dict(r, last_seen=later, first_seen=later) for r in scan] + [
            dict(base, id='j9', title='Commodities Trading Intern', url='https://e.com/9')]
        rows, redirects = store_offers(db, rescan)
        self.assertEqual(store.read_bytes(), before)  # le scanner n'écrit jamais le suivi
        # 5 : régénération Excel + site
        out = ROOT / f'site-{uuid4().hex}'
        self.addCleanup(lambda: __import__('shutil').rmtree(out, ignore_errors=True))
        result = export(rows, cfg, [], self.tmp('.xlsx'), set(), {}, redirects, {}, decisions_path=store)
        records, mine = result[4], result[5]
        site_build.write_data(out, records, [], {}, [], [], cfg)
        site_build.write_suivi(out, store)
        # 6 : tout est encore là, favori et statut coexistent, le masqué reste masqué, le nouveau est nouveau
        self.assertEqual([r[0] for r in mine['applied']], ['j0'])
        self.assertEqual(sorted(r[0] for r in mine['favourites']), ['j0', 'j2'])
        self.assertNotIn('j1', [r[0] for r in mine['active']])
        suivi = json.loads((out / 'suivi.json').read_text(encoding='utf-8'))['offers']
        self.assertEqual((suivi['j0']['statut'], suivi['j0']['favori'], suivi['j0']['note']), ('Postulé', '1', 'OA reçu'))
        self.assertEqual(suivi['j0']['date_candidature'], today)
        self.assertEqual(suivi['j1']['masque'], '1')
        data = json.loads((out / 'data.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted(o[0] for o in data['offers']), ['j0', 'j1', 'j2', 'j3', 'j9'])
        self.assertNotIn('token', (out / 'data.json').read_text(encoding='utf-8').lower())
        # l'ancien format (une décision par ligne) est toujours lu
        legacy = self.tmp('.csv')
        legacy.write_text('id,entreprise,decision,date,poste\nj0,Bank,Postulé,2026-12-01,x\n,Other,Masquer entreprise,2026-12-01,\n',
                          encoding='utf-8')
        offers, companies = decisions.load(legacy)
        self.assertEqual((offers['j0']['statut'], companies['Other']['masque']), ('Postulé', '1'))


if __name__ == '__main__':
    unittest.main()
