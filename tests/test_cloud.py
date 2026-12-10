import datetime as dt
import json
import sqlite3
import subprocess
import sys
import unittest
from contextlib import closing
from pathlib import Path
from uuid import uuid4

import cloud_scan
from cloud_state import pack, unpack
from coverage import RESTRICTED, build, mode_for
from notify_github import build as build_briefing
from offers import store_offers
from radar_watch import observed_openings, projections, watch_pages
from terminal import ROOT, collection_health, duplicate_groups, display_names


class TestCloud(unittest.TestCase):
    def folder(self):
        import shutil
        path = ROOT / f'tmp-test-{uuid4().hex}'
        path.mkdir()
        self.addCleanup(shutil.rmtree, path, ignore_errors=True)
        return path

    # --- couverture et politique de collecte
    def test_policy_excludes_bypass_connectors_and_restricted_terms(self):
        self.assertEqual(mode_for({'ats': 'greenhouse', 'verified': True}, 'X')[0], 'auto')
        for ats in ('generic', 'citadel', 'bnpparibas_paced', 'workday_playwright', 'manual'):
            self.assertEqual(mode_for({'ats': ats, 'verified': True}, 'X')[0], 'manuel', ats)
        self.assertEqual(mode_for({'ats': 'greenhouse', 'verified': False}, 'X')[0], 'manuel')
        for name in RESTRICTED:
            self.assertEqual(mode_for({'ats': 'greenhouse', 'verified': True}, name)[0], 'manuel')

    def test_coverage_reaches_limit_with_personal_list_first(self):
        targets = [{'name': f'Bank {i}', 'ats': 'workday', 'verified': True, 'category': 'Global Investment Banks'}
                   for i in range(10)] + [{'name': 'Citigroup', 'ats': 'workday', 'verified': True, 'category': 'x'}]
        rows = build(targets, [('Citi', 'Banques'), ('Inconnue', 'Banques')], 5)
        self.assertEqual(rows[0][:2], ['Citi', 'Citigroup'])
        self.assertEqual(rows[1][5], 'manuel')
        self.assertEqual(len({r[0] for r in rows if r[5] == 'auto' and r[4] < 3}), 5)
        self.assertEqual(len({r[0] for r in rows if r[5] == 'auto'}), 11)  # the rest is scanned as « Découverte »
        self.assertEqual({r[4] for r in rows[7:]}, {3})

    def test_real_coverage_has_200_automatic_employers(self):
        from coverage import read_coverage
        rows = read_coverage()
        self.assertGreaterEqual(len({r['entreprise'] for r in rows if r['mode'] == 'auto'}), 200)
        self.assertFalse([r for r in rows if r['mode'] == 'auto' and r['entreprise'] in RESTRICTED])

    # --- garde-fous Jobfeed (processus séparé pour ne pas polluer les modules importés)
    def test_guards_refuse_impersonation_browser_and_curl(self):
        upstream = cloud_scan.UPSTREAM
        code = '''
import sys
sys.path[:0] = [{root!r}, {up!r}]
import safe_jobfeed
safe_jobfeed.install_guards()
import curl_cffi, playwright.sync_api
from scrapers import _http
refused = 0
for call in (lambda: curl_cffi.requests.get('https://example.com'), lambda: _http.curl_get('https://example.com'),
             lambda: playwright.sync_api.sync_playwright()):
    try:
        call()
    except safe_jobfeed.Refused:
        refused += 1
from jobfeed import main as jm
print(refused, 'applications' in sys.modules, jm.scrape_heavy_targets is safe_jobfeed.guarded_heavy_targets)
'''.format(root=str(ROOT), up=str(upstream))
        result = subprocess.run([sys.executable, '-c', code], cwd=upstream, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.stdout.strip(), '3 False True', result.stderr[-2000:])

    # --- scan quotidien
    def test_plan_prioritises_least_recent_attempt(self):
        coverage = [{'entreprise': n, 'cible_jobfeed': n, 'mode': 'auto', 'palier': '2'} for n in 'ABC']
        coverage.append({'entreprise': 'D', 'cible_jobfeed': '', 'mode': 'manuel', 'palier': '1'})
        state = {'A': {'attempt': '2026-12-10'}, 'B': {'attempt': '2026-12-09'}}
        self.assertEqual([r['cible_jobfeed'] for r in cloud_scan.plan(coverage, state)], ['C', 'B', 'A'])

    def test_classify_scan_results(self):
        verify = {'last_clean_scan': {'A': '2026-12-10T05:31'}, 'degraded': ['B'], 'last_unique_counts': {'A': 12}}
        output = 'scan: 1 new roles stored, 2 firms checked, 1 errors\n  error: C: HTTPError: 403\n'
        result = cloud_scan.classify(['A', 'B', 'C', 'D'], output, verify, '2026-12-10T05:30', 0)
        self.assertEqual([result[n][0] for n in 'ABCD'],
                         ['Collecte terminee', 'Couverture incertaine', 'Erreur', 'Non concluant'])

    # --- sauvegarde cloud
    def make_db(self, path, count, table='seen_jobs'):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(f'CREATE TABLE {table} (id TEXT PRIMARY KEY, payload TEXT)')
            db.executemany(f'INSERT INTO {table} VALUES (?, ?)', [(str(i), 'x') for i in range(count)])

    def test_pack_unpack_roundtrip_and_refuses_data_loss(self):
        state, packed, restored = self.folder(), self.folder() / 'etat', self.folder() / 'state'
        self.make_db(state / 'jobs.db', 3)
        self.make_db(state / 'jobs-canonical.db', 5, 'offers')
        (state / 'scan_state.json').write_text('{}', encoding='utf-8')
        self.assertEqual(pack(state, packed), {'jobs.db': 3, 'jobs-canonical.db': 5})
        unpack(packed, restored)
        with closing(sqlite3.connect(restored / 'jobs-canonical.db')) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM offers').fetchone()[0], 5)
        (state / 'jobs-canonical.db').unlink()
        self.make_db(state / 'jobs-canonical.db', 4, 'offers')
        with self.assertRaises(ValueError):
            pack(state, packed)
        with self.assertRaises(FileExistsError):
            unpack(packed, restored)

    # --- radar
    def test_radar_uses_reliable_dates_and_projects_without_year_limit(self):
        rows = [
            {'company': 'Bank', 'title': 'Inventaire 2027 Summer Analyst', 'first_seen': '2026-12-09', 'posted': '2026-12-09'},
            {'company': 'Bank', 'title': '2040 Summer Analyst', 'first_seen': '2039-09-20', 'posted': '2039-09-01'},
            {'company': 'Bank', 'title': '2041 Summer Analyst London', 'first_seen': '2040-09-12', 'posted': ''},
        ]
        observed = observed_openings(rows)
        self.assertNotIn(('Bank', 'Summer', 2027), observed)
        self.assertEqual(observed[('Bank', 'Summer', 2040)][0], dt.date(2039, 9, 1))
        self.assertEqual(observed[('Bank', 'Summer', 2041)][0], dt.date(2040, 9, 12))
        result = projections(observed, dt.date(2041, 1, 1))
        estimate = [r for r in result if r[3] == 'Estimation'][0]
        self.assertEqual(estimate[2], 2042)
        self.assertEqual(estimate[5], dt.date(2041, 8, 18))
        single = projections({('Fund', 'VIE', 2030): (dt.date(2029, 3, 1), 't', 'u')}, dt.date(2029, 6, 1))
        self.assertEqual([r[3] for r in single], ['Ouverture observée', 'Indicatif (1 cycle)'])

    def test_page_watch_detects_change_and_skips_restricted(self):
        pages = [('Bank', 'Graduate', 'https://example.com/a'), ('Goldman Sachs', 'X', 'https://example.com/b')]
        html = {'v': '<p>Applications are now open</p><script>noise()</script>'}
        state = watch_pages(pages, {}, dt.date(2026, 12, 10), {'Goldman Sachs'}, fetch=lambda url: html['v'])
        self.assertEqual(state['https://example.com/a']['status'], 'Surveillée')
        self.assertEqual(state['https://example.com/a']['signals'], 'ouverture')
        self.assertEqual(state['https://example.com/b']['status'], 'Non surveillée')
        html['v'] = '<p>Applications are closed</p>'
        state = watch_pages(pages, state, dt.date(2026, 12, 11), {'Goldman Sachs'}, fetch=lambda url: html['v'])
        self.assertEqual((state['https://example.com/a']['status'], state['https://example.com/a']['changed']),
                         ('Modifiée', '2026-12-11'))

    # --- doublons
    def test_no_duplicates_across_runs_and_campus_boards(self):
        db = self.folder() / 'canonical.db'
        names = display_names([{'cible_jobfeed': 'RBC Capital Markets (Campus)', 'entreprise': 'RBC'},
                               {'cible_jobfeed': 'RBC Capital Markets', 'entreprise': 'RBC'}])
        url = 'https://jobs.rbc.com/ca/en/job/123'
        rows = [{'id': 'a', 'company': 'RBC Capital Markets', 'title': 'Analyst', 'url': url,
                 'first_seen': '2026-12-10', 'last_seen': '2026-12-10'},
                {'id': 'b', 'company': 'RBC Capital Markets (Campus)', 'title': 'Analyst', 'url': url + '?utm_source=x',
                 'first_seen': '2026-12-11', 'last_seen': '2026-12-11'}]
        for row in rows:
            row['company'] = names[row['company']]
        for _ in range(3):
            stored, _ = store_offers(db, [dict(r) for r in rows])
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]['first_seen'], '2026-12-10')
        self.assertEqual(duplicate_groups(stored), [])
        self.assertTrue(duplicate_groups([{'id': '1', 'company': 'A', 'url': url}, {'id': '2', 'company': 'A', 'url': url}]))

    def test_health_keeps_worst_board_per_employer(self):
        coverage = [{'entreprise': 'RBC', 'cible_jobfeed': 'RBC A', 'mode': 'auto', 'raison': ''},
                    {'entreprise': 'RBC', 'cible_jobfeed': 'RBC B', 'mode': 'auto', 'raison': ''},
                    {'entreprise': 'GS', 'cible_jobfeed': '', 'mode': 'manuel', 'raison': 'Conditions'}]
        state = {'RBC A': {'status': 'Collecte terminee'}, 'RBC B': {'status': 'Erreur', 'detail': '403'}}
        health = collection_health(['RBC', 'GS'], coverage, state, ROOT / f'{uuid4().hex}.log')
        self.assertEqual([(r[0], r[2]) for r in health], [('RBC', 'Erreur'), ('GS', 'Veille manuelle')])

    # --- briefing
    def test_briefing_flags_priority_and_sunday_outlook(self):
        summary = {'new_match_rows': [['Bank', 'Summer Analyst', 'Paris', 'https://example.com/1', '2026-12-20']],
                   'new_by_company': {'Bank': 1}, 'deadline_rows': [], 'matches': 1, 'offers': 10, 'duplicates': 0,
                   'health': {'Collecte terminee': 1}}
        links = {'report': 'r', 'ics': 'i', 'run': 'u'}
        title, body = build_briefing(summary, dt.date(2026, 12, 13), links)
        self.assertIn('🔴 1 nouvelle(s) cible(s)', title)
        self.assertIn('Récap du dimanche', body)
        self.assertIn('[Summer Analyst](https://example.com/1)', body)
        title, body = build_briefing(dict(summary, new_match_rows=[]), dt.date(2026, 12, 14), links)
        self.assertIn('aucune nouvelle cible', title)
        self.assertNotIn('Récap', body)
        self.assertNotIn('candidature', json.dumps(summary))


if __name__ == '__main__':
    unittest.main()
