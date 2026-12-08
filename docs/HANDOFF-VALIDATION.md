# Source handoff validation

Executed 8 December 2026 in the Linux Cloud workspace.

`python -m unittest discover -s tests -v`: **89 tests passed, no skips**. The 11 new bundle
tests cover CLI packaging, exact inventory, source/delivery preservation, private/unrelated
file exclusion, reproducible archive bytes, offline verification, stale/tampered inputs,
unsafe/duplicate/symlink entries, malformed ZIP/manifests, size limits, receipt disagreement,
concurrent delivery changes, existing destinations and atomic publication races. The
existing source, OCR/PDF and renderer integration tests also passed.

## Actual sample delivery

The standard `examples/summer-launch` JSON brief ran through `plan`, `apply`, `bundle`,
and `verify-bundle`. The source plan contained six files and 14 literal replacements.
Source hashes were unchanged after packaging. The ZIP was opened and its inventory and
README were inspected: six patched sources plus receipt, review, manifest and handoff guide
(ten entries total). The guide names the excluded `flattened-story.png` manual asset and
explains that this is a patch set rather than a complete campaign.

Actual sample ZIP SHA-256: `346543ebe5c529db6f9156f6e1ec1deaa2ef863827ddb60fae865a72c8722cf9`.

A final `verify-bundle` check passed after the last implementation change. Tests additionally
prove that offline ZIP verification works after removing the source, delivery and plan.

These checks do not establish creative approval or authenticity: the manifest and receipt
are unsigned. Cross-platform and GitHub-hosted execution are not claimed. Existing
source/render validation records remain in [VALIDATION.md](VALIDATION.md).
