# M0-08: Windows runtime support decision (ADR-0006)

- Status: ready
- Tags: [ARCH]
- Depends on: M0-07
- Read first: `docs/decisions/0001-agent-skill-packaging.md`,
  `docs/decisions/0005-ci-system-tools.md`, `docs/SCRIPT-CONTRACT.md`, `docs/DEV-SETUP.md`,
  `docs/TESTING.md`, `.github/workflows/ci.yml`, `skills/is-it-really-real/scripts/doctor.py`

## Goal

Record which platforms the skill supports and how that support is checked, then plan the
implementation. The User's direction: **the skill's scripts must run on Windows** (Claude Code on
Windows runs skill scripts natively, with Windows Python and `uv`, through Git Bash or
PowerShell), while **development stays on Linux** (cloud sessions, CI, WSL2 per
`docs/DEV-SETUP.md`). Windows support must therefore be checked by means that do not need a
Windows development machine.

## Background

Where skill scripts run, by product (checked 2026-10-23):

| Product | Scripts run on |
|---|---|
| Claude Code (CLI, IDE, desktop app) on Windows | native Windows |
| Claude Cowork, local session (desktop app) | Linux VM on the user's machine |
| Cowork cloud sessions, claude.ai, Claude Code on the web | Linux container |

Sources: <https://code.claude.com/docs/en/setup>,
<https://support.claude.com/en/articles/14479288-claude-cowork-architecture-overview>,
<https://code.claude.com/docs/en/skills>.

Found when the User ran `scripts/dev/verify.sh` on Windows (Git Bash), mypy step:

- `doctor.py`: `os.killpg` / `signal.SIGKILL` (POSIX-only). A real user bug: a tool that hung past
  its timeout crashed doctor on Windows. Fixed separately (`fix(doctor)` PR, branch
  `fix/doctor-windows-timeout`).
- `tests/test_irr_common_rundir.py:157`: `os.geteuid` (POSIX-only), test code only.
- pytest did not run on Windows (verify stops at the first failing step), so further
  Windows-only test failures are unknown. Likely candidates: the symlink tests in
  `tests/test_irr_common_rundir.py` (symlink creation needs Developer Mode or admin), read-only
  file handling (`irr_common/rundir.py`, `irr_common/jsonio.py`), tests that start processes.

## Deliverables

1. `docs/decisions/0006-windows-runtime-support.md`: supported products and operating systems;
   what "supported" means for scripts; how it is checked without Windows development; costs.
2. `ready` specs for the implementation tasks the ADR needs, added to `docs/PLAN.md` (before
   M1 or alongside it, as the ADR decides).
3. PR summarising the decisions; stop for User approval.

## Options to evaluate in the ADR (proposal, not decided)

1. `mypy --platform win32` over the skill scripts in `verify.sh`: catches POSIX-only APIs on
   Linux in seconds (the skill scripts already pass it after the doctor fix). Decide whether
   tests are included.
2. A `windows-latest` CI job running only the skill-runtime tests (no lint/format). Estimated
   1-2 min per run (parallel to the ~20 s Linux job); the repository is private, so Windows
   minutes are billed at 2x. Decide triggers (every PR, only PRs touching `skills/`, or `main`
   only).
3. One-time fixes for what that job finds. Tests that cannot work on Windows get an explicit
   `skipif` with a reason; never skip to hide a real failure.
4. A cross-platform rule in `docs/SCRIPT-CONTRACT.md`: `pathlib`, no shell, explicit UTF-8,
   no POSIX-only APIs without a Windows branch, no reliance on permission bits or symlinks for
   correctness without a Windows equivalent.
5. `doctor.py` install hints for Windows (for example winget) for exiftool and ffmpeg.
6. `.gitattributes` with `*.sh text eol=lf` so `verify.sh` survives a Windows checkout.
7. Validation runbooks (`docs/validation/`) run in the products users use: Claude Code on native
   Windows, plus Cowork or another Linux environment.
8. M2-00 dependency: how a Windows CI job would get exiftool and ffmpeg, under the same
   verified-binary concerns as ADR-0005.

## Acceptance criteria

1. ADR-0006 states the supported products and operating systems and, for each option above,
   adopted / rejected / deferred with a reason.
2. Every adopted option has a `ready` task spec with testable acceptance criteria, listed in
   `docs/PLAN.md`.
3. `scripts/dev/verify.sh` passes (docs-only change).

## Out of scope

Implementing the adopted options (that is the follow-up tasks). Native Windows as a development
platform.

## Decisions

## Outcome

## Follow-ups
