"""Local workflow helpers; no uploads, dependency installation or source edits."""
import csv
import html
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import campaign_patch as cp


def csv_cell(value):
    if isinstance(value, str) and (value.startswith(('\t', '\r', '\n')) or value.lstrip().startswith(('=', '+', '-', '@'))):
        return "'" + value
    return value


def write_csv(path, fields, rows):
    with Path(path).open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: csv_cell(row.get(k, '')) for k in fields})


def publish(out, files, before_publish=lambda: None):
    out = Path(out).absolute()
    if out.exists() or out.is_symlink() or not out.parent.is_dir():
        raise cp.PatchError('Output must be a new directory with an existing parent')
    stage = Path(tempfile.mkdtemp(prefix='.campaign-workflow-', dir=out.parent))
    try:
        for name, data in files.items():
            (stage / name).write_text(data, encoding='utf-8')
        before_publish()
        # Claim the destination atomically; never replace an existing directory.
        out.mkdir()
        try:
            for item in stage.iterdir():
                os.link(item, out / item.name)
        except BaseException:
            shutil.rmtree(out)
            raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return out


def document(title, body):
    return '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>''' + html.escape(title) + '''</title><style>body{margin:0;background:#f4f3ef;color:#182c26;font:17px/1.6 system-ui}pre{white-space:pre-wrap;overflow-wrap:anywhere}main{overflow-wrap:anywhere;max-width:920px;margin:auto;padding:48px 24px}header{border-top:8px solid #28644d;padding-top:24px}h1{font-size:clamp(36px,6vw,64px);line-height:1.1}article,aside{background:white;border:1px solid #ccd5cd;padding:24px;margin:20px 0}code,li,p{overflow-wrap:anywhere}.label{letter-spacing:.14em;font:12px monospace}.review{background:#fff0cb}h2{font-size:24px}</style><main><header><div class="label">CAMPAIGN PATCH / LOCAL WORKFLOW</div><h1>''' + html.escape(title) + '</h1></header>' + body + '</main></html>'


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + '\n'


def doctor(workflow, chromium=None):
    checks = [{'name': 'Python 3.10+', 'required': True, 'found': sys.version_info >= (3, 10)}]
    names = [] if workflow == 'source' else ['tesseract']
    if workflow in {'pdf', 'rebuild'}:
        names += ['pdfinfo', 'pdftoppm', 'pdftotext']
    for name in names:
        path = shutil.which(name)
        checks.append({'name': name, 'required': name != 'pdftotext', 'found': bool(path), 'path': path})
        if name == 'tesseract':
            languages = ''
            if path:
                try:
                    result = subprocess.run([path, '--list-langs'], capture_output=True, text=True, timeout=10)
                    if result.returncode == 0:
                        languages = result.stdout + '\n' + result.stderr
                except (OSError, subprocess.TimeoutExpired):
                    pass
            checks.append({'name': 'Tesseract English data', 'required': True, 'found': 'eng' in languages.split()})
    if workflow == 'rebuild':
        installed = importlib.util.find_spec('playwright') is not None
        checks.append({'name': 'Python Playwright', 'required': True, 'found': installed})
        browser = chromium or shutil.which('chromium') or shutil.which('chromium-browser') or shutil.which('google-chrome')
        if not browser and installed:
            try:
                from playwright.sync_api import sync_playwright
                with sync_playwright() as pw:
                    browser = pw.chromium.executable_path
            except Exception:
                browser = None
        checks.append({'name': 'Chromium executable', 'required': True,
                       'found': bool(browser and Path(browser).is_file() and os.access(browser, os.X_OK)),
                       'path': str(browser) if browser else None,
                       'usage': 'Pass this path to rebuild --chromium; presence is not a launch test.'})
    found = all(c['found'] for c in checks if c['required'])
    return {'status': 'PREREQUISITES_FOUND' if found else 'MISSING_PREREQUISITES', 'workflow': workflow,
            'checks': checks, 'limitation': 'Presence check only; no render, OCR quality or campaign validation performed.'}


def check_changes(changes, out):
    rules = cp.read_changes(changes)
    cards = ''.join('<article><h2>' + html.escape(r['id']) + '</h2><p>From: ' + html.escape(r['old']) + '</p><p>To: ' + html.escape(r['new']) + '</p><p>Scope: ' + html.escape(r['scope']) + '; files: ' + html.escape(', '.join(r['files'])) + '</p><pre>' + html.escape(json_text(r)) + '</pre></article>' for r in rules)
    return publish(out, {'changes.json': json_text({'changes': rules}), 'review.html': document('Your change brief, checked.', '<aside class="review">Valid structure and literal rules. Match counts and campaign coverage have not been checked.</aside>' + cards)})


