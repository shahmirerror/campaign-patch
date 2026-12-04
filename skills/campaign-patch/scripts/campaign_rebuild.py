"""Static mapped-source regeneration. Originals remain read-only; publication is separate."""
from __future__ import annotations

import base64
from html.parser import HTMLParser
import html
import json
import math
from pathlib import Path
import re
import shutil
import struct
import tempfile
import xml.etree.ElementTree as ET

from campaign_patch import (VERSION, MAX_BYTES, PatchError, active_rules, digest, external_destination,
                            inventory, load_rules, read_json, source_path, write_json)
from campaign_audit import load_source_map, ocr_page, run_tool, source_findings

SCHEMA = "campaign-patch-rebuild/1"
MAX_EXPORTS = 10
CSP = "default-src 'none'; script-src 'none'; img-src data:; style-src 'unsafe-inline'; font-src 'none'; base-uri 'none'; form-action 'none'"


def png_dimensions(path):
    data = path.read_bytes()
    if len(data) < 33 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise PatchError("Original/output PNG has no valid PNG dimension header")
    width, height = struct.unpack(">II", data[16:24])
    if not 1 <= width <= 8192 or not 1 <= height <= 8192 or width * height > 32_000_000:
        raise PatchError("PNG dimensions exceed the 8192px/32-megapixel render limit")
    return {"width": width, "height": height, "pages": 1}


def pdf_dimensions(path):
    tool = shutil.which("pdfinfo")
    if not tool:
        raise PatchError("PDF regeneration requires pdfinfo and pdftoppm on PATH")
    value = run_tool([tool, str(path)])
    size = re.search(r"^Page size:\s+([\d.]+) x ([\d.]+) pts", value, re.M)
    pages = re.search(r"^Pages:\s+(\d+)", value, re.M)
    rotation = re.search(r"^Page rot:\s+(-?\d+)", value, re.M)
    if not size or not pages or (rotation and int(rotation[1]) != 0):
        raise PatchError("PDF must have readable, unrotated page dimensions")
    width_pt, height_pt = map(float, size.groups())
    width, height = round(width_pt * 96 / 72), round(height_pt * 96 / 72)
    if not all(math.isfinite(v) and 0 < v <= 6144 for v in (width_pt, height_pt)) or width * height > 32_000_000:
        raise PatchError("PDF dimensions exceed the render limit")
    return {"width": width, "height": height, "width_pt": width_pt, "height_pt": height_pt, "pages": int(pages[1])}


def dimensions(path):
    return png_dimensions(path) if path.suffix.lower() == ".png" else pdf_dimensions(path)


def raster_data(value):
    match = re.fullmatch(r"data:image/(png|jpeg|gif|webp);base64,([A-Za-z0-9+/=\s]+)", value, re.I)
    if not match:
        raise PatchError("Only inline base64 PNG/JPEG/GIF/WebP images are supported; external resources are not loaded")
    try:
        decoded = base64.b64decode(re.sub(r"\s+", "", match[2]), validate=True)
    except ValueError as exc:
        raise PatchError("Invalid inline image data") from exc
    if not decoded or len(decoded) > MAX_BYTES:
        raise PatchError("Inline image is empty or larger than 5 MiB")


def static_css(css):
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    if "\\" in css or re.search(r"@(?:import|font-face|page)\b", css, re.I):
        raise PatchError("CSS escapes, imports, web fonts and @page rules are outside static rebuild support")
    for match in re.finditer(r"url\(\s*(['\"]?)(.*?)\1\s*\)", css, re.I | re.S):
        value = match[2].strip()
        if not value.startswith("#"):
            raster_data(value)


