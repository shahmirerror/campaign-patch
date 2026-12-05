# Validation record — 0.4.0

Executed December 5, 2026 in Linux Cloud, Python 3.12.14, Node.js 24.22.3,
HyperFrames 0.10.15, Chromium 156, local FFmpeg/ffprobe and Tesseract 5.5.0.

## Tests actually executed

The full suite with `CAMPAIGN_HYPERFRAMES` pointing to an explicitly installed 0.10.15
CLI: **100 tests passed, no skips**, in 119.130 seconds. This includes the 78 existing
source/discovery/static-rebuild tests and 22 HyperFrames tests, with real rendering,
MP4 decoding, OCR and fresh video verification. The final attribute-parser guard was
also rerun with its focused tests; it produces a byte-identical demo plan and render inputs.

Video coverage includes template text, declared defaults, per-mount string values, fallbacks,
protected scripts/styles/timing/attributes, HTML escaping, aliases remaining discovery-only,
malformed JSON, missing matches/counts, unused HTML, source/asset drift, edited plans,
mount traversal/missing/external paths, invalid samples and incomplete field coverage,
size/time/fps budgets, output placement, missing tools, unedited binary assets, and refusal
of skipped/incomplete HyperFrames browser checks. Actual integration checks demonstrate
unchanged original bytes, correct new values at selected times, a missing-value result at
the invisible entrance frame, and rejection of extra or modified output files.

## Actual video workflow

The fixture is an existing six-second, two-scene HyperFrames project. The offer is a
bound variable with a declared default, per-mount override and text fallback. The date is
scene-template text. The plan performs four literal source replacements across three
mounted HTML files. Scripts, styles, clip timing, dimensions and IDs were compared against
the delivered revised project and remain unchanged.

| Measure | Observed |
|---|---|
| Original and revised dimensions | 640 × 360 |
| Frame rate | 30 fps |
| Duration | 6.0 seconds each |
| Audio streams | 0 each (silent fixture) |
| 1.5s requested-field OCR | 25%, no recognized old candidate |
| 4.5s requested-field OCR | June 19, no recognized old candidate |
| Sample-wide OCR coverage | Inspected for both samples |
| Fresh verification | VERIFIED_VIDEO_BYTES_REVIEW_REQUIRED |
| Original project bytes changed | 0 |

The actual adapter runs HyperFrames checks and local strict renders in temporary project
copies, then ships the clean revised project and separate MP4s. Source defaults and mount
values are revised together so runtime variable application does not restore the old offer.
A preliminary plain-text project also ran through the actual `video-plan`, `video-render`
and `verify-video` CLI commands successfully. The final variable-based fixture was exercised
by the integration test calling the same adapter functions.

The initial automatic GPU capture path stalled in this Cloud environment. Conservative
software/low-memory capture with bounded protocol/readiness timeouts completed the actual
renders. The adapter retains those settings and does not queue behind another account
render. This is a tested environment workaround, not a general performance claim.

Dimensions, hashes, sample findings and scope: [video-eval.json](video-eval.json).
The portable [video report](video-demo/report.html) includes actual MP4s, decoded frame pairs
and the revised source project. Local receipts/renderer logs are omitted from that public
sample; reproduce a verifiable receipt with the documented CLI commands.

## Playback and visual evidence

`tests/check_video_render.py` ran at 1280 and 390 px. Both actual MP4s decoded with six-second
metadata and 640 × 360 geometry. Both played to the end in Chromium, presenting at least
170 frames each; four sampled preview images decoded, with no horizontal report overflow.
Screenshots capture the actual players and original/revised offer/date frame pairs.

The offer/date pairs and 12-frame filmstrips of each MP4 were visually inspected for the
changed text and gross layout problems. This is sampled visual inspection plus a full
technical playback check, not frame-by-frame human approval. There is no narration or
music in this fixture, so audio editing/preservation is not established by it.

The installable ZIP was extracted into a fresh directory, every bundled file compared
against the skill source, and its standalone `video-plan` command executed successfully.
No renderer or dependencies are bundled in the ZIP.

## Limits and hosted checks

Trusted HyperFrames source projects only; rendering executes project JavaScript and can
resolve network dependencies. This is separate from the static rebuild sandbox. No native
editor/finished-MP4 retouching, script-generated text edits, narration changes, or publication.
Sampled OCR cannot establish every-frame correctness. Watch/listen to complete deliverables.
Unsigned local receipts retain HyperFrames render-time checks rather than independently
rerunning the renderer. Only Linux actual video rendering has been validated.

The Linux renderer CI job now installs pinned HyperFrames, Node.js and FFmpeg, and enables
the real video integration test. Previous hosted jobs could not start because of the
GitHub account billing lock. Consult current Actions runs; no hosted/cross-platform success
is inferred from this Linux run.

Historical records: [0.3.0](VALIDATION-0.3.md) · [0.2.0](VALIDATION-0.2.md) · [0.1.0](VALIDATION-0.1.md).
