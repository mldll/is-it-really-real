# M2-09: exiftool and ffmpeg in the Linux and Windows CI jobs

- Status: done
- Tags: none
- Depends on: M2-00 (ADR-0010 accepted; the maintainer has approved the Chocolatey package
  versions)
- Read first: `docs/decisions/0010-ci-system-tools-restored.md`,
  `docs/decisions/0005-ci-system-tools.md` (option A, measurements), `docs/TESTING.md`,
  `docs/dev/DEV-SETUP.md` section 4, `.github/workflows/ci.yml`, `.github/workflows/windows.yml`

## Goal

Both CI workflows install exiftool and ffmpeg/ffprobe again, and a test that needs a missing
tool fails in CI instead of skipping, so every M2 code path that calls a tool is tested on
every PR (Linux) and at milestone ends (Windows). Must merge before any M2 test that needs a
tool. Carries backlog B-011 (Node 24 actions).

## Deliverables

- `.github/workflows/ci.yml`: `runs-on: ubuntu-24.04`; the apt `.deb` cache of commit
  `3cf0d87` (key `apt-debs-v2-$ImageOS-$ImageVersion-exiftool-ffmpeg`), download step limit
  10 minutes, `dpkg -i` install, version lines printed; `IRR_REQUIRE_TOOLS: "1"` for the verify
  step.
- `.github/workflows/windows.yml`: `runs-on: windows-2025`; step "Install system tools" running
  `choco install exiftool --version <v> -y --no-progress` and the same for `ffmpeg`, step limit
  10 minutes, versions printed (`exiftool -ver`, `ffmpeg -version`, `ffprobe -version`);
  `IRR_REQUIRE_TOOLS: "1"` for the test step. The versions and a comment naming the upstream
  source of each package (exiftool.org Windows executable; gyan.dev ffmpeg build) are the ones
  the maintainer approved.
- Both workflows: `actions/checkout@v7`, `astral-sh/setup-uv@v10` (B-011).
- `tests/conftest.py`: `requires_tool(*names) -> pytest.MarkDecorator` and the matching runtime
  helper `need_tool(name) -> str` (returns the path from `shutil.which`; skips, or fails when
  `IRR_REQUIRE_TOOLS=1`).
- Existing tool `skipif`s (`tests/test_fixtures.py`, any in `tests/test_doctor.py`) use the
  helper.
- Docs: `docs/TESTING.md` (markers section: the helper and `IRR_REQUIRE_TOOLS`; Windows run
  time measured), `docs/dev/DEV-SETUP.md` section 4, comments in both workflows pointing at
  ADR-0010. If ADR-0010 is accepted: ADR-0005 status `superseded by 0010`, ADR-0006 option 8
  row points at ADR-0010, `docs/decisions/README.md` updated.

## Interface

```python
# tests/conftest.py
REQUIRE_TOOLS_ENV = "IRR_REQUIRE_TOOLS"


def requires_tool(*names: str) -> pytest.MarkDecorator:
    """Skip the test when a tool is missing; fail it instead when IRR_REQUIRE_TOOLS=1."""


def need_tool(name: str) -> str:
    """Return the tool's path; pytest.skip / pytest.fail by the same rule."""
```

`requires_tool` is evaluated at collection: with `IRR_REQUIRE_TOOLS=1` and a tool missing it
returns a mark that fails the test at setup with the message
`<name> is required in CI (IRR_REQUIRE_TOOLS=1) but not on PATH`.

## Acceptance criteria

1. With `IRR_REQUIRE_TOOLS` unset and a tool absent (PATH without it, `monkeypatch`), a test
   marked `requires_tool("exiftool")` is skipped; with `IRR_REQUIRE_TOOLS=1` it fails with the
   message above (`pytester` test in `tests/test_conftest_tools.py`).
2. `need_tool` follows the same rule at runtime.
3. No test in `tests/` calls `shutil.which("exiftool"|"ffmpeg"|"ffprobe")` in a `skipif`
   directly (a test in `tests/test_repo_contracts.py` greps for it).
4. The `ci` workflow on the PR is green and its log shows exiftool, ffmpeg and ffprobe versions;
   the synthetic video fixture test ran (not skipped). Link the run in the PR.
