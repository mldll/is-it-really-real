---
name: new-script
description: Scaffold a new single-purpose skill script (CLI + JSON envelope + tests) that follows docs/SCRIPT-CONTRACT.md. Use whenever a task adds a script under skills/is-it-really-real/scripts/.
argument-hint: "<script-name> <one-line purpose>"
metadata:
  internal: "true"
---

# Add a skill script

Arguments: `$ARGUMENTS` (script name without `.py`, then a one-line purpose).

1. Re-read `docs/SCRIPT-CONTRACT.md`. The script must satisfy every rule in it.
2. Create `skills/is-it-really-real/scripts/<name>.py` with:
   - a PEP 723 header (`requires-python = "==3.14.*"`, exact runtime dependencies),
   - a module docstring: purpose, inputs, outputs, what the result means and does **not** mean,
     and a usage example,
   - argument parsing via `irr_common.cli` helpers (`--run`, `--out`, exit codes),
   - a pydantic `Result` model; output written with `irr_common.envelope` under schema
     `irr.<name>/1`,
   - a short stdout summary ending with `-> <output path>`,
   - logic in pure functions that tests can call without the CLI.
3. Create `tests/test_<name>.py` covering: happy path on fixtures, malformed input (exit code 2),
   missing tool/service (exit code 3), offline behaviour, and determinism (same input, same result).
4. Add runtime dependencies with `uv add <pkg>` **and** in the PEP 723 header.
5. If the script produces evidence that can satisfy a gate, register its gate predicate as
   specified in `docs/EVIDENCE-RULES.md` and test the predicate.
6. Update the script inventory in `docs/ARCHITECTURE.md`, and `docs/DATA-SOURCES.md` if the
   script uses an external service.
7. Run `/verify`.
