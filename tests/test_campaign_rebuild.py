"""Mapped regeneration preflight, real renderer failures, and output integrity."""
import copy
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'skills/campaign-patch/scripts'))
import campaign_patch as cp
import campaign_rebuild as cr

RULES = cp.load_rules(cp.read_json(ROOT / 'examples/sale-changes.json'))
MAPPING = cp.read_json(ROOT / 'examples/rebuild-source-map.json')
CHROMIUM = os.environ.get('CAMPAIGN_CHROMIUM') or shutil.which('chromium') or shutil.which('chromium-browser')
RENDER = bool(importlib.util.find_spec('playwright') and CHROMIUM and all(shutil.which(t) for t in ('tesseract','pdfinfo','pdftoppm')))


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'campaign'
        shutil.copytree(ROOT / 'examples/rebuild', self.root)

    def plan(self, mapping=None):
        return cr.build_plan(self.root, copy.deepcopy(RULES), mapping or {'exports':[{'asset':'story.png','source':'story.svg'}]})

    def test_ready_plan_preserves_original_dimensions(self):
        plan = self.plan()
        self.assertEqual(plan['status'], 'READY_TO_REBUILD')
        self.assertEqual(plan['exports'][0]['target'], {'width':540,'height':960,'pages':1})
        cr.validate_plan(plan)

    def test_stale_source_blocks(self):
        p = self.root / 'story.svg'
        p.write_text(p.read_text().replace('25%', '20%'))
        self.assertEqual(self.plan()['status'], 'BLOCKED')

    def test_missing_new_value_blocks(self):
        p = self.root / 'story.svg'
        p.write_text(p.read_text().replace('June 19', 'Coming soon'))
        self.assertEqual(self.plan()['status'], 'BLOCKED')

    def test_plan_drift_and_tamper_rejected(self):
        plan = self.plan()
        altered = copy.deepcopy(plan)
        altered['exports'][0]['target']['width'] = 1
        with self.assertRaises(cp.PatchError): cr.validate_plan(altered)
        (self.root / 'new.txt').write_text('new inventory')
        with self.assertRaises(cp.PatchError): cr.validate_plan(plan)

    def test_aspect_ratio_blocks(self):
        p = self.root / 'story.svg'
        p.write_text(p.read_text().replace('0 0 540 960', '0 0 960 540'))
        self.assertEqual(self.plan()['status'], 'BLOCKED')

    def test_bad_png_blocks(self):
        (self.root / 'story.png').write_bytes(b'not a png')
        self.assertEqual(self.plan()['status'], 'BLOCKED')

    def test_unsupported_pair_blocks(self):
        (self.root / 'project.psd').write_text('native project')
        self.assertEqual(self.plan({'exports':[{'asset':'story.png','source':'project.psd'}]})['status'], 'BLOCKED')

    def test_empty_duplicate_and_traversal_map_rejected(self):
        for mapping in ({'exports':[]}, {'exports':[{'asset':'../story.png','source':'story.svg'}]},
                        {'exports':[{'asset':'story.png','source':'story.svg'}]*2}):
            with self.subTest(mapping=mapping), self.assertRaises(cp.PatchError): self.plan(mapping)

    def test_existing_or_nested_destination_rejected(self):
        for out in (self.root / 'delivery', self.root):
            with self.assertRaises(cp.PatchError): cr.write_plan(self.root, RULES, MAPPING, out)

    def test_no_rules_for_export_blocks(self):
        rules = copy.deepcopy(RULES)
        for r in rules: r['files'] = ['unrelated.*']
        self.assertEqual(cr.build_plan(self.root,rules,{'exports':[{'asset':'story.png','source':'story.svg'}]})['status'], 'BLOCKED')

    @unittest.skipUnless(shutil.which('pdfinfo'), 'Poppler unavailable')
    def test_multpage_pdf_blocks(self):
        shutil.copyfile(ROOT / 'examples/sale-change/poster.pdf', self.root / 'flyer.pdf')
        plan = self.plan({'exports':[{'asset':'flyer.pdf','source':'flyer.html'}]})
        self.assertIn('single-page',plan['errors'][0])

    def test_active_and_external_templates_rejected(self):
        cases = ['<script>alert(1)</script>', '<div onclick="x()">25%</div>', '<img src="https://example.com/a.png">',
                 '<style>@import "https://example.com/a.css";</style>', '<style>body{background:url(file:///tmp/a)}</style>',
                 '<style>@font-face{font-family:x}</style>', '<style>@page{size:A4}</style>',
                 '<iframe srcdoc="text"></iframe>', '<link rel="stylesheet" href="x.css">',
                 '<a href="javascript:alert(1)">text</a>',
                 '<svg><rect fill="url(https://example.com/a.svg)"/></svg>']
        for text in cases:
            with self.subTest(text=text), self.assertRaises(cp.PatchError):
                parser = cr.StaticTemplate(); parser.feed(text); parser.close()

    def test_bad_inline_image_rejected(self):
        for value in ('data:image/svg+xml;base64,PHN2Zz4=', 'data:image/png;base64,a', 'data:image/png;base64,'):
            with self.subTest(value=value), self.assertRaises(cp.PatchError): cr.raster_data(value)

    def test_missing_inspector_fails_without_creating_delivery(self):
        plan = self.plan()
        with patch.object(cr.shutil,'which',return_value=None), self.assertRaises(cp.PatchError):
            cr.rebuild(plan,self.base/'missing-tool')
        self.assertFalse((self.base/'missing-tool').exists())


