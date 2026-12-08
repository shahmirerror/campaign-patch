#!/usr/bin/env python3
"""Campaign Patch: local, literal, reviewable campaign revisions. Python 3.10+."""
from __future__ import annotations

import argparse
import csv
import io
import difflib
import fnmatch
import hashlib
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET

VERSION = "0.3.2"
SCHEMA = "campaign-patch/1"
SUPPORTED = {".txt", ".md", ".html", ".htm", ".svg", ".srt", ".vtt"}
PRUNED = {"node_modules", "__pycache__", "vendor", "dist", "build"}
MAX_BYTES = 5 * 1024 * 1024
MAX_TOTAL_BYTES = 50 * 1024 * 1024
MAX_FILES = 2000


class PatchError(ValueError):
    pass


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PatchError(f"Cannot read JSON: {path}: {exc}") from exc


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def safe_relative(value):
    if not isinstance(value, str) or not value or "\\" in value:
        raise PatchError(f"Invalid relative path: {value!r}")
    p = PurePosixPath(value)
    if p.is_absolute() or any(part in {"..", "."} for part in value.split("/")) or ":" in value:
        raise PatchError(f"Unsafe relative path: {value!r}")
    return p


def source_path(root, rel):
    path = root.joinpath(*safe_relative(rel).parts)
    if not path.resolve().is_relative_to(root):
        raise PatchError(f"Path escapes campaign: {rel}")
    current = path
    while current != root:
        if current.is_symlink():
            raise PatchError(f"Symlink not allowed: {rel}")
        current = current.parent
    if not path.is_file():
        raise PatchError(f"Source file missing: {rel}")
    return path


def external_destination(root, target):
    target = Path(target).absolute()
    if target.resolve().is_relative_to(root):
        raise PatchError("Output must be outside the source campaign directory")
    if target.exists() or target.is_symlink():
        raise PatchError(f"Output already exists: {target}")
    if not target.parent.is_dir():
        raise PatchError(f"Output parent does not exist: {target.parent}")
    return target


def load_rules(document):
    if not isinstance(document, dict) or set(document) != {"changes"}:
        raise PatchError('Changes document must contain only a "changes" list')
    rules = document["changes"]
    if not isinstance(rules, list) or not rules or len(rules) > 100:
        raise PatchError("Provide between 1 and 100 changes")
    seen = set()
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) - {"id", "old", "new", "scope", "files", "expected_matches", "aliases"}:
            raise PatchError("Unknown change fields or invalid change object")
        if not all(isinstance(rule.get(k), str) and rule[k] for k in ("id", "old", "new")):
            raise PatchError("Every change needs nonempty string id, old and new")
        if rule["id"] in seen:
            raise PatchError(f"Duplicate change id: {rule['id']}")
        seen.add(rule["id"])
        if rule["old"] == rule["new"] or any("\n" in rule[k] or "\r" in rule[k] for k in ("old", "new")):
            raise PatchError("Changes must differ and cannot contain line breaks")
        if len(rule["old"]) > 2000 or len(rule["new"]) > 2000:
            raise PatchError("Change strings must be at most 2000 characters")
        rule.setdefault("scope", "text")
        if rule["scope"] not in {"text", "url"}:
            raise PatchError("scope must be text or url")
        rule.setdefault("files", ["*"])
        if not isinstance(rule["files"], list) or not rule["files"] or not all(isinstance(v, str) and v for v in rule["files"]):
            raise PatchError("files must be a nonempty list of relative glob strings")
        for pattern in rule["files"]:
            safe_relative(pattern)
        if "expected_matches" in rule and (type(rule["expected_matches"]) is not int or rule["expected_matches"] < 1):
            raise PatchError("expected_matches must be a positive integer")
        if "aliases" in rule:
            aliases = rule["aliases"]
            if not isinstance(aliases, list) or len(aliases) > 30 or not all(isinstance(a, str) and 0 < len(a) <= 2000 and not any(c in a for c in "\r\n") for a in aliases):
                raise PatchError("aliases must be a list of at most 30 nonempty single-line strings")
    for i, left in enumerate(rules):
        for right in rules[i + 1:]:
            if left["scope"] == right["scope"] and (left["old"] in right["old"] or right["old"] in left["old"]):
                raise PatchError("Overlapping old values are ambiguous; split these changes into separate plans")
    return rules


