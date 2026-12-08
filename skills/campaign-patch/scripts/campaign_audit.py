"""Read-only, local OCR discovery. External tools are optional; no network calls."""
from __future__ import annotations

import csv
from html.parser import HTMLParser
import html
import io
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unicodedata
import xml.etree.ElementTree as ET

from campaign_patch import (VERSION, MAX_BYTES, SUPPORTED, PatchError, active_rules,
                            digest, external_destination, inventory, source_path, write_json)

AUDIT_SCHEMA = "campaign-patch-audit/1"
MEDIA_BYTES = 25 * 1024 * 1024
CONFIDENCE_THRESHOLD = 75.0
IMAGES = {".png", ".jpg", ".jpeg"}
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "zero ten twenty thirty forty fifty sixty seventy eighty ninety".split()
NUMBER_WORDS = set(ONES + TENS + ["hundred", "and"])


def normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def english_number(number):
    if number < 20:
        return ONES[number]
    if number == 100:
        return "one hundred"
    return TENS[number // 10] + (" " + ONES[number % 10] if number % 10 else "")


def variants(value, aliases=()):
    values = [(value, "literal")]+[(a, "alias") for a in aliases]
    match = re.fullmatch(r"(\d{1,3}(?:\.\d+)?)\s*%", value)
    if match:
        number = match[1]
        values += [(number + " percent", "percent_variant"), (number + " per cent", "percent_variant")]
        if number.isdigit() and int(number) <= 100:
            values.append((english_number(int(number)) + " percent", "number_words"))
            if 20 < int(number) < 100 and int(number) % 10:
                values.append((english_number(int(number)).replace(" ", "-") + " percent", "number_words"))
    seen = set()
    result = []
    for text, method in values:
        text = normalize(text)
        if text not in seen:
            seen.add(text)
            result.append((text, method))
    return result


def match_line(words, rules):
    """Match normalized words while keeping original OCR boxes and raw excerpts."""
    line, positions = "", []
    for word in words:
        start = len(line)
        line += normalize(word["text"])
        positions.append((start, len(line), word))
        line += " "
    findings, seen = [], set()
    for rule in rules:
        for kind, value, aliases in (("old", rule["old"], rule.get("aliases", [])), ("new", rule["new"], [])):
            for variant, method in variants(value, aliases):
                escaped = re.escape(variant).replace(r"\ ", r"\s+").replace("%", r"\s*%")
                left = r"(?<![\w.,])" if variant[0].isdigit() else r"(?<!\w)"
                for match in re.finditer(left + escaped + r"(?![\w%])", line):
                    if method == "number_words":
                        preceding = re.search(r"([\w-]+)\s*$", line[:match.start()])
                        if preceding and (preceding[1] in NUMBER_WORDS or preceding[1].endswith("-")):
                            continue
                    selected = [w for start, end, w in positions if start < match.end() and end > match.start()]
                    if not selected:
                        continue
                    key = (rule["id"], kind, match.start(), match.end())
                    if key in seen:
                        continue
                    seen.add(key)
                    confidence = min(w["confidence"] for w in selected)
                    finding = {"rule_id": rule["id"], "kind": kind, "expected_old": rule["old"], "requested_new": rule["new"],
                               "observed": " ".join(w["text"] for w in selected), "method": method,
                               "confidence": round(confidence, 2), "uncertain": confidence < CONFIDENCE_THRESHOLD}
                    if all("box" in w for w in selected):
                        left_x = min(w["box"][0] for w in selected)
                        top = min(w["box"][1] for w in selected)
                        right = max(w["box"][0] + w["box"][2] for w in selected)
                        bottom = max(w["box"][1] + w["box"][3] for w in selected)
                        finding["box"] = [left_x, top, right - left_x, bottom - top]
                    findings.append(finding)
    # A phrase can itself be an alias for the other state. Never silently resolve that ambiguity.
    for finding in findings:
        if any(other is not finding and other["rule_id"] == finding["rule_id"] and other["kind"] != finding["kind"]
               and other["observed"] == finding["observed"] for other in findings):
            finding["uncertain"] = True
            finding["reason"] = "Observed phrase matches both old and new forms"
    return findings


def run_tool(argv, timeout=60):
    try:
        result = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout,
                                env={**os.environ, "LC_ALL": "C", "OMP_THREAD_LIMIT": "1"})
    except subprocess.TimeoutExpired as exc:
        raise PatchError(f"{Path(argv[0]).name} timed out after {timeout}s") from exc
    if result.returncode:
        raise PatchError(f"{Path(argv[0]).name} failed: {result.stderr.decode('utf-8', 'replace')[:500].strip()}")
    if len(result.stdout) > 10 * 1024 * 1024:
        raise PatchError("OCR output exceeds the 10 MiB result limit")
    return result.stdout.decode("utf-8", "replace")


