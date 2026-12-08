"""Portable source patch-set archives. No extraction, uploads or campaign approval."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import stat
import tempfile
import zipfile
import zlib

from campaign_patch import (MAX_FILES, VERSION, PatchError, digest, external_destination,
                            render_review, safe_relative, validate_plan, verify_plan)

SCHEMA = 'campaign-patch-bundle/1'
MAX_BUNDLE_BYTES = 128 * 1024 * 1024
STATUSES = {'VERIFIED_PATCH_SET', 'VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW'}


def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def verify_bundle(archive):
    """Check internal archive consistency; this does not authenticate the sender."""
    archive = Path(archive)
    if archive.is_symlink() or not archive.is_file():
        raise PatchError('Bundle must be a regular ZIP file')
    try:
        with zipfile.ZipFile(archive) as bundle:
            entries = bundle.infolist()
            names = [entry.filename for entry in entries]
            if len(names) != len(set(names)) or len(names) > MAX_FILES + 4:
                raise PatchError('Bundle contains duplicate or too many entries')
            if sum(entry.file_size for entry in entries) > MAX_BUNDLE_BYTES:
                raise PatchError('Bundle exceeds the 128 MiB uncompressed limit')
            for entry in entries:
                safe_relative(entry.filename)
                mode = entry.external_attr >> 16
                if (entry.is_dir() or stat.S_IFMT(mode) not in {0, stat.S_IFREG} or entry.flag_bits & 1
                        or entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}):
                    raise PatchError('Bundle contains an unsupported ZIP entry')
            if 'manifest.json' not in names or bundle.getinfo('manifest.json').file_size > 1024 * 1024:
                raise PatchError('Bundle manifest is missing or too large')
            manifest = json.loads(bundle.read('manifest.json'))
            if (not isinstance(manifest, dict)
                    or set(manifest) != {'schema', 'kind', 'source_verification', 'files'}
                    or manifest['schema'] != SCHEMA or manifest['kind'] != 'source-patch-set'
                    or manifest['source_verification'] not in STATUSES
                    or not isinstance(manifest['files'], list)):
                raise PatchError('Unsupported bundle manifest')
            expected = {}
            for entry in manifest['files']:
                if (not isinstance(entry, dict) or set(entry) != {'path', 'bytes', 'sha256'}
                        or not isinstance(entry['path'], str) or entry['path'] in expected
                        or type(entry['bytes']) is not int or entry['bytes'] < 0
                        or not isinstance(entry['sha256'], str)
                        or not re.fullmatch('[0-9a-f]{64}', entry['sha256'])):
                    raise PatchError('Invalid bundle manifest entry')
                safe_relative(entry['path'])
                if entry['path'] not in {'README.txt', 'receipt.json', 'review.html'} and not entry['path'].startswith('patched/'):
                    raise PatchError('Unexpected bundle payload')
                expected[entry['path']] = entry
            if (set(names) != set(expected) | {'manifest.json'}
                    or not {'README.txt', 'receipt.json', 'review.html'} <= set(expected)
                    or not any(name.startswith('patched/') for name in expected)):
                raise PatchError('Bundle file inventory differs from the manifest')
            for name, entry in expected.items():
                data = bundle.read(name)
                if len(data) != entry['bytes'] or digest(data) != entry['sha256']:
                    raise PatchError(f'Bundle payload differs from manifest: {name}')
            receipt = json.loads(bundle.read('receipt.json'))
            if (not isinstance(receipt, dict) or set(receipt) != {'schema', 'plan_sha256', 'files'}
                    or receipt.get('schema') != 'campaign-patch/1'
                    or not isinstance(receipt.get('plan_sha256'), str)
                    or not re.fullmatch('[0-9a-f]{64}', receipt['plan_sha256'])
                    or not isinstance(receipt.get('files'), list)):
                raise PatchError('Invalid patch-set receipt')
            receipt_files = {}
            for item in receipt['files']:
                if (not isinstance(item, dict) or set(item) != {'path', 'sha256'}
                        or not isinstance(item['path'], str) or item['path'] in receipt_files):
                    raise PatchError('Invalid patch-set receipt file')
                safe_relative(item['path'])
                receipt_files[item['path']] = item['sha256']
            if receipt_files != {name[len('patched/'):]: entry['sha256'] for name, entry in expected.items() if name.startswith('patched/')}:
                raise PatchError('Bundle files differ from the patch-set receipt')
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, zlib.error) as exc:
        if isinstance(exc, PatchError):
            raise
        raise PatchError(f'Cannot verify bundle: {exc}') from exc
    return 'VERIFIED_BUNDLE_BYTES_REVIEW_REQUIRED'


def bundle_patch_set(plan, delivery, archive):
    root = validate_plan(plan)
    status = verify_plan(plan, delivery)
    delivery = Path(delivery).resolve()
    archive = external_destination(root, archive)
    if archive.suffix.lower() != '.zip':
        raise PatchError('Bundle destination must end in .zip')
    if archive.resolve().is_relative_to(delivery):
        raise PatchError('Bundle must be outside the delivery directory')
    payloads = {}
    total = 0

    def collect(name, path):
        nonlocal total
        if path.is_symlink() or not path.is_file():
            raise PatchError(f'Delivery file is unavailable: {name}')
        with path.open('rb') as source:
            data = source.read(MAX_BUNDLE_BYTES - total + 1)
        total += len(data)
        if total > MAX_BUNDLE_BYTES:
            raise PatchError('Bundle exceeds the 128 MiB uncompressed limit')
        payloads[name] = data
        return data

    for edit in plan['edits']:
        name = 'patched/' + edit['path']
        safe_relative(name)
        if digest(collect(name, delivery / name)) != edit['after_sha256']:
            raise PatchError('Delivery changed while collecting bundle files')
    receipt = collect('receipt.json', delivery / 'receipt.json')
    expected_receipt = {'schema': plan['schema'],
                        'plan_sha256': digest(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode()),
                        'files': [{'path': e['path'], 'sha256': e['after_sha256']} for e in plan['edits']]}
    if json.loads(receipt) != expected_receipt:
        raise PatchError('Receipt changed while collecting bundle files')
    if collect('review.html', delivery / 'review.html') != render_review(plan).encode():
        raise PatchError('Review changed while collecting bundle files')
    manual = [r['path'] for r in plan['inventory'] if r['status'] == 'manual']
    payloads['README.txt'] = (f'Campaign Patch {VERSION} — source patch set\n\n'
        f'{len(plan["edits"])} changed files; {sum(plan["counts"].values())} literal replacements.\n'
        f'Source verification at packaging: {status}\n\n'
        'Start with review.html. patched/ contains changed source files only, not a complete\n'
        'campaign or regenerated exports. Original assets are not included or modified.\n'
        'Visual/audio review and publication are separate. No-match is not approval.\n\n'
        'Manual-review assets excluded from this ZIP:\n' +
        ('\n'.join('- ' + name for name in manual) if manual else '(none listed; creative review still required)') +
        '\n\nChecksums detect inconsistent bytes, not sender authenticity. The manifest and\n'
        'receipt are unsigned. Someone able to rewrite the archive can replace both.\n').encode()
    manifest = {'schema': SCHEMA, 'kind': 'source-patch-set', 'source_verification': status,
                'files': [{'path': name, 'bytes': len(data), 'sha256': digest(data)} for name, data in sorted(payloads.items())]}
    payloads['manifest.json'] = encoded(manifest)
    if sum(map(len, payloads.values())) > MAX_BUNDLE_BYTES:
        raise PatchError('Bundle exceeds the 128 MiB uncompressed limit')
    fd, temporary = tempfile.mkstemp(prefix='.campaign-bundle-', suffix='.zip', dir=archive.parent)
    os.close(fd)
    try:
        with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as bundle:
            for name, data in sorted(payloads.items()):
                entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                entry.create_system = 3
                entry.external_attr = 0o100644 << 16
                bundle.writestr(entry, data)
        verify_bundle(temporary)
        verify_plan(plan, delivery)
        # A hard link publishes complete bytes without replacing a destination that raced us.
        os.link(temporary, archive)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return archive