@unittest.skipUnless(RENDER, 'Requires Playwright, Chromium, Tesseract and Poppler (CAMPAIGN_CHROMIUM optional)')
class RenderTests(unittest.TestCase):
    setUp = PreflightTests.setUp
    plan = PreflightTests.plan
    def test_real_three_format_workflow_and_integrity(self):
        before = {p.name:cp.digest(p.read_bytes()) for p in self.root.iterdir()}
        plan = cr.write_plan(self.root,RULES,MAPPING,self.base/'plan')
        out = self.base/'delivery'
        receipt = cr.rebuild(plan,out,CHROMIUM)
        self.assertTrue(receipt['passed'], json.dumps(receipt['exports'],indent=2))
        self.assertEqual(len(receipt['exports']),3)
        self.assertEqual(cr.verify_rebuild(plan,out),'VERIFIED_REBUILD_BYTES_REVIEW_REQUIRED')
        self.assertEqual(before,{p.name:cp.digest(p.read_bytes()) for p in self.root.iterdir()})
        with self.assertRaises(cp.PatchError): cr.rebuild(plan,out,CHROMIUM)
        extra = out/'extra.txt'; extra.write_text('extra')
        with self.assertRaises(cp.PatchError): cr.verify_rebuild(plan,out)
        extra.unlink()
        f = out/'rebuilt/story.png'; f.write_bytes(f.read_bytes()+b'modified')
        with self.assertRaises(cp.PatchError): cr.verify_rebuild(plan,out)

    def test_clipped_text_requires_attention(self):
        (self.root/'landing.html').write_text('<html><style>body{margin:0;font:48px Arial}.box{height:15px;overflow:hidden}</style><p>25%</p><div class="box">June 19</div></html>')
        plan = self.plan({'exports':[{'asset':'landing.png','source':'landing.html'}]})
        receipt = cr.rebuild(plan,self.base/'clipped',CHROMIUM)
        self.assertFalse(receipt['passed'])
        self.assertGreater(receipt['exports'][0]['checks']['layout']['issue_count'],0)

    def test_unrendered_source_value_requires_attention(self):
        (self.root/'landing.html').write_text('<html><style>body{font:48px Arial}.hide{display:none}</style><p>25%</p><p class="hide">June 19</p></html>')
        receipt = cr.rebuild(self.plan({'exports':[{'asset':'landing.png','source':'landing.html'}]}),self.base/'hidden',CHROMIUM)
        self.assertFalse(receipt['passed'])
        self.assertIn('launch-date',receipt['exports'][0]['checks']['missing_new_values'])

    def test_extra_pdf_pages_require_attention(self):
        (self.root/'flyer.html').write_text('<html><style>body{font:48px Arial}.extra{break-before:page}</style><p>25% June 19</p><p class="extra">Extra page</p></html>')
        receipt = cr.rebuild(self.plan({'exports':[{'asset':'flyer.pdf','source':'flyer.html'}]}),self.base/'pages',CHROMIUM)
        self.assertFalse(receipt['passed'])
        self.assertFalse(receipt['exports'][0]['checks']['dimensions_match'])
        self.assertEqual(receipt['exports'][0]['checks']['dimensions']['pages'],2)

    def test_broken_inline_image_requires_attention(self):
        (self.root/'landing.html').write_text('<html><p style="font:48px Arial">25% June 19</p><img src="data:image/png;base64,YWJj"></html>')
        receipt = cr.rebuild(self.plan({'exports':[{'asset':'landing.png','source':'landing.html'}]}),self.base/'image',CHROMIUM)
        self.assertFalse(receipt['passed'])
        self.assertIn('Inline image failed to decode', receipt['exports'][0]['checks']['layout']['resource_errors'])


if __name__ == '__main__': unittest.main()