def parse_tsv(value):
    reader = csv.DictReader(io.StringIO(value), delimiter="\t", quoting=csv.QUOTE_NONE)
    required = {"level", "width", "height", "left", "top", "conf", "text", "block_num", "par_num", "line_num"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        raise PatchError("Malformed OCR TSV: required columns missing")
    width = height = None
    groups = {}
    try:
        for row in reader:
            if row["level"] == "1":
                width, height = int(row["width"]), int(row["height"])
            if row["level"] != "5" or not row["text"].strip():
                continue
            confidence = float(row["conf"])
            box = [int(row[k]) for k in ("left", "top", "width", "height")]
            if not math.isfinite(confidence) or not 0 <= confidence <= 100 or any(n < 0 for n in box) or not box[2] or not box[3]:
                raise ValueError("invalid confidence or box")
            groups.setdefault((row["block_num"], row["par_num"], row["line_num"]), []).append({"text": row["text"], "confidence": confidence, "box": box})
        if not width or not height or width > 30000 or height > 30000:
            raise ValueError("invalid page dimensions")
        if any(w["box"][0] + w["box"][2] > width or w["box"][1] + w["box"][3] > height for group in groups.values() for w in group):
            raise ValueError("word box outside page")
    except (ValueError, TypeError, KeyError, AttributeError, csv.Error) as exc:
        raise PatchError(f"Malformed OCR TSV: {exc}") from exc
    return width, height, list(groups.values())


def ocr_page(path, rules, preview):
    tesseract = shutil.which("tesseract")
    if not tesseract:
        raise PatchError("Tesseract is not installed; this asset was not inspected")
    data = run_tool([tesseract, str(path), "stdout", "-l", "eng", "--psm", "11", "tsv"])
    width, height, lines = parse_tsv(data)
    findings = [f for line in lines for f in match_line(line, rules)]
    words = [w for line in lines for w in line]
    low_confidence = sum(w["confidence"] < CONFIDENCE_THRESHOLD for w in words)
    return {"width": width, "height": height, "preview": preview, "method": "tesseract-eng-psm11",
            "recognized_words": len(words), "low_confidence_words": low_confidence,
            "findings": findings, "coverage": "uncertain" if not words or low_confidence else "inspected",
            "coverage_reason": "No readable words recognized" if not words else f"{low_confidence} recognized words below the OCR score threshold" if low_confidence else "OCR completed; no low-score words recorded"}


def pdf_text_findings(value, width, height, rules):
    """Keep native PDF text separate from OCR; transform point boxes to preview pixels."""
    try:
        tree = ET.fromstring(value)
        pages = [e for e in tree.iter() if e.tag.split("}")[-1] == "page"]
        if len(pages) != 1:
            raise ValueError("expected exactly one text-layer page")
        page = pages[0]
        page_width, page_height = float(page.attrib["width"]), float(page.attrib["height"])
        if not all(math.isfinite(n) and n > 0 for n in (page_width, page_height)):
            raise ValueError("invalid text-layer page dimensions")
        findings = []
        for line in (e for e in page.iter() if e.tag.split("}")[-1] == "line"):
            words = []
            for word in (e for e in line if e.tag.split("}")[-1] == "word"):
                left, top, right, bottom = [float(word.attrib[k]) for k in ("xMin", "yMin", "xMax", "yMax")]
                if not all(math.isfinite(n) for n in (left, top, right, bottom)) or not (0 <= left < right <= page_width and 0 <= top < bottom <= page_height):
                    raise ValueError("text-layer word outside page")
                words.append({"text": "".join(word.itertext()), "confidence": 100.0,
                              "box": [round(left * width / page_width), round(top * height / page_height),
                                      round((right-left) * width / page_width), round((bottom-top) * height / page_height)]})
            for finding in match_line(words, rules):
                finding["method"] = "pdf-text-layer-" + finding["method"]
                findings.append(finding)
        return findings
    except (ET.ParseError, ValueError, KeyError, TypeError) as exc:
        raise PatchError(f"Cannot parse PDF text layer: {exc}") from exc


def overlaps(left, right):
    a, b = left.get("box"), right.get("box")
    if not a or not b:
        return False
    return min(a[0]+a[2], b[0]+b[2]) > max(a[0], b[0]) and min(a[1]+a[3], b[1]+b[3]) > max(a[1], b[1])


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.parts, self.urls = [], []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "template"}:
            self.hidden.append(tag)
        if not self.hidden:
            if tag in {"div", "p", "br", "section", "li", "h1", "h2", "aside"}:
                self.parts.append("\n")
            self.urls += [value for name, value in attrs if name in {"href", "src", "xlink:href"} and value]

    def handle_endtag(self, tag):
        if tag in self.hidden:
            self.hidden = self.hidden[:self.hidden.index(tag)]
        if not self.hidden and tag in {"div", "p", "section", "li", "h1", "h2", "aside"}:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def source_findings(path, rules):
    raw = path.read_bytes()
    if len(raw) > MAX_BYTES or b"\x00" in raw:
        raise PatchError("Source exceeds text limit or contains NUL bytes")
    text = raw.decode("utf-8-sig")
    urls = []
    suffix = path.suffix.lower()
    if suffix in {".html", ".htm"}:
        parser = VisibleText()
        parser.feed(text)
        text, urls = "".join(parser.parts), parser.urls
    elif suffix == ".svg":
        tree = ET.fromstring(text)
        chunks = []
        def collect(element):
            if element.tag.split("}")[-1] in {"text", "title", "desc"}:
                chunks.append("".join(element.itertext()))
            else:
                for child in element:
                    collect(child)
        collect(tree)
        text = "\n".join(chunks)
        urls = [v for e in tree.iter() for k, v in e.attrib.items() if k.split("}")[-1] in {"href", "src"}]
    elif suffix in {".srt", ".vtt"}:
        chunks, in_cue = [], False
        for line in text.splitlines():
            if not line.strip():
                in_cue = False
            elif "-->" in line:
                in_cue = True
            elif in_cue:
                chunks.append(re.sub(r"<[^>]*>", "", line))
        text = "\n".join(chunks)
    findings = []
    text_rules = [r for r in rules if r["scope"] == "text"]
    for number, line in enumerate(text.splitlines(), 1):
        for f in match_line([{"text": w, "confidence": 100.0} for w in line.split()], text_rules):
            f.update(line=number, method="source-" + f["method"])
            findings.append(f)
    for value in urls:
        for rule in (r for r in rules if r["scope"] == "url"):
            for kind in ("old", "new"):
                if value == rule[kind]:
                    findings.append({"rule_id": rule["id"], "kind": kind, "observed": value, "expected_old": rule["old"],
                                     "requested_new": rule["new"], "method": "source-url", "confidence": 100.0, "uncertain": False})
    return {"method": "source-text", "findings": findings, "coverage": "inspected"}