def export_inventory(root, out):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise cp.PatchError('Campaign root must be a directory')
    out = cp.external_destination(root, out)
    records = cp.inventory(root)
    # CSV and JSON share the same snapshot; candidate means format/size only.
    import io
    stream = io.StringIO(newline='')
    fields = ['path', 'status', 'reason']
    writer = csv.DictWriter(stream, fieldnames=fields)
    writer.writeheader()
    for record in records:
        writer.writerow({k: csv_cell(record.get(k, '')) for k in fields})
    report = {'status': 'INVENTORY_ONLY', 'assets': records, 'limitation': 'Candidates are not parsed or approved. Excluded directories are not traversed.'}
    def stable():
        if cp.inventory(root) != records:
            raise cp.PatchError('Campaign inventory changed; rerun')
    return publish(out, {'inventory.csv': stream.getvalue(), 'inventory.json': json_text(report)}, stable)


def findings_csv(report, path):
    fields = ['row_type', 'asset', 'page', 'asset_status', 'asset_coverage', 'page_coverage', 'rule_id', 'kind', 'observed', 'expected_old', 'expected_new', 'confidence', 'uncertain', 'reason']
    rows = []
    for asset in report['assets']:
        base = {'asset': asset['path'], 'asset_status': asset['status'], 'asset_coverage': asset['coverage'], 'reason': asset.get('reason', '')}
        rows.append(dict(base, row_type='asset_coverage'))
        for page in asset['pages']:
            page_base = dict(base, page=page.get('page', ''), page_coverage=page.get('coverage', ''), reason=page.get('coverage_reason', ''))
            rows.append(dict(page_base, row_type='page_coverage'))
            for finding in page['findings']:
                rows.append(dict(page_base, **{k: finding.get(k, '') for k in fields if k in finding}, row_type='finding'))
    write_csv(path, fields, rows)


def markdown(value):
    return re.sub(r'([\\`*_{}\[\]()#+.!|>~-])', r'\\\1', html.escape(str(value)).replace('\n', ' ').replace('\r', ' '))


def summarize(plan, delivery, out):
    status = cp.verify_plan(plan, delivery)
    out = cp.external_destination(Path(plan['root']).resolve(), out)
    cp.external_destination(Path(delivery).resolve(), out)
    manual = [{'path': r['path'], 'reason': r.get('reason', '')} for r in plan['inventory'] if r['status'] == 'manual']
    report = {'status': status, 'changed_files': [e['path'] for e in plan['edits']],
              'changes': [{k: r[k] for k in ('id', 'old', 'new')} | {'replacements': plan['counts'][r['id']]} for r in plan['rules']],
              'manual_assets': manual, 'review_required': True,
              'limitation': 'Changed source files only. Unchanged assets, visual fidelity, manual work and publication are not approved.'}
    esc = lambda v: html.escape(str(v))
    body = '<aside class="review"><b>' + esc(status) + '</b><p>Source patch bytes verified. Creative review and manual assets still need your approval.</p></aside>'
    md = '# Campaign revision summary\n\n' + status + '\n\nCreative review required.\n\n'
    for r in report['changes']:
        body += '<article><h2>' + esc(r['id']) + '</h2><p>' + esc(r['old']) + ' → <b>' + esc(r['new']) + '</b></p><p>' + str(r['replacements']) + ' literal replacements</p></article>'
        md += '- ' + markdown(r['id']) + ': ' + markdown(r['old']) + ' → ' + markdown(r['new']) + ' (' + str(r['replacements']) + ' replacements)\n'
    for label, entries in [('Changed sources', report['changed_files']), ('Manual review', [r['path'] + ': ' + r['reason'] for r in manual])]:
        body += '<h2>' + label + '</h2><ul>' + ''.join('<li>' + esc(v) + '</li>' for v in entries) + '</ul>'
        md += '\n## ' + label + '\n\n' + ('\n'.join('- ' + markdown(v) for v in entries) or 'None listed.') + '\n'
    body += '<aside>' + esc(report['limitation']) + '</aside>'
    md += '\n' + report['limitation'] + '\n'
    return publish(out, {'summary.json': json_text(report), 'summary.md': md, 'summary.html': document('Your revisions, ready to review.', body)}, lambda: cp.verify_plan(plan, delivery))


def run(args):
    if args.command == 'doctor':
        report = doctor(args.workflow, args.chromium)
        print(json_text(report), end='')
        return 0 if report['status'] == 'PREREQUISITES_FOUND' else 1
    if args.command == 'check-changes':
        out = check_changes(args.changes, args.out)
    elif args.command == 'inventory':
        out = export_inventory(args.root, args.out)
    else:
        out = summarize(cp.read_json(args.plan), args.delivery, args.out)
    print(f'REVIEW_WRITTEN: {out}; originals untouched')
    return 0
