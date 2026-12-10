import json
import unittest
from zipfile import ZipFile
from pathlib import Path
from uuid import uuid4

from control import WEIGHTS, apply_control, create_control, read_control
from offers import normalized_url, store_offers
from terminal import ROOT


class TestOffers(unittest.TestCase):
    def setUp(self):
        self.db = ROOT / f'{uuid4().hex}.db'
        self.addCleanup(self.db.unlink, missing_ok=True)
        self.row = {'id': 'jobfeed-1', 'company': 'J.P. Morgan', 'title': 'Global Markets Analyst',
                    'location': 'Paris', 'first_seen': '2026-10-10', 'last_seen': '2026-10-10',
                    'url': 'https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/123'}

    def test_normalizes_tracking_and_preserves_job_parameter(self):
        self.assertEqual(normalized_url('https://EXAMPLE.com:443/jobs/?job=42&utm_source=mail#apply'),
                         'https://example.com/jobs?job=42#apply')

    def test_merges_sources_and_updates_original_id(self):
        store_offers(self.db, [self.row])
        translated_url = self.row['url'].replace('/en/', '/fr/')
        alert = dict(self.row, id='alert-88', source='alert', title='Global Markets Junior Analyst',
                     url=translated_url + '?utm_source=alert', last_seen='2026-11-02')
        rows, aliases = store_offers(self.db, [alert])
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['id'], rows[0]['title'], rows[0]['first_seen']),
                         ('jobfeed-1', alert['title'], '2026-10-10'))

    def test_distinct_official_ids_survive_identical_title_and_location(self):
        other = dict(self.row, id='jobfeed-2', url=self.row['url'].replace('/123', '/124'))
        rows, _ = store_offers(self.db, [self.row, other])
        self.assertEqual(len(rows), 2)
        rows, _ = store_offers(self.db, [self.row])
        self.assertTrue(next(row for row in rows if row['id'] == 'jobfeed-2')['missing_from_feed'])

    def test_redirects_previous_ids_after_new_identity_evidence(self):
        alert = dict(self.row, id='alert-88', source='alert', url='https://example.com/apply?job=88')
        store_offers(self.db, [self.row, alert])
        bridge = dict(alert, official_id='123')
        rows, redirects = store_offers(self.db, [self.row, bridge])
        self.assertEqual(len(rows), 1)
        self.assertEqual(redirects['alert-88'], 'jobfeed-1')
        self.assertEqual(store_offers(self.db, [bridge])[0][0]['id'], 'jobfeed-1')

    def test_no_merge_across_companies(self):
        rows, _ = store_offers(self.db, [self.row, dict(self.row, company='Another Company')])
        self.assertEqual(len(rows), 2)


class TestControl(unittest.TestCase):
    def test_workbook_roundtrip_and_keeps_edits(self):
        path = ROOT / f'{uuid4().hex}.xlsx'
        self.addCleanup(path.unlink, missing_ok=True)
        config = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        create_control(path, config, {})
        original = path.read_bytes()
        create_control(path, dict(config, companies=[]), {})
        self.assertEqual(path.read_bytes(), original)
        updated, applications = apply_control(config, read_control(path))
        self.assertEqual(updated['companies'], config['companies'])
        self.assertEqual(updated['weights'], WEIGHTS)
        self.assertEqual(applications, {})

    def test_application_notes_survive_refresh_and_alias_merge(self):
        from terminal import export
        path = ROOT / f'{uuid4().hex}.xlsx'
        edited = ROOT / f'{uuid4().hex}.xlsx'
        report = ROOT / f'{uuid4().hex}.xlsx'
        for file in (path, edited, report):
            self.addCleanup(file.unlink, missing_ok=True)
        config = json.loads((ROOT / 'config.json').read_text(encoding='utf-8'))
        create_control(path, config, {})
        with ZipFile(path) as original, ZipFile(edited, 'w') as destination:
            for name in original.namelist():
                data = original.read(name)
                if name == 'xl/worksheets/sheet7.xml':
                    source_rows = (
                        '<row r="2"><c r="A2" t="inlineStr"><is><t>current</t></is></c>'
                        '<c r="C2" t="inlineStr"><is><t>First note</t></is></c></row>'
                        '<row r="3"><c r="A3" t="inlineStr"><is><t>old</t></is></c>'
                        '<c r="C3" t="inlineStr"><is><t>Second note</t></is></c></row>'
                    ).encode()
                    data = data.replace(b'</sheetData>', source_rows + b'</sheetData>')
                destination.writestr(name, data)
        before = edited.read_bytes()
        for _ in range(2):
            updated, applications = apply_control(config, read_control(edited))
            self.assertEqual(len(applications), 2)
            row = {'id': 'current', 'company': updated['companies'][0], 'title': 'Associate', 'url': 'https://example.com/job/1'}
            export([row], updated, [], report, set(), applications, {'old': 'current'}, {})
        self.assertEqual(edited.read_bytes(), before)
        with ZipFile(report) as result:
            shared = result.read('xl/sharedStrings.xml').decode()
            self.assertIn('First note\nSecond note', shared)