def read_changes(path):
    """Read JSON or a UTF-8 spreadsheet CSV into the same validated rules."""
    path = Path(path)
    if path.suffix.lower() != ".csv":
        return load_rules(read_json(path))
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise PatchError("Changes CSV must be at most 5 MiB")
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, None)
        allowed = {"id", "old", "new", "scope", "files", "expected_matches", "aliases"}
        if (not header or len(set(header)) != len(header)
                or not {"id", "old", "new"}.issubset(header) or set(header) - allowed):
            raise PatchError("CSV needs unique id,old,new headers; optional: scope,files,expected_matches,aliases")
        rules = []
        for cells in reader:
            line = reader.line_num
            if not cells or all(cell == "" for cell in cells):
                continue
            if len(cells) != len(header):
                raise PatchError(f"CSV line {line}: expected {len(header)} cells, got {len(cells)}; quote values containing commas")
            row = dict(zip(header, cells))
            rule = {"id": row["id"].strip(), "old": row["old"], "new": row["new"]}
            if row.get("scope", "").strip():
                rule["scope"] = row["scope"].strip()
            for field in ("files", "aliases"):
                if row.get(field, ""):
                    rule[field] = [value.strip() for value in row[field].split("|")]
                    if any(not value for value in rule[field]):
                        raise PatchError(f"CSV line {line}: {field} contains an empty pipe-separated value")
            count = row.get("expected_matches", "").strip()
            if count:
                if not re.fullmatch(r"[0-9]{1,10}", count) or int(count) < 1:
                    raise PatchError(f"CSV line {line}: expected_matches must be a positive integer (at most 10 digits)")
                rule["expected_matches"] = int(count)
            try:
                load_rules({"changes": [rule]})
            except PatchError as exc:
                raise PatchError(f"CSV line {line}: {exc}") from exc
            rules.append(rule)
            if len(rules) > 100:
                raise PatchError("Provide between 1 and 100 changes")
        return load_rules({"changes": rules})
    except (OSError, UnicodeError, csv.Error) as exc:
        raise PatchError(f"Cannot read changes CSV {path}: {exc}") from exc


def active_rules(rules, rel, scope):
    return [r for r in rules if r["scope"] == scope and any(fnmatch.fnmatchcase(rel, p) for p in r["files"])]


def replace_text(text, rules, counts):
    if not rules:
        return text
    alternatives = []
    for i, r in enumerate(rules):
        alternatives.append(f"(?P<r{i}>(?<!\\w){re.escape(r['old'])}(?!\\w))")
    pattern = re.compile("|".join(alternatives))

    def substitute(match):
        rule = rules[int(match.lastgroup[1:])]
        counts[rule["id"]] = counts.get(rule["id"], 0) + 1
        return rule["new"]

    return pattern.sub(substitute, text)


