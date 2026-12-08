# Campaign Patch

[![Checks](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml/badge.svg)](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml)

**The copy changed. Did the exports?**

A Codex skill and local Python tool for finding stale campaign details and making reviewable
source revisions. Catch the old offer inside a flattened graphic, even after the caption was
updated. Rebuild supported exports from explicitly mapped current sources, compare before
and after, and preserve originals.

![Actual generated review: original story beside separately rebuilt story](docs/screenshots/rebuild-story-1280.png)

*Actual local SVG → PNG rebuild of the included synthetic campaign. The original stays
20% / June 12; the new export says 25% / June 19. Automated checks pass while page-wide OCR
uncertainty and the need for visual review remain visible.*

```text
Use $campaign-patch. We changed the offer from 20% to 25%
and moved the launch from June 12 to June 19.
Find the old details, preview the source edits, and rebuild the supported
exports using my source map. Show the before/after checks.
```

## What 0.3.2 does

| Workflow | Output |
|---|---|
| Check local prerequisites | `doctor` reports missing tools without installing anything |
| Validate a brief before scanning assets | `check-changes` produces normalized JSON and an escaped review |
| Export an asset inventory | CSV and JSON distinguish candidates, manual assets and exclusions |
| Triage audit results in a spreadsheet | `findings.csv` retains coverage rows, uncertainty and uninspected assets |
| Share a client revision summary | Verified delivery → HTML, Markdown and JSON with manual work listed |
| Read a spreadsheet change brief | UTF-8 CSV from Excel/Google Sheets, using the same rule validation as JSON |
| Find details in PNG/JPEG | Local English OCR, confidence, highlighted locations |
| Inspect PDF exports | Per-page raster/OCR plus positioned encoded-text findings when available |
| Find variations | `20%`, `20 percent`, `twenty percent`, case/spacing variants and explicit aliases |
| Connect an export to a source | Display a supplied mapping; never invent provenance |
| Revise supported sources | Exact edits in text, Markdown, HTML, SVG text and SRT/VTT captions |
| Package a client handoff | Verified source patch-set ZIP, review report, checksum manifest and offline integrity check |
| Verify a patch set | Check planned output bytes; refuse stale plans and overwrite attempts |
| Rebuild explicitly mapped exports | Static SVG → PNG and HTML → PNG/single-page PDF, separate from originals |
| Check generated exports | Actual size/page count, requested-field OCR, text bounds, resources and before/after report |

This version does not retouch flattened pixels, open native design projects, transcribe
finished videos, or publish campaigns. Regeneration requires a supported current source and
explicit map; JPEG and multi-page PDF regeneration are unsupported. OCR findings are review candidates. A no-match
result is not an approval or proof that an asset is current.

## Install

```sh
git clone https://github.com/shahmirerror/campaign-patch.git
cd campaign-patch
```

Copy the **entire** `skills/campaign-patch` folder to `~/.agents/skills/campaign-patch/` for
personal use, or `<project>/.agents/skills/campaign-patch/` for one project. Keep all scripts,
the references, metadata and license. Start a new Codex chat and type `$campaign-patch`.

Python 3.10+ is required. The literal editing workflow uses only the standard library.
Optional image discovery requires **Tesseract with English language data**. PDF discovery
also requires **Poppler** (`pdfinfo`, `pdftoppm`); `pdftotext` is recommended for encoded text.
These tools must be on PATH. **Optional export regeneration additionally needs Python
Playwright and Chromium**, plus Tesseract and Poppler for PDF exports. See the
[rebuild contract](skills/campaign-patch/references/rebuild.md) for dependencies and
supported templates. No hosted OCR or extra API key is used. Codex itself uses your normal
account/model access.

## Demo 1: rebuild the forgotten exports

Three real recipes: a story SVG → PNG, landing HTML → PNG, and flyer HTML → PDF.
The current sources say 25% / June 19; the committed old exports say 20% / June 12.
The map is explicit, and no arbitrary render commands or external resources are loaded.

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py rebuild-plan --root examples/rebuild --changes examples/sale-changes.json --source-map examples/rebuild-source-map.json --out demo-rebuild-plan

# Read the plan preview, then render the mapped current sources.
python3 skills/campaign-patch/scripts/campaign_patch.py rebuild --plan demo-rebuild-plan/rebuild-plan.json --out demo-rebuilt

