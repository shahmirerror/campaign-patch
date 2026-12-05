"""Literal HyperFrames source revisions and local sampled video checks.

Rendering executes trusted project JavaScript through an explicitly selected CLI.
This adapter is not a sandbox, a video retoucher, or a full timeline certification.
"""
from __future__ import annotations

import copy
import difflib
import html
from html.parser import HTMLParser
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from campaign_patch import (VERSION, MAX_BYTES, PatchError, MarkupPatch, active_rules, digest,
                            external_destination, inventory, load_rules, read_json,
                            replace_text, source_path, write_json)
from campaign_audit import ocr_page

SCHEMA = "campaign-patch-video/1"
CLI_VERSION = "0.10.15"
MAX_PROJECT_BYTES = 100 * 1024 * 1024


class VideoMarkup(MarkupPatch):
    """Reuse exact byte-span edits, allowing visible text inside scene templates."""
    def patch_attributes(self, tag):
        raw = self.get_starttag_text()
        if tag in {"script", "style"}:
            return
        tag_end = re.match(r"<[^\s/>]+", raw).end()
        pattern = r'''([^\s/>=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?'''
        for match in re.finditer(pattern, raw[tag_end:]):
            if match[1].lower() not in {"data-composition-variables", "data-variable-values"}:
                continue
            if match[2] is None and match[3] is None:
                raise PatchError("HyperFrames variable JSON attributes must be quoted")
            group = 2 if match[2] is not None else 3
            original = html.unescape(match[group])
            value = json.loads(original)
            if match[1].lower() == "data-composition-variables":
                if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
                    raise PatchError("Composition variables must be a JSON array of objects")
                for item in value:
                    if item.get("type") == "string" and isinstance(item.get("default"), str):
                        item["default"] = replace_text(item["default"], self.rules, self.counts)
            else:
                if not isinstance(value, dict):
                    raise PatchError("Per-mount variable values must be a JSON object")
                for key, item in value.items():
                    if isinstance(item, str):
                        value[key] = replace_text(item, self.rules, self.counts)
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            if value != json.loads(original):
                start = self.position() + tag_end + match.start(group)
                self.spans.append((start, self.position() + tag_end + match.end(group), html.escape(encoded, quote=True)))

    def handle_data(self, data):
        if any(t in {"script", "style", "head"} for t in self.stack):
            return
        updated = replace_text(data, self.rules, self.counts)
        if updated != data:
            start = self.position()
            self.spans.append((start, start + len(data), html.escape(updated, quote=False)))


def patch_html(text, rules):
    parser = VideoMarkup(text, rules, {})
    parser.feed(text)
    parser.close()
    return parser.result(), parser.counts


class ProjectHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.roots, self.scenes = [], []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "data-composition-src" in attrs:
            self.scenes.append(attrs["data-composition-src"])
        elif "data-composition-id" in attrs and "data-duration" in attrs:
            self.roots.append(attrs)

    handle_startendtag = handle_starttag


def mounted_files(root, records):
    available = {r["path"] for r in records if r["status"] != "excluded"}
    pending, seen, metadata = ["index.html"], set(), None
    while pending:
        rel = pending.pop()
        if rel in seen:
            continue
        if rel not in available or Path(rel).suffix.lower() not in {".html", ".htm"}:
            raise PatchError(f"Mounted composition must be a local, included HTML file: {rel}")
        path = source_path(root, rel)
        raw = path.read_bytes()
        if len(raw) > MAX_BYTES or b"\0" in raw:
            raise PatchError(f"Composition must be UTF-8 text within 5 MiB: {rel}")
        parser = ProjectHTML()
        parser.feed(raw.decode("utf-8-sig"))
        if rel == "index.html":
            if len(parser.roots) != 1:
                raise PatchError("index.html needs one root composition with duration and dimensions")
            attrs = parser.roots[0]
            try:
                width, height = int(attrs["data-width"]), int(attrs["data-height"])
                duration = float(attrs["data-duration"])
                fps = int(attrs.get("data-fps", "30"))
            except (KeyError, ValueError) as exc:
                raise PatchError("Root dimensions/fps must be integers and duration numeric") from exc
            if not (2 <= width <= 1920 and 2 <= height <= 1920 and width % 2 == height % 2 == 0
                    and math.isfinite(duration) and 0 < duration <= 60 and 1 <= fps <= 60 and 1 <= duration * fps <= 1800):
                raise PatchError("Video limits: even dimensions 2–1920px, 1–60fps, duration up to 60s/1800 frames")
            metadata = {"width": width, "height": height, "duration": duration, "fps": fps}
        seen.add(rel)
        pending.extend(parser.scenes)
    return sorted(seen), metadata


