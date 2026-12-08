"""Spreadsheet briefs must retain literal text and the existing integrity contract."""
import csv
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'skills/campaign-patch/scripts/campaign_patch.py'
spec = importlib.util.spec_from_file_location('csv_campaign_patch', SCRIPT)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


class SpreadsheetBriefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.brief = self.base / 'changes.csv'
        self.campaign = self.base / 'campaign'
        self.campaign.mkdir()

    def write_csv(self, rows, header=('id', 'old', 'new'), bom=False):
        text = io.StringIO(newline='')
        writer = csv.writer(text)
        writer.writerow(header)
        writer.writerows(rows)
        self.brief.write_bytes((b'\xef\xbb\xbf' if bom else b'') + text.getvalue().encode())

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True)

    def test_spreadsheet_bom_crlf_quotes_unicode_and_literal_spaces(self):
        self.write_csv([['label', ' Save, "été" ', ' Enjoy, "été" ']], bom=True)
        rules = cp.read_changes(self.brief)
        self.assertEqual(rules[0]['old'], ' Save, "été" ')
        self.assertEqual(rules[0]['new'], ' Enjoy, "été" ')
        self.assertEqual(rules[0]['scope'], 'text')
        self.assertEqual(rules[0]['files'], ['*'])

    def test_optional_columns_reordered_and_empty_defaults(self):
        self.write_csv([['20%', 'sale', '25%', ' text ', 'copy.txt | nested/*.md', ' 2 ', '20 percent | twenty percent']],
                       ('old', 'id', 'new', 'scope', 'files', 'expected_matches', 'aliases'))
        r = cp.read_changes(self.brief)[0]
        self.assertEqual(r['files'], ['copy.txt', 'nested/*.md'])
        self.assertEqual(r['aliases'], ['20 percent', 'twenty percent'])
        self.assertEqual(r['expected_matches'], 2)
        self.write_csv([['offer', '20%', '25%', '', '', '', '']],
                       ('id', 'old', 'new', 'scope', 'files', 'expected_matches', 'aliases'))
        self.assertNotIn('aliases', cp.read_changes(self.brief)[0])

    def test_bad_headers_ragged_records_and_malformed_quotes(self):
        for raw in ['id,old\nx,20%\n', 'id,old,new,id\nx,a,b,x\n',
                    'id,old,new,typo\nx,a,b,z\n', 'id;old;new\nx;a;b\n',
                    'id,old,new\nx,20%,25%,extra\n', 'id,old,new\nx,20%\n',
                    'id,old,new\nx,"unclosed,25%\n']:
            with self.subTest(raw=raw):
                self.brief.write_text(raw)
                with self.assertRaises(cp.PatchError): cp.read_changes(self.brief)

    def test_invalid_semantics_and_list_entries_rejected(self):
        header = ('id', 'old', 'new', 'scope', 'files', 'expected_matches', 'aliases')
        for row in [
            ['x', '20%', '20%', '', '', '', ''],
            ['x', '20%\n', '25%', '', '', '', ''],
            [' ', '20%', '25%', '', '', '', ''],
            ['x', '20%', '25%', 'regex', '', '', ''],
            ['x', '20%', '25%', '', '../private.txt', '', ''],
            ['x', '20%', '25%', '', '*.md|', '', ''],
            ['x', '20%', '25%', '', '', '1.5', ''],
            ['x', '20%', '25%', '', '', '0', ''],
            ['x', '20%', '25%', '', '', '-1', ''],
            ['x', '20%', '25%', '', '', '1e3', ''],
            ['x', '20%', '25%', '', '', '', 'a||b'],
        ]:
            with self.subTest(row=row):
                self.write_csv([row], header)
                with self.assertRaises(cp.PatchError): cp.read_changes(self.brief)

    def test_empty_duplicate_overlapping_and_oversized_briefs(self):
        for rows in [[], [['x', '20%', '25%']] * 2,
                     [['x', '20%', '25%'], ['y', '120%', '130%']],
                     [[str(i), f'old-{i}', f'new-{i}'] for i in range(101)]]:
            self.write_csv(rows)
            with self.assertRaises(cp.PatchError): cp.read_changes(self.brief)
        self.brief.write_bytes(b'x' * (cp.MAX_BYTES + 1))
        with self.assertRaisesRegex(cp.PatchError, '5 MiB'): cp.read_changes(self.brief)
        self.brief.write_bytes(b'id,old,new\nx,\xff,new\n')
        with self.assertRaises(cp.PatchError): cp.read_changes(self.brief)

    def test_invalid_csv_creates_no_plan_and_does_not_edit_input(self):
        self.brief.write_text('id,old,new\nx,20%,25%,oops\n')
        source = self.campaign / 'copy.txt'
        source.write_text('20%')
        out = self.base / 'review'
        result = self.cli('plan', '--root', self.campaign, '--changes', self.brief, '--out', out)
        self.assertEqual(result.returncode, 2)
        self.assertIn('CSV line 2', result.stderr)
        self.assertFalse(out.exists())
        self.assertEqual(source.read_text(), '20%')

    def test_csv_json_equivalence_and_complete_patch_verification(self):
        shutil.copytree(ROOT / 'examples/summer-launch', self.campaign, dirs_exist_ok=True)
        originals = {p.relative_to(self.campaign): p.read_bytes() for p in self.campaign.rglob('*') if p.is_file()}
        csv_rules = cp.read_changes(ROOT / 'examples/changes.csv')
        self.assertEqual(csv_rules, cp.read_changes(ROOT / 'examples/changes.json'))
        review, delivery = self.base / 'review', self.base / 'delivery'
        r = self.cli('plan', '--root', self.campaign, '--changes', ROOT / 'examples/changes.csv', '--out', review)
        self.assertEqual(r.returncode, 0, r.stderr)
        plan = json.loads((review / 'plan.json').read_text())
        self.assertEqual(sum(plan['counts'].values()), 14)
        self.assertEqual(len(plan['edits']), 6)
        for command in ('apply', 'verify'):
            r = self.cli(command, '--plan', review / 'plan.json', '--out', delivery)
            self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW', r.stdout)
        self.assertEqual(originals, {p.relative_to(self.campaign): p.read_bytes() for p in self.campaign.rglob('*') if p.is_file()})
        next((delivery / 'patched').rglob('*.md')).write_text('tampered')
        self.assertEqual(self.cli('verify', '--plan', review / 'plan.json', '--out', delivery).returncode, 2)

    def test_aliases_are_discovery_only_and_count_mismatch_still_blocks(self):
        source = self.campaign / 'copy.txt'
        source.write_text('Save twenty percent')
        self.write_csv([['offer', '20%', '25%', 'twenty percent']], ('id', 'old', 'new', 'aliases'))
        r = self.cli('audit', '--root', self.campaign, '--changes', self.brief, '--out', self.base / 'audit')
        self.assertEqual(r.returncode, 0, r.stderr)
        report = json.loads((self.base / 'audit/audit.json').read_text())
        self.assertGreater(report['old_findings'], 0)
        r = self.cli('plan', '--root', self.campaign, '--changes', self.brief, '--out', self.base / 'review')
        self.assertEqual(r.returncode, 2)
        self.assertEqual(source.read_text(), 'Save twenty percent')
        source.write_text('Save 20%')
        self.write_csv([['offer', '20%', '25%', '2']], ('id', 'old', 'new', 'expected_matches'))
        r = self.cli('plan', '--root', self.campaign, '--changes', self.brief, '--out', self.base / 'blocked')
        self.assertEqual(r.returncode, 2)
        self.assertIn('BLOCKED', r.stdout)

    def test_rebuild_planning_accepts_csv_with_same_rules(self):
        shutil.copytree(ROOT / 'examples/rebuild', self.campaign, dirs_exist_ok=True)
        self.write_csv([['offer', '20%', '25%'], ['date', 'June 12', 'June 19']])
        r = self.cli('rebuild-plan', '--root', self.campaign, '--changes', self.brief,
                     '--source-map', ROOT / 'examples/rebuild-source-map.json', '--out', self.base / 'rebuild')
        self.assertEqual(r.returncode, 0, r.stderr)
        plan = json.loads((self.base / 'rebuild/rebuild-plan.json').read_text())
        self.assertEqual(plan['status'], 'READY_TO_REBUILD')
        self.assertEqual(len(plan['exports']), 3)


if __name__ == '__main__':
    unittest.main()
