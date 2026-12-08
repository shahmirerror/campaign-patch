"""Portable handoffs must preserve verified bytes without including unrelated assets."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'skills/campaign-patch/scripts'
sys.path.insert(0, str(SCRIPTS))
import campaign_patch as cp
import campaign_bundle as cb


class BundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.source = self.base / 'source'
        self.source.mkdir()
        (self.source / 'copy.md').write_text('Save 20% on June 12')
        (self.source / 'unchanged.txt').write_text('Approved brand copy')
        (self.source / '.env').write_text('PRIVATE_VALUE=do-not-package')
        (self.source / 'flattened.png').write_bytes(b'unsupported pixels')
        self.plan = cp.build_plan(self.source.resolve(), cp.load_rules({'changes': [
            {'id': 'offer', 'old': '20%', 'new': '25%'}]}))
        self.delivery = self.base / 'delivery'
        cp.apply_plan(self.plan, self.delivery)
        self.archive = self.base / 'handoff.zip'
        self.plan_path = self.base / 'plan.json'
        cp.write_json(self.plan_path, self.plan)

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / 'campaign_patch.py'), *map(str, args)], capture_output=True, text=True)

    def snapshot(self, directory):
        return {p.relative_to(directory).as_posix(): p.read_bytes() for p in directory.rglob('*') if p.is_file()}

    def test_end_to_end_exact_inventory_hashes_and_no_originals(self):
        originals, delivery = self.snapshot(self.source), self.snapshot(self.delivery)
        (self.delivery / 'private-notes.txt').write_text('do not share')
        r = self.cli('bundle', '--plan', self.plan_path, '--out', self.delivery, '--zip', self.archive)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('BUNDLE_WRITTEN_REVIEW_REQUIRED', r.stdout)
        with zipfile.ZipFile(self.archive) as z:
            self.assertEqual(set(z.namelist()), {'patched/copy.md', 'receipt.json', 'review.html', 'manifest.json', 'README.txt'})
            self.assertEqual(z.read('patched/copy.md'), b'Save 25% on June 12')
            manifest = json.loads(z.read('manifest.json'))
            self.assertEqual(manifest['source_verification'], 'VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW')
            for item in manifest['files']:
                self.assertEqual(item['sha256'], cp.digest(z.read(item['path'])))
            self.assertIn(b'flattened.png', z.read('README.txt'))
            self.assertIn(b'not a complete', z.read('README.txt'))
            self.assertNotIn(str(self.source).encode(), z.read('manifest.json'))
            self.assertNotIn(b'do-not-package', b''.join(z.read(n) for n in z.namelist()))
        self.assertEqual(originals, self.snapshot(self.source))
        self.assertEqual(delivery, {k: v for k, v in self.snapshot(self.delivery).items() if k != 'private-notes.txt'})
        self.assertEqual(cb.verify_bundle(self.archive), 'VERIFIED_BUNDLE_BYTES_REVIEW_REQUIRED')

    def test_offline_verification_and_reproducible_archives(self):
        cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        second = self.base / 'second.zip'
        cb.bundle_patch_set(self.plan, self.delivery, second)
        self.assertEqual(self.archive.read_bytes(), second.read_bytes())
        shutil.rmtree(self.source)
        shutil.rmtree(self.delivery)
        self.plan_path.unlink()
        r = self.cli('verify-bundle', '--zip', self.archive)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('VERIFIED_BUNDLE_BYTES_REVIEW_REQUIRED', r.stdout)

    def test_stale_sources_or_modified_delivery_block_packaging(self):
        for target in [self.source / 'copy.md', self.delivery / 'patched/copy.md', self.delivery / 'review.html', self.delivery / 'receipt.json']:
            with self.subTest(target=target):
                before = target.read_bytes()
                target.write_text('tampered')
                with self.assertRaises(cp.PatchError): cb.bundle_patch_set(self.plan, self.delivery, self.archive)
                self.assertFalse(self.archive.exists())
                target.write_bytes(before)

    def test_existing_nested_and_wrong_extension_destinations_rejected(self):
        self.archive.write_bytes(b'keep this')
        for target in [self.archive, self.source / 'handoff.zip', self.delivery / 'handoff.zip', self.base / 'handoff.txt']:
            with self.subTest(target=target), self.assertRaises(cp.PatchError): cb.bundle_patch_set(self.plan, self.delivery, target)
        self.assertEqual(self.archive.read_bytes(), b'keep this')

    def test_payload_manifest_or_inventory_tampering_rejected(self):
        cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        with zipfile.ZipFile(self.archive) as z: original = {n: z.read(n) for n in z.namelist()}
        for name in ['patched/copy.md', 'review.html', 'manifest.json', 'receipt.json']:
            with self.subTest(name=name):
                bad = self.base / 'bad.zip'
                with zipfile.ZipFile(bad, 'w') as z:
                    for n, data in original.items(): z.writestr(n, b'changed' if n == name else data)
                with self.assertRaises(cp.PatchError): cb.verify_bundle(bad)
        for extra in ['../outside.txt', '/absolute.txt', 'extra.txt', 'patched/../outside.txt']:
            bad = self.base / 'extra.zip'
            with zipfile.ZipFile(bad, 'w') as z:
                for n, data in original.items(): z.writestr(n, data)
                z.writestr(extra, b'extra')
            with self.assertRaises(cp.PatchError): cb.verify_bundle(bad)
        self.assertFalse((self.base / 'outside.txt').exists())

    def test_duplicate_symlink_and_non_zip_input_rejected(self):
        cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', UserWarning)
            with zipfile.ZipFile(self.archive, 'a') as z: z.writestr('README.txt', b'duplicate')
        with self.assertRaises(cp.PatchError): cb.verify_bundle(self.archive)
        self.archive.write_bytes(b'not a zip')
        r = self.cli('verify-bundle', '--zip', self.archive)
        self.assertEqual(r.returncode, 2)
        self.assertNotIn('Traceback', r.stderr)
        self.archive.unlink()
        self.archive.symlink_to(self.delivery / 'receipt.json')
        with self.assertRaises(cp.PatchError): cb.verify_bundle(self.archive)
        with self.assertRaises(cp.PatchError): cb.bundle_patch_set(self.plan, self.delivery, self.archive)

    def test_rehashed_payload_still_must_agree_with_receipt(self):
        cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        with zipfile.ZipFile(self.archive) as z:
            payloads = {n: z.read(n) for n in z.namelist()}
        manifest = json.loads(payloads['manifest.json'])
        payloads['patched/copy.md'] = b'changed with an updated manifest'
        for item in manifest['files']:
            if item['path'] == 'patched/copy.md':
                item['bytes'] = len(payloads['patched/copy.md'])
                item['sha256'] = cp.digest(payloads['patched/copy.md'])
        payloads['manifest.json'] = cb.encoded(manifest)
        bad = self.base / 'rehashed.zip'
        with zipfile.ZipFile(bad, 'w') as z:
            for name, data in payloads.items(): z.writestr(name, data)
        with self.assertRaisesRegex(cp.PatchError, 'receipt'): cb.verify_bundle(bad)

    def test_archive_symlink_entry_and_invalid_manifest_are_rejected(self):
        cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        with zipfile.ZipFile(self.archive) as z:
            payloads = {n: z.read(n) for n in z.namelist()}
        bad = self.base / 'symlink.zip'
        with zipfile.ZipFile(bad, 'w') as z:
            for name, data in payloads.items():
                entry = zipfile.ZipInfo(name)
                entry.create_system = 3
                entry.external_attr = (0o120777 if name == 'patched/copy.md' else 0o100644) << 16
                z.writestr(entry, data)
        with self.assertRaisesRegex(cp.PatchError, 'unsupported ZIP entry'): cb.verify_bundle(bad)
        for value in [[], {'schema': 'other'}, {'schema': cb.SCHEMA, 'kind': 'source-patch-set', 'source_verification': [], 'files': []}]:
            with zipfile.ZipFile(bad, 'w') as z:
                for name, data in payloads.items(): z.writestr(name, cb.encoded(value) if name == 'manifest.json' else data)
            with self.assertRaises(cp.PatchError): cb.verify_bundle(bad)

    def test_publication_race_does_not_overwrite_and_cleans_staging(self):
        link = cb.os.link
        def race(source, target):
            Path(target).write_bytes(b'another writer')
            link(source, target)
        with patch.object(cb.os, 'link', side_effect=race), self.assertRaises(FileExistsError):
            cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        self.assertEqual(self.archive.read_bytes(), b'another writer')
        self.assertEqual(list(self.base.glob('.campaign-bundle-*')), [])

    def test_delivery_changed_during_collection_is_rejected(self):
        original = cb.render_review
        def changed(plan):
            (self.delivery / 'patched/copy.md').write_text('late change')
            return original(plan)
        with patch.object(cb, 'render_review', side_effect=changed), self.assertRaises(cp.PatchError):
            cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        self.assertFalse(self.archive.exists())
        self.assertEqual(list(self.base.glob('.campaign-bundle-*')), [])

    def test_archive_size_limit_is_enforced_before_reading_payloads(self):
        cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        with patch.object(cb, 'MAX_BUNDLE_BYTES', 10), self.assertRaises(cp.PatchError): cb.verify_bundle(self.archive)
        self.archive.unlink()
        with patch.object(cb, 'MAX_BUNDLE_BYTES', 10), self.assertRaises(cp.PatchError): cb.bundle_patch_set(self.plan, self.delivery, self.archive)
        self.assertFalse(self.archive.exists())


if __name__ == '__main__':
    unittest.main()
