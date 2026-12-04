"""Discovery, confidence, coverage and actual OCR integration checks."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/campaign-patch/scripts"
sys.path.insert(0, str(SCRIPTS))
import campaign_patch as cp
import campaign_audit as ca


def words(text, confidence=95):
    return [{"text": token, "confidence": confidence, "box": [index * 100, 10, 90, 20]} for index, token in enumerate(text.split())]


def rules(**extra):
    return cp.load_rules({"changes": [{"id": "discount", "old": "20%", "new": "25%", **extra}]})


TSV = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


class MatchingTests(unittest.TestCase):
    def test_percent_variants_are_found_with_word_boxes(self):
        for text in ("Save 20% today", "Save 20 % today", "Save 20 percent today", "Save twenty percent today", "SAVE TWENTY PERCENT TODAY", "Save ２０％ today"):
            with self.subTest(text=text):
                found = ca.match_line(words(text), rules())
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]["kind"], "old")
                self.assertIn("box", found[0])

    def test_nearby_numbers_are_not_the_requested_offer(self):
        for text in ("120%", "1.20%", "1,20%", "20%off", "20%%", "twenty-five percent", "one hundred twenty percent", "one hundred and twenty percent", "twenty percentage points", "120 percent"):
            with self.subTest(text=text):
                self.assertEqual([f for f in ca.match_line(words(text), rules()) if f["kind"] == "old"], [])

    def test_new_form_is_not_reported_as_old(self):
        for text in ("save twenty five percent", "save twenty-five percent"):
            found = ca.match_line(words(text), rules())
            self.assertEqual(len(found), 1)
            self.assertEqual(found[0]["kind"], "new")

    def test_alias_is_discovery_only(self):
        request = rules(aliases=["opening offer"])
        self.assertEqual(ca.match_line(words("opening offer"), request)[0]["method"], "alias")
        self.assertEqual(cp.patch_content("opening offer", ".txt", request)[0], "opening offer")

    def test_ambiguous_old_alias_for_new_value_is_uncertain(self):
        found = ca.match_line(words("25%"), rules(aliases=["25%"]))
        self.assertEqual(len(found), 2)
        self.assertTrue(all(f["uncertain"] for f in found))

    def test_low_confidence_match_is_uncertain(self):
        self.assertTrue(ca.match_line(words("20%", 24), rules())[0]["uncertain"])

    def test_bad_aliases_are_rejected(self):
        for aliases in ("twenty percent", [""], ["a\nb"], [1], ["x"] * 31):
            with self.subTest(aliases=aliases), self.assertRaises(cp.PatchError):
                rules(aliases=aliases)

    def test_tsv_groups_lines_and_preserves_coordinates(self):
        data = TSV + "1\t1\t0\t0\t0\t0\t0\t0\t800\t600\t-1\t\n5\t1\t1\t1\t1\t1\t40\t50\t100\t30\t91.5\t20%\n"
        width, height, lines = ca.parse_tsv(data)
        self.assertEqual((width, height), (800, 600))
        self.assertEqual(lines[0][0]["box"], [40, 50, 100, 30])

    def test_ocr_quotes_are_literal_not_csv_record_delimiters(self):
        data = TSV + '1\t1\t0\t0\t0\t0\t0\t0\t800\t600\t-1\t\n5\t1\t1\t1\t1\t1\t40\t50\t100\t30\t91\t"20%\n5\t1\t1\t1\t1\t2\t150\t50\t50\t30\t92\ttoday\n'
        _, _, lines = ca.parse_tsv(data)
        self.assertEqual([w["text"] for w in lines[0]], ['"20%', 'today'])

    def test_invalid_tsv_never_becomes_a_clean_scan(self):
        prefix = TSV + "1\t1\t0\t0\t0\t0\t0\t0\t800\t600\t-1\t\n"
        for data in ("garbage", TSV, prefix + "5\t1\t1\t1\t1\t1\t900\t0\t100\t30\t91\t20%\n", prefix + "5\t1\t1\t1\t1\t1\t40\t0\t100\t30\tnan\t20%\n"):
            with self.subTest(data=data), self.assertRaises(cp.PatchError):
                ca.parse_tsv(data)

    def test_native_pdf_boxes_scale_and_variants_match(self):
        xml = '<doc><page width="400" height="300"><line><word xMin="10" yMin="20" xMax="60" yMax="40">twenty</word><word xMin="70" yMin="20" xMax="130" yMax="40">percent</word></line></page></doc>'
        found = ca.pdf_text_findings(xml, 800, 600, rules())
        self.assertEqual(found[0]["box"], [20, 40, 240, 40])
        self.assertEqual(found[0]["method"], "pdf-text-layer-number_words")

    def test_invalid_native_pdf_boxes_are_rejected(self):
        xml = '<doc><page width="400" height="300"><line><word xMin="nan" yMin="20" xMax="60" yMax="40">20%</word></line></page></doc>'
        with self.assertRaises(cp.PatchError):
            ca.pdf_text_findings(xml, 800, 600, rules())


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "campaign"
        self.root.mkdir()

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    def audit(self, **kwargs):
        return ca.audit(self.root.resolve(), rules(), self.base / "audit", **kwargs)

    def test_source_audit_is_read_only_and_flags_alias_variants(self):
        original = self.put("copy.txt", "Save twenty percent")
        report = self.audit()
        self.assertEqual(original.read_text(), "Save twenty percent")
        self.assertEqual(report["old_findings"], 1)
        self.assertEqual(report["assets"][0]["status"], "needs_source_edit")
        self.assertTrue((self.base / "audit/audit.html").is_file())

    def test_source_html_excludes_scripts_and_decodes_entities(self):
        p = self.put("page.html", '<script>20%</script><style>20%</style><template>20%</template><p>Save twenty&nbsp;percent</p>')
        page = ca.source_findings(p, rules())
        self.assertEqual(len(page["findings"]), 1)
        self.assertEqual(page["findings"][0]["observed"], "twenty percent")

    def test_subtitle_metadata_is_not_a_finding(self):
        p = self.put("clip.vtt", "WEBVTT\n\nNOTE 20%\n\n00:00.000 --> 00:03.000\n25%\n")
        self.assertEqual([f["kind"] for f in ca.source_findings(p, rules())["findings"]], ["new"])

    def test_missing_ocr_engine_is_not_inspected(self):
        self.put("image.png", b"image")
        with patch.object(ca.shutil, "which", return_value=None):
            report = self.audit()
        self.assertEqual(report["assets"][0]["status"], "not_inspected")
        self.assertTrue(report["needs_attention"])

    def test_ocr_timeout_is_reported_as_not_inspected(self):
        self.put("image.png", b"image")
        with patch.object(ca.shutil, "which", return_value="tesseract"), patch.object(ca.subprocess, "run", side_effect=subprocess.TimeoutExpired(["tesseract"], 60)):
            report = self.audit()
        self.assertEqual(report["assets"][0]["status"], "not_inspected")
        self.assertIn("timed out", report["assets"][0]["reason"])

    def test_unsupported_video_is_not_inspected(self):
        self.put("clip.mp4", b"video")
        report = self.audit()
        self.assertEqual(report["counts"], {"not_inspected": 1})

    def test_explicit_file_scope_does_not_read_excluded_assets(self):
        self.put("other.png", b"image")
        report = ca.audit(self.root.resolve(), rules(files=["emails/*"]), self.base / "audit")
        self.assertEqual(report["assets"][0]["status"], "out_of_scope")
        self.assertTrue(report["needs_attention"])
        self.assertEqual(report["status"], "AUDIT_NOTHING_INSPECTED")

    def test_empty_campaign_does_not_claim_a_completed_inspection(self):
        report = self.audit()
        self.assertEqual(report["status"], "AUDIT_NOTHING_INSPECTED")
        self.assertTrue(report["needs_attention"])

    def test_scan_budget_is_visible(self):
        self.put("a.txt", "25%")
        self.put("b.txt", "20%")
        report = self.audit(max_assets=1)
        self.assertEqual(report["counts"], {"new_value_seen": 1, "not_inspected": 1})

    def test_valid_source_map_is_shown_as_a_hint(self):
        self.put("a.png", b"image")
        self.put("source.svg", '<svg><text>20%</text></svg>')
        mapping = {"exports": [{"asset": "a.png", "source": "source.svg"}]}
        with patch.object(ca.shutil, "which", return_value=None):
            report = self.audit(source_map=mapping)
        self.assertEqual(report["assets"][0]["source"], "source.svg")

    def test_source_map_rejects_traversal_and_hidden_sources(self):
        self.put("a.png", b"image")
        self.put(".env", "secret")
        for source in ("../outside", ".env"):
            with self.subTest(source=source), self.assertRaises(cp.PatchError):
                self.audit(source_map={"exports": [{"asset": "a.png", "source": source}]})

    def test_empty_ocr_is_uncertain(self):
        self.put("a.png", b"image")
        empty = TSV + "1\t1\t0\t0\t0\t0\t0\t0\t800\t600\t-1\t\n"
        with patch.object(ca.shutil, "which", return_value="tesseract"), patch.object(ca, "run_tool", return_value=empty):
            report = self.audit()
        self.assertEqual(report["assets"][0]["status"], "uncertain")
        self.assertTrue(report["needs_attention"])

    def test_truncated_pdf_is_partial_not_clean(self):
        self.put("a.pdf", b"pdf")
        page = {"findings": [], "coverage": "inspected"}
        with patch.object(ca.shutil, "which", side_effect=lambda name: None if name == "pdftotext" else "tool"), patch.object(ca, "run_tool", return_value="Pages: 3\n"), patch.object(ca, "ocr_page", return_value=page):
            report = self.audit(max_pages=1)
        record = report["assets"][0]
        self.assertEqual(record["coverage"], "partial")
        self.assertEqual(record["status"], "uncertain")
        self.assertIn("Page limit", record["warnings"][0])

    def test_changed_source_during_audit_is_rejected(self):
        p = self.put("a.txt", "20%")
        real_inspect = ca.inspect_asset
        def change(*args):
            real_inspect(*args)
            p.write_text("25%")
        with patch.object(ca, "inspect_asset", side_effect=change), self.assertRaisesRegex(cp.PatchError, "changed during"):
            self.audit()
        self.assertFalse((self.base / "audit").exists())

    def test_added_asset_during_audit_is_rejected(self):
        self.put("a.txt", "20%")
        real_inspect = ca.inspect_asset
        def add_file(*args):
            real_inspect(*args)
            self.put("new.txt", "20%")
        with patch.object(ca, "inspect_asset", side_effect=add_file), self.assertRaisesRegex(cp.PatchError, "inventory changed"):
            self.audit()
        self.assertFalse((self.base / "audit").exists())

    def test_existing_output_and_invalid_budgets_rejected(self):
        (self.base / "audit").mkdir()
        with self.assertRaises(cp.PatchError):
            self.audit()
        for pages in (0, 21):
            with self.assertRaises(cp.PatchError):
                self.audit(max_pages=pages)

    def test_audit_report_escapes_untrusted_content(self):
        self.put('<script>.txt', '20% <img src=x onerror=alert(1)>')
        report = self.audit()
        rendered = ca.render_audit(report)
        self.assertNotIn('<script>', rendered)
        self.assertIn('&lt;script&gt;', rendered)

    def test_cli_fail_on_findings_exit_and_artifact(self):
        self.put("copy.txt", "20%")
        request = self.base / "changes.json"
        cp.write_json(request, {"changes": rules()})
        command = [sys.executable, str(SCRIPTS / "campaign_patch.py"), "audit", "--root", str(self.root), "--changes", str(request), "--out", str(self.base / "audit"), "--fail-on-findings"]
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("AUDIT_NEEDS_REVIEW", result.stdout)
        self.assertTrue((self.base / "audit/audit.json").is_file())

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract optional integration dependency")
    def test_real_ocr_detects_demo_discount_and_date(self):
        fixture = Path(__file__).resolve().parents[1] / "examples/summer-launch/flattened-story.png"
        original = self.root / "story.png"
        shutil.copyfile(fixture, original)
        before = original.read_bytes()
        request = cp.load_rules({"changes": [{"id": "discount", "old": "20%", "new": "25%"}, {"id": "date", "old": "June 12", "new": "June 19"}]})
        report = ca.audit(self.root.resolve(), request, self.base / "audit")
        found = {f["rule_id"] for p in report["assets"][0]["pages"] for f in p["findings"] if f["kind"] == "old"}
        self.assertEqual(found, {"discount", "date"})
        self.assertEqual(original.read_bytes(), before)
        self.assertTrue(all("box" in f for p in report["assets"][0]["pages"] for f in p["findings"]))

    @unittest.skipUnless(all(shutil.which(t) for t in ("tesseract", "pdfinfo", "pdftoppm", "pdftotext")), "Optional PDF/OCR integration dependencies")
    def test_real_pdf_detects_both_versions_on_correct_pages(self):
        fixture = Path(__file__).resolve().parents[1] / "examples/sale-change/poster.pdf"
        original = self.root / "poster.pdf"
        shutil.copyfile(fixture, original)
        before = original.read_bytes()
        report = self.audit()
        asset = report["assets"][0]
        found = {(p["page"], f["kind"]) for p in asset["pages"] for f in p["findings"]}
        self.assertEqual(found, {(1, "old"), (2, "new")})
        self.assertEqual(original.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
