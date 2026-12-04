"""Evaluate actual OCR/PDF discovery on the committed seeded campaign, without mocks."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    required = ("tesseract", "pdfinfo", "pdftoppm", "pdftotext")
    missing = [name for name in required if not shutil.which(name)]
    if missing:
        parser.error("Missing optional evaluation tools: " + ", ".join(missing))
    if args.out.exists():
        parser.error("Output file already exists")
    truth = json.loads((root / "evals/sale-change.json").read_text())
    expected = {tuple(v) for v in truth["expected"]}
    with tempfile.TemporaryDirectory(prefix="campaign-eval-") as tmp:
        folder = Path(tmp)
        campaign = folder / "campaign"
        shutil.copytree(root / "examples/sale-change", campaign)
        before = {p.relative_to(campaign).as_posix(): p.read_bytes() for p in campaign.rglob("*") if p.is_file()}
        script = root / "skills/campaign-patch/scripts/campaign_patch.py"
        result = subprocess.run([sys.executable, str(script), "audit", "--root", str(campaign), "--changes", str(root / "examples/sale-changes.json"), "--source-map", str(root / "examples/sale-source-map.json"), "--out", str(folder / "audit")], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stderr)
        report = json.loads((folder / "audit/audit.json").read_text())
        actual, uncertain = set(), []
        for asset in report["assets"]:
            for page in asset["pages"]:
                for finding in page["findings"]:
                    label = (asset["path"], page.get("page", 0), finding["rule_id"], finding["kind"])
                    if finding["uncertain"]:
                        uncertain.append(label)
                    else:
                        actual.add(label)
        after = {p.relative_to(campaign).as_posix(): p.read_bytes() for p in campaign.rglob("*") if p.is_file()}
        assert before == after, "Audit changed fixture originals"
        true_positives = sorted(expected & actual)
        false_positives = sorted(actual - expected)
        false_negatives = sorted(expected - actual)
        negative_hits = sorted(v for v in actual if v[0] in truth["negative_assets"])
        versions = {}
        for tool in required:
            version = subprocess.run([shutil.which(tool), "--version" if tool == "tesseract" else "-v"], capture_output=True, text=True)
            versions[tool] = (version.stdout + version.stderr).splitlines()[0]
        outcome = {"suite": "sale-change/1", "scope": truth["description"], "expected_labels": len(expected),
                   "python": sys.version.split()[0], "tool_versions": versions,
                   "fixture_sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(before.items())},
                   "true_positives": len(true_positives), "false_positives": false_positives, "false_negatives": false_negatives,
                   "uncertain_labels": uncertain, "negative_asset_hits": negative_hits, "originals_unchanged": True,
                   "asset_coverage": {a["path"]: a["coverage"] for a in report["assets"]},
                   "precision": len(true_positives) / len(actual) if actual else None,
                   "recall": len(true_positives) / len(expected),
                   "passed": not (false_positives or false_negatives or negative_hits or uncertain),
                   "limitations": "Seeded English fixtures only. These figures do not estimate accuracy on unseen client campaigns or certify page-wide readability."}
        args.out.write_text(json.dumps(outcome, indent=2) + "\n")
        print(json.dumps(outcome, indent=2))
        return 0 if outcome["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