def load_samples(document, rules, duration):
    if not isinstance(document, dict) or set(document) != {"samples"}:
        raise PatchError('Samples document must contain only "samples"')
    samples = document["samples"]
    if not isinstance(samples, list) or not 1 <= len(samples) <= 12:
        raise PatchError("Provide 1–12 explicit sample times and expected rule IDs")
    ids, covered, times = {r["id"] for r in rules}, set(), set()
    for sample in samples:
        if not isinstance(sample, dict) or set(sample) != {"at", "rules"}:
            raise PatchError("Each sample needs only at and rules")
        at, selected = sample["at"], sample["rules"]
        if type(at) not in {int, float} or not math.isfinite(at) or not 0 <= at < duration or at in times:
            raise PatchError("Sample times must be unique finite seconds within the video")
        if not isinstance(selected, list) or not selected or any(not isinstance(v, str) or v not in ids for v in selected) or len(set(selected)) != len(selected):
            raise PatchError("Sample rules must be unique known change IDs")
        covered.update(selected)
        times.add(at)
    if covered != ids:
        raise PatchError("Every requested change needs at least one explicit review sample")
    return sorted(samples, key=lambda s: s["at"])


def build_plan(root, rules, samples_document):
    if any(r["scope"] != "text" for r in rules):
        raise PatchError("Video revisions support text changes only; URLs/media/timing remain unchanged")
    records = inventory(root)
    total = 0
    for record in records:
        if record["status"] == "excluded":
            continue
        path = source_path(root, record["path"])
        total += path.stat().st_size
        if total > MAX_PROJECT_BYTES:
            raise PatchError("Included HyperFrames project exceeds 100 MiB")
        record["sha256"] = digest(path.read_bytes())
    mounted, metadata = mounted_files(root, records)
    samples = load_samples(samples_document, rules, metadata["duration"])
    edits, errors, counts = [], [], {r["id"]: 0 for r in rules}
    for rel in mounted:
        raw = source_path(root, rel).read_bytes()
        text = raw.decode("utf-8")
        after, matches = patch_html(text, active_rules(rules, rel, "text"))
        for key, value in matches.items():
            counts[key] += value
        if text != after:
            edits.append({"path": rel, "before_sha256": digest(raw), "after_sha256": digest(after.encode()),
                          "after_text": after, "counts": matches,
                          "diff": "".join(difflib.unified_diff(text.splitlines(True), after.splitlines(True), fromfile=rel, tofile=rel+" (revised)"))})
    for rule in rules:
        if not counts[rule["id"]]:
            errors.append(f'{rule["id"]}: no supported literal source match in mounted compositions')
        elif "expected_matches" in rule and counts[rule["id"]] != rule["expected_matches"]:
            errors.append(f'{rule["id"]}: expected {rule["expected_matches"]}, found {counts[rule["id"]]} source matches')
    return {"schema": SCHEMA, "version": VERSION, "root": str(root), "rules": rules,
            "samples_document": samples_document, "samples": samples, "metadata": metadata,
            "mounted_files": mounted, "inventory": records, "edits": edits, "counts": counts,
            "errors": errors, "status": "BLOCKED" if errors else "READY_VIDEO_REVISION"}


def review_html(plan):
    esc = lambda v: html.escape(str(v), quote=True)
    diffs = "".join(f'<h2>{esc(e["path"])}</h2><pre>{esc(e["diff"])}</pre>' for e in plan["edits"])
    return f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Video revision plan</title><body style="font:17px/1.6 system-ui;max-width:1000px;margin:40px auto;padding:24px;overflow-wrap:anywhere"><h1>Revise the source. Keep the timeline.</h1><p>{esc(plan["status"])}</p><p>Source text/declared string variables only. Rendering executes project JavaScript through HyperFrames: use trusted projects. Sources stay untouched. No publication.</p><p>Original geometry and timing: {esc(plan["metadata"])}</p><p>Review samples: {esc(plan["samples"])}</p><p>{esc(plan["errors"])}</p><style>pre{{white-space:pre-wrap;overflow-wrap:anywhere}}</style>{diffs}</body></html>'


