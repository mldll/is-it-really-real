# M9-03: One Python version, 3.14, for running and testing

- Status: done
- Tags: none (planning tags stay in the private plan; a published task is untagged)
- Depends on: none (the measurement it rests on, taken on the maintainer's machine, is recorded in ADR-0037
  and "Interface", section 3)
- Read first: `docs/decisions/0037-one-python-version.md`, `docs/decisions/0024-ci-modes-and-local-gate.md`
  (decision 8), `docs/decisions/0006-windows-runtime-support.md`, `docs/SCRIPT-CONTRACT.md`, `docs/TESTING.md`
  ("Windows"), `docs/dev/WORKFLOW.md` ("Checks"), `.github/workflows/windows.yml`, `scripts/dev/check_inline_deps.py`,
  `skills/is-it-really-real/scripts/doctor.py` (`MIN_PYTHON`, `check_python`)

## Goal

From v0.3.0 the skill runs on one Python version, 3.14, and is tested on that version alone, on Linux and on native
Windows. Every script's PEP 723 header and `pyproject.toml` require `==3.14.*`, so `uv` runs the scripts with 3.14
on every machine and downloads it when it is not installed. The release checks then run one Windows suite instead of
two, with `pytest -n auto`, and Linux runs on 3.14 instead of whatever Python uv found. ADR-0037, published with
this spec, records the decision; it amends ADR-0024 decision 8 and ADR-0006.

## Deliverables

1. **The pin.**
   - `requires-python = "==3.14.*"` in the PEP 723 header of every script in `skills/is-it-really-real/scripts/`
     (16 today) and in `pyproject.toml`; `uv.lock` regenerated with `uv lock`.
   - `scripts/dev/check_inline_deps.py`: `REQUIRED_PYTHON` and its docstring follow.
   - `pyproject.toml`: mypy `python_version = "3.14"`, ruff `target-version = "py314"`.
   - `doctor.py`: `MIN_PYTHON` becomes the required version, `(3, 14)`, and `check_python` reports any other
     version, not only an older one, with the hint saying that `uv run` fetches 3.14.
2. **The checks.**
   - `.github/workflows/windows.yml`: the matrix becomes one job on `3.14` (no matrix); the test step runs as
     decided in section 3 of "Interface"; `timeout-minutes` and the comments follow (the "oldest and newest"
     comment goes).
   - `scripts/dev/verify.sh` and `.github/workflows/ci.yml`: no version flag; the pin selects 3.14. If either
     needs one (uv picks another version in a test), add `--python 3.14` and say why in a comment.
3. **The documents.** Every statement of the supported or tested Python version says 3.14:
   - `docs/INSTALL.md` and `docs/DATA-SOURCES.md` (uv "fetches Python 3.14 when it is not installed");
   - `docs/SCRIPT-CONTRACT.md` (the header example), `CLAUDE.md`, `.claude/skills/new-script/SKILL.md`;
   - `docs/TESTING.md` (the cache warm-up for one version, and the Windows suite);
   - `docs/dev/WORKFLOW.md` ("Checks", the workflow table);
   - `docs/VALIDATION.md`, the current description of the release checks only (the results of past milestones,
     with their versions, stay as recorded).
4. **The ADR amendments.** ADR-0037 (`docs/decisions/0037-one-python-version.md`, published with this spec,
   `accepted`) records the decision. ADR-0024 and ADR-0006 each get an "Amended" line naming it, as in ADR-0006's
   existing one (ADR-0024: decision 8, the release checks run Linux and Windows on 3.14; ADR-0006: the Windows
   suite runs on one version).
5. **Tests** that name 3.11 follow the pin (`tests/test_check_inline_deps.py`, `test_ci_modes.py`,
   `test_irr_common_envelope.py`, `test_irr_common_rundir.py`, `test_settings.py`, `test_skill_package.py`); a test
   that guards a 3.11-only behaviour is kept if the behaviour can still occur on 3.14, otherwise removed with a line
   in "Decisions".

## Interface

1. `requires-python = "==3.14.*"`, the same string in all headers and `pyproject.toml`; `check_inline_deps.py`
   refuses any other.
2. `doctor.py --json`: the `python` check is `OK` on 3.14.x and `MISSING` on any other version, with the detail
   "Python <version> is not 3.14".
3. **The Windows test command** is `uv run --frozen pytest -q -n auto`, on 3.14 alone, in `windows.yml`,
   `TESTING.md` and `WORKFLOW.md` (measured on the maintainer's machine: the same results as in one process, in about
   a sixth of the time).

## Acceptance criteria

1. Every script header and `pyproject.toml` say `requires-python = "==3.14.*"`; `check_inline_deps.py` passes and
   refuses a header with `>=3.11` (test).
2. `uv run --frozen python -V` in the repository prints `Python 3.14.x` on a machine that also has a newer Python
   installed (`verify.sh` and `ci.yml` add no version flag unless this fails).
3. `doctor.py` reports `OK` on 3.14 and `MISSING` with the new detail for another version (test with a fake
   `Environment`).
4. `windows.yml` has one job on 3.14 and the test command of "Interface", section 3; a repository contract test
   pins both.
5. No document outside past results and the ADRs' history names 3.11 as supported or tested (a check with
   `grep -rn "3\.11"` over `docs/`, `CLAUDE.md`, `.claude/` and `skills/` lists only those).
