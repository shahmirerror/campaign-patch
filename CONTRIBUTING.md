# Contributing to Campaign Patch

Campaign Patch helps teams find stale campaign details and produce reviewable source
revisions. Useful contributions include reproducible bug reports, clearer setup instructions,
small synthetic campaign examples, and fixes backed by failure cases.

## Start with a small task

- Reproduce the source-edit demo below on your operating system and report unclear steps.
- Add a synthetic example of a literal boundary, HTML attribute, or subtitle timing case.
  State the expected replacements and the text that must remain unchanged.
- Improve an error message with the command that triggered it and an actionable next step.
- Improve the explanation of OCR uncertainty without presenting a no-match as approval.

These are contribution ideas, not confirmed bugs. Check existing issues and pull requests
before starting. Discuss format extensions and renderer changes before a large implementation.

## Run the source-edit demo

Clone the repository and use Python 3.10 or newer. From the repository root:

```sh
python3 skills/campaign-patch/scripts/campaign_patch.py plan --root examples/summer-launch --changes examples/changes.json --out ../campaign-patch-review
python3 skills/campaign-patch/scripts/campaign_patch.py apply --plan ../campaign-patch-review/plan.json --out ../campaign-patch-delivery
python3 skills/campaign-patch/scripts/campaign_patch.py verify --plan ../campaign-patch-review/plan.json --out ../campaign-patch-delivery
```

Use fresh output directories outside the campaign. Inspect the plan's `review.html` before
applying it, then inspect the delivery report and revised files. This demo needs only the
Python standard library; it makes 14 literal replacements in six files and preserves originals.
Use `python` or `py -3` if that is your Python command.

Image/PDF discovery and export rebuilding have optional dependencies. See the
[README setup](README.md#install), [discovery contract](skills/campaign-patch/references/discovery.md),
and [rebuild contract](skills/campaign-patch/references/rebuild.md) before running those workflows.

## Report a problem

Include your OS, Python version, exact command, relevant tool versions, expected result,
and actual result or error. Attach the smallest synthetic input that reproduces the problem.
For an OCR issue, include the expected text and the reported confidence/coverage uncertainty.
For a rendering issue, include dimensions, page count and before/after observations.

Do not upload client campaigns, credentials, personal data or proprietary artwork.
Replace sensitive content with a synthetic fixture before sharing logs or reports.

## Submit a pull request

1. Branch from current `main` and keep the change focused on one problem.
2. For behavior changes, add a regression case that fails before the fix. Preserve originals,
   path confinement, stale-plan checks and output-integrity checks.
3. Run the relevant existing tests; the full suite is:

   ```sh
   python3 -m unittest discover -s tests -v
   ```

4. Report the actual result, including skipped tests and missing optional tools. For docs-only
   changes, check links and run any commands you introduce; new tests are unnecessary.
5. Explain the user-visible problem, resulting behavior, and validation in the PR description.
   Use `Co-authored-by:` only for people who actually contributed, with their agreed identity.

Optional integration tests can skip when tools are missing; a passing test run with skips
does not establish OCR or renderer support. See [validation records](docs/VALIDATION.md).
Screenshots should show actual generated output with synthetic content. Keep automated
checks and the need for human visual review clear in examples and documentation.