def load_source_map(document, root, records):
    if document is None:
        return {}
    if not isinstance(document, dict) or set(document) != {"exports"} or not isinstance(document["exports"], list):
        raise PatchError('Source map must contain only an "exports" list')
    available = {r["path"] for r in records if r["status"] != "excluded"}
    mapping = {}
    for entry in document["exports"]:
        if not isinstance(entry, dict) or set(entry) != {"asset", "source"}:
            raise PatchError("Each source-map entry needs asset and source")
        asset, source = entry["asset"], entry["source"]
        if not isinstance(asset, str) or not isinstance(source, str) or asset == source or asset in mapping:
            raise PatchError("Invalid or duplicate export-to-source mapping")
        source_path(root, asset)
        source_path(root, source)
        if asset not in available or source not in available:
            raise PatchError("Source map refers to an excluded or unavailable asset")
        mapping[asset] = source
    return mapping


def asset_state(record):
    findings = [f for p in record["pages"] for f in p["findings"]]
    if any(f["kind"] == "old" and not f["uncertain"] for f in findings):
        old = [f for f in findings if f["kind"] == "old" and not f["uncertain"]]
        literal = all(f["method"] == "source-literal" and f["observed"] == f["expected_old"] for f in old)
        return "source_edit_available" if record["editable"] and literal else "needs_source_edit"
    if record["coverage"] != "inspected" or any(f["uncertain"] for f in findings):
        return "uncertain"
    return "new_value_seen" if any(f["kind"] == "new" for f in findings) else "no_match_found"


