# Spreadsheet brief validation — 0.3.1

Executed 8 December 2026 in the Linux Cloud workspace.

- `python -m unittest discover -s tests -v`: **87 tests passed, no skips**. Includes
  nine new CSV tests and the existing source, OCR/PDF and actual renderer integrations.
- Spreadsheet cases cover UTF-8 BOM, CRLF, quoted commas/quotes, Unicode, literal spaces,
  reordered/optional columns, aliases, file scopes and expected counts. Invalid headers,
  row lengths, quoting, UTF-8, lists, counts, duplicate IDs, overlapping old values and
  oversized briefs are rejected. Invalid input creates no plan output.
- CSV/JSON equivalence: the committed `examples/changes.csv` normalizes to the same rules
  as `examples/changes.json`. The CLI produced six changed source files and 14 replacements;
  `apply` and `verify` succeeded with the existing manual-review status. Source hashes were
  unchanged, and a deliberately altered delivery was rejected by verification.
- CSV audit detects a discovery alias without turning it into an authorized literal edit.
  CSV rebuild planning accepts the three existing mapped exports.
- A separate real CSV plan/apply/verify demo ran in the workspace. Its source-review report
  passed 1280px and 390px viewport checks, with six proposed files and no horizontal overflow.
  The committed `docs/screenshots/csv-review.png` is an actual Chromium capture of that report.

This validates exported CSV input, not Excel/Google Sheets integration or workbook/formula
execution. No hosted CI or Windows/macOS execution is claimed for this update. The historical
0.3.0 evaluation records below remain scoped to their original run.

---

# Validation record — 0.3.0

Executed December 4, 2026 in Linux Cloud with Python 3.12.14, Chromium 156,
Tesseract 5.5.0 and Poppler 26.05.0 (pdftotext 25.03.0).

## Checks actually executed

`python3 -m unittest discover -s tests`: **78 tests passed**, no skips locally.
This includes the 59 existing source/discovery tests and 19 regeneration tests.
The real renderer integration exercises all three supported pairs, output verification,
unchanged originals, extra/modified output rejection, clipped text, hidden requested text,
broken inline raster data and extra PDF pages. Preflight tests cover stale/missing new
values, inventory drift, altered plans, unsupported pairs, aspect ratios, malformed PNG
headers, map traversal/duplicates, output placement, active content and external resources.

The actual discovery CLI evaluation was rerun: 12/12 seeded asset/page/field/state labels,
no false-positive or missed labels, unchanged fixture bytes. Two assets retain uncertain
OCR-wide coverage. See [recorded evaluation](discovery-eval.json); the fixture suite and
metrics are unchanged from 0.2.0, not an estimate of real-campaign accuracy.

## Actual regeneration demo

The CLI commands `rebuild-plan`, `rebuild`, and `verify-rebuild` ran against committed
`examples/rebuild` with `examples/rebuild-source-map.json` and `examples/sale-changes.json`.

| Export | Recipe | Observed result |
|---|---|---|
| story.png | SVG → PNG | 540 × 960; both requested new fields recognized; no old candidates |
| landing.png | HTML → PNG | 1280 × 900; both requested new fields recognized; no old candidates |
| flyer.pdf | HTML → PDF | One page, 960 × 675.12 pt; both new fields recognized; no old candidates |

All three passed the requested automated checks, with zero text-bounds/resource failures.
`verify-rebuild` returned `VERIFIED_REBUILD_BYTES_REVIEW_REQUIRED`. It checked file hashes,
report integrity and fresh OCR of actual generated outputs. The integration test compared
all campaign files before/after and found no byte changes. Page-wide OCR uncertainty
remains visible in the sample; requested-field recognition does not prove every word.

The original colored landing panel exposed an actual OCR miss of a visually legible 25%.
The dedicated rebuild fixture uses a white panel with an orange border for this controlled
passing example. The original summer-launch fixture remains unchanged. OCR failures are
not hidden or converted into passes. Chromium also exposed paper-size rounding drift;
rendering in integer CSS pixels avoids drift for this sample, while strict size checks
continue to reject incompatible generated paper sizes.

`tests/check_rebuild_render.py` rendered the generated report at 1280 and 390 px, verified
six decoded before/after previews and no horizontal overflow, and captured real screenshots.
The story pair, landing pair and mobile report were visually inspected for the changed
25% / June 19 text and gross clipping. The PDF raster is included in the inspected report.
This is limited fixture inspection, not expert brand or print-production approval.

Recorded dimensions, coverage and hashes: [rebuild-eval.json](rebuild-eval.json).

The [portable report](rebuild-demo/report.html), previews, actual generated files and
[screenshots](screenshots) are committed. Local absolute-path plan/receipt metadata is
omitted from that portable sample. Reproduce a verifiable receipt with the CLI.

The installable skill ZIP was extracted into a fresh directory and its actual CLI rebuilt
and verified all three formats successfully. Source editing was also rerun with 0.3.0:
14 replacements across six files, followed by `VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW`.

## Limits and hosted checks

Static, self-contained SVG/HTML only. No native design applications, JPEG regeneration,
multi-page PDF regeneration, finished video or spoken audio. System fonts can substitute;
SVG masks, legal context and complete visual fidelity need inspection. PDF rounding may
fail the strict size check. See the [full contract](../skills/campaign-patch/references/rebuild.md).
Receipts are unsigned local records, not independent attestations. Verification retains
render-time DOM diagnostics rather than re-running the browser.

GitHub Actions now includes a renderer job with actual optional dependencies. Hosted runs
have been blocked from starting by the account's billing lock; no cross-platform or hosted
success is inferred from this Linux run. Consult current Actions runs for subsequent status.

Historical records: [0.2.0](VALIDATION-0.2.md) · [0.1.0](VALIDATION-0.1.md).
