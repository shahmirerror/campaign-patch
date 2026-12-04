# Install Campaign Patch

Extract this `campaign-patch/` folder into `~/.agents/skills/` for personal use,
or `<project>/.agents/skills/` for one project. Keep SKILL.md, agents/, references/,
scripts/ and LICENSE together. Start a new Codex chat and type `$campaign-patch`.

Requires Python 3.10+. Source editing uses the Python standard library only.
It edits supported UTF-8 source assets into a separate output folder. Optional read-only
image discovery needs local Tesseract; PDF previews need Poppler (`pdfinfo`, `pdftoppm`),
and `pdftotext` adds encoded-text checks. Optional mapped regeneration needs Python Playwright
and Chromium plus Tesseract (and Poppler for PDFs). It creates separate PNG/PDF exports from
current static HTML/SVG templates; see references/rebuild.md for dependencies and limits.
Native design projects and finished video require native-tool work. Read
references/format-support.md and references/discovery.md for the exact scope.

To inspect the CLI without executing any campaign edits:

```sh
python3 scripts/campaign_patch.py --help
```

Creating a plan and patch set does not publish or upload anything.
