# 0006. Skill scripts run on Windows; development stays on Linux

- Status: accepted
- Amended: maintainer, 2026-11-13 ([0024](0024-ci-modes-and-local-gate.md) decision 8: the
  Windows suite runs once per milestone in the release checks, started by the maintainer)
- Amended: maintainer, 2026-12-18 and 2026-12-19 ([0037](0037-one-python-version.md): the Windows suite runs on
  Python 3.14 alone, with `pytest -n auto`)
- Date: 2026-10-23

## Context

Users install only `skills/is-it-really-real/` (ADR-0001), and the agent that loads the skill runs
its scripts with `uv run` on whatever machine hosts the agent. Where that is, by product (checked
2026-10-23; sources: <https://code.claude.com/docs/en/setup>,
<https://support.claude.com/en/articles/14479288-claude-cowork-architecture-overview>,
<https://code.claude.com/docs/en/skills>):

| Product | Scripts run on |
|---|---|
| Claude Code (CLI, IDE, desktop app) on Windows | native Windows (Windows Python and `uv`, via Git Bash or PowerShell) |
| Claude Code on macOS or Linux | native macOS or Linux |
| Claude Cowork, local session (desktop app) | Linux VM on the user's machine |
| Cowork cloud sessions, claude.ai, Claude Code on the web | Linux container |

Development, CI and every check so far run on Linux (cloud sessions, `ubuntu-latest`, WSL2 per
`docs/dev/DEV-SETUP.md`). The maintainer's direction: the scripts must run on native Windows, while
development stays on Linux, so Windows support must be checked without a Windows development
machine.

The first run of `scripts/dev/verify.sh` on Windows (Git Bash) stopped at mypy:

- `doctor.py` used `os.killpg` / `signal.SIGKILL`; a tool that hung past its timeout crashed
  doctor on Windows. Fixed in `153d3d2`.
- `tests/test_irr_common_rundir.py:157` uses `os.geteuid` (test code only). It is the only error
  of `mypy --platform win32` over all configured files today; the skill scripts alone are clean.

pytest never ran there, so Windows-only test failures are unknown. Reading the code gives these
candidates:

- **Line endings.** `actions/checkout` on Windows runners checks out with `core.autocrlf=true`.
  Without `.gitattributes`, text files get CRLF: `verify.sh` breaks under bash, and any recorded
  HTTP body (`tests/fixtures/http/*.body`, hashed in its `.json` metadata) would no longer match
  its hash.
- **Symlinks.** Five tests in `tests/test_irr_common_rundir.py` create symlinks, which needs
  Developer Mode or admin rights on Windows. The guard they test still matters there: Windows
  also has directory junctions, which any user can create and which `Path.resolve` follows.
- **Read-only files.** `RunDir.copy_input` marks inputs read-only. On Windows, replacing or
  deleting a read-only file fails with `PermissionError`, unlike POSIX, where only the directory's
  permissions count (affects `atomic_write_bytes` over a read-only target and temporary-directory
  cleanup).
- **stdout encoding.** When stdout is a pipe (how an agent runs a script), Windows Python before
  3.15 encodes it with the ANSI code page (for example cp1252), not UTF-8. A summary line holding
  external text outside that code page (a Cyrillic page title, for example) raises
  `UnicodeEncodeError`, which `run_main` reports as an internal error (exit 70).

## Decision

### Supported platforms

| Platform | Status | How it is checked |
|---|---|---|
| Linux x86_64 and arm64 (Cowork, cloud, Claude Code) | supported, primary | Linux CI job (full `verify.sh`), cloud sessions |
| Windows 10/11 x86_64, native, Claude Code via Git Bash or PowerShell | supported | `mypy --platform win32` in `verify.sh` (every run); Windows CI workflow (offline tests) at milestone ends and before `[MAINTAINER]` validation; `[MAINTAINER]` runs |
| macOS (Claude Code) | expected to work, not checked | Same POSIX code paths as Linux. No CI: macOS minutes are billed at 10x. Bugs reported are fixed |
| Windows on Arm, WSL1 | not checked | No hosted runners or demand yet |

"Supported" covers the skill folder only: every script and `irr_common` module behaves as
documented and gives the same `result` on Windows as on Linux, apart from fields that are
platform-specific by meaning (tool paths, install hints). Development tooling (`scripts/dev/`,
`verify.sh`, `.claude/` hooks) stays Linux/WSL2-only; `verify.sh` keeps working on Windows Git
Bash only on a best-effort basis.

### Options from the M0-08 spec

| # | Option | Decision | Reason | Task |
|---|---|---|---|---|
| 1 | `mypy --platform win32` in `verify.sh` | **adopted**, over all configured files including tests | Catches POSIX-only APIs on Linux in seconds; tests are included because a test that cannot import on Windows hides every other Windows result. Uses its own cache directory so it does not invalidate the Linux mypy cache | M0-09 |
| 2 | `windows-latest` CI job | **adopted** as a separate, manually triggered workflow (`workflow_dispatch`): offline `pytest` only (no format, lint or mypy). Claude triggers it on `main` before the PR of each milestone's last task and before preparing a `[MAINTAINER]` runbook (`docs/dev/WORKFLOW.md`), and on demand | Only way to execute code on Windows without a Windows machine. The maintainer chose milestone-end runs over every PR: Windows behaviour matters when the maintainer validates, and mypy win32 already guards every PR against the most common breakage (missing APIs). Not a required check, so it never blocks a PR | M0-09 |
| 3 | One-time fixes for what the job finds | **adopted**, in the same task as the job (first run green before the task is done); later failures are fixed in the milestone-end task that finds them | The job cannot be merged red. A test that cannot run on Windows gets `skipif` with a reason naming what Windows lacks; a skip never hides a bug in skill code. The symlink guard gets a junction-based test on Windows so the guard stays tested there | M0-09 |
| 4 | Portability rules in `docs/SCRIPT-CONTRACT.md` | **adopted**, with enforcement where a tool can do it: ruff `PLW1514` (unspecified encoding, a preview rule enabled on its own via `explicit-preview-rules`), mypy win32 (option 1) | Rules in prose drift; the two checks cover the most common mistakes. The current code already passes `PLW1514` | M0-09 |
| 5 | Windows install hints in `doctor.py` | **adopted**: hints chosen by platform (`winget install --id OliverBetz.ExifTool -e`, `winget install --id Gyan.FFmpeg -e`, `winget install --id astral-sh.uv -e`) | Doctor is the first script a Windows user runs; apt/brew hints are useless there | M0-09 |
| 6 | `.gitattributes` | **adopted**, broader than proposed: `* text=auto eol=lf`, plus `binary` for recorded HTTP bodies and media | `*.sh` alone does not protect hashed fixtures or byte-compared files on a Windows checkout | M0-09 |
| 7 | Validation runbooks on Windows | **adopted** as a rule: every `[MAINTAINER]` runbook from M2-08 on lists a run in Claude Code on native Windows and one in a Linux product (Cowork or cloud), or in a local Linux container when the inputs are private (added in M2-08). No separate runbook now | Before M2 there is nothing user-facing to validate beyond doctor, which M0-09 covers by tests; the Windows workflow covers the rest | M0-09 (rule kept with the validation runbooks; method in `docs/VALIDATION.md`) |
| 8 | System tools (exiftool, ffmpeg) in the Windows CI job | **adopted** ([ADR 0010](0010-ci-system-tools-restored.md)): pinned Chocolatey packages `exiftool` and `ffmpeg`, versions approved by the maintainer | Same verified-binary concerns as ADR-0005; Chocolatey checks each package's pinned upstream SHA-256 | M2-09 |

### Placement in the plan

One task, M0-09, before M1. Options 1-6 are small and share one goal and one check (the Windows
workflow green); splitting them would cost three PR cycles for about one task's work. M1 adds the
board with file persistence; catching portability problems before more I/O code exists is
cheaper than retrofitting it.

## Consequences

- Every change to the skill is type-checked against Windows on every `verify.sh` run, and the
  skill is executed on Windows at every milestone end; contributors need no Windows machine.
- A behavioural Windows bug (encoding, read-only files, junctions) can sit on `main` until the
  next milestone-end run. It is found before the maintainer validates, but the fix may land in a
  different task than the change that caused it.
- CI cost: about 35 s per run (measured in M0-09; 1 billed minute, x2 while the repository is
  private), a few runs per milestone.
- New scripts must follow the portability rules; the reviewer subagent checks them, and mypy
  win32, `PLW1514` and the Windows job catch most violations automatically.
- Behaviour that depends on the OS (process groups, permission bits, symlinks vs junctions) must
  be written with an explicit Windows branch and a test for each branch.
- Not covered: macOS, Windows on Arm, and system-tool code paths on Windows until M2-00.

## Alternatives considered

- **Linux-only skill (Windows users use WSL2 or Cowork).** Rejected by the maintainer: Claude Code on
  Windows runs scripts natively, and most Windows users would not know why the skill fails.
- **Static check only (option 1 without the CI job).** Rejected: mypy finds missing APIs, not
  behavioural differences (read-only replace, encodings, junctions, line endings).
- **Windows CI job on every pull request.** Proposed first; the maintainer chose milestone-end runs
  (lower cost and noise; mypy win32 covers every PR statically).
- **Windows CI job on every push to `main`.** Not chosen for the same reason, and failures there
  would not be tied to a validation point.
- **Full `verify.sh` on Windows.** Rejected: format, lint and mypy results do not depend on the
  OS (mypy win32 already runs on Linux), and running them doubles the billed time.
- **Self-hosted Windows runner.** Rejected: needs a machine the maintainer maintains; hosted minutes
  are cheap at this volume.
