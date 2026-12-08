# Source patch-set handoff

Use `bundle` after a source-editing `apply`, when a user requests a portable ZIP delivery.
This feature handles the source patch set only. It does not package audit reports, rebuilt
PNG/PDF exports or HyperFrames video deliveries.

```sh
python3 <skill-dir>/scripts/campaign_patch.py bundle --plan <review>/plan.json --out <delivery> --zip <new-handoff.zip>
python3 <skill-dir>/scripts/campaign_patch.py verify-bundle --zip <new-handoff.zip>
```

Python 3.10+ and its standard library are sufficient. No network, packages or credentials
are needed. The ZIP must be outside both the source campaign and delivery directory, and
its parent must exist. Existing paths and symlink destinations are refused. The output
filesystem must support creating a hard link to a temporary file in the same directory;
if it does not, packaging fails instead of weakening the no-overwrite publication step.

## Contents

| Entry | Purpose |
|---|---|
| `patched/` | Changed supported source files, preserving their relative paths |
| `review.html` | The exact delivery review, with source diffs and coverage limits |
| `receipt.json` | The existing plan-bound patch-set receipt |
| `manifest.json` | File inventory, byte sizes, SHA-256 hashes and source verification status |
| `README.txt` | Handoff guide, change counts and excluded manual-review assets |

Original files, unchanged sources, flattened graphics, hidden files, arbitrary files in
the delivery root, and the source plan are not copied. Review artifacts can contain old
and new campaign copy and relative filenames: inspect them before authorized sharing.
The source plan's absolute campaign directory is not added to the manifest or handoff guide.

## Verification boundaries

Creation validates the source plan, checks the existing delivery, verifies the collected
file bytes, writes and checks the ZIP, then checks the plan/delivery again before publishing.
Stale source files, mismatched receipts/reviews, altered outputs and concurrent destination
creation fail. Temporarily staged ZIP files are removed on ordinary failures. Originals
and delivery contents are not modified. Identical inputs produce identical archive bytes
within the same Python/compression environment.

`verify-bundle` works offline without the original source, delivery or plan. It does not
extract files or execute content. It rejects unsupported manifests, missing/extra/duplicate
entries, unsafe paths, symlinks, encrypted entries, inconsistent checksums and disagreement
between the patched files and receipt. Only stored/deflated ZIP entries are accepted.
The uncompressed archive limit is 128 MiB, with at most 2,000 patched files plus the four
root artifacts. The manifest itself must fit within 1 MiB.

The manifest and receipt are **unsigned**. Offline verification checks internal consistency;
it cannot prove the sender's identity, that the original plan was approved, that the source
still exists, or that someone did not rewrite the files and all their checksums together.
It does not replace source-bound `verify` or human visual/audio review.

## Status and handling

- Creation: `BUNDLE_WRITTEN_REVIEW_REQUIRED`, exit 0.
- Internal verification: `VERIFIED_BUNDLE_BYTES_REVIEW_REQUIRED`, exit 0.
- Invalid inputs, stale/tampered delivery or archive errors: exit 2.

A successful ZIP is a **source patch set**, not a complete campaign export or a publication
approval. Read the included manual-review list and original report. Keep unsupported assets
as separate follow-up work; do not silently mark them approved or include client material
outside the authorized scope. Creating the ZIP does not authorize sending, uploading or
publishing it.