python3 skills/campaign-patch/scripts/campaign_patch.py verify-rebuild --plan demo-rebuild-plan/rebuild-plan.json --out demo-rebuilt
```

Use `--chromium /path/to/chromium` on `rebuild` to select an existing browser. Open
`demo-rebuilt/report.html` and inspect `rebuilt/`. All three included exports passed the
local automated checks. **Visual review remains required**, and OCR-wide uncertainty is
retained. Clipped/hidden requested text, broken inline images and extra PDF pages produce
needs-attention results. Font substitution and brand fidelity require human inspection.

![Actual HTML to PNG rebuild in the generated report](docs/screenshots/rebuild-landing.png)

[Portable before/after report](docs/rebuild-demo/report.html) ·
[Actual generated files](docs/rebuild-demo/rebuilt) ·
[Limits, statuses and trust model](skills/campaign-patch/references/rebuild.md)

The PDF dimension check is strict: Chromium rounding can fail some paper sizes. The sample
uses a compatible size; a failed check stays failed. Templates are static and self-contained,
with scripts, network fetching, CSS imports and web fonts blocked. No build step publishes.

## Demo 2: catch the forgotten export

The seeded sale campaign has current Markdown/SVG sources, a stale PNG/JPEG, a two-page PDF
containing both versions, and a negative image with an unrelated `120%` figure.

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py audit --root examples/sale-change --changes examples/sale-changes.json --source-map examples/sale-source-map.json --out demo-audit
```

Open `demo-audit/audit.html`; keep `previews/` beside it. The CLI never changes originals.

![Actual audit overview showing candidates and uncertain coverage](docs/screenshots/audit-overview-1280.png)

On the local seeded evaluation, all **12 labeled asset/page/field/state cases** were detected,
including six old-detail candidates, with no unexpected labels. The `120%` negative produced
no match for `20%`. **Two assets still had uncertain page-wide OCR coverage**—visible in the
report. These small controlled results do not estimate accuracy on real client campaigns.

Reproduce the evaluation with the same optional tools:

```sh
python3 tests/evaluate_discovery.py --out discovery-eval.json
```

[Labels](evals/sale-change.json) · [Recorded local results](docs/discovery-eval.json) ·
[Detailed workflow](docs/WORKFLOWS.md) · [Portable sample report](docs/sale-audit/audit.html) ·
[Matching and coverage contract](skills/campaign-patch/references/discovery.md)

## Demo 3: revise supported source files

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py plan --root examples/summer-launch --changes examples/changes.json --out demo-review

# Inspect demo-review/review.html before producing revised files.
python3 skills/campaign-patch/scripts/campaign_patch.py apply --plan demo-review/plan.json --out demo-delivery

python3 skills/campaign-patch/scripts/campaign_patch.py verify --plan demo-review/plan.json --out demo-delivery
```

This sample makes **14 literal replacements in six source files**. Originals stay untouched;
its flattened PNG remains a separate manual item. Output folders must be new and outside
the campaign. Use `python` or `py -3` if that is your Python command.

| Original story export | Revised SVG, rendered |
|---|---|
| ![Original: 20 percent, June 12](examples/summer-launch/flattened-story.png) | ![Revised SVG: 25 percent, June 19](docs/screenshots/story-after.png) |

`patched/` contains changed supported files only—not a complete campaign export. The delivery
also includes `receipt.json` and `review.html`. Visual/audio review and publication remain
separate. Regenerate old plans after upgrading: the verification workflow binds its version.

## Spreadsheet briefs: Excel or Google Sheets → review

Export your change sheet as **UTF-8 CSV** and pass it directly to `--changes`. No spreadsheet
package or account connection is needed. JSON still works. The importer reads literal cell
values; it does not execute formulas or open `.xlsx` files.

```csv
id,old,new,scope,expected_matches
launch-date,June 12,June 19,,7
discount,20%,25%,,6
signup-link,https://example.com/summer-early,https://example.com/summer-launch,url,1
```

Try the committed [spreadsheet brief](examples/changes.csv):

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py plan --root examples/summer-launch --changes examples/changes.csv --out csv-review
python3 skills/campaign-patch/scripts/campaign_patch.py apply --plan csv-review/plan.json --out csv-delivery
python3 skills/campaign-patch/scripts/campaign_patch.py verify --plan csv-review/plan.json --out csv-delivery
```

Inspect `csv-review/review.html` before applying. This is the same six-file, 14-replacement
source demo shown above. Originals remain unchanged; the flattened PNG remains a manual item.
![Actual source-review report generated from the included CSV brief](docs/screenshots/csv-review.png)

