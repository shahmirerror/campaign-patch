# Source-linked export regeneration

Use this workflow when the user authorizes re-exporting a campaign and provides an explicit
mapping from an existing export to a current static source. The map is a user-supplied recipe,
not verified provenance or a promise of native-tool fidelity. Do not guess a source from names.

## Supported recipes

| Source | Existing export | Result |
|---|---|---|
| SVG | PNG | New PNG at the original pixel dimensions; matching aspect ratio required |
| HTML/HTM | PNG | New viewport PNG at the original pixel dimensions |
| HTML/HTM | Single-page, unrotated PDF | New PDF checked against original page count and paper size |

Templates must be UTF-8, static and self-contained. System fonts, inline CSS, inline SVG,
fragment references and base64 raster images are supported. Template scripts, event handlers,
embedded documents, external/local-file resources, web fonts, CSS imports, animation elements,
forms and custom PDF page CSS are rejected. JavaScript is disabled, network requests are
aborted and a restrictive CSP is added during rendering. This is not a general HTML sandbox.
Use trusted templates; browser and native tool vulnerabilities are outside this tool's scope.

SVG sources must have a readable viewBox or numeric/px dimensions. Native design projects,
JPEG regeneration, multi-page PDFs, finished video and arbitrary shell render commands are
outside this workflow. Browser fonts may differ from those used for the old export.
Chromium paper-size rounding can cause an otherwise readable PDF to fail the strict size
check (0.02 pt tolerance); retain that failure for manual export rather than relaxing it.

Optional dependencies: Python Playwright with Chromium, local Tesseract with English data;
PDFs additionally require Poppler `pdfinfo` and `pdftoppm`. Install them using the environment's
normal package process. `--chromium /path/to/chromium` selects an existing executable; otherwise
Playwright uses its installed Chromium. No hosted media service or API key is used.

## Plan, render, verify

Keep the changes JSON and source map outside the campaign. Example map:

```json
{"exports":[{"asset":"story.png","source":"story.svg"},{"asset":"flyer.pdf","source":"flyer.html"}]}
```

Paths are relative to the campaign root, without traversal or symlinks. Both files must exist.
Change `files` patterns select **export paths**, not source paths. Each mapped source must
already contain all selected new values and no recognized old forms. URL changes are checked
in source attributes; they are not treated as visible raster text. Source-patch output contains
only changed files: prepare a separate complete campaign working copy if source edits are
needed, copying approved changes into that copy before making a rebuild plan.

```sh
python3 <skill-dir>/scripts/campaign_patch.py rebuild-plan --root <campaign-folder> --changes <changes.json> --source-map <source-map.json> --out <new-plan-folder>
# Read rebuild-plan.json and preview.html. Resolve BLOCKED entries and regenerate the plan.
python3 <skill-dir>/scripts/campaign_patch.py rebuild --plan <plan-folder>/rebuild-plan.json --out <new-delivery-folder>
python3 <skill-dir>/scripts/campaign_patch.py verify-rebuild --plan <plan-folder>/rebuild-plan.json --out <delivery-folder>
```

All output directories must be new and outside the campaign. Plans bind the full inventory,
source/export hashes, version, dimensions, rules and mapping. Drift or manual plan edits are
rejected. Rebuild writes `rebuilt/`, `previews/`, `report.html` and `receipt.json` separately,
then rechecks source inventory before completing the output. Original files are never edited.
There is a limit of ten mapped exports, 25 MiB per original export, 5 MiB per template,
8192 pixels per PNG axis and 32 megapixels per output; PDF axes are limited to 6144 points.

## What the checks establish

For each generated file, check actual dimensions/page count, high-confidence OCR evidence for
every selected new text value, no recognized old candidates, text outside the canvas/container
overflow, and failed resources. The report keeps page-wide OCR uncertainty visible even when
the requested fields pass. An old detail can still be missed elsewhere. Complex SVG masks
are flagged for visual inspection; bounding rectangles do not prove a mask preserved text.

`verify-rebuild` checks the exact output file set and recorded hashes/report, then rerasterizes
actual outputs for fresh OCR and dimensions. It retains render-time DOM diagnostics; it does
not rerun the browser or independently verify those diagnostics. Receipts are local, unsigned
records, not tamper-proof attestations. Rewriting the plan, source and receipt together is
outside this trust model. Keep source and output snapshots unchanged until verification ends.

- `READY_TO_REBUILD`: preflight passed, exit 0. No visual approval.
- `BLOCKED`: unsupported or inconsistent recipe, exit 2.
- `REBUILD_CHECKS_PASSED_REVIEW_REQUIRED`: requested automated checks passed, exit 0.
- `REBUILD_CHECKS_NEED_ATTENTION`: output was produced with failed checks, exit 1.
- `VERIFIED_REBUILD_BYTES_REVIEW_REQUIRED`: integrity and fresh OCR/size checks passed, exit 0.
- `REBUILD_NEEDS_ATTENTION`: verification found failed checks, exit 1.
- Tool errors, stale plans and output modifications exit 2.

Open the before/after report and the actual rebuilt files. Inspect every mapped export for
fonts, content, clipping, masks, image placement, brand fidelity and layout. State exactly
which visual checks were performed. Rebuilding never authorizes publication or ad changes.
