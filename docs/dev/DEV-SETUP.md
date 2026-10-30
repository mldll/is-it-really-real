# Development setup

Development normally happens in **Claude Code cloud sessions** started from claude.ai/code or the
Claude desktop app with **Cloud** selected. Live checks against real services happen on a local
machine.

## 1. Cloud environment `irr-dev` (one-time, done by the maintainer)

Create a cloud environment named `irr-dev` (environment selector at claude.ai/code → add or edit
environment).

**Network access:** `Custom`, including the default (Trusted) allowlist, plus:

```
web.archive.org
archive.org
archive-api.open-meteo.com
api.open-meteo.com
factchecktools.googleapis.com
huggingface.co
cdn-lfs.huggingface.co
*.hf.co
```

Known limitation: `web.archive.org` resets connections from the cloud environment's addresses
(during the TLS handshake, after the proxy has allowed it), although it is on the allowlist.
`archive.org` endpoints such as `archive.org/wayback/available` work. Live Wayback checks run on
a local machine.

The defaults already cover PyPI, GitHub and Ubuntu packages. Search engines (Google, Yandex,
Bing, TinEye web) are intentionally **not** allowed: reverse image search runs on a local
machine (see section 3).

**Setup script:**

```bash
#!/bin/bash
set -euo pipefail
apt-get update -qq
apt-get install -y -qq libimage-exiftool-perl ffmpeg >/dev/null
```

**Environment variables:** none required. API keys (from M5) are added as network secrets on the
environment, never as plain variables and never in the repository.

`irr-dev` was created and validated in M0-02 (`docs/VALIDATION.md`).

**Contributors** (collaborators with write access, `docs/dev/WORKFLOW.md`, "Working in
parallel") create the same `irr-dev` environment in their own Claude account with the settings
above. Environments are per account and are not shared. Sessions are started on this repository
and `main`, and begin with `/next-task`.

## 2. What happens at session start

`.claude/hooks/session-start.sh` runs `uv sync --frozen` in cloud sessions, reports missing
system tools, prints the first unchecked task from `docs/dev/PLAN.md`, and prints the session's
role and the claimed tasks (`scripts/dev/claim.sh`).

`uv` may warn that `UV_NATIVE_TLS` is deprecated in favour of `UV_SYSTEM_CERTS`. The variable is
set by the cloud platform (for its HTTPS proxy), not by this repository; the warning is harmless.

## 3. Local machine (for live tests and real-data validation)

Requirements: Python 3.11+, [uv](https://docs.astral.sh/uv/), git, exiftool, ffmpeg; from M3
also Google Chrome or Playwright Chromium (`uvx playwright install chromium`).

```bash
git clone <repository-url> && cd is-it-really-real
uv sync
bash scripts/dev/verify.sh          # offline checks
uv run pytest -m live               # live-service tests
uv run skills/is-it-really-real/scripts/doctor.py --network   # from M0-06
```

macOS: `brew install exiftool ffmpeg`. Windows development: use WSL2 (Ubuntu) for parity with CI.

Windows as a runtime: the skill's scripts run on native Windows (Claude Code with Windows Python
and `uv`; [ADR 0006](../decisions/0006-windows-runtime-support.md)), while development tooling
(`verify.sh`, hooks) stays Linux/WSL2. Skill users on Windows install the tools with
`winget install --id OliverBetz.ExifTool -e`, `winget install --id Gyan.FFmpeg -e` and
`winget install --id astral-sh.uv -e`; `doctor.py` prints these hints on Windows.

Real-data validation: real inputs stay in the git-ignored `validation-media/<task-id>/`, and the
Linux run for private inputs uses a local container, so that step also needs Docker
(`docs/dev/validation/README.md`).

## 4. Continuous integration

`.github/workflows/ci.yml` runs `scripts/dev/verify.sh` on pushes to `main` and on pull requests.
CI is offline like the local verify run.

CI installs exiftool, ffmpeg and ffprobe
([ADR 0010](../decisions/0010-ci-system-tools-restored.md)). The job runs on the pinned
`ubuntu-24.04` image and installs Ubuntu's signed packages from `.deb` files kept in the Actions
cache (key: runner image and package list), so the package mirror, which stalled CI before
([ADR 0005](../decisions/0005-ci-system-tools.md)), is contacted only on a cache miss; the
download step stops after 10 minutes. The verify step sets `IRR_REQUIRE_TOOLS=1`: a test that
needs a missing tool fails there instead of skipping (`requires_tool` / `need_tool` in
`tests/conftest.py`, `docs/TESTING.md`). Local runs and cloud sessions without a tool still skip.

Images and actions are pinned (`ubuntu-24.04`, `windows-2025`, `actions/checkout@v7`,
`astral-sh/setup-uv@v10.3.2`, `actions/cache/restore@v6` and `actions/cache/save@v6`, all on
Node.js 24); bumping one is a deliberate change that a repository contract test checks.

`verify.sh` (and so CI) also runs `mypy --platform win32`. A second workflow,
`.github/workflows/windows.yml`, runs the offline tests on a Windows runner with exiftool and
ffmpeg from pinned Chocolatey packages (versions approved by the maintainer; a bump is reviewed
the same way); it runs on demand at milestone ends, not on every PR (`docs/dev/WORKFLOW.md`,
"Windows check"). Its job limit is 25 minutes (the Linux job keeps 15) to fit the 10-minute
install step.
