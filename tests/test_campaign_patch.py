"""Behavior and integrity tests using real temporary campaign directories."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / "skills/campaign-patch/scripts/campaign_patch.py"
spec = importlib.util.spec_from_file_location("campaign_patch", SCRIPT)
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)


class CampaignTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "campaign"
        self.root.mkdir()

    def put(self, name, content):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content.encode() if isinstance(content, str) else content)
        return p

    def rules(self, old="20%", new="25%", **kwargs):
        return cp.load_rules({"changes": [{"id": "offer", "old": old, "new": new, **kwargs}]})

    def plan(self, rules=None):
        return cp.build_plan(self.root.resolve(), rules or self.rules())

    def test_end_to_end_cli_preserves_originals_and_verifies(self):
        self.put("email.txt", "Save 20% on June 12\r\n")
        self.put("nested/card.svg", '<svg xmlns="http://www.w3.org/2000/svg"><text>20%</text></svg>')
        self.put("final.png", b"\x89PNG\r\n\x1a\n")
        self.put(".env", "PRIVATE=20%")
        before = {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        request = self.base / "changes.json"
        cp.write_json(request, {"changes": self.rules()})
        review, delivery = self.base / "review", self.base / "delivery"
        for args in (["plan", "--root", str(self.root), "--changes", str(request), "--out", str(review)],
                     ["apply", "--plan", str(review / "plan.json"), "--out", str(delivery)],
                     ["verify", "--plan", str(review / "plan.json"), "--out", str(delivery)]):
            result = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW", result.stdout)
        self.assertEqual((delivery / "patched/email.txt").read_bytes(), b"Save 25% on June 12\r\n")
        self.assertEqual(before, {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertFalse((delivery / "patched/.env").exists())
        self.assertFalse((delivery / "patched/final.png").exists())

    def test_token_boundaries_and_case(self):
        self.put("copy.txt", "20% 120% 20%off (20%). 20percent")
        plan = self.plan()
        self.assertEqual(plan["counts"], {"offer": 2})
        self.assertEqual(plan["edits"][0]["after_text"], "25% 120% 20%off (25%). 20percent")

    def test_simultaneous_changes_never_cascade(self):
        self.put("copy.txt", "June July")
        rules = cp.load_rules({"changes": [{"id": "a", "old": "June", "new": "July"}, {"id": "b", "old": "July", "new": "August"}]})
        self.assertEqual(self.plan(rules)["edits"][0]["after_text"], "July August")

    def test_html_scripts_comments_styles_and_attributes_not_text(self):
        source = '<!-- 20% --><style>.a{width:20%}</style><script>let a="20%";</script><template>20%</template><p title="20%">Save 20%</p>'
        self.put("page.html", source)
        plan = self.plan()
        self.assertEqual(plan["counts"]["offer"], 1)
        self.assertEqual(plan["edits"][0]["after_text"], source.replace("Save 20%", "Save 25%"))

    def test_html_insertion_escapes_markup(self):
        self.put("page.html", "<p>Old</p>")
        plan = self.plan(self.rules("Old", '<script>alert("x")</script>'))
        self.assertEqual(plan["edits"][0]["after_text"], '<p>&lt;script&gt;alert("x")&lt;/script&gt;</p>')

    def test_url_scope_decodes_entities_and_ignores_fake_attribute(self):
        source = '''<a title="href='https://old.test/?a=1&amp;b=2'" href="https://old.test/?a=1&amp;b=2">https://old.test/?a=1&amp;b=2</a><script src="https://old.test/?a=1&amp;b=2"></script>'''
        self.put("page.html", source)
        plan = self.plan(self.rules("https://old.test/?a=1&b=2", "https://new.test/?c=3&d=4", scope="url"))
        self.assertEqual(plan["counts"]["offer"], 1)
        self.assertIn('title="href=\'https://old.test/?a=1&amp;b=2\'"', plan["edits"][0]["after_text"])
        self.assertIn('href="https://new.test/?c=3&amp;d=4"', plan["edits"][0]["after_text"])

    def test_svg_geometry_preserved_and_output_valid(self):
        self.put("card.svg", '<svg xmlns="http://www.w3.org/2000/svg"><style>.a{width:20%}</style><rect width="20%"/><text>20% <tspan>20%</tspan></text></svg>')
        plan = self.plan()
        self.assertEqual(plan["counts"]["offer"], 2)
        result = plan["edits"][0]["after_text"]
        self.assertIn('width="20%"', result)
        self.assertIn("width:20%", result)
        cp.ET.fromstring(result)

    def test_srt_and_vtt_preserve_metadata_timing_and_tags(self):
        srt = '\ufeff1\r\n00:00:01,000 --> 00:00:02,000\r\n<c.red>red</c>\r\n\r\n'
        vtt = 'WEBVTT\n\nNOTE red\nred\n\nSTYLE\n::cue { color: red; }\n\nid-red\n00:01.000 --> 00:02.000 align:start\n<c.red>red</c>\n\n'
        self.put("a.srt", srt)
        self.put("b.vtt", vtt)
        plan = self.plan(self.rules("red", "blue"))
        self.assertEqual(plan["counts"]["offer"], 2)
        for edit in plan["edits"]:
            original = srt if edit["path"] == "a.srt" else vtt
            self.assertEqual(edit["after_text"], original.replace(">red<", ">blue<"))

    def test_rule_file_scope(self):
        self.put("email/a.txt", "20%")
        self.put("archive/a.txt", "20%")
        plan = self.plan(self.rules(files=["email/*"]))
        self.assertEqual([e["path"] for e in plan["edits"]], ["email/a.txt"])

    def test_missing_or_wrong_count_blocks_apply(self):
        self.put("a.txt", "20%")
        for rules in (self.rules("missing", "new"), self.rules(expected_matches=2)):
            plan = self.plan(rules)
            self.assertEqual(plan["status"], "BLOCKED")
            with self.assertRaises(cp.PatchError):
                cp.apply_plan(plan, self.base / "delivery")
            self.assertFalse((self.base / "delivery").exists())

    def test_stale_source_refused_before_writing(self):
        p = self.put("a.txt", "20%")
        plan = self.plan()
        p.write_text("changed since review 20%")
        with self.assertRaisesRegex(cp.PatchError, "stale"):
            cp.apply_plan(plan, self.base / "delivery")
        self.assertFalse((self.base / "delivery").exists())

    def test_new_source_file_invalidates_plan(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        self.put("forgotten.txt", "20%")
        with self.assertRaisesRegex(cp.PatchError, "stale"):
            cp.apply_plan(plan, self.base / "delivery")

    def test_modified_payload_refused_even_with_recomputed_hash(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        plan["edits"][0]["after_text"] = "arbitrary content"
        plan["edits"][0]["after_sha256"] = cp.digest(b"arbitrary content")
        with self.assertRaisesRegex(cp.PatchError, "modified"):
            cp.apply_plan(plan, self.base / "delivery")

    def test_traversal_in_modified_plan_refused(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        plan["edits"][0]["path"] = "../../outside.txt"
        with self.assertRaises(cp.PatchError):
            cp.apply_plan(plan, self.base / "delivery")
        self.assertFalse((self.base.parent / "outside.txt").exists())

    def test_existing_and_inside_source_output_refused(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        for target in (self.root / "output", self.root):
            with self.assertRaises(cp.PatchError):
                cp.apply_plan(plan, target)

    def test_symlinks_never_read_or_written(self):
        self.put("a.txt", "20%")
        outside = self.base / "outside.txt"
        outside.write_text("20% secret")
        (self.root / "linked.txt").symlink_to(outside)
        plan = self.plan()
        self.assertEqual(plan["counts"]["offer"], 1)
        self.assertEqual(next(r for r in plan["inventory"] if r["path"] == "linked.txt")["status"], "excluded")
        cp.apply_plan(plan, self.base / "delivery")
        p = self.base / "delivery/patched/a.txt"
        p.unlink()
        p.symlink_to(outside)
        with self.assertRaisesRegex(cp.PatchError, "symlink"):
            cp.verify_plan(plan, self.base / "delivery")

    def test_verify_rejects_missing_extra_and_modified_files(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        out = self.base / "delivery"
        cp.apply_plan(plan, out)
        p = out / "patched/a.txt"
        p.write_text("wrong")
        with self.assertRaises(cp.PatchError):
            cp.verify_plan(plan, out)
        p.write_text("25%")
        extra = out / "patched/extra.txt"
        extra.write_text("extra")
        with self.assertRaises(cp.PatchError):
            cp.verify_plan(plan, out)
        extra.unlink()
        p.unlink()
        with self.assertRaises(cp.PatchError):
            cp.verify_plan(plan, out)

    def test_verify_rejects_wrong_receipt(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        out = self.base / "delivery"
        cp.apply_plan(plan, out)
        cp.write_json(out / "receipt.json", {"plan_sha256": "wrong"})
        with self.assertRaises(cp.PatchError):
            cp.verify_plan(plan, out)

    def test_verify_rejects_modified_review(self):
        self.put("a.txt", "20%")
        plan = self.plan()
        out = self.base / "delivery"
        cp.apply_plan(plan, out)
        (out / "review.html").write_text("Everything approved!")
        with self.assertRaisesRegex(cp.PatchError, "Review"):
            cp.verify_plan(plan, out)

    def test_failed_write_does_not_publish_partial_output(self):
        original = self.put("a.txt", "20%")
        plan = self.plan()
        out = self.base / "delivery"
        with patch.object(Path, "write_bytes", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                cp.apply_plan(plan, out)
        self.assertFalse(out.exists())
        self.assertFalse(list(self.base.glob(".campaign-patch-*")))
        self.assertEqual(original.read_text(), "20%")

    def test_total_source_limit_blocks_before_output(self):
        self.put("a.txt", "20% " * 10)
        with patch.object(cp, "MAX_TOTAL_BYTES", 10), self.assertRaisesRegex(cp.PatchError, "50 MiB"):
            self.plan()

    def test_timing_line_is_not_editable_text(self):
        self.put("a.srt", "1\n00:00:00,000 --> 00:00:03,000\n00 balloons\n")
        plan = self.plan(self.rules("00", "99"))
        self.assertEqual(plan["counts"]["offer"], 1)
        self.assertEqual(plan["edits"][0]["after_text"], "1\n00:00:00,000 --> 00:00:03,000\n99 balloons\n")

    def test_report_escapes_campaign_content(self):
        self.put("<script>.txt", "20% <img src=x onerror=alert(1)>")
        report = cp.render_review(self.plan())
        self.assertNotIn("<img src=x", report)
        self.assertNotIn("<script>", report)
        self.assertIn("&lt;img", report)

    def test_non_utf8_malformed_svg_and_binary_are_manual(self):
        self.put("a.txt", "20%")
        self.put("bad.svg", "<svg><text>20%</svg>")
        self.put("latin.txt", b"\xff20%")
        self.put("binary.txt", b"20%\x00secret")
        plan = self.plan()
        self.assertEqual(sum(r["status"] == "manual" for r in plan["inventory"]), 3)

    def test_entity_split_is_not_falsely_claimed_as_matched(self):
        self.put("a.html", "<p>June&nbsp;12</p>")
        plan = self.plan(self.rules("June 12", "June 19"))
        self.assertEqual(plan["status"], "BLOCKED")

    def test_invalid_rules_rejected(self):
        bad = [[], [{"id": "x", "old": "x", "new": "x"}],
               [{"id": "x", "old": "x", "new": "y", "files": ["../*"]}],
               [{"id": "x", "old": "x", "new": "y", "expected_matches": True}],
               [{"id": "x", "old": "x", "new": "y", "unknown": 1}],
               [{"id": "x", "old": "20", "new": "25"}, {"id": "y", "old": "20%", "new": "25%"}]]
        for rules in bad:
            with self.subTest(rules=rules), self.assertRaises(cp.PatchError):
                cp.load_rules({"changes": rules})

    def test_blocked_cli_exit_is_nonzero_and_review_exists(self):
        self.put("a.txt", "nothing here")
        request = self.base / "changes.json"
        cp.write_json(request, {"changes": self.rules()})
        out = self.base / "review"
        result = subprocess.run([sys.executable, str(SCRIPT), "plan", "--root", str(self.root), "--changes", str(request), "--out", str(out)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("BLOCKED", result.stdout)
        self.assertTrue((out / "review.html").is_file())


if __name__ == "__main__":
    unittest.main()
