import csv
import datetime as dt
import sqlite3
import unittest
from contextlib import closing
from uuid import uuid4

from briefing import build_message, send_once
from cloud_state import restore, seed
from radar import COLUMNS, calendar_snapshot, read_radar
from sources import read_import
from terminal import ROOT


class TestFeatures(unittest.TestCase):
    def path(self, extension):
        path = ROOT / f'{uuid4().hex}.{extension}'
        self.addCleanup(path.unlink, missing_ok=True)
        return path

    def test_delivery_reserves_before_sending(self):
        ledger = self.path('db')
        calls = []
        self.assertTrue(send_once(ledger, 'briefing:2026-12-09', lambda: calls.append('sent')))
        self.assertFalse(send_once(ledger, 'briefing:2026-12-09', lambda: calls.append('duplicate')))
        self.assertEqual(calls, ['sent'])
        def ambiguous():
            raise TimeoutError
        with self.assertRaises(TimeoutError):
            send_once(ledger, 'briefing:2026-12-10', ambiguous)
        self.assertFalse(send_once(ledger, 'briefing:2026-12-10', lambda: calls.append('duplicate')))

    def test_briefing_has_attachment(self):
        report = self.path('xlsx')
        report.write_bytes(b'attachment')
        message = build_message('preview@example.invalid', report, dt.date(2026, 12, 9), [], [], set())
        attachment = next(message.iter_attachments())
        self.assertEqual(attachment.get_payload(decode=True), b'attachment')
        self.assertEqual(attachment.get_filename(), report.name)

    def test_radar_estimation_has_year_unlimited_and_one_calendar_event(self):
        source = self.path('csv')
        with source.open('w', encoding='utf-8', newline='') as stream:
            writer = csv.DictWriter(stream, COLUMNS)
            writer.writeheader()
            common = {'company': 'Test', 'programme': 'Graduate', 'region': 'EMEA',
                      'source_url': 'https://example.com/graduate', 'verified_on': '2026-12-09'}
            writer.writerow(dict(common, cycle=2025, status='historical', opening_date='2024-08-15'))
            writer.writerow(dict(common, cycle=2026, status='historical', opening_date='2025-08-19'))
            writer.writerow(dict(common, cycle=2035, status='watch'))
        programmes = read_radar(source)
        future = programmes[-1]
        self.assertEqual(future['status'], 'estimated')
        self.assertEqual(future['window_start'], dt.date(2034, 8, 15))
        self.assertFalse(future['opening_date'])
        dest = self.path('ics')
        calendar_snapshot(dest, programmes + [future], [], dt.date(2034, 6, 1))
        calendar_data = dest.read_text(encoding='utf-8')
        self.assertEqual(calendar_data.count('BEGIN:VEVENT'), 1)
        self.assertEqual(calendar_data.count('BEGIN:VALARM'), 4)
        self.assertIn('DTSTART;VALUE=DATE:20340815', calendar_data)

    def test_import_requires_an_official_host(self):
        path = self.path('csv')
        header = 'company,employer,title,location,job_type,official_id,url,observed_on,deadline\n'
        href = 'https://careers.societegenerale.com/en/job-offers/123'
        row = 'Société Générale,,Trading Internship,Paris,Internship,123,' + href + ',2026-12-09,\n'
        path.write_text(header + row, encoding='utf-8')
        today = dt.date(2026, 12, 9)
        self.assertEqual(read_import(path, today)[0]['official_id'], '123')
        path.write_text(header + row.replace(href, 'https://example.com/job/123'), encoding='utf-8')
        with self.assertRaises(ValueError):
            read_import(path, today)

    def test_cloud_seed_excludes_notes_and_extra_tables(self):
        source, bundle = self.path('db'), self.path('zip')
        from zipfile import ZipFile
        with closing(sqlite3.connect(source)) as db, db:
            db.execute('CREATE TABLE seen_jobs (id, company, notes)')
            db.execute("INSERT INTO seen_jobs VALUES ('1', 'Bank', 'private')")
            db.execute('CREATE TABLE application_accounts (secret)')
        seed(source, self.path('json'), bundle)
        restored = self.path('db')
        with ZipFile(bundle) as archive:
            restored.write_bytes(archive.read('jobs.db'))
        with closing(sqlite3.connect(restored)) as db:
            self.assertEqual(db.execute('SELECT id, company FROM seen_jobs').fetchall(), [('1', 'Bank')])
            self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [('seen_jobs',)])
            self.assertNotIn('notes', [row[1] for row in db.execute('PRAGMA table_info(seen_jobs)')])
