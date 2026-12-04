# Campaign Patch

[![Checks](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml/badge.svg)](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml)

**The copy changed. Did the exports?**

A Codex skill and local Python tool for finding stale campaign details and making reviewable
source revisions. Catch the old offer inside a flattened graphic, even after the caption was
updated. Highlight the evidence, preserve originals, and say what still needs native-tool work.

![Actual audit highlighting the old discount and launch date inside a flattened story graphic](docs/screenshots/audit-stale-story-1280.png)

*Real local audit of the included synthetic campaign. The mapped SVG already says 25% / June 19;
its stale PNG still says 20% / June 12. The boxes are report overlays, not edits to the PNG.*

```text
Use $campaign-patch. We changed the offer from 20% to 25%
and moved the launch from June 12 to June 19.
Find the old details across the campaign and preview the supported source edits.
```

## What 0.2.0 does

| Workflow | Output |
|---|---|
| Find details in PNG/JPEG | Local English OCR, confidence, highlighted locations |
| Inspect PDF exports | Per-page raster/OCR plus positioned encoded-text findings when available |
| Find variations | `20%`, `20 percent`, `twenty percent`, case/spacing variants and explicit aliases |
| Connect an export to a source | Display a supplied mapping; never invent provenance |
| Revise supported sources | Exact edits in text, Markdown, HTML, SVG text and SRT/VTT captions |
| Verify a patch set | Check planned output bytes; refuse stale plans and overwrite attempts |

This version does **not** automatically edit PNG/JPEG/PDF exports, open native design projects,
transcribe finished videos, or publish campaigns. OCR findings are review candidates. A no-match
result is not an approval or proof that an asset is current.

## Install

```sh
git clone https://github.com/shahmirerror/campaign-patch.git
cd campaign-patch
```

Copy the **entire** `skills/campaign-patch` folder to `~/.agents/skills/campaign-patch/` for
personal use, or `<project>/.agents/skills/campaign-patch/` for one project. Keep both scripts,
the references, metadata and license. Start a new Codex chat and type `$campaign-patch`.

Python 3.10+ is required. The literal editing workflow uses only the standard library.
Optional image discovery requires **Tesseract with English language data**. PDF discovery
also requires **Poppler** (`pdfinfo`, `pdftoppm`); `pdftotext` is recommended for encoded text.
These tools must be on PATH. No hosted OCR, extra API key or Python packages are used by
the CLI. Codex itself uses your normal account/model access.

## Demo 1: catch the forgotten export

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

## Demo 2: revise supported source files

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

```sh
python3 -m unittest discover -s tests -v
```

Tests cover unchanged originals, HTML/subtitle protection, literal boundaries, aliases,
confidence, OCR boxes, PDF page coverage, missing tools, stale sources, altered plans,
output integrity and path handling. Actual OCR/PDF integration tests skip explicitly if
optional executables are missing. The dedicated CI OCR job installs them and runs the
seeded evaluation. [Validation records](docs/VALIDATION.md).

Screenshots are Chromium captures of actual generated reports and source renders. Optional
render checks need Playwright and its Chromium browser:

```sh
python3 tests/check_audit_render.py --audit demo-audit
python3 tests/check_render.py --review demo-review --delivery demo-delivery
```

Use `--chromium /path/to/chromium` for an existing browser. Rebuilding the synthetic media
fixtures uses the optional development-only `tests/build_sale_demo.py` (Playwright + reportlab).

MIT licensed. Campaign content, previews and reports stay local unless you choose to share them.