class StaticTemplate(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_style = False

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "iframe", "frame", "object", "embed", "applet", "base", "link", "form", "audio", "video", "canvas", "foreignobject", "animate", "animatetransform", "set"}:
            raise PatchError(f"Unsupported active/external template element: {tag}")
        self.in_style = tag == "style"
        for key, value in attrs:
            key, value = key.lower(), value or ""
            if key.startswith("on") or key in {"srcdoc", "srcset", "ping"}:
                raise PatchError(f"Unsupported active template attribute: {key}")
            if tag == "meta" and key == "http-equiv":
                raise PatchError("Template HTTP-equivalent metadata is not supported")
            if key == "style":
                static_css(value)
            if key in {"fill", "stroke", "filter", "clip-path", "mask", "cursor"}:
                static_css(value)
            if key in {"src", "href", "xlink:href"}:
                if tag == "a" and key == "href" and re.match(r"\s*(?:javascript|data|file|vbscript):", value, re.I):
                    raise PatchError("Active/data/local-file hyperlinks are not supported")
                if value.startswith("#") or (tag == "a" and key == "href"):
                    continue
                raster_data(value)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.in_style = False

    def handle_endtag(self, tag):
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        if self.in_style:
            static_css(data)


def template_text(path, target):
    data = path.read_bytes()
    if len(data) > MAX_BYTES or b"\x00" in data:
        raise PatchError("Template must be UTF-8 text no larger than 5 MiB")
    text = data.decode("utf-8-sig")
    if re.search(r"<!ENTITY|<!DOCTYPE\s+svg", text, re.I):
        raise PatchError("Custom XML entities and SVG document types are not supported")
    if path.suffix.lower() == ".svg":
        tree = ET.fromstring(text)
        if tree.tag.split("}")[-1] != "svg":
            raise PatchError("SVG source must have an svg root")
        if tree.get("viewBox"):
            values = [float(v) for v in re.split(r"[\s,]+", tree.get("viewBox").strip())]
            if len(values) != 4:
                raise PatchError("SVG viewBox needs four numbers")
            width, height = values[2:]
        else:
            width = float(re.sub(r"px$", "", tree.get("width", "")))
            height = float(re.sub(r"px$", "", tree.get("height", "")))
        if not all(math.isfinite(v) and v > 0 for v in (width, height)) or abs(width / height - target["width"] / target["height"]) > .001:
            raise PatchError("SVG aspect ratio must match the original export; do not silently stretch the design")
    parser = StaticTemplate()
    parser.feed(text)
    parser.close()
    if path.suffix.lower() == ".svg":
        text = re.sub(r'^\s*<\?xml[^?]*\?>', '', text)
    return text


def build_plan(root, rules, mapping_document):
    records = inventory(root)
    mapping = load_source_map(mapping_document, root, records)
    if not 1 <= len(mapping) <= MAX_EXPORTS:
        raise PatchError("Rebuild plans need 1–10 explicit export-to-source mappings")
    exports, errors = [], []
    for asset, source in sorted(mapping.items()):
        entry = {"asset": asset, "source": source}
        exports.append(entry)
        try:
            asset_path, source_file = source_path(root, asset), source_path(root, source)
            pair = (source_file.suffix.lower(), asset_path.suffix.lower())
            if pair not in {(".svg", ".png"), (".html", ".png"), (".htm", ".png"), (".html", ".pdf"), (".htm", ".pdf")}:
                raise PatchError("Supported rebuilds are SVG → PNG and HTML → PNG/PDF only")
            if asset_path.stat().st_size > 25 * 1024 * 1024:
                raise PatchError("Original export exceeds the 25 MiB limit")
            target = dimensions(asset_path)
            if target["pages"] != 1:
                raise PatchError("Only single-page PDF exports can be regenerated")
            template_text(source_file, target)
            selected = active_rules(rules, asset, "text") + active_rules(rules, asset, "url")
            if not selected:
                raise PatchError("No requested changes target this export path")
            findings = source_findings(source_file, selected)["findings"]
            found_new = {f["rule_id"] for f in findings if f["kind"] == "new" and not f["uncertain"]}
            if any(f["kind"] == "old" for f in findings) or found_new != {r["id"] for r in selected}:
                raise PatchError("Mapped source must contain every requested new form and no recognized old forms")
            entry.update(asset_sha256=digest(asset_path.read_bytes()), source_sha256=digest(source_file.read_bytes()),
                         target=target, rule_ids=sorted(found_new))
        except (ValueError, OSError, ET.ParseError) as exc:
            entry["error"] = str(exc)
            errors.append(f"{asset}: {exc}")
    return {"schema": SCHEMA, "version": VERSION, "root": str(root), "rules": rules,
            "source_map": mapping_document, "inventory": records, "exports": exports,
            "errors": errors, "status": "BLOCKED" if errors else "READY_TO_REBUILD"}