def inspect_asset(path, record, rules, staging, index, max_pages):
    suffix = path.suffix.lower()
    record.update(editable=suffix in SUPPORTED, pages=[], coverage="not_inspected")
    if suffix in SUPPORTED:
        record["pages"] = [source_findings(path, rules)]
        record["coverage"] = "inspected"
    elif suffix in IMAGES:
        if not shutil.which("tesseract"):
            raise PatchError("Tesseract is not installed; this image was not inspected")
        preview = f"previews/{index:04d}{suffix}"
        target = staging / preview
        shutil.copyfile(path, target)
        record["pages"] = [ocr_page(target, rules, preview)]
        record["pages"][0]["page"] = 1
        record["coverage"] = record["pages"][0]["coverage"]
    elif suffix == ".pdf":
        required = {tool: shutil.which(tool) for tool in ("pdfinfo", "pdftoppm", "tesseract")}
        if not all(required.values()):
            raise PatchError("PDF audit needs pdfinfo, pdftoppm and Tesseract; this PDF was not inspected")
        info = run_tool([required["pdfinfo"], str(path)])
        count = re.search(r"^Pages:\s+(\d+)\s*$", info, re.M)
        if not count or int(count[1]) < 1:
            raise PatchError("Cannot determine PDF page count")
        record["total_pages"] = int(count[1])
        for page in range(1, min(record["total_pages"], max_pages) + 1):
            preview = f"previews/{index:04d}-page-{page:02d}.png"
            prefix = staging / preview[:-4]
            try:
                run_tool([required["pdftoppm"], "-f", str(page), "-l", str(page), "-singlefile", "-scale-to", "1800", "-png", str(path), str(prefix)])
                result = ocr_page(staging / preview, rules, preview)
                result["page"] = page
                text_tool = shutil.which("pdftotext")
                if text_tool:
                    try:
                        layer = run_tool([text_tool, "-f", str(page), "-l", str(page), "-bbox-layout", "-enc", "UTF-8", str(path), "-"])
                        native = pdf_text_findings(layer, result["width"], result["height"], rules)
                        result["findings"] = [f for f in result["findings"] if not any(f["rule_id"] == n["rule_id"] and f["kind"] == n["kind"] and overlaps(f, n) for n in native)] + native
                        result["method"] += "+pdf-text-layer"
                    except PatchError as exc:
                        record.setdefault("warnings", []).append(f"Page {page}: text-layer extraction unavailable; OCR only: {exc}")
                record["pages"].append(result)
            except PatchError as exc:
                record.setdefault("warnings", []).append(f"Page {page}: {exc}")
        complete = len(record["pages"]) == record["total_pages"]
        record["coverage"] = ("partial" if not complete else
                              "inspected" if all(p["coverage"] == "inspected" for p in record["pages"]) else "uncertain")
        if record["total_pages"] > max_pages:
            record.setdefault("warnings", []).append(f"Page limit: inspected at most {max_pages} of {record['total_pages']} pages")
        if not record["pages"]:
            raise PatchError("No PDF page could be inspected")
    else:
        raise PatchError("Unsupported format: not inspected; use the native tool")
    record["status"] = asset_state(record)


