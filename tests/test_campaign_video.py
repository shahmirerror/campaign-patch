"""HyperFrames source integrity, explicit sampling, and optional real CLI integration."""
import copy
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'skills/campaign-patch/scripts'))
import campaign_patch as cp
import campaign_video as cv

RULES = cp.load_rules(cp.read_json(ROOT/'examples/sale-changes.json'))
SAMPLES = cp.read_json(ROOT/'examples/video-samples.json')
CLI = os.environ.get('CAMPAIGN_HYPERFRAMES')
CHROMIUM = os.environ.get('CAMPAIGN_CHROMIUM') or shutil.which('chromium')
INTEGRATION = bool(CLI and CHROMIUM and all(shutil.which(t) for t in ('ffmpeg','ffprobe','tesseract')))


class SourceTests(unittest.TestCase):
    def test_skipped_or_incomplete_browser_checks_do_not_pass(self):
        check={'ok':True,'browserSkipped':False,**{k:{'ok':True} for k in ('lint','runtime','layout','contrast')}}
        self.assertTrue(cv.tool_check_passed(check))
        check['browserSkipped']=True
        self.assertFalse(cv.tool_check_passed(check))
        check['browserSkipped']=False
        del check['layout']
        self.assertFalse(cv.tool_check_passed(check))

    def test_scene_template_text_changes_but_code_styles_and_timing_do_not(self):
        text = '<template><style>/* 20% */</style><div data-duration="20" data-start="0"><p>Save 20%</p></div><script>const label="20%";</script></template>'
        revised, counts = cv.patch_html(text, RULES)
        self.assertEqual(revised, text.replace('<p>Save 20%</p>','<p>Save 25%</p>'))
        self.assertEqual(counts, {'discount':1})

    def test_declared_string_defaults_and_mount_values_change(self):
        text = '''<html data-composition-variables='[{"id":"offer","type":"string","default":"20%","label":"20%"},{"id":"count","type":"number","default":20}]'><div data-variable-values='{"offer":"20%","count":20}'><p data-var-text="offer">20%</p></div></html>'''
        revised, counts = cv.patch_html(text,RULES)
        self.assertEqual(counts, {'discount':3})
        parser = cp.HTMLParser(convert_charrefs=True)
        attrs = []
        parser.handle_starttag = lambda tag, values: attrs.append(dict(values))
        parser.feed(revised)
        variables = json.loads(attrs[0]['data-composition-variables'])
        self.assertEqual(variables[0]['default'],'25%')
        self.assertEqual(variables[0]['label'],'20%')
        self.assertEqual(variables[1]['default'],20)
        self.assertEqual(json.loads(attrs[1]['data-variable-values']), {'offer':'25%','count':20})

    def test_entities_and_quotes_are_escaped_in_new_text(self):
        revised, _ = cv.patch_html('<template><p>20%</p></template>',cp.load_rules({'changes':[{'id':'a','old':'20%','new':'25% <sale> & "offer"'}]}))
        self.assertIn('25% &lt;sale&gt; &amp; "offer"',revised)

    def test_script_attributes_links_and_head_are_not_text_targets(self):
        text = '<head><title>20%</title></head><div title="20%" onclick="save(20)"><a href="https://example.com/20%">20%</a></div>'
        revised, counts = cv.patch_html(text,RULES)
        self.assertEqual(revised,text.replace('>20%</a>','>25%</a>'))
        self.assertEqual(counts,{'discount':1})

    def test_unrelated_variable_attribute_is_not_patched(self):
        for text in ('''<div x-data-variable-values='{"offer":"20%"}'>text</div>''',
                     '''<div title='Example: data-variable-values="20%"'>text</div>'''):
            self.assertEqual(cv.patch_html(text,RULES),(text,{}))

    def test_aliases_are_not_automatic_edits(self):
        self.assertEqual(cv.patch_html('<p>Opening 12 June</p>',RULES),('<p>Opening 12 June</p>',{}))

    def test_malformed_variable_json_rejected(self):
        for value in ('broken', '"text"', '42'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cv.patch_html("<div data-variable-values='"+value+"'></div>",RULES)


class PlanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base/'project'
        shutil.copytree(ROOT/'examples/hyperframes-launch',self.root)

    def plan(self, rules=None, samples=None):
        return cv.build_plan(self.root,copy.deepcopy(rules or RULES),copy.deepcopy(samples or SAMPLES))

    def test_mounted_compositions_and_complete_hash_inventory(self):
        plan = self.plan()
        self.assertEqual(plan['status'],'READY_VIDEO_REVISION')
        self.assertEqual(len(plan['mounted_files']),3)
        self.assertEqual(plan['metadata'],{'width':640,'height':360,'duration':6.0,'fps':30})
        self.assertTrue(all('sha256' in r for r in plan['inventory'] if r['status']!='excluded'))
        cv.validate_plan(plan)

    def test_unused_html_is_not_revised(self):
        (self.root/'unused.html').write_text('<p>20%</p>')
        self.assertNotIn('unused.html',[e['path'] for e in self.plan()['edits']])

    def test_asset_drift_invalidates_plan(self):
        asset=self.root/'asset.txt';asset.write_text('original')
        plan=self.plan();asset.write_text('changed')
        with self.assertRaises(cp.PatchError):cv.validate_plan(plan)

    def test_modified_plan_rejected(self):
        plan=self.plan();plan['metadata']['duration']=5
        with self.assertRaises(cp.PatchError):cv.validate_plan(plan)

    def test_missing_match_and_wrong_expected_count_block(self):
        for changes in ([{'id':'missing','old':'not here','new':'elsewhere'}], [{'id':'discount','old':'20%','new':'25%','expected_matches':99}]):
            rules=cp.load_rules({'changes':changes})
            plan=self.plan(rules,{'samples':[{'at':1.5,'rules':[rules[0]['id']]}]})
            self.assertEqual(plan['status'],'BLOCKED')
            with self.assertRaises(cp.PatchError):cv.validate_plan(plan)

    def test_url_scope_rejected(self):
        rules=copy.deepcopy(RULES);rules[0]['scope']='url'
        with self.assertRaises(cp.PatchError):self.plan(rules)

    def test_mount_traversal_missing_or_external_rejected(self):
        index=self.root/'index.html';original=index.read_text()
        for ref in ('../offer.html','missing.html','https://example.com/offer.html'):
            index.write_text(original.replace('compositions/offer.html',ref))
            with self.subTest(ref=ref), self.assertRaises(cp.PatchError):self.plan()

    def test_invalid_sample_times_ids_and_coverage_rejected(self):
        for samples in ([],[{'at':6,'rules':['discount']}],[{'at':float('nan'),'rules':['discount']}],
                        [{'at':True,'rules':['discount']}],[{'at':1,'rules':['unknown']}],
                        [{'at':1,'rules':['discount']}],[{'at':1,'rules':['discount']},{'at':1,'rules':['launch-date']}],
                        [{'at':1,'rules':['discount','discount','launch-date']}]):
            with self.subTest(samples=samples),self.assertRaises(cp.PatchError):self.plan(samples={'samples':samples})

    def test_geometry_duration_and_frame_budget_rejected(self):
        index=self.root/'index.html';original=index.read_text()
        for old,new in (('data-width="640"','data-width="641"'),('data-duration="6"','data-duration="61"'),('data-fps="30"','data-fps="240"')):
            index.write_text(original.replace(old,new))
            with self.subTest(new=new),self.assertRaises(cp.PatchError):self.plan()

    def test_no_overwrite_or_nested_output(self):
        for out in (self.root/'output',self.base):
            with self.assertRaises(cp.PatchError):cv.write_plan(self.root,RULES,SAMPLES,out)

    def test_source_plan_html_escapes_diff_and_no_code_execution(self):
        index=self.root/'index.html'
        index.write_text(index.read_text().replace('</body>','<script>throw new Error("must not execute during plan")</script></body>'))
        plan=cv.write_plan(self.root,RULES,SAMPLES,self.base/'plan')
        self.assertIn('&lt;',cv.review_html(plan))
        self.assertTrue((self.base/'plan/video-plan.json').exists())

    def test_missing_renderer_tools_fail_without_delivery(self):
        plan=self.plan()
        with patch.object(cv.shutil,'which',return_value=None),self.assertRaises(cp.PatchError):
            cv.render(plan,self.base/'out','/not-installed')
        self.assertFalse((self.base/'out').exists())

    def test_full_revised_copy_preserves_unedited_assets(self):
        (self.root/'asset.bin').write_bytes(b'asset bytes')
        plan=self.plan();cv.copy_project(self.root,self.base/'revised',plan,True)
        self.assertEqual((self.base/'revised/asset.bin').read_bytes(),b'asset bytes')
        for edit in plan['edits']:
            self.assertEqual((self.base/'revised'/edit['path']).read_bytes(),edit['after_text'].encode())


@unittest.skipUnless(INTEGRATION,'Set CAMPAIGN_HYPERFRAMES and install Chromium, FFmpeg and Tesseract')
class IntegrationTests(unittest.TestCase):
    def test_real_cli_render_frames_metadata_and_integrity(self):
        with tempfile.TemporaryDirectory() as temporary:
            base=Path(temporary);root=base/'project'
            shutil.copytree(ROOT/'examples/hyperframes-launch',root)
            originals={p.relative_to(root).as_posix():cp.digest(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
            plan=cv.write_plan(root,RULES,SAMPLES,base/'plan')
            out=base/'delivery'
            receipt=cv.render(plan,out,CLI,CHROMIUM)
            self.assertTrue(receipt['passed'],json.dumps(receipt['samples'],indent=2))
            self.assertEqual(cv.verify(plan,out),'VERIFIED_VIDEO_BYTES_REVIEW_REQUIRED')
            self.assertEqual(originals,{p.relative_to(root).as_posix():cp.digest(p.read_bytes()) for p in root.rglob('*') if p.is_file()})
            self.assertEqual(receipt['output_metadata']['revised']['duration'],6.0)
            # A sample at the entrance cannot prove new text that is not yet visible.
            blank=base/'blank.png';cv.frame(out/'revised.mp4',0,blank)
            self.assertFalse(cv.sample_check(blank,{'rules':['discount']},RULES)['passed'])
            artifacts=os.environ.get('CAMPAIGN_VIDEO_ARTIFACTS')
            if artifacts:
                shutil.copytree(out,artifacts)
            extra=out/'extra.txt';extra.write_text('extra')
            with self.assertRaises(cp.PatchError):cv.verify(plan,out)
            extra.unlink()
            video=out/'revised.mp4';video.write_bytes(video.read_bytes()+b'tampered')
            with self.assertRaises(cp.PatchError):cv.verify(plan,out)


if __name__=='__main__':unittest.main()
