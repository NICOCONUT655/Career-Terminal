import datetime as dt
import json
import sqlite3
from contextlib import closing
from uuid import uuid4
import unittest
from pathlib import Path
from terminal import rank, availability, parse_date, load_rows, hits, safe_url, ROOT, connector_result, scan_health

class TestTerminal(unittest.TestCase):
    def setUp(self):
        self.cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    def test_match(self):
        row={'title':'2029 Global Markets Summer Analyst','location':'Hong Kong'}
        self.assertEqual(rank(row,self.cfg)[0],70)
    def test_unknown_deadline(self):
        self.assertTrue(availability({},dt.date(2026,12,9)).startswith('Présumée'))
    def test_closed(self):
        self.assertEqual(availability({'deadline':'2026-12-01'},dt.date(2026,12,9)),'Deadline passée')
        self.assertIn('vérifier',availability({'delisted_at':'2026-12-01','delisted_by_age':1},dt.date(2026,12,9)))
    def test_vie_boundary(self):
        self.assertEqual(hits('interview',['vie']),[])
        self.assertEqual(hits('V.I.E. Sales',['v.i.e']),['v.i.e'])
    def test_url(self):
        self.assertFalse(safe_url('file:///etc/passwd'))
        self.assertTrue(safe_url('https://example.com/job'))
    def test_missing_database(self):
        with self.assertRaises(RuntimeError):
            load_rows(ROOT / f'{uuid4().hex}.db')

    def test_database(self):
        p = ROOT / f'{uuid4().hex}.db'
        self.addCleanup(p.unlink, missing_ok=True)
        with closing(sqlite3.connect(p)) as c, c:
            c.execute('CREATE TABLE seen_jobs(id,company,title,url,first_seen,last_seen,delisted_at)')
            c.execute('INSERT INTO seen_jobs VALUES (?,?,?,?,?,?,?)', ('1','HSBC','Test','https://example.com','2026-12-09','2026-12-09',None))
        self.assertEqual(load_rows(p)[0]['company'], 'HSBC')

    def test_connector_result_uses_upstream_summary(self):
        self.assertEqual(connector_result('scan: 0 new roles stored, 0 firms checked, 1 errors', 0)[0], 'Erreur')
        self.assertEqual(connector_result('scan: 0 new roles stored, 1 firms checked, 0 errors', 0)[0], 'Collecte terminee')
        self.assertEqual(connector_result('', 0)[0], 'Non concluant')

    def test_export_recovers_health_from_legacy_log(self):
        p = ROOT / f'{uuid4().hex}.log'
        self.addCleanup(p.unlink, missing_ok=True)
        p.write_text('--- utc | HSBC ---\nscan: 2 new roles stored, 1 firms checked, 0 errors\n--- utc | BNP Paribas ---\n', encoding='utf-8')
        health = scan_health(['HSBC', 'BNP Paribas', 'Autre'], p)
        self.assertEqual([row[2] for row in health], ['Collecte terminee', 'Sans resultat final', 'Non execute'])

    def test_invalid_date(self):
        self.assertIsNone(parse_date('rolling'))

if __name__=='__main__': unittest.main()