class MarkupPatch(HTMLParser):
    """Edit visible text nodes; URL attributes require a separate explicit scope."""
    def __init__(self, text, rules, counts, svg=False):
        super().__init__(convert_charrefs=False)
        self.text, self.rules, self.counts, self.svg = text, rules, counts, svg
        self.offsets = [0]
        for m in re.finditer("\n", text):
            self.offsets.append(m.end())
        self.stack, self.spans = [], []

    def position(self):
        line, col = self.getpos()
        return self.offsets[line - 1] + col

    def handle_starttag(self, tag, attrs):
        self.stack.append(tag)
        self.patch_attributes(tag)

    def handle_startendtag(self, tag, attrs):
        self.patch_attributes(tag)

    def handle_endtag(self, tag):
        if tag in self.stack:
            self.stack = self.stack[:len(self.stack) - 1 - self.stack[::-1].index(tag)]

    def patch_attributes(self, tag):
        start = self.position()
        raw = self.get_starttag_text()
        # Only quoted href/src/xlink:href attributes. Never scripts, handlers or styles.
        if tag in {"script", "style"}:
            return
        attribute_pattern = r'''([^\s/>=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?'''
        tag_end = re.match(r"<[^\s/>]+", raw).end()
        for match in re.finditer(attribute_pattern, raw[tag_end:]):
            if match[1].lower() not in {"href", "src", "xlink:href"} or (match[2] is None and match[3] is None):
                continue
            group = 2 if match[2] is not None else 3
            original = html.unescape(match[group])
            rule = next((r for r in self.rules if r["scope"] == "url" and r["old"] == original), None)
            if rule:
                self.counts[rule["id"]] = self.counts.get(rule["id"], 0) + 1
                self.spans.append((start + tag_end + match.start(group), start + tag_end + match.end(group), html.escape(rule["new"], quote=True)))

    def handle_data(self, data):
        if any(t in {"script", "style", "template"} for t in self.stack):
            return
        if self.svg and not any(t in {"text", "tspan", "title", "desc"} for t in self.stack):
            return
        updated = replace_text(data, [r for r in self.rules if r["scope"] == "text"], self.counts)
        if updated != data:
            start = self.position()
            self.spans.append((start, start + len(data), html.escape(updated, quote=False)))

    def result(self):
        value = self.text
        for start, end, replacement in sorted(self.spans, reverse=True):
            value = value[:start] + replacement + value[end:]
        return value


def patch_content(text, suffix, rules):
    counts = {}
    if suffix in {".html", ".htm", ".svg"}:
        if suffix == ".svg":
            ET.fromstring(text)
        parser = MarkupPatch(text, rules, counts, suffix == ".svg")
        parser.feed(text)
        parser.close()
        result = parser.result()
        if suffix == ".svg":
            ET.fromstring(result)
        return result, counts
    rules = [r for r in rules if r["scope"] == "text"]
    if suffix in {".srt", ".vtt"}:
        lines = text.splitlines(keepends=True)
        # Preserve cue metadata, including WEBVTT NOTE/STYLE/REGION blocks.
        in_cue = False
        for i, line in enumerate(lines):
            stripped = line.strip()
            if not stripped:
                in_cue = False
            elif "-->" in line:
                in_cue = True
            elif in_cue:
                parts = re.split(r"(<[^>]*>)", line)
                lines[i] = "".join(part if j % 2 else replace_text(part, rules, counts) for j, part in enumerate(parts))
        return "".join(lines), counts
    return replace_text(text, rules, counts), counts


def inventory(root):
    records = []
    def walk_error(exc):
        raise PatchError(f"Cannot inventory campaign: {exc}")

    for folder, directories, files in os.walk(root, followlinks=False, onerror=walk_error):
        for name in sorted(directories[:]):
            p = Path(folder) / name
            if name.startswith(".") or name in PRUNED or p.is_symlink():
                directories.remove(name)
                records.append({"path": p.relative_to(root).as_posix(), "status": "excluded", "reason": "Hidden, generated, dependency or symlink directory"})
        for name in sorted(files):
            p = Path(folder) / name
            rel = p.relative_to(root).as_posix()
            entry = {"path": rel}
            if p.is_symlink() or name.startswith(".") or name.lower().endswith((".pem", ".key")):
                entry.update(status="excluded", reason="Hidden, key or symlink file")
            elif p.suffix.lower() not in SUPPORTED:
                entry.update(status="manual", reason="Unsupported format: inspect/edit with its native tool")
            elif p.stat().st_size > MAX_BYTES:
                entry.update(status="manual", reason="Larger than the 5 MiB text limit")
            else:
                entry.update(status="candidate")
            records.append(entry)
            if len(records) > MAX_FILES:
                raise PatchError("Campaign exceeds the 2000-entry limit; select a smaller campaign folder")
    return sorted(records, key=lambda r: r["path"])


