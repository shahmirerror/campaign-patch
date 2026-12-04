# Campaign Patch

[![Checks](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml/badge.svg)](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml)

**The launch moved. Fix the campaign, not just the caption.**

A local Codex skill and dependency-free Python tool for last-minute campaign revisions.
Preview approved changes across copy, HTML, SVG text, and subtitles; produce revised source
files in a separate folder; verify the patch set and identify manual work left over.

![Actual Campaign Patch report: six revised source files, fourteen replacements, and one asset flagged for manual review](docs/screenshots/review-overview.png)

*Screenshot of the generated review from the included campaign. The demo changes June 12 →
June 19 and 20% → 25%; its flattened PNG is explicitly left for manual review.*

```text
Use $campaign-patch. The launch moved from June 12 to June 19,
and the offer changed from 20% to 25%. Update this campaign folder.
```

Version 0.1.0 is a working source-editing MVP. It does not edit arbitrary Photoshop,
Figma, Illustrator or video project files. It does not perform OCR or transcription.
Flat graphics, finished videos and unsupported files are listed for manual review.

## Install the skill

Clone this repository:

```sh
git clone https://github.com/shahmirerror/campaign-patch.git
cd campaign-patch
```

Copy the **entire** `skills/campaign-patch` directory into either:

- `~/.agents/skills/campaign-patch/` for personal use;
- `<project>/.agents/skills/campaign-patch/` for one project.

Start a new Codex chat and invoke `$campaign-patch`. Python 3.10+ is required. No API keys,
pip packages, Node installation or network access are required by the bundled CLI.
Codex itself uses your normal account/model access. This repository has not been published
to a marketplace, so no marketplace installation command is claimed.

## See the demo

| Original story | Revised editable SVG, rendered |
|---|---|
| ![Original: 20 percent, June 12](examples/summer-launch/flattened-story.png) | ![Revised: 25 percent, June 19](docs/screenshots/story-after.png) |

[View the sample revision report](docs/example-review.html).
The PNG at left is a flattened reference; it remains on the manual-review list. The
right image is a screenshot of the revised SVG, not an automatically edited PNG.

### Revised landing page

![Actual rendered landing page with the revised launch date and discount](docs/screenshots/landing-1280.png)

The screenshots come from the real local CLI demo and Chromium renders. They are not
generated concept images. To reproduce them after running the demo, install Playwright
and its Chromium browser as optional development tools, then run:

```sh
python3 tests/check_render.py --review demo-review --delivery demo-delivery
```

Use `--chromium /path/to/chromium` to select an existing browser. The render check saves
desktop/mobile screenshots and asserts the demo's updated text, URL and layout bounds.

## Try the included campaign

From this repository directory:

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py plan \
  --root examples/summer-launch --changes examples/changes.json --out demo-review

# Read demo-review/review.html and inspect the proposed changes.
python3 skills/campaign-patch/scripts/campaign_patch.py apply \
  --plan demo-review/plan.json --out demo-delivery

python3 skills/campaign-patch/scripts/campaign_patch.py verify \
  --plan demo-review/plan.json --out demo-delivery
```

Use `python` or `py -3` if that is your Python command. Output folders must be new and
outside the source campaign. The demo makes 14 replacements in 6 supported source files.
Its flattened PNG still needs manual work; the tool deliberately leaves it untouched.

The delivery contains:

```text
demo-delivery/
  patched/             # changed supported files only, preserving relative paths
  receipt.json         # source-plan identity and proposed output hashes
  review.html          # differences, match counts, coverage and limitations
```

This is a patch set, not a complete export. Original source files are never replaced.
Merge reviewed changes into your actual creative project with its normal workflow.
Rendering, visual/audio approval and publishing are separate steps.

## Change requests

```json
{
  "changes": [
    {"id": "date", "old": "June 12", "new": "June 19", "expected_matches": 4},
    {"id": "discount", "old": "20%", "new": "25%", "files": ["emails/*", "*.svg"]},
    {"id": "cta", "old": "https://example.com/old", "new": "https://example.com/new", "scope": "url"}
  ]
}
```

Matching is literal, case-sensitive and bounded by non-word characters. Replacements
are simultaneous. `url` edits complete quoted href/src/xlink:href values in HTML/SVG;
plain-text URLs use `text` scope. No regex execution, fuzzy replacement or automatic date
inference. Read [the complete matching and format contract](skills/campaign-patch/references/format-support.md).

## What verification establishes

The tool recomputes the plan against the source, rejects stale or edited plans, and
checks the exact changed-file set and output bytes. It refuses to overwrite existing
output folders. Verify also rejects modified, missing or extra patched files.

`VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW` means those bytes were checked and manual assets
remain. It does **not** mean a campaign is ready to publish. No-match files may still
contain paraphrases, embedded image text, entity-split phrases or spoken old details.
SVG/HTML text changes can overflow. Review renders before delivery.

Plans and HTML reports contain campaign copy and paths. Keep them with the project;
they are local artifacts, not signed approvals or tamper-proof audit logs.

## Development and validation

```sh
python3 -m unittest discover -s tests -v
```

Tests exercise the actual CLI and temporary campaigns, including byte-preserved originals,
CRLF/BOM captions, protected markup, literal boundaries, plan drift, output tampering,
path escape attempts, symlinks, manual formats and blocked exits. See
[VALIDATION.md](docs/VALIDATION.md) for the checks actually performed on this release.

Ideas for later versions: OCR/transcript-assisted discovery, native editor adapters,
rendered layout checks and an asset-to-source map. These are not implemented in 0.1.0.

MIT licensed.
