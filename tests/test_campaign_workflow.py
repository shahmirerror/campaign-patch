"""Workflow outputs retain uncertainty and require verified, current inputs."""
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / 'skills/campaign-patch/scripts'
sys.path.insert(0, str(SCRIPTS))
import campaign_patch as cp
import campaign_workflow as cw
import campaign_audit as ca
import campaign_bundle as cb


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / 'campaign'
        self.root.mkdir()
        (self.root / 'copy.md').write_text('Save 20%')
        (self.root / 'story.png').write_bytes(b'pixels')
        self.brief = self.base / 'brief.csv'
        self.brief.write_text('id,old,new\noffer,20%,25%\n')
        self.plan = cp.build_plan(self.root, cp.read_changes(self.brief))
        self.delivery = self.base / 'delivery'
        cp.apply_plan(self.plan, self.delivery)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / 'campaign_patch.py'), *map(str, args)], capture_output=True, text=True)

    def test_doctor_source_and_missing_image_requirements(self):
        self.assertEqual(cw.doctor('source')['status'], 'PREREQUISITES_FOUND')
        with patch.object(cw.shutil, 'which', return_value=None), patch.object(cw.subprocess, 'run') as run:
            report = cw.doctor('images')
            self.assertEqual(report['status'], 'MISSING_PREREQUISITES')
            self.assertFalse(report['checks'][-1]['found'])
            run.assert_not_called()
        self.assertEqual(self.cli('doctor', '--workflow', 'source').returncode, 0)

    def test_doctor_english_data_and_optional_pdf_text(self):
        with patch.object(cw.shutil, 'which', side_effect=lambda n: None if n == 'pdftotext' else '/bin/' + n), patch.object(cw.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'eng\nosd', '')):
            self.assertEqual(cw.doctor('pdf')['status'], 'PREREQUISITES_FOUND')
        with patch.object(cw.shutil, 'which', return_value='/bin/tesseract'), patch.object(cw.subprocess, 'run', side_effect=subprocess.TimeoutExpired('tesseract', 10)):
            self.assertEqual(cw.doctor('images')['status'], 'MISSING_PREREQUISITES')

    def test_doctor_rebuild_reports_explicit_missing_browser(self):
        with patch.object(cw.shutil, 'which', return_value='/bin/tool'), patch.object(cw.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'eng', '')):
            report = cw.doctor('rebuild', str(self.base / 'missing-chromium'))
        browser = report['checks'][-1]
        self.assertEqual(report['status'], 'MISSING_PREREQUISITES')
        self.assertFalse(browser['found'])
        self.assertEqual(browser['path'], str(self.base / 'missing-chromium'))

    def test_publish_preserves_existing_files_and_symlinks(self):
        out = self.base / 'existing'
        out.mkdir()
        (out / 'keep.txt').write_text('keep')
        for path in [out, self.base / 'link']:
            if path.name == 'link': path.symlink_to(out, target_is_directory=True)
            with self.assertRaises(cp.PatchError): cw.publish(path, {'note.txt': 'new'})
        self.assertEqual((out / 'keep.txt').read_text(), 'keep')
        self.assertFalse((out / 'note.txt').exists())

    def test_brief_normalizes_and_escapes_without_campaign(self):
        self.brief.write_text('id,old,new\n<script>,20%,<b>25%</b>\n')
        out = self.base / 'brief-review'
        cw.check_changes(self.brief, out)
        self.assertEqual(cp.read_changes(out / 'changes.json'), cp.read_changes(self.brief))
        self.assertNotIn('<script>', (out / 'review.html').read_text())
        self.assertIn('&lt;b&gt;', (out / 'review.html').read_text())
        with self.assertRaises(cp.PatchError): cw.check_changes(self.brief, out)

    def test_invalid_brief_creates_no_output(self):
        self.brief.write_text('id,old,new\nbad,20%,20%\n')
        out = self.base / 'invalid'
        result = self.cli('check-changes', '--changes', self.brief, '--out', out)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(out.exists())

    def test_inventory_exclusions_candidates_and_csv_formula_escape(self):
        (self.root / '=cmd.md').write_text('20%')
        (self.root / '.env').write_text('SECRET')
        (self.root / 'linked.md').symlink_to(self.root / 'copy.md')
        out = self.base / 'inventory'
        cw.export_inventory(self.root, out)
        report = json.loads((out / 'inventory.json').read_text())
        statuses = {r['path']: r['status'] for r in report['assets']}
        self.assertEqual(statuses['.env'], 'excluded')
        self.assertEqual(statuses['linked.md'], 'excluded')
        self.assertEqual(statuses['story.png'], 'manual')
        self.assertEqual(statuses['copy.md'], 'candidate')
        with (out / 'inventory.csv').open() as stream: rows = list(csv.DictReader(stream))
        self.assertIn("'=cmd.md", [r['path'] for r in rows])
        self.assertNotIn('SECRET', (out / 'inventory.json').read_text())
        self.assertEqual((self.root / 'copy.md').read_text(), 'Save 20%')
        with self.assertRaises(cp.PatchError): cw.export_inventory(self.root, self.root / 'nested')

    def test_findings_csv_retains_empty_and_uncertain_coverage(self):
        report = {'assets': [
            {'path': '=file.png', 'status': 'not_inspected', 'coverage': 'not_inspected', 'reason': 'Missing OCR', 'pages': []},
            {'path': 'flyer.pdf', 'status': 'uncertain', 'coverage': 'partial', 'pages': [
                {'page': 1, 'coverage': 'uncertain', 'coverage_reason': 'Low OCR confidence', 'findings': [{'rule_id': 'offer', 'kind': 'old', 'observed': '@formula', 'uncertain': True, 'confidence': 40}]},
                {'page': 2, 'coverage': 'inspected', 'findings': []}]}]}
        path = self.base / 'findings.csv'
        cw.findings_csv(report, path)
        with path.open() as stream: rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 5)
        self.assertEqual(rows[0]['asset'], "'=file.png")
        self.assertEqual(rows[0]['asset_coverage'], 'not_inspected')
        self.assertEqual(rows[3]['observed'], "'@formula")
        self.assertEqual(rows[3]['uncertain'], 'True')
        self.assertEqual(rows[4]['page'], '2')

    def test_audit_automatically_writes_coverage_csv(self):
        out = self.base / 'audit'
        with patch.object(ca.shutil, 'which', return_value=None):
            report = ca.audit(self.root, self.plan['rules'], out)
        with (out / 'findings.csv').open() as stream: rows = list(csv.DictReader(stream))
        self.assertEqual(sum(r['row_type'] == 'asset_coverage' for r in rows), len(report['assets']))
        self.assertTrue(any(r['asset'] == 'story.png' and r['asset_coverage'] == 'not_inspected' for r in rows))

    def test_summary_complete_workflow_no_root_and_manual_items(self):
        out = self.base / 'summary'
        cw.summarize(self.plan, self.delivery, out)
        report = json.loads((out / 'summary.json').read_text())
        self.assertTrue(report['review_required'])
        self.assertEqual(report['manual_assets'][0]['path'], 'story.png')
        self.assertEqual(report['changes'][0]['replacements'], 1)
        for path in out.iterdir(): self.assertNotIn(str(self.root), path.read_text())
        archive = self.base / 'handoff.zip'
        cb.bundle_patch_set(self.plan, self.delivery, archive)
        self.assertEqual(cb.verify_bundle(archive), 'VERIFIED_BUNDLE_BYTES_REVIEW_REQUIRED')
        self.assertEqual((self.root / 'copy.md').read_text(), 'Save 20%')
        with self.assertRaises(cp.PatchError): cw.summarize(self.plan, self.delivery, out)
        with self.assertRaises(cp.PatchError): cw.summarize(self.plan, self.delivery, self.delivery / 'summary')

    def test_summary_rejects_tampered_source_and_delivery(self):
        for target in [self.root / 'copy.md', self.delivery / 'patched/copy.md', self.delivery / 'review.html']:
            before = target.read_bytes()
            target.write_text('tampered')
            out = self.base / 'bad-summary'
            with self.assertRaises(cp.PatchError): cw.summarize(self.plan, self.delivery, out)
            self.assertFalse(out.exists())
            target.write_bytes(before)

    def test_summary_checks_again_before_publication(self):
        real_verify = cp.verify_plan
        calls = []
        def change_after_verifying(plan, delivery):
            result = real_verify(plan, delivery)
            if not calls:
                calls.append(True)
                (self.root / 'copy.md').write_text('changed during summary')
            return result
        with patch.object(cp, 'verify_plan', side_effect=change_after_verifying):
            with self.assertRaises(cp.PatchError): cw.summarize(self.plan, self.delivery, self.base / 'raced')
        self.assertFalse((self.base / 'raced').exists())

    def test_markdown_escapes_links_and_html(self):
        text = cw.markdown('<script>[click](https://example.com)\n# heading')
        self.assertNotIn('<script>', text)
        self.assertNotIn('[click](', text)
        self.assertNotIn('\n', text)


if __name__ == '__main__': unittest.main()