def plan_html(plan):
    esc = lambda v: html.escape(str(v), quote=True)
    rows = "".join(f'<li><b>{esc(e["asset"])}</b> ← {esc(e["source"])} · {esc(e.get("target", e.get("error")))}</li>' for e in plan["exports"])
    errors = "".join(f"<li>{esc(e)}</li>" for e in plan["errors"])
    return f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Campaign Patch rebuild plan</title><body style="font:18px/1.6 system-ui;max-width:960px;margin:40px auto;padding:24px"><h1>Rebuild the forgotten exports</h1><p>{esc(plan["status"])}</p><ul>{rows}</ul><ul>{errors}</ul><p>Sources and original exports stay untouched. This plan authorizes no publication. Rebuilt files need visual review.</p></body></html>'


def write_plan(root, rules, mapping, out):
    out = external_destination(root, out)
    plan = build_plan(root, rules, mapping)
    stage = Path(tempfile.mkdtemp(prefix=".campaign-rebuild-plan-", dir=out.parent))
    try:
        write_json(stage / "rebuild-plan.json", plan)
        (stage / "preview.html").write_bytes(plan_html(plan).encode())
        if out.exists():
            raise PatchError("Output appeared during plan; refusing to overwrite")
        stage.rename(out)
    except BaseException:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    return plan


def validate_plan(plan):
    if not isinstance(plan, dict) or plan.get("schema") != SCHEMA:
        raise PatchError("Unsupported rebuild plan")
    root = Path(plan["root"]).resolve(strict=True)
    load_rules({"changes": plan["rules"]})
    expected = build_plan(root, plan["rules"], plan["source_map"])
    if plan != expected:
        raise PatchError("Rebuild plan is stale or modified; generate a new plan")
    if plan["errors"]:
        raise PatchError("Rebuild plan is BLOCKED: " + "; ".join(plan["errors"]))
    return root


LAYOUT_CHECK = r"""() => {
 const issues=[];
 const check=(r,e,text)=>{
   if(!r.width || !r.height)return;
   if(r.left < -1 || r.top < -1 || r.right > innerWidth+1 || r.bottom > innerHeight+1)
     issues.push({type:'text_outside_canvas',text:text.slice(0,100)});
   for(let p=e;p;p=p.parentElement){
     const s=getComputedStyle(p),b=p.getBoundingClientRect();
     const x=b.left+p.clientLeft,y=b.top+p.clientTop;
     if((['hidden','clip','scroll','auto'].includes(s.overflowX)&&(r.left<x-1||r.right>x+p.clientWidth+1)) ||
        (['hidden','clip','scroll','auto'].includes(s.overflowY)&&(r.top<y-1||r.bottom>y+p.clientHeight+1)))
       issues.push({type:'text_clipped_by_container',text:text.slice(0,100)});
   }
 };
 const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
 while(walker.nextNode()){
   const n=walker.currentNode,e=n.parentElement;
   if(!n.textContent.trim() || e.closest('svg,style,script,head,template'))continue;
   const s=getComputedStyle(e);if(s.visibility==='hidden'||s.display==='none'||s.opacity==='0')continue;
   const r=document.createRange();r.selectNodeContents(n);
   for(const b of r.getClientRects())check(b,e,n.textContent);
 }
 for(const e of document.querySelectorAll('svg text'))check(e.getBoundingClientRect(),e,e.textContent);
 if(document.documentElement.scrollWidth > innerWidth+1 || document.documentElement.scrollHeight > innerHeight+1)
   issues.push({type:'document_overflow'});
 return {issues:issues.slice(0,30),issue_count:issues.length,
         complex_svg_clipping:!!document.querySelector('[clip-path],[mask],clipPath,mask')};
}"""