5. The `windows` workflow (triggered by the PR, since it changes `windows.yml`) is green on
   Python 3.11 and 3.14 with the tools installed and the video fixture test run. Link it.
6. Both workflows use `actions/checkout@v7` and `astral-sh/setup-uv@v10` and pinned images
   (`ubuntu-24.04`, `windows-2025`) (checked by reading the files in a repo-contract test).

## Out of scope

Tests of intake or keyframes themselves (M2-02 onwards). macOS CI. An own release mirror
(ADR-0010 decision 7, only if the mirror stalls again).

## Decisions

- **setup-uv pinned to `v10.3.2`, not `@v10`.** `astral-sh/setup-uv` publishes only full-version
  tags from v8 on (checked with `git ls-remote` on 2026-10-28: `v10.3.2` is the newest, no `v10`),
  so `@v10` would not resolve. Recorded in ADR-0010 decision 5 and checked by
  `test_workflows_pin_images_and_node24_actions_and_require_tools`.
- **Cache actions moved to `actions/cache/restore@v6` / `save@v6`** (Node.js 24) in the same
  change, since the restored apt cache steps would otherwise bring back Node.js 20 actions (B-011).
- **Chocolatey versions `exiftool 13.59.0` and `ffmpeg 9.0.2`**: the newest listed versions found
  through a web search on 2026-10-28; community.chocolatey.org is not reachable from the cloud
  session, so the upstream URLs and checksums were not read here. The maintainer approves them in
  the PR (ADR-0010 decision 2) after checking the package pages. Approved by the maintainer on
  2026-10-28, with the essentials build kept (not `ffmpeg-full`).
- **A `requires_tool` failure is a setup error, `need_tool` a test failure.** The mark is evaluated
  at collection and carries the message as `missing=`; a `pytest_runtest_setup` hook in
  `tests/conftest.py` fails the test before its body runs, as the spec's interface says.
- **AC3 is broader than `skipif`:** the contract test refuses any `which("exiftool"|"ffmpeg"|"ffprobe")`
  call in `tests/` outside `conftest.py` and the fixture generator (an `if ...: pytest.skip()` in a
  test body would hide a tool the same way). Detection uses the AST, so it also finds
  `from shutil import which`.
- **Windows job limit raised from 15 to 25 minutes** to fit the 10-minute install step; the Linux
  job keeps 15 minutes as in commit `3cf0d87`.
- **ffmpeg variant:** the Chocolatey `ffmpeg` package installs gyan.dev's *essentials* build;
  winget `Gyan.FFmpeg` (the `doctor.py` hint) installs gyan.dev's *full* build. Same upstream and
  both ship ffprobe, but not byte-identical to what users get. Kept `ffmpeg` (smaller download);
  `ffmpeg-full` is the alternative if the maintainer prefers the user's exact build.
- **Version steps fail on a missing tool** (`version=$(exiftool -ver)` under `bash -e`), since
  no current test needs exiftool and `echo "$(...)"` would pass without it (reviewer finding).
- The install step on Windows runs in PowerShell (Chocolatey's own shell) and checks
  `$LASTEXITCODE` after each package; the other steps stay in bash.

## Outcome

Both workflows install the tools again and set `IRR_REQUIRE_TOOLS=1`; `requires_tool` /
`need_tool` in `tests/conftest.py` skip locally and fail in CI. First PR runs (cache miss on
Linux): `ci` about 1.5 min with exiftool 12.76 and ffmpeg/ffprobe 6.1.1; `windows` about 2 min
10 s per Python with exiftool 13.59 and ffmpeg/ffprobe 9.0.2 (gyan.dev essentials), both
Chocolatey packages `[Approved]`; the video fixture test ran in all three jobs. Deviation:
setup-uv pinned to `v10.3.2` (no `v10` tag exists). The Chocolatey `exiftool` package also
creates a `perl.exe` shim in `C:\ProgramData\chocolatey\bin`; no test uses Perl.

## Follow-ups

- (reviewer, non-blocking) Without `IRR_REQUIRE_TOOLS` and with a tool missing, `requires_tool`
  returns `pytest.mark.skip` instead of `pytest.mark.requires_tool`, so `-m requires_tool`
  selects different tests by machine. Not needed today; revisit if a task selects by the mark.