def write_plan(root, rules, samples, out):
    out = external_destination(root, out)
    plan = build_plan(root, rules, samples)
    stage = Path(tempfile.mkdtemp(prefix=".campaign-video-plan-", dir=out.parent))
    try:
        write_json(stage / "video-plan.json", plan)
        (stage / "review.html").write_text(review_html(plan), encoding="utf-8")
        if out.exists():
            raise PatchError("Output appeared; refusing overwrite")
        stage.rename(out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return plan


def validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("schema") != SCHEMA:
        raise PatchError("Unsupported video revision plan")
    root = Path(plan["root"]).resolve(strict=True)
    rules = load_rules({"changes": copy.deepcopy(plan["rules"])})
    if build_plan(root, rules, plan["samples_document"]) != plan:
        raise PatchError("Video plan is stale or modified; generate a new plan")
    if plan["errors"]:
        raise PatchError("Video revision plan is BLOCKED")
    return root


def copy_project(root, destination, plan, revised):
    destination.mkdir()
    edits = {e["path"]: e for e in plan["edits"]} if revised else {}
    for record in plan["inventory"]:
        if record["status"] == "excluded":
            continue
        rel = record["path"]
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        data = edits[rel]["after_text"].encode() if rel in edits else source_path(root, rel).read_bytes()
        target.write_bytes(data)


def run(argv, cwd=None, env=None, timeout=900, log=None):
    try:
        if log:
            with log.open("w", encoding="utf-8") as stream:
                result = subprocess.run(argv, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                        timeout=timeout, shell=False)
            output = log.read_text(encoding="utf-8", errors="replace")
        else:
            result = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=timeout, shell=False)
            output = result.stdout
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PatchError(f"Local video tool failed or timed out: {exc}") from exc
    if result.returncode:
        detail = output if log else output+result.stderr
        raise PatchError(f"Local video tool failed ({Path(str(argv[0])).name}): {detail[-3000:]}")
    return output


def probe(path):
    value = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)], timeout=60))
    videos = [s for s in value["streams"] if s["codec_type"] == "video"]
    if len(videos) != 1:
        raise PatchError("Expected one video stream")
    stream = videos[0]
    rate = stream["avg_frame_rate"].split("/")
    return {"width": stream["width"], "height": stream["height"], "fps": float(rate[0])/float(rate[1]),
            "duration": float(value["format"]["duration"]),
            "audio_streams": sum(s["codec_type"] == "audio" for s in value["streams"])}


def frame(video, at, destination):
    run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-ss", str(at),
         "-frames:v", "1", "-threads", "1", str(destination)], timeout=60)
    if not destination.is_file():
        raise PatchError(f"No decoded frame at {at}s")


def sample_check(preview, sample, rules):
    ocr = ocr_page(preview, rules, None)
    found = {f["rule_id"] for f in ocr["findings"] if f["kind"] == "new" and not f["uncertain"]}
    missing = sorted(set(sample["rules"]) - found)
    old = [f for f in ocr["findings"] if f["kind"] == "old"]
    return {"passed": not missing and not old, "missing_new_values": missing, "old_candidates": old, "ocr": ocr}


def plan_hash(plan):
    return digest(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode())


def file_hashes(out):
    return {p.relative_to(out).as_posix(): digest(p.read_bytes()) for p in sorted(out.rglob("*")) if p.is_file() and p != out/"receipt.json"}