def render_source(browser, source, target, out):
    context = browser.new_context(viewport={"width": target["width"], "height": target["height"]},
                                  device_scale_factor=1, java_script_enabled=False, offline=True, service_workers="block")
    blocked = []
    context.route("**/*", lambda route: (blocked.append(route.request.url), route.abort()))
    page = context.new_page()
    errors = []
    page.on("console", lambda msg: errors.append(msg.text[:500]) if msg.type == "error" else None)
    try:
        text = template_text(source, target)
        if source.suffix.lower() == ".svg":
            text = f'<html><style>html,body{{margin:0;width:100%;height:100%;overflow:hidden}}body>svg{{display:block;width:100%;height:100%}}</style><body>{text}</body></html>'
        page.emulate_media(media="print" if out.suffix.lower() == ".pdf" else "screen", reduced_motion="reduce")
        override = '<style>*{animation:none!important;transition:none!important}</style>'
        page.set_content(f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' + override + text, wait_until="load", timeout=30000)
        page.evaluate("() => document.fonts.ready")
        image_errors = page.locator("img").evaluate_all("els => Promise.all(els.map(e=>e.decode().then(()=>null,()=> 'Inline image failed to decode'))).then(v=>v.filter(Boolean))")
        layout = page.evaluate(LAYOUT_CHECK)
        if out.suffix.lower() == ".pdf":
            page.pdf(path=str(out), width=f'{target["width"]}px', height=f'{target["height"]}px',
                     print_background=True, margin={"top":"0", "right":"0", "bottom":"0", "left":"0"}, prefer_css_page_size=False)
        else:
            page.screenshot(path=str(out), full_page=False, animations="disabled")
        layout.update(blocked_requests=blocked, resource_errors=errors + image_errors)
        return layout
    finally:
        context.close()


def preview_image(path, destination):
    if path.suffix.lower() == ".png":
        shutil.copyfile(path, destination)
    else:
        tool = shutil.which("pdftoppm")
        if not tool:
            raise PatchError("PDF previews require pdftoppm")
        run_tool([tool, "-f", "1", "-l", "1", "-singlefile", "-scale-to", "1800", "-png", str(path), str(destination.with_suffix(""))])


def check_export(path, preview, entry, rules, layout):
    actual = dimensions(path)
    target = entry["target"]
    size_ok = actual["pages"] == 1 and actual["width"] == target["width"] and actual["height"] == target["height"]
    if path.suffix.lower() == ".pdf":
        size_ok = size_ok and abs(actual["width_pt"] - target["width_pt"]) < .02 and abs(actual["height_pt"] - target["height_pt"]) < .02
    selected = [r for r in rules if r["id"] in entry["rule_ids"]]
    # URLs are checked in source text, not treated as visible raster text.
    visible = [r for r in selected if r["scope"] == "text"]
    page = ocr_page(preview, visible, None)
    found = {f["rule_id"] for f in page["findings"] if f["kind"] == "new" and not f["uncertain"]}
    old = [f for f in page["findings"] if f["kind"] == "old"]
    missing = sorted({r["id"] for r in visible} - found)
    passed = size_ok and not old and not missing and not layout["issue_count"] and not layout["blocked_requests"] and not layout["resource_errors"]
    return {"passed": bool(passed), "dimensions_match": size_ok, "dimensions": actual,
            "missing_new_values": missing, "old_candidates": old, "ocr": page, "layout": layout}


def report_html(receipt):
    esc = lambda v: html.escape(str(v), quote=True)
    cards = []
    for item in receipt["exports"]:
        c = item["checks"]
        cards.append(f'<article><h2>{esc(item["asset"])}</h2><p>Source: {esc(item["source"])} · {"Automated checks passed; visual review required" if c["passed"] else "Checks need attention"}</p><div class="pair"><figure><img src="{esc(item["before_preview"])}" alt="Original export"><figcaption>Original export</figcaption></figure><figure><img src="{esc(item["after_preview"])}" alt="Rebuilt export"><figcaption>Rebuilt separately</figcaption></figure></div><p>Dimensions match: {esc(c["dimensions_match"])} · old candidates: {len(c["old_candidates"])} · missing new values: {esc(c["missing_new_values"])}</p><p>Layout findings: {c["layout"]["issue_count"]} · OCR-wide coverage: {esc(c["ocr"]["coverage"])}</p><details><summary>Inspection details</summary><pre>{esc(json.dumps(c,ensure_ascii=False,indent=2))}</pre></details></article>')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Campaign Patch rebuild review</title><style>body{{margin:0;background:#f4f3ef;color:#17201d;font:16px/1.6 system-ui}}main{{max-width:1120px;margin:auto;padding:40px 24px}}header{{border-top:8px solid #26634d;padding-top:24px}}h1{{font-size:clamp(36px,6vw,66px);line-height:1.1}}h2,p,pre{{overflow-wrap:anywhere}}article{{background:white;border:1px solid #d4d9d3;padding:24px;margin:24px 0}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:20px}}figure{{margin:0}}img{{width:100%;height:auto;border:1px solid #ddd;box-sizing:border-box}}figcaption{{padding:10px 0}}pre{{white-space:pre-wrap;font:13px/1.5 monospace}}@media(max-width:600px){{main{{padding:24px 16px}}article{{padding:16px}}.pair{{grid-template-columns:1fr}}}}</style><body><main><header><p>CAMPAIGN PATCH / {esc(VERSION)} / SOURCE-LINKED REBUILD</p><h1>The forgotten export.<br>Rebuilt and checked.</h1><p>{esc(receipt["status"])}</p><p>{len(receipt["exports"])} exports · originals untouched · no publication</p></header>{''.join(cards)}<footer><h2>Review still required</h2><p>OCR and text bounds are limited checks. Fonts, masks, brand fidelity, all wording and visual quality still need inspection. PDF previews show page 1; any extra generated pages fail the dimension/page-count check. Native design projects and finished video are outside this workflow.</p></footer></main></body></html>'''


def rebuild(plan, out, chromium=None):
    root = validate_plan(plan)
    out = external_destination(root, out)
    if not shutil.which("tesseract") or any(e["asset"].lower().endswith(".pdf") for e in plan["exports"]) and not shutil.which("pdftoppm"):
        raise PatchError("Rebuild verification needs Tesseract, and PDF exports also need pdftoppm")
    try:
        from playwright.sync_api import sync_playwright, Error
    except ImportError as exc:
        raise PatchError("Regeneration requires optional Playwright and its Chromium browser") from exc
    stage = Path(tempfile.mkdtemp(prefix=".campaign-rebuild-", dir=out.parent))
    (stage / "previews").mkdir()
    try:
        entries = []
        with sync_playwright() as p:
            options = {"headless": True}
            if chromium:
                options["executable_path"] = chromium
            browser = p.chromium.launch(**options)
            try:
                for index, entry in enumerate(plan["exports"], 1):
                    output = "rebuilt/" + entry["asset"]
                    target = stage / output
                    target.parent.mkdir(parents=True, exist_ok=True)
                    before = f"previews/{index:04d}-before.png"
                    after = f"previews/{index:04d}-after.png"
                    preview_image(source_path(root, entry["asset"]), stage / before)
                    layout = render_source(browser, source_path(root, entry["source"]), entry["target"], target)
                    preview_image(target, stage / after)
                    checks = check_export(target, stage / after, entry, plan["rules"], layout)
                    entries.append({"asset": entry["asset"], "source": entry["source"], "output": output,
                                    "before_preview": before, "after_preview": after, "checks": checks})
            finally:
                browser.close()
        validate_plan(plan)
        passed = all(e["checks"]["passed"] for e in entries)
        receipt = {"schema": SCHEMA, "plan_sha256": digest(json.dumps(plan, sort_keys=True,ensure_ascii=False).encode()),
                   "exports": entries, "passed": passed,
                   "status": "REBUILD_CHECKS_PASSED_REVIEW_REQUIRED" if passed else "REBUILD_CHECKS_NEED_ATTENTION"}
        (stage / "report.html").write_bytes(report_html(receipt).encode())
        receipt["files"] = {f.relative_to(stage).as_posix(): digest(f.read_bytes()) for f in sorted(stage.rglob("*")) if f.is_file()}
        write_json(stage / "receipt.json", receipt)
        if out.exists():
            raise PatchError("Output appeared during rebuild; refusing to overwrite")
        stage.rename(out)
        return receipt
    except BaseException as exc:
        shutil.rmtree(stage, ignore_errors=True)
        if isinstance(exc, Error):
            raise PatchError(f"Chromium regeneration failed: {exc}") from exc
        raise


def verify_rebuild(plan, out):
    validate_plan(plan)
    out = Path(out).absolute()
    if out.is_symlink() or not out.is_dir():
        raise PatchError("Rebuild output must be a regular directory")
    for path in out.rglob("*"):
        if path.is_symlink():
            raise PatchError("Symlinks are not allowed in rebuild output")
    receipt = read_json(out / "receipt.json")
    expected_hash = digest(json.dumps(plan,sort_keys=True,ensure_ascii=False).encode())
    if receipt["schema"] != SCHEMA or receipt["plan_sha256"] != expected_hash:
        raise PatchError("Rebuild receipt does not match this plan")
    expected_files = {"report.html"}
    if len(receipt["exports"]) != len(plan["exports"]):
        raise PatchError("Rebuild receipt has the wrong export count")
    for i, (record, entry) in enumerate(zip(receipt["exports"], plan["exports"]),1):
        identity = {"asset":entry["asset"],"source":entry["source"],"output":"rebuilt/"+entry["asset"],
                    "before_preview":f"previews/{i:04d}-before.png","after_preview":f"previews/{i:04d}-after.png"}
        if any(record.get(k) != v for k,v in identity.items()):
            raise PatchError("Rebuild receipt paths do not match the plan")
        expected_files.update(identity[k] for k in ("output","before_preview","after_preview"))
    actual = {f.relative_to(out).as_posix(): digest(f.read_bytes()) for f in out.rglob("*") if f.is_file() and f != out/"receipt.json"}
    if set(actual) != expected_files or actual != receipt["files"]:
        raise PatchError("Rebuild files are missing, extra or modified")
    if (out / "report.html").read_bytes() != report_html(receipt).encode():
        raise PatchError("Rebuild report was modified")
    all_passed = True
    with tempfile.TemporaryDirectory(prefix="campaign-verify-rebuild-") as temporary:
        for index, (record, entry) in enumerate(zip(receipt["exports"],plan["exports"])):
            # OCR a fresh raster from the actual output. DOM diagnostics remain render-time
            # observations, not a fresh design approval or signed attestation.
            preview = Path(temporary) / f"{index}.png"
            preview_image(out / record["output"], preview)
            checks = check_export(out / record["output"], preview, entry, plan["rules"],record["checks"]["layout"])
            all_passed = all_passed and checks["passed"]
    return "VERIFIED_REBUILD_BYTES_REVIEW_REQUIRED" if all_passed else "REBUILD_NEEDS_ATTENTION"
