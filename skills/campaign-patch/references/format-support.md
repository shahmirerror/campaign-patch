# Format support and matching contract

This is the **literal source-editing** contract. Optional read-only image/PDF discovery,
normalization, aliases, confidence and source-map behavior are in [discovery.md](discovery.md).

## Automatic source editing

| Format | What changes | What is preserved / limited |
|---|---|---|
| UTF-8 `.txt`, `.md` | Literal text occurrences | Case-sensitive; Markdown is source text, not parsed prose. A match can occur in a link, code block or example: review the diff and scope the file. |
| `.html`, `.htm` | Text-node content outside script, style and template | Comments, arbitrary attributes and executable content are not edited. The script does not run JavaScript or render the page. Hidden DOM text may still be included. |
| `.svg` | Text inside text/tspan/title/desc elements | Geometry, style and other text are not edited. XML must parse before and after. Text changes can still overflow: visual review is separate. |
| `.srt`, `.vtt` | Cue text following a timing line | Cue IDs, timing lines, blank lines, inline tags, NOTE/STYLE/REGION metadata and newline bytes are preserved. The tool does not validate caption syntax or synchronization. |

All inputs must be UTF-8 (a UTF-8 BOM is preserved). Maximum 5 MiB per editable file and 50 MiB total editable source; campaigns with more than 2000 inventoried file entries are rejected. Non-UTF-8 files, malformed SVG and binary-looking text are marked for manual review.

## Rules

JSON document: `{"changes": [...]}`. A UTF-8 CSV brief can supply the same rules; see [spreadsheet-briefs.md](spreadsheet-briefs.md). Each entry requires a unique `id`, `old`, and `new`. Values must be nonempty, different, single-line strings, at most 2000 characters. Optional fields:

- `scope`: `text` (default) or `url`.
- `files`: a nonempty list of root-relative, case-sensitive glob patterns (default `['*']`). Matching uses Python `fnmatchcase`: `*` **also matches slashes**. `*.html` includes nested HTML. `emails/*` includes every descendant of emails. Paths are never renamed.
- `expected_matches`: positive integer, the required total replacements for that rule. A mismatch blocks apply. Without it, at least one replacement per rule is required.
- `aliases`: up to 30 nonempty single-line strings (2000 characters each), used only by `audit` to find old forms. They do not affect literal edits or replacement counts.

Text matches are literal, case-sensitive and require no adjacent Unicode word characters. Thus `20%` does not match inside `120%` or `20%off`; punctuation and spaces are allowed alongside it. No fuzzy matching, case folding, Unicode normalization or semantic inference. Write separate rules for `20 percent` and `20%`. Overlapping old values within one scope are rejected to avoid ambiguous replacements; use separately reviewed passes when necessary. All replacements within a pass are simultaneous, so new text is not processed as another rule's old text.

`url` rules match complete **quoted** href/src/xlink:href values in HTML/SVG after entity decoding. Unquoted URLs are not edited. Other attributes and CSS URLs are not edited. To update Markdown URLs or plain-text links use a `text` rule scoped to those files. Validate the destination separately; the tool makes no network requests.

HTML entities and text split across tags can prevent a phrase match: `June&nbsp;12` or `June <strong>12</strong>` will not match `June 12`. An unmatched required rule blocks the plan, but a rule that matches somewhere else cannot establish that all variants were found. Treat the inventory and diff as a review aid, not a comprehensive content audit.

## Exclusions and manual work

Hidden files/directories, dependency/generated directories (`node_modules`, `vendor`, `dist`, `build`, `__pycache__`), symlinks, and `.pem`/`.key` files are excluded without reading their content. Keep only campaign assets in the selected source root; this is not a general secret detector.

Every format unsupported for **editing** is listed for manual review by `plan`, including PNG, JPG, GIF, PDF, PSD, AI, MP4, MOV and native editor projects. Use the separate `audit` command for read-only PNG/JPEG/PDF discovery. For separately requested static source-linked regeneration, see [rebuild.md](rebuild.md). Neither source editing nor discovery preserves editability through image conversion or certifies every asset's contents. Empty folders are not deliverables.

## Integrity and statuses

Planning records source hashes, requested rules, counts, proposed UTF-8 content and diffs. Apply recomputes the plan against the source and refuses stale sources, newly inventoried files or changed plan content. Plans are review artifacts, not cryptographically signed approvals. An attacker able to rewrite both the source and plan is outside this local tool's trust model.

Apply writes a new separate directory, rechecks sources, then publishes that directory by rename. It never replaces original assets or an existing output folder. Verify recomputes the source plan and checks the exact patched file set and bytes, receipt and review HTML. Keep the source snapshot unchanged until verification completes. Interrupted output staging directories may remain after a forced process kill; they are not completed deliveries.

- `READY`: literal edits can be applied; this is not a creative approval.
- `READY_WITH_MANUAL_REVIEW`: editable changes found, unsupported/unparseable assets remain.
- `BLOCKED`: a required match/count failed. Plan artifacts are still available; exit 2.
- `PATCH_SET_WRITTEN`: output created; verification still required.
- `VERIFIED_PATCH_SET`: expected changed-file set and bytes verified against current source.
- `VERIFIED_PATCH_SET_WITH_MANUAL_REVIEW`: patch set verified; manual assets remain.

Successful commands exit 0; blocked plans and errors exit 2. Manual-review status is visible in both the report and status word but does not by itself cause a nonzero exit. Exit 0 never means the whole campaign is ready to publish.