def report_html(receipt):
    esc = lambda v: html.escape(str(v), quote=True)
    cards = "".join(f'<article><h2>{s["at"]} seconds</h2><p>{"Requested sample checks passed; visual review required" if s["checks"]["passed"] else "Sample needs attention"}</p><div class="pair"><figure><img src="{esc(s["before"])}" alt="Original video frame"><figcaption>Original rendered project</figcaption></figure><figure><img src="{esc(s["after"])}" alt="Revised video frame"><figcaption>Revised rendered project</figcaption></figure></div><p>Expected fields: {esc(s["rules"])} · missing: {esc(s["checks"]["missing_new_values"])} · old candidates: {len(s["checks"]["old_candidates"])} · OCR coverage: {esc(s["checks"]["ocr"]["coverage"])}</p></article>' for s in receipt["samples"])
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Campaign Patch video review</title><style>body{{margin:0;background:#f4f3ef;color:#17201d;font:16px/1.6 system-ui}}main{{max-width:1120px;margin:auto;padding:32px 24px}}h1{{font-size:clamp(36px,6vw,64px);line-height:1.1}}p{{overflow-wrap:anywhere}}article{{background:white;border:1px solid #ddd;padding:20px;margin:24px 0}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}figure{{margin:0}}img,video{{width:100%;height:auto}}@media(max-width:600px){{.pair{{grid-template-columns:1fr}}main{{padding:24px 16px}}}}</style><body><main><p>CAMPAIGN PATCH / {esc(VERSION)} / HYPERFRAMES</p><h1>New campaign details.<br>Same source timeline.</h1><p>{esc(receipt["status"])}</p><p>Rendered with HyperFrames {esc(receipt["hyperframes_version"])}. Originals untouched. No publication.</p><div class="pair"><div><h2>Original render</h2><video controls preload="metadata" poster="{esc(receipt["samples"][0]["before"])}" src="original.mp4"></video></div><div><h2>Revised render</h2><video controls preload="metadata" poster="{esc(receipt["samples"][0]["after"])}" src="revised.mp4"></video></div></div><p>Geometry, fps, duration and audio stream count match: {esc(receipt["metadata_match"])}</p>{cards}<h2>Review the whole video</h2><p>Only {len(receipt["samples"])} explicitly selected times were checked with OCR. These samples cannot establish that every frame is current. Watch both videos for clipping, motion, transitions and audio. Narration is not transcribed or revised. HyperFrames checks are retained from rendering; verification does not independently rerun them.</p><details><summary>HyperFrames checks and output metadata</summary><pre style="white-space:pre-wrap;overflow-wrap:anywhere">{esc(json.dumps(receipt["tool_checks"],ensure_ascii=False,indent=2))}\n{esc(receipt["output_metadata"])}</pre></details></main></body></html>'''


def metadata_matches(before, after, expected):
    return all(v["width"] == expected["width"] and v["height"] == expected["height"]
               and abs(v["fps"]-expected["fps"]) < .01 and abs(v["duration"]-expected["duration"]) <= 1/expected["fps"]+.01
               for v in (before, after)) and before["audio_streams"] == after["audio_streams"]


def tool_check_passed(check):
    return (check.get("ok") is True and check.get("browserSkipped") is False
            and all(check.get(k, {}).get("ok") is True for k in ("lint", "runtime", "layout", "contrast")))


def render(plan, out, executable, chromium=None):
    root = validate_plan(plan)
    out = external_destination(root, out)
    for tool in ("ffmpeg", "ffprobe", "tesseract"):
        if not shutil.which(tool):
            raise PatchError(f"Video rendering/checks require {tool} on PATH")
    executable = str(Path(executable).resolve(strict=True))
    env = {**os.environ, "HYPERFRAMES_NO_TELEMETRY": "1", "DO_NOT_TRACK": "1"}
    if chromium:
        env["HYPERFRAMES_BROWSER_PATH"] = str(Path(chromium).resolve(strict=True))
    version = run([executable, "--version"], env=env, timeout=60).strip()
    if version != CLI_VERSION:
        raise PatchError(f"This adapter is tested with HyperFrames {CLI_VERSION}; supplied CLI reports {version}")
    stage = Path(tempfile.mkdtemp(prefix=".campaign-video-", dir=out.parent))
    try:
        with tempfile.TemporaryDirectory(prefix="campaign-hyperframes-") as temporary:
            work = Path(temporary)
            original, revised = work/"original", work/"revised"
            copy_project(root, original, plan, False)
            copy_project(root, revised, plan, True)
            tool_checks = {}
            (stage/"logs").mkdir()
            for label, project in (("original", original), ("revised", revised)):
                check = run([executable, "check", str(project), "--json"], env=env, cwd=work)
                parsed = json.loads(check)
                if not tool_check_passed(parsed):
                    raise PatchError(f"HyperFrames checks did not pass for {label}")
                # CLI findings may contain transient absolute paths; retain them locally.
                tool_checks[label] = json.loads(json.dumps(parsed).replace(str(project), label+"-project"))
                run([executable, "render", str(project), "--output", str(stage/(label+".mp4")),
                     "--quality", "looks", "--workers", "1", "--strict", "--no-wait",
                     "--no-browser-gpu", "--low-memory-mode", "--protocol-timeout", "30000",
                     "--player-ready-timeout", "15000"], cwd=work, env=env,
                    log=stage/"logs"/(label+".txt"))
            # Ship the complete clean revised source, without renderer-generated state.
            copy_project(root, stage/"project", plan, True)
        before, after = probe(stage/"original.mp4"), probe(stage/"revised.mp4")
        matched = metadata_matches(before, after, plan["metadata"])
        (stage/"frames").mkdir()
        samples = []
        for index, sample in enumerate(plan["samples"], 1):
            old, new = f"frames/{index:04d}-before.png", f"frames/{index:04d}-after.png"
            frame(stage/"original.mp4", sample["at"], stage/old)
            frame(stage/"revised.mp4", sample["at"], stage/new)
            samples.append({**sample, "before": old, "after": new, "checks": sample_check(stage/new, sample, plan["rules"])})
        validate_plan(plan)
        passed = matched and all(s["checks"]["passed"] for s in samples)
        receipt = {"schema": SCHEMA, "plan_sha256": plan_hash(plan), "hyperframes_version": version,
                   "metadata_match": matched, "output_metadata": {"original": before, "revised": after},
                   "tool_checks": tool_checks, "samples": samples, "passed": passed,
                   "status": "VIDEO_CHECKS_PASSED_REVIEW_REQUIRED" if passed else "VIDEO_CHECKS_NEED_ATTENTION"}
        (stage/"report.html").write_text(report_html(receipt), encoding="utf-8")
        receipt["files"] = file_hashes(stage)
        write_json(stage/"receipt.json", receipt)
        if out.exists():
            raise PatchError("Output appeared; refusing overwrite")
        stage.rename(out)
        return receipt
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def verify(plan, out):
    validate_plan(plan)
    out = Path(out).absolute()
    if out.is_symlink() or not out.is_dir() or any(p.is_symlink() for p in out.rglob("*")):
        raise PatchError("Video output must be a regular directory without symlinks")
    receipt = read_json(out/"receipt.json")
    if receipt["schema"] != SCHEMA or receipt["plan_sha256"] != plan_hash(plan):
        raise PatchError("Video receipt does not match plan")
    if set(receipt["tool_checks"]) != {"original", "revised"} or receipt["hyperframes_version"] != CLI_VERSION:
        raise PatchError("Video receipt is missing the pinned original/revised tool checks")
    expected = {"original.mp4", "revised.mp4", "report.html", "logs/original.txt", "logs/revised.txt"}
    expected.update("project/"+r["path"] for r in plan["inventory"] if r["status"] != "excluded")
    if len(receipt["samples"]) != len(plan["samples"]):
        raise PatchError("Video sample count does not match plan")
    for i, (sample, recorded) in enumerate(zip(plan["samples"], receipt["samples"]), 1):
        fields = {**sample, "before":f"frames/{i:04d}-before.png", "after":f"frames/{i:04d}-after.png"}
        if any(recorded.get(k) != v for k, v in fields.items()):
            raise PatchError("Video sample paths/times/rules do not match plan")
        expected.update((fields["before"], fields["after"]))
    actual = file_hashes(out)
    if set(actual) != expected or actual != receipt["files"] or (out/"report.html").read_text(encoding="utf-8") != report_html(receipt):
        raise PatchError("Video output files or report are missing, extra or modified")
    edits = {e["path"]:e["after_sha256"] for e in plan["edits"]}
    for record in plan["inventory"]:
        if record["status"] != "excluded" and actual["project/"+record["path"]] != edits.get(record["path"], record["sha256"]):
            raise PatchError("Revised project bytes do not match planned edits")
    passed = metadata_matches(probe(out/"original.mp4"), probe(out/"revised.mp4"), plan["metadata"])
    passed = passed and all(tool_check_passed(v) for v in receipt["tool_checks"].values())
    with tempfile.TemporaryDirectory(prefix="campaign-verify-video-") as temporary:
        for index, sample in enumerate(plan["samples"]):
            image = Path(temporary)/f"{index}.png"
            frame(out/"revised.mp4", sample["at"], image)
            passed = sample_check(image, sample, plan["rules"])["passed"] and passed
    return "VERIFIED_VIDEO_BYTES_REVIEW_REQUIRED" if passed else "VIDEO_NEEDS_ATTENTION"
