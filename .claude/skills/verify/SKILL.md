---
name: verify
description: Run the full offline quality gate (ruff format check, ruff lint, mypy strict, pytest without live tests, inline-dependency check) and report the result. Use before committing and whenever correctness of the current change is in question.
allowed-tools: Bash(bash scripts/dev/verify.sh) Bash(uv sync:*) Bash(uv run:*)
---

# Verify

1. If dependencies changed or imports fail, run `uv sync`.
2. Run `bash scripts/dev/verify.sh`.
3. Report a compact table: step, result, and for failures the first relevant error lines.
4. If anything fails, fix it and run the script again. Never:
   - delete, skip, or `xfail` a test to make the run green,
   - loosen a cap, gate, or threshold from `docs/EVIDENCE-RULES.md`,
   - add `# type: ignore` or `# noqa` without a one-line reason in the same comment.
5. Live tests (`pytest -m live`) are not part of verify. Mention them only if the task touched
   network code; they run on the maintainer's machine (see `docs/TESTING.md`).
