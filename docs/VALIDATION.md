# Validation record — 0.2.0

Executed on December 4, 2026 in the selected Linux Cloud environment with Python 3.12.14,
Tesseract 5.5.0 and local Poppler tools. Exact tool versions and fixture SHA-256 values
are recorded in [discovery-eval.json](discovery-eval.json).

## Tests actually executed

`python3 -m unittest discover -s tests -v`: **59 tests passed**, including the actual PNG OCR
and two-page PDF integration tests. No optional integration tests were skipped locally.

The 27 existing source-edit tests still pass. New tests cover percent/number-word forms,
explicit aliases, old/new ambiguity, misleading numbers, confidence, OCR boxes/quoted text,
native PDF box scaling, source maps, missing tools, timeouts, empty scans, PDF truncation,
empty/out-of-scope campaigns, protected HTML/subtitle metadata, unchanged originals,
changed inventory and source drift during audit, report escaping and CLI exit behavior.

The real PDF demo exposed an OCR miss (`twenty` read as `wenty`). Encoded PDF text is now
checked separately when pdftotext is available, retaining its distinct method and the
OCR-wide uncertainty. Native text is not presented as a visual-quality certification.

## Seeded discovery evaluation

`python3 tests/evaluate_discovery.py --out <new-result.json>` ran the actual CLI against a
fresh copy of the committed sale-change fixtures, without mocked OCR or PDF output.

| Measure | Observed |
|---|---|
| Labeled asset/page/field/state cases | 12 |
| Expected labels detected | 12 |
| Unexpected labels | 0 |
| Missed labeled fields | 0 |
| Hits on the unrelated 120% negative | 0 |
| Old-detail candidates | 6 |
| Assets with uncertain OCR-wide coverage | 2 |
| Original fixture bytes changed | 0 |

These are small controlled English fixtures, not a representative client benchmark.
The metric is a set of asset/page/field/state labels, not an occurrence-level count.
Correct target labels do not establish that every word on a page was recognized correctly.

## Render verification

The actual discovery audit was rendered in Chromium at 1280 px and 390 px. Automated
checks verified five decoded media previews, eight finding boxes within their page
coordinate systems, three needs-source-edit assets, two new-value-seen sources, the
unrelated-number result, and the explicit export-to-source hint. Screenshots of the
highlighted stale graphic and mobile report were visually inspected.

The original source-revision demo was rerun with 0.2.0: 14 replacements in six files,
verified patch set with manual work remaining. Its review and landing page rendered at
both widths, and its revised SVG text fit within the canvas. Originals were preserved.

Reproducible checks: `tests/check_audit_render.py` and `tests/check_render.py`.
Optional Playwright is only needed for these development checks, not the CLI.
The portable [sample audit](sale-audit/audit.html) includes its preview copies.

## What remains unverified

Real client campaigns, other OCR languages, native design applications, finished video,
spoken audio and automatic export regeneration have not been evaluated. OCR may miss
or misread text; native PDF text may be hidden, clipped or inconsistent with its rendering.
File/page/timeout budgets can leave coverage gaps. Both workflows report their own scope
and cannot certify that an entire campaign is ready to publish.

Cross-platform jobs and a dedicated actual-OCR fixture evaluation are configured in
[GitHub Actions](https://github.com/shahmirerror/campaign-patch/actions/workflows/check.yml).
The previous hosted run could not start due to GitHub account billing; consult current
runs for hosted results. No cross-platform success is inferred from this Linux run.

[Historical 0.1.0 validation record](VALIDATION-0.1.md).
