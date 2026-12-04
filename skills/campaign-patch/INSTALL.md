# Install Campaign Patch

Extract this `campaign-patch/` folder into `~/.agents/skills/` for personal use,
or `<project>/.agents/skills/` for one project. Keep SKILL.md, agents/, references/,
scripts/ and LICENSE together. Start a new Codex chat and type `$campaign-patch`.

Requires Python 3.10+. The bundled command uses the Python standard library only.
It edits supported UTF-8 source assets into a separate output folder. Images, PDFs,
native design projects and finished video require manual/native-tool work. Read
references/format-support.md for the exact scope.

To inspect the CLI without executing any campaign edits:

```sh
python3 scripts/campaign_patch.py --help
```

Creating a plan and patch set does not publish or upload anything.