def build_plan(root, rules):
    records = inventory(root)
    totals = {r["id"]: 0 for r in rules}
    edits, errors = [], []
    total_bytes = 0
    for record in records:
        if record["status"] != "candidate":
            continue
        rel = record["path"]
        path = source_path(root, rel)
        before = path.read_bytes()
        total_bytes += len(before)
        if total_bytes > MAX_TOTAL_BYTES:
            raise PatchError("Editable source exceeds 50 MiB; select a smaller campaign folder")
        record["sha256"] = digest(before)
        selected = active_rules(rules, rel, "text") + active_rules(rules, rel, "url")
        try:
            if b"\x00" in before:
                raise ValueError("NUL byte in text")
            text = before.decode("utf-8")
            after_text, counts = patch_content(text, path.suffix.lower(), selected)
        except (UnicodeError, ValueError, ET.ParseError) as exc:
            record.update(status="manual", reason=f"Cannot safely parse UTF-8 source: {exc}")
            continue
        for key, count in counts.items():
            totals[key] += count
        after = after_text.encode("utf-8")
        record["status"] = "changed" if after != before else "unchanged"
        if after != before:
            edits.append({"path": rel, "before_sha256": digest(before), "after_sha256": digest(after), "after_text": after_text,
                          "counts": counts, "diff": "".join(difflib.unified_diff(text.splitlines(True), after_text.splitlines(True), fromfile=rel, tofile=rel + " (revised)"))})
    for rule in rules:
        count = totals[rule["id"]]
        if count == 0:
            errors.append(f"{rule['id']}: no editable match; check wording, scope and file patterns")
        elif "expected_matches" in rule and count != rule["expected_matches"]:
            errors.append(f"{rule['id']}: expected {rule['expected_matches']} matches, found {count}")
    manual = sum(r["status"] == "manual" for r in records)
    return {"schema": SCHEMA, "version": VERSION, "root": str(root), "rules": rules,
            "status": "BLOCKED" if errors else ("READY_WITH_MANUAL_REVIEW" if manual else "READY"),
            "errors": errors, "counts": totals, "inventory": records, "edits": edits,
            "limitations": ["Literal, case-sensitive changes only; no paraphrase or date inference.",
                            "HTML entity-spanning phrases and split text nodes may not match.",
                            "No OCR, transcription, binary editing, native design-app editing or publishing.",
                            "Unchanged source text and unsupported assets are not certified free of stale details.",
                            "Output is a patch set containing changed files, not a complete campaign export."]}


