# M0-10: Windows CI job and Windows test fixes

- Status: ready
- Tags: none
- Depends on: M0-09
- Read first: `docs/decisions/0006-windows-runtime-support.md`, `.github/workflows/ci.yml`,
  `docs/decisions/0005-ci-system-tools.md`, `tests/test_irr_common_rundir.py`,
  `skills/is-it-really-real/scripts/irr_common/rundir.py`,
  `skills/is-it-really-real/scripts/irr_common/jsonio.py`, `docs/TESTING.md`

## Goal

Every pull request and push to `main` runs the offline test suite on a GitHub-hosted Windows
runner, and it is green. Tests that cannot work on Windows skip with a stated reason; real
Windows bugs in skill code are fixed. This is how Windows support is checked without a Windows
development machine.

## Deliverables

1. `.github/workflows/ci.yml`: new job `test-windows`:
   - `runs-on: windows-latest`, `timeout-minutes: 15`, same triggers as `verify` (no path
     filters), `defaults.run.shell: bash` (Git Bash on the runner).
   - Steps: `actions/checkout@v4`, `astral-sh/setup-uv@v6`, `uv sync --frozen`,
     `uv run --frozen pytest -q`. No format, lint or mypy (those run on Linux, including mypy
     win32 from M0-09). No system tools (ADR-0005; M2-00 decides for both jobs).
   - A comment pointing to ADR-0006.
2. Fixes for every failure the job shows, each either:
   - a fix in skill code with a test that fails without it, or
   - a fix in test code (wrong assumption about the OS), or
   - `pytest.mark.skipif(...)` with a reason naming what the platform lacks (for example
     `"creating symlinks needs Developer Mode or admin rights on Windows"`). Skips that depend on
     a capability (symlinks) probe the capability, not just `sys.platform`.
3. Junction coverage: on Windows, tests equivalent to the symlink-escape tests in
   `tests/test_irr_common_rundir.py` use a directory junction (created with
   `subprocess.run(["cmd", "/c", "mklink", "/J", link, target])` or `_winapi.CreateJunction`) and
   assert `RunDir.resolve_inside` refuses a junction pointing outside the run and accepts one
   staying inside; `copy_input` refuses `input/` as a junction elsewhere. If a junction is not
   refused, fix `rundir.py`.
4. Read-only inputs: decide and test the Windows behaviour of `atomic_write_bytes` onto a
   read-only target (either clear the read-only attribute before replace, or refuse with a clear
   error and update the docstring), and make sure tests that create read-only inputs clean up on
   Windows (pytest's `tmp_path` cleanup, or a fixture that restores write permission).
5. `docs/TESTING.md`: Windows job in the markers/CI section, the skip-reason rule, and the
   measured job duration. `docs/DEV-SETUP.md` section 4: the second job.
6. Under Decisions: each failure found, its cause and its fix or skip reason.

## Interface

No change to script CLIs or JSON contracts. Any change to `irr_common` behaviour on Windows is
documented in the affected function's docstring (what it does on Windows and what it does not).

## Acceptance criteria

1. The `test-windows` job exists with the settings above and is green on the PR's last commit
   (link the run under Outcome).
2. The Linux `verify` job stays green and unchanged except for comments.
3. Every `skipif` added in this task names the missing capability in its reason and is listed
   under Decisions with the reason the test cannot run there; no test in `tests/` is skipped on
   Windows for a failure in skill code.
4. On Windows, `RunDir.resolve_inside` refuses a path through a junction that points outside the
   run and accepts one that stays inside (tests from deliverable 3, run by the Windows job).
5. The behaviour of `atomic_write_bytes` onto a read-only target is the same documented result on
   Linux and Windows (one test, run by both jobs).
6. `verify.sh` passes locally.

## Out of scope

Running format, lint or mypy on Windows. Installing exiftool or ffmpeg on the Windows runner
(M2-00). macOS CI. Making `verify.sh` or other dev tooling Windows-native.

## Decisions

## Outcome

## Follow-ups