6. ADR-0024 and ADR-0006 carry an "Amended" line naming ADR-0037, and `docs/decisions/README.md` lists ADR-0037.
7. `verify.sh` (full) passes, and the PR body says that the Python in its run is 3.14.

## Out of scope

- Python 3.15, or any version other than 3.14.
- Removing workarounds for behaviour that still occurs on 3.14 (for example the stdout encoding of ADR-0006, which
  changes only in 3.15).
- Modernising code for 3.14 beyond what `ruff check --fix` changes mechanically after the target change; a larger
  change found then is a follow-up.
- The private release-check template and the release notes (the maintainer's planning repository).
- Starting the `windows` workflow: the maintainer starts it on this task's branch before the merge (its own
  comment: "A change to this file is checked by starting it on the branch before merging"), and the PR lists it
  under "Needs maintainer attention".

## Decisions

- `check_inline_deps.py` also checks `pyproject.toml` `[project].requires-python` (Interface 1 names
  both); a problem there is one line `pyproject.toml: requires-python is ...`.
- `doctor.py`: `MIN_PYTHON` is renamed `REQUIRED_PYTHON` (`(3, 14)`), since it is no longer a minimum;
  the hint reads "run the scripts with `uv run`, which fetches Python 3.14 when it is not installed".
- The mechanical changes of the target move are kept: `ruff check --fix` removed 72 quoted annotations
  (UP037; 3.14 evaluates annotations lazily), and `ruff format` wrote `except A, B:` without
  parentheses (PEP 758) in 41 files. The code therefore no longer parses on Python 3.13 or older:
  run there outside `uv run`, a script stops with a `SyntaxError` at import before `doctor.py` can
  report the version (checked on 3.13; on 3.15.0b4 `doctor.py` reports "Python 3.15.0 is not 3.14").
  ADR-0037's consequence line was corrected to say so; users run the scripts through `uv run`, which
  picks 3.14 from the header.
- UP046 and UP047 (PEP 695 type parameters) are ignored in `pyproject.toml`: their fixes rewrite the
  generic `Envelope` model and its readers, beyond the mechanical changes (Out of scope); follow-up.
- The `imagehash` dev dependency loses its `python_full_version >= '3.12'` marker, and the two
  `skipif(sys.version_info < (3, 12))` marks of `tests/test_irr_common_perceptual.py` are removed:
  the case cannot occur on 3.14. `docs/DATA-SOURCES.md` drops the matching note.
- Tests naming 3.11 that are kept, because what they guard still holds on 3.14: the JSON depth limit
  (`test_irr_common_envelope.py`, the M5-08 attack) and the settings depth limit (`test_settings.py`)
  are decided by the check, not the interpreter; the symlink-loop test (`test_irr_common_rundir.py`)
  keeps both outcomes, since `resolve()` of a loop is not pinned on Windows. Comments in
  `irr_common/envelope.py` and `irr_common/settings.py` no longer name 3.11.
- `verify.sh` and `ci.yml` get no version flag: with 3.13 (system), 3.14.6 and 3.15.0b4 installed,
  `uv run --frozen python -V` in a fresh project environment printed `Python 3.14.6`; the contract test
  `test_the_suite_runs_on_the_pinned_python` asserts the suite runs on 3.14 and that neither file
  names a version.
- `windows.yml`: `timeout-minutes` 75 -> 45 (the M9-02 run took about 10 minutes on 12 workers; the
  runner has fewer cores), and the comment on cost speaks of one job.
- AC5's check is `test_no_current_document_names_python_3_11` (docs without ADRs and specs,
  `CLAUDE.md`, `.claude/`, the skill folder; VALIDATION.md before "Results by milestone").

## Outcome

- Every script header and `pyproject.toml` require `==3.14.*`; `check_inline_deps.py` checks both and
  refuses any other string; mypy and ruff target 3.14; `uv.lock` regenerated (numpy, pyee single
  versions, tomli dropped).
- `doctor.py` reports `OK` on 3.14.x only, otherwise `MISSING` with "Python <version> is not 3.14".
- `windows.yml` is one job on 3.14 running `uv run --frozen pytest -q -n auto` (timeout 45 minutes).
- Documents, `CLAUDE.md`, the `new-script` skill and the skill's `SKILL.md` say 3.14; ADR-0006 and
  ADR-0024 carry an "Amended" line naming ADR-0037. Deviation: ADR-0037's consequence on other Python
  versions was corrected (the code now uses 3.14 syntax; see "Decisions").

## Follow-ups

- PEP 695 type parameters for `Envelope`, `read_envelope` and `evidence.load` (UP046, UP047, now
  ignored): by any later task.
- Fallbacks for versions before 3.14 can become direct calls: `getattr(os.path, "isjunction", None)`
  (`irr_common/board_evidence.py`, `irr_common/outputs.py`), `getattr(path, "is_junction", None)`
  (`crop.py`), `getattr(os, "process_cpu_count", None)` (`forensics.py`); backlog B-028 (junctions
  not detected on 3.11) no longer applies: by any later task.
- Raise the lower bounds of the dependencies (headers and `pyproject.toml`, e.g. `pydantic>=2.7`) to
  the first releases that support Python 3.14; uv resolves the newest today, so only
  `--resolution lowest` would fail: by any later task.
