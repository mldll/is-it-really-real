# M0-09: Windows portability: static checks, Windows CI workflow, fixes, doctor hints

- Status: done
- Tags: none
- Depends on: M0-08
- Read first: `docs/decisions/0006-windows-runtime-support.md`, `docs/SCRIPT-CONTRACT.md`,
  `scripts/dev/verify.sh`, `pyproject.toml`, `.github/workflows/ci.yml`,
  `docs/decisions/0005-ci-system-tools.md`, `docs/dev/WORKFLOW.md`, `docs/dev/validation/README.md`,
  `skills/is-it-really-real/scripts/irr_common/cli.py`,
  `skills/is-it-really-real/scripts/irr_common/rundir.py`,
  `skills/is-it-really-real/scripts/irr_common/jsonio.py`,
  `skills/is-it-really-real/scripts/doctor.py`, `tests/test_irr_common_rundir.py`,
  `tests/test_doctor.py`

## Goal

The skill's scripts run on native Windows, and that is checked without a Windows development
machine: statically on every `verify.sh` run (mypy win32, ruff `PLW1514`), and by executing the
offline test suite on a GitHub-hosted Windows runner at milestone ends (ADR-0006). The Windows
run is green once in this task; real Windows bugs in skill code are fixed, and doctor gives
Windows users working install commands.

## Deliverables

### A. Static checks and repository settings

1. `scripts/dev/verify.sh`: step `mypy (strict, platform win32)` after the existing mypy step:
   `uv run --frozen mypy --platform win32 --cache-dir .mypy_cache/win32`.
2. `tests/test_irr_common_rundir.py`: replace `os.geteuid()` with a portable check so mypy win32
   passes.
3. `pyproject.toml`, `[tool.ruff.lint]`: `preview = true`, `explicit-preview-rules = true`, add
   `"PLW1514"` to `select`.
4. `.gitattributes`:
   ```
   * text=auto eol=lf
   *.body binary
   *.jpg binary
   *.jpeg binary
   *.png binary
   *.webp binary
   *.gif binary
   *.mp4 binary
   *.mov binary
   ```

### B. Runtime fixes known before the first Windows run

5. `irr_common/cli.py`: `run_main` reconfigures `sys.stdout` and `sys.stderr` to UTF-8
   (`errors="replace"`) before calling the script's main, when the stream supports `reconfigure`
   and is not already UTF-8.
6. Read-only targets: decide and test the behaviour of `atomic_write_bytes` onto a read-only
   target so it is the same documented result on Linux and Windows (either clear the read-only
   attribute before replacing, or refuse with a clear error), and update its docstring.

### C. Windows CI workflow and the fixes it finds

7. `.github/workflows/windows.yml`, name `windows`:
   - trigger `workflow_dispatch` only (input: none; run on any ref);
   - job `test-windows`: `runs-on: windows-latest`, `timeout-minutes: 15`,
     `defaults.run.shell: bash`; steps `actions/checkout@v4`, `astral-sh/setup-uv@v6`,
     `uv sync --frozen`, `uv run --frozen pytest -q`. No format, lint or mypy; no system tools
     (ADR-0005; M2-00 decides);
   - a comment pointing to ADR-0006 and the `docs/dev/WORKFLOW.md` rule.
8. Fixes for every failure the run shows, each either a fix in skill code with a test that fails
   without it, a fix in test code (wrong OS assumption), or `pytest.mark.skipif(...)` with a reason
   naming what the platform lacks. Capability-dependent skips (symlinks) probe the capability,
   not only `sys.platform`. No test is skipped for a failure in skill code.
9. Junction coverage: on Windows, tests equivalent to the symlink-escape tests in
   `tests/test_irr_common_rundir.py` use a directory junction (`_winapi.CreateJunction`, or
   `cmd /c mklink /J`) and assert `RunDir.resolve_inside` refuses a junction pointing outside the
   run and accepts one staying inside, and `copy_input` refuses `input/` as a junction elsewhere
   in the run. If a junction is not refused, fix `rundir.py`.