def audit(root, rules, out, source_map=None, max_pages=5, max_assets=100):
    if not 1 <= max_pages <= 20 or not 1 <= max_assets <= 500:
        raise PatchError("max-pages must be 1–20 and max-assets must be 1–500")
    out = external_destination(root, out)
    records = inventory(root)
    mapping = load_source_map(source_map, root, records)
    staging = Path(tempfile.mkdtemp(prefix=".campaign-audit-", dir=out.parent))
    (staging / "previews").mkdir()
    assets, inspected = [], 0
    fingerprints = {}
    try:
        for index, entry in enumerate(records, 1):
            record = {"path": entry["path"], "status": "not_inspected", "coverage": "not_inspected", "editable": False, "pages": []}
            assets.append(record)
            if entry["status"] == "excluded":
                record.update(status="excluded", reason=entry["reason"])
                continue
            selected = active_rules(rules, entry["path"], "text") + active_rules(rules, entry["path"], "url")
            if not selected:
                record.update(status="out_of_scope", reason="No requested change targets this path")
                continue
            path = source_path(root, entry["path"])
            if path.stat().st_size > MEDIA_BYTES:
                record["reason"] = "Asset exceeds the 25 MiB audit limit"
                continue
            if inspected >= max_assets:
                record["reason"] = "Inspection budget reached"
                continue
            inspected += 1
            fingerprints[entry["path"]] = digest(path.read_bytes())
            record["sha256"] = fingerprints[entry["path"]]
            if entry["path"] in mapping:
                record["source"] = mapping[entry["path"]]
            try:
                inspect_asset(path, record, selected, staging, index, max_pages)
            except (PatchError, OSError, UnicodeError, ET.ParseError) as exc:
                record.update(status="not_inspected", coverage="not_inspected", reason=str(exc))
        for rel, sha in fingerprints.items():
            if digest(source_path(root, rel).read_bytes()) != sha:
                raise PatchError(f"Source changed during audit: {rel}; rerun against a stable snapshot")
        if inventory(root) != records:
            raise PatchError("Campaign inventory changed during audit; rerun against a stable snapshot")
        counts = {}
        for a in assets:
            counts[a["status"]] = counts.get(a["status"], 0) + 1
        needs_attention = any(a["status"] in {"needs_source_edit", "source_edit_available", "uncertain", "not_inspected"} or a["coverage"] == "partial" for a in assets)
        inspected_assets = sum(bool(a["pages"]) for a in assets)
        needs_attention = needs_attention or not inspected_assets
        report = {"schema": AUDIT_SCHEMA, "version": VERSION, "root": str(root), "rules": rules, "assets": assets,
                  "counts": counts, "max_pages": max_pages, "max_assets": max_assets,
                  "old_findings": sum(f["kind"] == "old" for a in assets for p in a["pages"] for f in p["findings"]),
                  "inspected_assets": inspected_assets, "needs_attention": needs_attention,
                  "status": "AUDIT_NOTHING_INSPECTED" if not inspected_assets else "AUDIT_NEEDS_REVIEW" if needs_attention else "AUDIT_NO_OLD_MATCHES_FOUND",
                  "limitations": ["Read-only discovery: no images, PDFs or campaign source files are edited.",
                                  "English OCR only. Confidence is an engine score, not a probability of correctness.",
                                  "No-match means no requested form was recognized, not that the asset is current.",
                                  "Only explicit aliases and bounded percent variants are recognized; no general semantic matching.",
                                  "PDF text-layer findings identify encoded text; the image preview still needs visual review.",
                                  "Source links are user-supplied hints; they do not prove export provenance.",
                                  "Page limits, unreadable text and unsupported formats remain visible in coverage.",
                                  "Review context before changing historical, legal or unrelated values."]}
        from campaign_workflow import findings_csv
        findings_csv(report, staging / "findings.csv")
        write_json(staging / "audit.json", report)
        (staging / "audit.html").write_bytes(render_audit(report).encode("utf-8"))
        if out.exists():
            raise PatchError("Output appeared during audit; refusing to overwrite")
        staging.rename(out)
        return report
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def render_audit(report):
    esc = lambda v: html.escape(str(v), quote=True)
    cards = []
    for asset in report["assets"]:
        pages = []
        for page in asset["pages"]:
            rows, boxes = [], []
            for f in page["findings"]:
                label = "uncertain" if f["uncertain"] else f["kind"]
                confidence = "native text (no OCR score)" if f["method"].startswith(("pdf-text-layer-", "source-")) else "OCR score " + str(f["confidence"])
                rows.append(f'<li class="{label}"><b>{esc(f["rule_id"])}</b>: “{esc(f["observed"])}” · {esc(f["method"])} · {esc(confidence)} · {esc(label)}</li>')
                if "box" in f:
                    x, y, w, h = f["box"]
                    boxes.append(f'<rect class="{label}" x="{x}" y="{y}" width="{w}" height="{h}"><title>{esc(f["observed"])}</title></rect>')
            visual = ""
            if page.get("preview"):
                visual = f'<div class="canvas"><img src="{esc(page["preview"])}" alt="Original {esc(asset["path"])} page {page.get("page", 1)}"><svg viewBox="0 0 {page["width"]} {page["height"]}" aria-label="OCR finding locations">{"".join(boxes)}</svg></div>'
            pages.append(f'<section><h3>{"Page " + str(page["page"]) if "page" in page else "Source text"}</h3><p class="legend">{esc(page.get("coverage_reason", "Encoded source text inspected; no visual approval implied"))}</p>{visual}<ul class="findings">{"".join(rows) or "<li>No requested forms recognized.</li>"}</ul></section>')
        source = f'<p>Mapped source: <code>{esc(asset["source"])}</code> · supplied mapping, not inferred provenance</p>' if asset.get("source") else ""
        warnings = "".join(f'<li>{esc(w)}</li>' for w in asset.get("warnings", []))
        cards.append(f'<article data-status="{esc(asset["status"])}"><header><h2>{esc(asset["path"])}</h2><span class="pill">{esc(asset["status"])}</span></header><p>Coverage: {esc(asset["coverage"])}</p>{source}<p>{esc(asset.get("reason", ""))}</p><ul>{warnings}</ul>{"".join(pages)}</article>')
    limits = "".join(f'<li>{esc(v)}</li>' for v in report["limitations"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Campaign Patch — discovery audit</title>
<style>body{{margin:0;background:#f4f3ef;color:#17201d;font:16px/1.55 system-ui}}main{{max-width:1080px;margin:auto;padding:40px 24px}}.eyebrow{{font:13px monospace;letter-spacing:.12em}}h1{{font-size:clamp(38px,6vw,68px);line-height:1.05;margin:20px 0}}h2{{font-size:22px;overflow-wrap:anywhere}}h3{{font-size:16px}}.intro{{border-top:8px solid #26634d;padding-top:24px}}.summary{{display:flex;gap:24px;flex-wrap:wrap;padding:20px 0}}.summary strong{{display:block;font-size:36px}}article{{background:white;border:1px solid #d4d9d3;padding:24px;margin:24px 0}}article header{{display:flex;justify-content:space-between;gap:16px;align-items:center;flex-wrap:wrap}}.pill{{background:#fff0c8;padding:6px 10px;font:13px monospace;overflow-wrap:anywhere}}.canvas{{position:relative;max-width:540px;margin:20px auto;background:#eee;line-height:0}}.canvas img{{width:100%;height:auto}}.canvas svg{{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}}rect{{fill:rgba(192,54,34,.12);stroke:#c03622;stroke-width:3;vector-effect:non-scaling-stroke}}rect.new{{fill:rgba(38,99,77,.1);stroke:#26634d}}rect.uncertain{{stroke:#996400;fill:rgba(255,195,50,.15);stroke-dasharray:5 3}}li{{margin:8px 0;overflow-wrap:anywhere}}.legend{{color:#49534d}}.findings{{padding-left:22px}}code{{overflow-wrap:anywhere}}footer{{border-top:1px solid #bbb;margin-top:40px}}@media(max-width:600px){{main{{padding:24px 16px}}article{{padding:16px}}}}</style>
</head><body><main><div class="intro"><div class="eyebrow">CAMPAIGN PATCH / {esc(VERSION)} / READ-ONLY DISCOVERY</div><h1>The copy changed.<br>Did the exports?</h1><p>{esc(report["status"])} · Originals untouched.</p><div class="summary"><div><strong>{report['old_findings']}</strong>old-detail candidates</div><div><strong>{report['inspected_assets']}</strong>assets inspected</div><div><strong>{report['counts'].get('not_inspected',0)}</strong>not inspected</div><div><strong>{sum(a['coverage'] in {'uncertain','partial'} for a in report['assets'])}</strong>partial / uncertain coverage</div></div><p class="legend">Red: old detail · Green: new form seen · Dashed amber: uncertain OCR. A match is a review candidate, not permission to edit.</p></div>{''.join(cards)}<footer><h2>What this audit establishes</h2><ul>{limits}</ul></footer></main></body></html>'''