CSV also works with `audit` and `rebuild-plan`. Required headers are `id,old,new`; optional
columns support file scoping, discovery aliases and exact match counts. Invalid briefs fail
before creating a report. [CSV format and export tips](skills/campaign-patch/references/spreadsheet-briefs.md).

## Hand off a verified source patch set

After `apply`, create one ZIP for a reviewer or client:

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py bundle --plan demo-review/plan.json --out demo-delivery --zip campaign-handoff.zip
python3 skills/campaign-patch/scripts/campaign_patch.py verify-bundle --zip campaign-handoff.zip
```

`bundle` first verifies the plan and delivery, then packages only `patched/`, the original
review report, receipt, a checksum manifest, and a short handoff guide. Originals, unchanged
assets and unrelated delivery files are excluded. The ZIP must be new and outside both
the campaign and delivery folders. No upload or publishing happens.

Recipients can run `verify-bundle` without your source folder or plan. It checks file
inventory and internal checksums without extracting anything. **Checksums are unsigned:
this detects inconsistent bytes, not sender authenticity or creative approval.** The archive
contains changed source files only; manual graphics and native-editor work remain separate.
[Handoff contract](skills/campaign-patch/references/handoff.md) · [Validation](docs/HANDOFF-VALIDATION.md).

## Five workflow additions: setup → client review

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py doctor --workflow source
python3 skills/campaign-patch/scripts/campaign_patch.py check-changes --changes examples/changes.csv --out brief-review
python3 skills/campaign-patch/scripts/campaign_patch.py inventory --root examples/summer-launch --out asset-inventory
# Every audit now also writes findings.csv, including assets/pages with no findings.
python3 skills/campaign-patch/scripts/campaign_patch.py summarize --plan demo-review/plan.json --delivery demo-delivery --out client-summary
```

![Actual client summary generated from the sample verified delivery](docs/screenshots/revision-summary.png)

[Open the actual sample summary](docs/revision-summary.html) · [Validation](docs/VALIDATION-0.3.2.md)

`doctor` checks prerequisite presence, not rendering or OCR quality. Brief validation checks
rules, not campaign match counts. Inventory candidates still need parsing and review.
The client summary verifies source/delivery bytes and lists manual assets; creative approval
remains separate. [Commands, CSV export details and limits](skills/campaign-patch/references/workflow-kit.md).

## Change requests

```json
{
  "changes": [
    {"id": "date", "old": "June 12", "new": "June 19", "aliases": ["12 June"]},
    {"id": "offer", "old": "20%", "new": "25%", "files": ["emails/*", "*.svg", "*.png", "*.pdf"]}
  ]
}
```

`aliases` are **discovery only**; `plan`/`apply` still require explicit literal forms. `files`
scopes both workflows. `expected_matches` can enforce exact replacement counts in plans.
`scope: "url"` edits complete quoted HTML/SVG href/src values; plaintext links use text scope.
No regex replacement or broad semantic inference is performed.

Read the [source-edit contract](skills/campaign-patch/references/format-support.md) and
[discovery contract](skills/campaign-patch/references/discovery.md) for supported formats,
confidence, aliases, exclusions, limits and exit codes.

## Development and proof

See [Contributing](CONTRIBUTING.md) for starter tasks, a dependency-free demo, and bug-report
and pull-request guidance.

```sh
python3 -m unittest discover -s tests -v
```

Tests cover unchanged originals, HTML/subtitle protection, literal boundaries, aliases,
confidence, OCR boxes, PDF page coverage, missing tools, stale sources, altered plans,
output integrity and path handling. Actual OCR/PDF integration tests skip explicitly if
optional executables are missing. The dedicated CI OCR job installs them and runs the
seeded evaluation. A renderer job installs optional dependencies for the three-format
workflow and failure cases. [Validation records](docs/VALIDATION.md).

Screenshots are Chromium captures of actual generated reports and source renders. Optional
render checks need Playwright and its Chromium browser:

```sh
python3 tests/check_audit_render.py --audit demo-audit
python3 tests/check_render.py --review demo-review --delivery demo-delivery
python3 tests/check_rebuild_render.py --delivery demo-rebuilt
```

Use `--chromium /path/to/chromium` for an existing browser. Rebuilding the synthetic media
fixtures uses the optional development-only `tests/build_sale_demo.py` (Playwright + reportlab).

MIT licensed. Campaign content, previews and reports stay local unless you choose to share them.