10. Tests that create read-only files clean up on Windows (fixture restoring write permission, or
    pytest's own cleanup if it already handles it).

### D. Doctor hints by platform

11. `doctor.py`: `Environment` gains `platform: str = sys.platform`; hints are chosen from it:

    | Check | win32 | darwin | other (Linux) |
    |---|---|---|---|
    | `exiftool` | `winget install --id OliverBetz.ExifTool -e` | `brew install exiftool` | `sudo apt-get install libimage-exiftool-perl` (Debian/Ubuntu) |
    | `ffmpeg` | `winget install --id Gyan.FFmpeg -e` (then open a new terminal so PATH updates) | `brew install ffmpeg` | `sudo apt-get install ffmpeg` (Debian/Ubuntu) |
    | `uv` | `winget install --id astral-sh.uv -e` | `brew install uv` | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
    | `python` | unchanged | unchanged | unchanged |

    Schema stays `irr.doctor/1`; `hint` stays a string.

### E. Documentation

12. `docs/SCRIPT-CONTRACT.md`: section `11. Portability`:
    > Scripts run on Linux, macOS and native Windows (ADR-0006).
    > - Paths: `pathlib` only; paths stored in outputs are relative and use `/` (`as_posix()`).
    > - Text files: always pass `encoding="utf-8"`; write `\n` newlines (`irr_common.jsonio`).
    > - Subprocesses: argument lists from `shutil.which`; never rely on a shell, shebang or `.sh`.
    > - No POSIX-only API (`os.killpg`, `signal.SIGKILL`, `os.geteuid`, `fcntl`, ...) without a
    >   `sys.platform == "win32"` branch, and a test for each branch.
    > - Correctness must not depend on permission bits or on symlinks alone: on Windows, read-only
    >   files cannot be replaced or deleted, and directory junctions behave like symlinks.
    > - Checked by `mypy --platform win32` and ruff `PLW1514` in `verify.sh`, and by the Windows
    >   workflow at milestone ends.
13. `docs/dev/WORKFLOW.md`: section "Windows check": Claude triggers the `windows` workflow on `main`
    before opening the PR of each milestone's last task and before preparing a `[MAINTAINER]` runbook;
    links the run in that PR or runbook; a red run is fixed before the milestone closes.
    `.claude/skills/finish-task/SKILL.md` and `.claude/skills/next-task/SKILL.md` get one line each
    pointing to it (how to trigger: GitHub REST
    `POST repos/OWNER/REPO/actions/workflows/windows.yml/dispatches` with `ref`, or the GitHub MCP
    `actions_run_trigger` tool).
14. `docs/dev/validation/README.md`: runbooks from M2-08 on include a run in Claude Code on native
    Windows and one in a Linux product (Cowork or a cloud session); add a `Platform` column to the
    results table template.
15. `docs/TESTING.md`, `docs/dev/DEV-SETUP.md`: the mypy win32 step, the Windows workflow (when it
    runs, measured duration), the skip-reason rule, and a Windows line for skill users (winget
    commands) next to the existing "Windows: use WSL2" note for development.

## Acceptance criteria

1. `verify.sh` contains the win32 mypy step and passes; reintroducing `os.geteuid()` in a test
   makes that step fail (checked once by hand; observed error recorded under Decisions).
2. ruff reports `PLW1514` for `read_text()` without `encoding`: a test runs ruff on a temporary
   file and asserts the rule fires.
3. `git check-attr text eol` gives `eol: lf` for `scripts/dev/verify.sh` and `text: unset` for a
   `*.body` path (test; skipped when git is not available).
4. A script run through `run_main` with stdout wrapped as a cp1252 `TextIOWrapper` prints a
   summary containing `"Ж"` without error, and the bytes written are UTF-8. A stream that is
   already UTF-8, or has no `reconfigure` (`io.StringIO`), is left unchanged.
5. `atomic_write_bytes` onto a read-only target gives the same documented result on Linux and
   Windows (one test, run by both).
6. The `windows` workflow exists with the settings above, and a run on this task's branch is green
   (run link under Outcome, with its duration).
7. Every `skipif` added in this task names the missing capability and is listed under Decisions.
8. On Windows, `resolve_inside` refuses a path through a junction that points outside the run and
   accepts one inside; `copy_input` refuses a junctioned `input/` (tests run by the workflow).
9. Doctor: with `platform="win32"` and exiftool, ffmpeg and uv missing, the hints are the winget
   commands and contain no `apt-get` or `brew`; `darwin` gives brew, `linux` gives apt and the uv
   script; the `Environment()` default is `sys.platform`; output still validates as
   `irr.doctor/1`; two runs with the same environment give identical `result`.
10. The Linux `ci` workflow is unchanged apart from comments and stays green.
11. Docs from section E exist (reviewed, not tested).

## Out of scope

Running format, lint or mypy on Windows. System tools on the Windows runner (M2-00). macOS CI.
Making `verify.sh` or other dev tooling Windows-native. Ruff preview rules other than `PLW1514`.
Detecting winget, or package managers other than winget/brew/apt.

## Decisions

- AC1 checked by hand: with `os.geteuid()` back in a test, the win32 step fails with
  `error: Module has no attribute "geteuid"; maybe "getpid"?  [attr-defined]`.
- Read-only targets: `atomic_write_bytes` **refuses** them on every platform (`RefusedError`,
  exit 4) instead of clearing the attribute. Read-only files in a run are input copies; refusing
  protects them and matches what Windows does anyway. The check reads the mode bits, so root on
  Linux gets the same result.
- `_ensure_utf8` reconfigures stdout/stderr when the encoding is not UTF-8 or unknown to Python
  (`LookupError`); streams without `reconfigure` (StringIO, pythonw's `None`) are left alone.
- Workflow trigger deviates from the spec: besides `workflow_dispatch`, a `pull_request` trigger
  filtered to changes of `windows.yml` itself. GitHub dispatches a workflow only once its file is
  on the default branch, so without it the first run (AC6) was impossible before merge; later it
  validates every change to the workflow.
- PLW1514 is enabled through `pyproject.toml` (`preview = true`, `explicit-preview-rules = true`);
  the AC2 test runs ruff without `--select`, so it fails if the config drops the rule.
- Skips added (AC7):
  - `needs_symlinks` on 5 tests in `tests/test_irr_common_rundir.py` (symlink escape, symlink
    inside, symlink in `input/`, `input/` symlinked, symlink loop): the machine or filesystem
    cannot create symlinks (Windows without Developer Mode or admin rights). Probes the capability.
    GitHub's Windows runner runs as admin, so they run there.
  - `windows_only` on the 3 junction tests: directory junctions exist only on Windows.
- Failures found by the first Windows run and how they were fixed (none skipped):
  1. `test_print_summary_short`: the summary printed `-> irr-runs\r\match\match.json`. Skill bug:
     unquoted in Git Bash the backslashes are escapes. Fix: `print_summary` prints
     `out_path.as_posix()`.
  2. `test_atomic_write_text_file_mode_is_0644`, `test_atomic_write_bytes`: Windows has no
     permission bits (`st_mode & 0o777` is `0o666`). Test fix: on Windows assert the file is
     not read-only, on POSIX keep `0o644`.
- The junction tests passed on the first run: `Path.resolve` follows junctions, so
  `RunDir.resolve_inside` already refused them; no change to `rundir.py`.

- Post-merge fix (found by the maintainer on a local Windows run): `test_resolve_inside_nul_byte_is_bad_input`
  failed there because `Path.resolve` did not raise on a NUL byte (CI's Windows runner had
  Python 3.12.10 and did raise). `RunDir.resolve_inside` now refuses NUL bytes itself, with a test
  that simulates a lenient `resolve` on any OS. The `windows` workflow now runs Python 3.11 and
  3.14 (oldest and newest supported), since path handling differs between versions.

## Outcome

- Static checks: `verify.sh` runs `mypy --platform win32` (own cache dir); ruff `PLW1514` on;
  `.gitattributes` keeps LF and marks fixtures/media binary.
- Runtime fixes: UTF-8 stdout/stderr in `run_main`; `/` in summary output paths; read-only
  targets refused by `atomic_write_bytes`; doctor install hints by platform (winget/brew/apt).
- `.github/workflows/windows.yml`: offline pytest on `windows-latest`, on demand (plus PRs that
  change the file). First green run:
  <https://github.com/mldll/is-it-really-real/actions/runs/39995742005> (34 s).
- Docs: `SCRIPT-CONTRACT.md` section 11, `WORKFLOW.md` "Windows check" (and pointers in the
  `next-task`/`finish-task` skills), validation runbook platform rule, `TESTING.md`,
  `DEV-SETUP.md`.

## Follow-ups

- `actions/checkout@v4` and `astral-sh/setup-uv@v6` target Node.js 20, which the runners
  report as deprecated (forced to Node 24). Bump both workflows when newer major versions are
  adopted.
- The winget package IDs were not tried by hand on Windows; the M2-08 runbook (first with a
  Windows run) should confirm `doctor.py` hints work.
