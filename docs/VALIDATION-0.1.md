# Validation record — 0.1.0

Executed on December 4, 2026 in the selected Linux Cloud environment with Python 3.12.14
and headless Chromium. This records observed checks, not a guarantee for arbitrary assets.

## Automated behavior checks

`python3 -m unittest discover -s tests -v`: **27 tests passed**.

Coverage includes an actual plan/apply/verify CLI round trip; original-byte preservation;
UTF-8 BOM and CRLF caption preservation; cue timing and inline-tag preservation;
HTML script/style/template/comment protection; quoted URL handling and escaping;
SVG geometry preservation and XML parseability; literal boundaries; simultaneous rules;
file scoping; missing/count-mismatched requests; stale and modified plans; newly added
source files; modified/missing/extra output files; altered receipt/review; path traversal;
symlink exclusion; interrupted write cleanup; source-size cap; report HTML escaping;
and manual handling of binary, malformed or non-UTF-8 sources.

The tests caught a review-integrity bug involving newline normalization. Review HTML
now uses explicit UTF-8 byte writes and byte comparison; the real CRLF CLI test passes.

## Complete demo

The included seven-asset campaign produces **14 replacements across six source files**:
7 date replacements, 6 discount replacements and 1 complete HTML URL replacement.
Originals remain unchanged. `flattened-story.png` is deliberately not revised; it is
listed for manual/native-tool work. Final tool status:

```text
VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW
```

The `voiceover.txt` change is only a script edit. No audio was generated or listened to,
and no subtitle synchronization against finished video is claimed.

## Render checks

`tests/check_render.py` was run against the generated demo review and patch set using
Playwright and `/usr/bin/chromium`. Playwright is optional development tooling, not
a runtime dependency of the skill CLI.

- Review HTML rendered at 1280 px and 390 px with no document-level horizontal overflow.
- Revised landing page rendered at both widths with the new offer, date and URL present.
- Landing offer container did not overflow.
- Revised SVG rendered with its new date/discount; every SVG text box stayed within canvas bounds.
- Saved screenshots were visually inspected. A cramped mobile table was changed to stacked,
  labeled rows and the render checks were rerun.

Screenshots are in `docs/screenshots/`. `docs/example-review.html` is a static copy of the
sample plan review; generate a new plan for your own campaign.

## Skill packaging

Skill YAML frontmatter, its linked format reference and Codex interface metadata were
parsed and checked. The complete skill was installed in this Cloud environment's personal
skill directory. `codex debug prompt-input` exposed its name/description and SKILL.md path.
This is a discovery check, not a paid model evaluation of natural-language behavior.

## Limits

Windows/macOS and Python 3.10 are configured as GitHub Actions test targets. Consult the
[workflow runs](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml)
for their current results; the local run described above used Linux and Python 3.12.
Real client campaigns, native design applications,
OCR, speech transcription, finished-video edits and publishing have not been validated.
The CLI cannot establish that every old fact has disappeared from an entire campaign.
Its successful status applies to the supported changed-source patch set.
