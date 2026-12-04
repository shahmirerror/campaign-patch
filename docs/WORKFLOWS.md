# Sample workflows — 0.3.0

## Rebuild the exports from current sources

Run the three rebuild commands in README Demo 1. Explicit mappings select `story.svg`
for `story.png`, `landing.html` for `landing.png`, and `flyer.html` for `flyer.pdf`.
Current sources already contain 25% / June 19. The CLI writes separate new exports,
checks their actual dimensions and requested text, and creates a before/after report.
Inspect the report and actual files; `REVIEW_REQUIRED` remains even when automation passes.

The committed [sample report](rebuild-demo/report.html) shows the actual three-format run.
For a different campaign, supply its real source mapping and inspect preflight failures.
Scripts, external resources and native projects are outside the static renderer.
See [the complete contract](../skills/campaign-patch/references/rebuild.md).

## The offer changed, but the exports did not

Run the read-only sale-change audit from the README. No edits or regeneration occur.

| Asset | Seeded state | Expected observation |
|---|---|---|
| caption.md | Approved date/offer | New forms seen |
| story.svg | Approved editable source | New forms seen |
| stale-story.png | Old export | Old discount/date highlighted; supplied source map shown |
| discount-card.jpg | Old words/date order | `20 percent` and explicit `12 June` alias found |
| poster.pdf page 1 | Old words/date | `twenty percent` and old date found; PDF text-layer method labeled |
| poster.pdf page 2 | Approved words/date | `twenty-five percent` and new date found |
| unrelated-growth.png | Different `120%` figure | No requested form found; never labeled approved |

The public label set measures 12 asset/page/field/state outcomes, not every individual text
occurrence. OCR-wide uncertainty remains independent of matching the labeled fields. This
fixture is useful for reproducibility, not a claim of general accuracy.

## Make the actual copy revision

Run `plan`, inspect its exact diffs, then `apply` and `verify` using the summer-launch example.
Fourteen source replacements are expected. The image stays on the manual list: revising an
SVG does not retroactively change a PNG. A voiceover script edit does not regenerate audio.

## A postponed event

Supply exact old/new dates and any authorized old forms in `aliases`. Use `audit` to find
them in copy/posters/PDF pages. Check context for past events and legal conditions, then
create file-scoped literal rules for supported sources. Do not infer which calendar Friday
was intended or automatically edit historical references.

## The client says “everything is updated”

Audit the delivered folder. Inspect not-inspected and partial/uncertain coverage first;
zero old candidates is not meaningful if the assets were unreadable. Review old candidates
in their real page/image positions. Use explicit supplied source maps to find the right
editable project, and re-export it with an appropriate native tool. This release does not
perform that native-tool regeneration. Reaudit the new export in a separate output folder.

## Automate a review gate

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py audit \
  --root <delivery-folder> --changes <changes.json> --out <new-audit-folder> \
  --fail-on-findings
```

Exit 1 signals old candidates, uncertainty, uninspected assets, or nothing inspected. Read
the JSON to distinguish them. Exit 2 is a command/setup error. Exit 0 does not certify the
whole campaign; it reports no recognized old forms or known gaps in the recorded scope.
