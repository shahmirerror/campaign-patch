# Spreadsheet change briefs

Pass a comma-separated UTF-8 `.csv` file to `--changes` on `plan`, `audit` or `rebuild-plan`.
The CSV becomes the same validated rule list as a JSON brief. Generated plans embed those
rules, so `apply` and `verify` still take the plan rather than reopening the spreadsheet.
The input brief and campaign files are never modified by reading a CSV.

## Export from your spreadsheet

In Excel, choose CSV UTF-8 (comma delimited). In Google Sheets, download the intended sheet
as comma-separated values. A UTF-8 BOM, CRLF line endings and quoted comma-containing cells
are supported. Other workbook tabs are not imported. No `.xlsx`, semicolon-delimited CSV,
formula evaluation, date conversion, or connection to a spreadsheet account is included.

Format offers, prices, dates and IDs as text before entering them into the sheet. Review
the exported CSV: a spreadsheet can otherwise change leading zeros, dates or numeric formats
before Campaign Patch reads the file. The importer uses the values present in the export.

## Columns

Headers are case-sensitive, must be unique, and may appear in any order. Unknown headers
are errors. `id`, `old` and `new` are required; all other columns can be omitted.

| Column | Cell format | Blank/default |
|---|---|---|
| `id` | Unique change ID; surrounding whitespace removed | Required |
| `old` | Exact old text; whitespace preserved | Required |
| `new` | Exact new text; whitespace preserved | Required |
| `scope` | `text` or `url`; surrounding whitespace removed | `text` |
| `files` | Root-relative globs separated by `\|` | `*` |
| `expected_matches` | Positive whole number, up to 10 digits | At least one source replacement |
| `aliases` | Discovery phrases separated by `\|` | No explicit aliases |

Spaces around each `files` or `aliases` entry are trimmed. Empty entries, such as `*.md|`,
are errors. There is no pipe escape syntax; use JSON if an entry needs a literal pipe or
leading/trailing whitespace. Aliases are discovery-only and never authorize source edits.
Blank records are ignored; other records must have exactly as many cells as the header.

```csv
id,old,new,files,aliases
sale,20%,25%,emails/*|*.svg,20 percent|twenty percent
headline,"Hello, summer","Hello, autumn",*.md,
```

Use normal CSV quoting for commas and doubled quotes inside cells. Old/new values must
remain single-line. The existing literal boundary, URL-scope, overlap, file-path and
match-count rules apply unchanged. See [format-support.md](format-support.md).

## Limits and review

Maximum input size is 5 MiB and maximum rule count is 100. Malformed quoting, invalid
UTF-8, ragged rows, duplicate IDs and invalid rules fail with exit 2. Row-specific errors
include the CSV physical line number where available. Invalid CSV is rejected before
planning or creating output artifacts.

An accepted CSV is a valid change request, not creative approval. Inspect the actual
review diff and match counts. A source patch does not update flattened exports; discovery
still has OCR uncertainty, and regeneration still needs an explicit source map.
