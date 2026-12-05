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

## What 0.4.0 does

| Workflow | Output |
|---|---|
| Find details in PNG/JPEG | Local English OCR, confidence, highlighted locations |
| Inspect PDF exports | Per-page raster/OCR plus positioned encoded-text findings when available |
| Find variations | `20%`, `20 percent`, `twenty percent`, case/spacing variants and explicit aliases |
| Connect an export to a source | Display a supplied mapping; never invent provenance |
| Revise supported sources | Exact edits in text, Markdown, HTML, SVG text and SRT/VTT captions |
| Verify a patch set | Check planned output bytes; refuse stale plans and overwrite attempts |
| Rebuild explicitly mapped exports | Static SVG → PNG and HTML → PNG/single-page PDF, separate from originals |
| Check generated exports | Actual size/page count, requested-field OCR, text bounds, resources and before/after report |
| Revise HyperFrames video sources | Exact mounted-scene text and declared string variables; separate original/revised MP4s |
| Check selected video moments | Explicit timestamps, fresh decoded-frame OCR, actual geometry/fps/duration and source integrity |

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
supported templates. Optional HyperFrames video revisions need an explicitly installed
**HyperFrames 0.10.15**, Node.js 22.19+, Chromium, FFmpeg/ffprobe and Tesseract. This adapter
executes trusted project JavaScript and has been render-tested on Linux; it does not use the
static renderer's sandbox. [Setup and video contract](skills/campaign-patch/references/hyperframes.md).
No hosted OCR or extra API key is used. Codex itself uses your normal account/model access.

## Demo 1: revise the campaign video source

The six-second, two-scene HyperFrames project in `examples/hyperframes-launch` has the old
20% offer and June 12 launch. The offer is bound to a declared string variable with a mount
override and fallback text. The revision updates all three source occurrences plus the date,
preserving scripts, styles, clip timing and asset references.

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py video-plan --root examples/hyperframes-launch --changes examples/sale-changes.json --samples examples/video-samples.json --out demo-video-plan

# Inspect the source diffs. Render only trusted projects with an explicitly installed CLI.
python3 skills/campaign-patch/scripts/campaign_patch.py video-render --plan demo-video-plan/video-plan.json --out demo-video --hyperframes /absolute/path/to/video-tools/node_modules/.bin/hyperframes

python3 skills/campaign-patch/scripts/campaign_patch.py verify-video --plan demo-video-plan/video-plan.json --out demo-video
```

Add `--chromium /path/to/chromium` to select an existing browser. The delivery contains both
MP4s, the revised source project, frame pairs, renderer logs and a review report. The sample
expects the offer at **1.5s** and date at **4.5s**. These are selected checks, not proof that
every frame is current. Watch the full videos for text, motion, transitions and audio.
Narration, script-generated text and finished-video retouching are outside this adapter.

![Actual decoded MP4 frame comparison at 1.5 seconds](docs/screenshots/video-offer-1280.png)

[Actual before/after sample](docs/video-demo/report.html) ·
[Video limits and trust model](skills/campaign-patch/references/hyperframes.md)

## Demo 2: rebuild the forgotten exports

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

## Demo 3: catch the forgotten export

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

## Demo 4: revise supported source files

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
seeded evaluation. A renderer job installs optional dependencies for the three-format
workflow and failure cases. [Validation records](docs/VALIDATION.md).

Screenshots are Chromium captures of actual generated reports and source renders. Optional
render checks need Playwright and its Chromium browser:

```sh
python3 tests/check_audit_render.py --audit demo-audit
python3 tests/check_render.py --review demo-review --delivery demo-delivery
python3 tests/check_rebuild_render.py --delivery demo-rebuilt
python3 tests/check_video_render.py --delivery demo-video
```

Use `--chromium /path/to/chromium` for an existing browser. Rebuilding the synthetic media
fixtures uses the optional development-only `tests/build_sale_demo.py` (Playwright + reportlab).

MIT licensed. Campaign content, previews and reports stay local unless you choose to share them.
