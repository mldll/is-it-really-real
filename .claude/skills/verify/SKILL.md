---
name: verify
description: Run the offline quality gate (ruff format check, ruff lint, mypy strict, pytest without live tests, inline-dependency check) and report the result. Use before committing and whenever correctness of the current change is in question.
argument-hint: "[--full | --fast | --static]"
allowed-tools: Bash(bash scripts/dev/verify.sh:*) Bash(uv sync:*) Bash(uv run:*)
metadata:
  internal: "true"
---

# Verify

Tier: `$ARGUMENTS` (empty means `--full`). Tiers and when each one is enough:
`docs/dev/WORKFLOW.md`, "Checks". The gate before a PR is merged is always the full tier.

1. If dependencies changed or imports fail, run `uv sync`.
2. Run `bash scripts/dev/verify.sh $ARGUMENTS`. The full tier takes 10-12 minutes, longer than
   one foreground command may run: start it in the background (Bash `run_in_background`) and
   wait for its completion notice; do not start a second copy while it runs. The static tier
   (about 2 minutes) may run in the foreground.
3. Report a compact table: step, result, and for failures the first relevant error lines. A
   `NOTE: IRR_REQUIRE_TOOLS is not set` line means the person's `irr-dev` environment lacks the
   variable: pass the note on (`docs/dev/DEV-SETUP.md`, section 1).
4. If anything fails, fix it and run the script again. Never:
   - delete, skip, or `xfail` a test to make the run green,
   - loosen a cap, gate, or threshold from `docs/EVIDENCE-RULES.md`,
   - add `# type: ignore` or `# noqa` without a one-line reason in the same comment.
5. While iterating, focused runs are fine: `IRR_REQUIRE_TOOLS=1 uv run pytest tests/test_x.py -q`.
6. Live tests (`pytest -m live`) are not part of verify. Mention them only if the task touched
   network code; they run on the maintainer's machine (see `docs/TESTING.md`).