def render_review(plan):
    esc = lambda v: html.escape(str(v), quote=True)
    items = "".join(f"<tr><td data-label=\"Asset\">{esc(r['path'])}</td><td data-label=\"Status\">{esc(r['status'])}</td><td data-label=\"Reason\">{esc(r.get('reason', ''))}</td></tr>" for r in plan["inventory"])
    diffs = "".join(f"<article><h2>{esc(e['path'])}</h2><pre>{esc(e['diff'])}</pre></article>" for e in plan["edits"])
    rules = "".join(f"<tr><td data-label=\"Change\">{esc(r['id'])}</td><td data-label=\"Before\">{esc(r['old'])}</td><td data-label=\"After\">{esc(r['new'])}</td><td data-label=\"Matches\">{plan['counts'][r['id']]}</td></tr>" for r in plan["rules"])
    errors = "".join(f"<li>{esc(e)}</li>" for e in plan["errors"])
    limits = "".join(f"<li>{esc(e)}</li>" for e in plan["limitations"])
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Campaign Patch — revision review</title><style>
body{{font:16px/1.6 system-ui,sans-serif;background:#f4f3ef;color:#17201d;margin:0}}main{{max-width:1050px;margin:auto;padding:48px 24px}}
header{{border-top:8px solid #26634d;padding-top:24px}}h1{{font-size:clamp(32px,6vw,58px);line-height:1.1;margin:16px 0}}
.label{{font:13px monospace;letter-spacing:.1em}}table{{width:100%;border-collapse:collapse;background:white;margin:20px 0}}td,th{{text-align:left;border-bottom:1px solid #ddd;padding:12px;overflow-wrap:anywhere}}
article{{background:white;padding:20px;margin:20px 0;border:1px solid #ddd}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.7 monospace}}
.status{{display:inline-block;background:#dce9e0;padding:8px 14px;border-radius:4px;font-weight:700}}.note{{color:#49534d}}h2{{font-size:23px}}footer{{border-top:1px solid #bbb;margin-top:32px;padding-top:16px}}
@media(max-width:600px){{table,tbody,tr,td{{display:block}}thead{{display:none}}tr{{padding:12px;border-bottom:1px solid #ccc}}td{{display:grid;grid-template-columns:78px minmax(0,1fr);gap:12px;border:0;padding:6px 0}}td::before{{content:attr(data-label);font-weight:650}}.status{{font-size:13px}}}}
</style></head><body><main><header><div class="label">CAMPAIGN PATCH / {esc(VERSION)}</div><h1>One change.<br>Every supported source.</h1>
<p class="status">{esc(plan['status'])}</p><p>{len(plan['edits'])} files proposed · {sum(plan['counts'].values())} replacements · {sum(r['status']=='manual' for r in plan['inventory'])} assets need manual review</p>
<p class="note">Originals are untouched. This is a source-change preview, not a rendered visual or audio approval.</p></header>
<ul>{errors}</ul><h2>Requested changes</h2><table><thead><tr><th>Change</th><th>Before</th><th>After</th><th>Matches</th></tr></thead><tbody>{rules}</tbody></table>
<h2>Proposed source edits</h2>{diffs}<h2>Coverage inventory</h2><table><thead><tr><th>Asset</th><th>Status</th><th>Reason</th></tr></thead><tbody>{items}</tbody></table>
<footer><h2>Review limits</h2><ul>{limits}</ul></footer></main></body></html>'''


def validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("schema") != SCHEMA:
        raise PatchError("Unsupported plan schema")
    root = Path(plan["root"])
    if not root.is_absolute() or not root.is_dir():
        raise PatchError("Plan source directory is unavailable")
    root = root.resolve()
    # Recompute the entire plan: reject stale sources, added files and edited plan payloads.
    expected = build_plan(root, load_rules({"changes": plan["rules"]}))
    if plan != expected:
        raise PatchError("Plan is stale or modified; regenerate it against the current campaign")
    if expected["status"] == "BLOCKED":
        raise PatchError("Plan is BLOCKED: " + "; ".join(expected["errors"]))
    return root


def apply_plan(plan, out):
    root = validate_plan(plan)
    out = external_destination(root, out)
    staging = Path(tempfile.mkdtemp(prefix=".campaign-patch-", dir=out.parent))
    try:
        for edit in plan["edits"]:
            path = staging / "patched" / edit["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(edit["after_text"].encode("utf-8"))
        write_json(staging / "receipt.json", {"schema": SCHEMA, "plan_sha256": digest(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()),
                                             "files": [{"path": e["path"], "sha256": e["after_sha256"]} for e in plan["edits"]]})
        (staging / "review.html").write_bytes(render_review(plan).encode("utf-8"))
        # Recheck immediately before committing the separate output directory.
        validate_plan(plan)
        if out.exists():
            raise PatchError("Output appeared during apply; refusing to overwrite")
        staging.rename(out)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return out


def verify_plan(plan, out):
    validate_plan(plan)
    out = Path(out)
    if out.is_symlink() or not out.is_dir():
        raise PatchError("Output must be a regular directory")
    out = out.resolve()
    expected = {e["path"]: e["after_sha256"] for e in plan["edits"]}
    patched = out / "patched"
    actual = {}
    if patched.is_symlink():
        raise PatchError("Output symlink not allowed")
    for folder, dirs, files in os.walk(patched, followlinks=False):
        for name in dirs + files:
            if (Path(folder) / name).is_symlink():
                raise PatchError("Output symlink not allowed")
        for name in files:
            p = Path(folder) / name
            actual[p.relative_to(patched).as_posix()] = digest(p.read_bytes())
    if actual != expected:
        raise PatchError("Output differs from the planned patch set (missing, extra or modified files)")
    if (out / "receipt.json").is_symlink() or (out / "review.html").is_symlink():
        raise PatchError("Output symlink not allowed")
    receipt = read_json(out / "receipt.json")
    expected_receipt = {"schema": SCHEMA, "plan_sha256": digest(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()),
                        "files": [{"path": e["path"], "sha256": e["after_sha256"]} for e in plan["edits"]]}
    if receipt != expected_receipt:
        raise PatchError("Receipt does not match this plan")
    if (out / "review.html").read_bytes() != render_review(plan).encode("utf-8"):
        raise PatchError("Review does not match this plan")
    return "VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW" if any(r["status"] == "manual" for r in plan["inventory"]) else "VERIFIED_PATCH_SET"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan", help="Scan and write a preview; never edit source assets")
    p.add_argument("--root", required=True)
    p.add_argument("--changes", required=True, help="Changes JSON or UTF-8 CSV exported from a spreadsheet")
    p.add_argument("--out", required=True, help="New review directory outside the campaign")
    for name in ("apply", "verify"):
        p = sub.add_parser(name)
        p.add_argument("--plan", required=True)
        p.add_argument("--out", required=True, help="Separate patch-set directory")
    p = sub.add_parser("audit", help="Read-only discovery in images, PDFs and supported source text")
    p.add_argument("--root", required=True)
    p.add_argument("--changes", required=True, help="Changes JSON or UTF-8 CSV exported from a spreadsheet")
    p.add_argument("--out", required=True, help="New audit directory outside the campaign")
    p.add_argument("--source-map", help="Optional explicit export-to-source JSON map")
    p.add_argument("--max-pages", type=int, default=5, help="Maximum pages per PDF (1–20, default 5)")
    p.add_argument("--max-assets", type=int, default=100, help="Maximum assets inspected (1–500)")
    p.add_argument("--fail-on-findings", action="store_true", help="Exit 1 for old details, uncertainty or uninspected assets")
    p = sub.add_parser("rebuild-plan", help="Preview regeneration from explicitly mapped, static local sources")
    p.add_argument("--root", required=True)
    p.add_argument("--changes", required=True, help="Changes JSON or UTF-8 CSV exported from a spreadsheet")
    p.add_argument("--source-map", required=True)
    p.add_argument("--out", required=True)
    for name in ("rebuild", "verify-rebuild"):
        p = sub.add_parser(name)
        p.add_argument("--plan", required=True)
        p.add_argument("--out", required=True)
        if name == "rebuild":
            p.add_argument("--chromium", help="Optional installed Chromium executable")
    p = sub.add_parser("bundle", help="Verify and package a source patch set for handoff")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True, help="Existing verified delivery directory")
    p.add_argument("--zip", required=True, help="New ZIP outside the source and delivery")
    p = sub.add_parser("verify-bundle", help="Check ZIP integrity without extracting or accessing source assets")
    p.add_argument("--zip", required=True)
    p = sub.add_parser("doctor", help="Check local prerequisites without installing anything")
    p.add_argument("--workflow", choices=["source", "images", "pdf", "rebuild"], default="source")
    p.add_argument("--chromium", help="Existing Chromium executable")
    p = sub.add_parser("check-changes", help="Validate a JSON/CSV brief before selecting assets")
    p.add_argument("--changes", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("inventory", help="Export a read-only asset inventory")
    p.add_argument("--root", required=True)
    p.add_argument("--out", required=True)
    p = sub.add_parser("summarize", help="Create a client summary from a verified delivery")
    p.add_argument("--plan", required=True)
    p.add_argument("--delivery", required=True)
    p.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command in {"doctor", "check-changes", "inventory", "summarize"}:
            from campaign_workflow import run
            return run(args)
        if args.command in {"bundle", "verify-bundle"}:
            from campaign_bundle import bundle_patch_set, verify_bundle
            if args.command == "bundle":
                archive = bundle_patch_set(read_json(args.plan), args.out, args.zip)
                print(f"BUNDLE_WRITTEN_REVIEW_REQUIRED: {archive}; changed source files only")
            else:
                print(verify_bundle(args.zip))
            return 0
        if args.command in {"rebuild-plan", "rebuild", "verify-rebuild"}:
            from campaign_rebuild import write_plan, rebuild, verify_rebuild
            if args.command == "rebuild-plan":
                root = Path(args.root).resolve(strict=True)
                if not root.is_dir():
                    raise PatchError("Campaign root must be a directory")
                plan = write_plan(root, read_changes(args.changes), read_json(args.source_map), args.out)
                print(f"{plan['status']}: {len(plan['exports'])} mapped exports; preview {Path(args.out).absolute() / 'preview.html'}")
                return 2 if plan["errors"] else 0
            plan = read_json(args.plan)
            if args.command == "rebuild":
                result = rebuild(plan, args.out, args.chromium)
                print(f"{result['status']}: {Path(args.out).absolute() / 'report.html'}; originals untouched")
                return 0 if result["passed"] else 1
            result = verify_rebuild(plan, args.out)
            print(result)
            return 0 if result == "VERIFIED_REBUILD_BYTES_REVIEW_REQUIRED" else 1
        if args.command == "audit":
            from campaign_audit import audit
            root = Path(args.root).resolve(strict=True)
            if not root.is_dir():
                raise PatchError("Campaign root must be a directory")
            report = audit(root, read_changes(args.changes), args.out,
                           read_json(args.source_map) if args.source_map else None,
                           args.max_pages, args.max_assets)
            print(f"{report['status']}: {report['old_findings']} old-detail candidates; review {Path(args.out).absolute() / 'audit.html'}")
            return 1 if args.fail_on_findings and report["needs_attention"] else 0
        if args.command == "plan":
            root = Path(args.root).resolve(strict=True)
            if not root.is_dir():
                raise PatchError("Campaign root must be a directory")
            out = external_destination(root, args.out)
            plan = build_plan(root, read_changes(args.changes))
            stage = Path(tempfile.mkdtemp(prefix=".campaign-review-", dir=out.parent))
            try:
                write_json(stage / "plan.json", plan)
                (stage / "review.html").write_bytes(render_review(plan).encode("utf-8"))
                stage.rename(out)
            except BaseException:
                shutil.rmtree(stage, ignore_errors=True)
                raise
            print(f"{plan['status']}: {len(plan['edits'])} files, {sum(plan['counts'].values())} replacements; review {out / 'review.html'}")
            return 2 if plan["status"] == "BLOCKED" else 0
        plan = read_json(args.plan)
        if args.command == "apply":
            out = apply_plan(plan, args.out)
            print(f"PATCH_SET_WRITTEN: {out}; originals untouched. Run verify next.")
        else:
            print(verify_plan(plan, args.out))
        return 0
    except (ValueError, OSError, KeyError, TypeError, ET.ParseError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
