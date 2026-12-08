# Workflow kit validation (0.3.2)

Validated locally on Linux/Python 3.12, 2026-12-08. These results describe the
included synthetic fixtures and this environment, not general campaign accuracy.

- `python -m unittest discover -s tests -v`: **111 passed**, no skips.
- Includes 13 new workflow tests, 9 CSV-brief tests, 11 bundle tests and the
  existing 78 source/audit/rebuild tests, including real local OCR/PDF/render checks.
- New cases cover missing dependencies/English data, language-list timeout, explicit
  missing browser, malformed briefs with no output, normalized CSV/JSON equivalence,
  escaped HTML/Markdown, excluded/symlink assets, formula-prefixed CSV cells,
  no-match/uninspected/uncertain page coverage, existing output preservation,
  stale/tampered sources/delivery, and re-verification before summary publication.

Actual combined CLI sample:

1. `doctor --workflow source` reported PREREQUISITES_FOUND.
2. `check-changes` normalized `examples/changes.csv` and wrote a brief review.
3. `inventory` exported the summer-launch assets without modifying them.
4. CSV → plan → apply produced six changed files and 14 literal replacements.
5. `summarize` verified that delivery and retained the flattened PNG as manual work.
6. `audit` on sale-change reported six old-detail candidates and wrote findings.csv
   with asset/page coverage rows as well as findings.
7. `bundle` → `verify-bundle` returned VERIFIED_BUNDLE_BYTES_REVIEW_REQUIRED.

The summary was rendered in installed Chromium through Playwright at 1280px and
390px widths. Both layouts passed a document horizontal-overflow check; desktop and
mobile screenshots were visually inspected. The initial mobile status-label overflow
was fixed before recording the committed screenshot. Browser HTML was supplied using
`set_content`; no campaign network resources were loaded.

[Actual portable summary](revision-summary.html) ·
[Actual desktop screenshot](screenshots/revision-summary.png)

Presence checks are not rendering guarantees. CSV escaping is a mitigation for common
formula interpretation, with lossless JSON available. Verified source bytes do not
approve visuals, unchanged assets, manual edits or publication. GitHub-hosted workflow
results must be checked separately; local results do not imply hosted checks ran.
