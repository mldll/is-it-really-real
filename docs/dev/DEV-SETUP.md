# Development setup

Development normally happens in **Claude Code cloud sessions** started from claude.ai/code or the
Claude desktop app with **Cloud** selected. Live checks against real services happen on a local
machine.

## 1. Cloud environment `irr-dev` (one-time, done by the maintainer)

Create a cloud environment named `irr-dev` (environment selector at claude.ai/code → add or edit
environment).

**Network access:** `Limited` (in older apps `Custom`), with "Allow package managers" ticked
(the default list), plus every host of `scripts/dev/allowed-hosts.txt` under Allowed domains:

```
web.archive.org
archive.org
archive-api.open-meteo.com
api.open-meteo.com
factchecktools.googleapis.com
huggingface.co
cdn-lfs.huggingface.co
*.hf.co
cv.iptc.org
iptc.org
```

`cv.iptc.org` and `iptc.org` serve the IPTC Digital Source Type vocabulary that the C2PA source
types follow (`data/c2pa/source-types.json`, ADR-0022); they were added on 2026-11-06 (M4-00).
`scripts/dev/allowed-hosts.txt` is the list of record: a task that needs a new host adds it
there and here in the same PR, and tells the maintainer and contributors to add it to their own
`irr-dev` environments (each person's environment is their own). In every cloud session the
session-start hook runs `scripts/dev/check_network.sh`, which prints one `NOTE` naming any listed
host the environment refuses (a CONNECT answered 403 by the proxy); hosts marked `# no-probe` in
the file are not probed.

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
also Google Chrome, Microsoft Edge or Playwright's Chromium for `browsersearch.py`
(`uvx playwright==1.64.0 install chromium`: the version pinned in `browsersearch.py`, since each
Playwright version expects its own Chromium build). `doctor.py` shows which browser is found.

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
`winget install --id astral-sh.uv -e`; `doctor.py` prints these hints on Windows. In Git
Bash, an argument such as `--pointer /result/...` is rewritten into a Windows path: use
PowerShell, or set `MSYS_NO_PATHCONV=1` (M3-08).

Pinned libraries with a reason (M3): OpenCV is `opencv-python-headless==4.14.0.94`, because
4.12.0.88 caps numpy below 2.3 and would downgrade numpy; its ORB and RANSAC results differ in
the Windows and Linux builds of one release (M3-08: PSNR up to 1.3 dB, one class change;
B-106), which is why `match.py`'s classes rely on margins. Playwright is `==1.64.0` in `browsersearch.py`'s header,
`pyproject.toml` and `browser_find.PLAYWRIGHT_VERSION`; a test keeps the three equal and checks
that no other script header carries the pin.

Real-data validation: real inputs stay in the git-ignored `validation-media/<task-id>/`, and the
Linux run for private inputs uses a local container, so that step also needs Docker
(`docs/dev/validation/README.md`).

### Recording Wayback responses (M3-04, M3-08)

The offline tests of `firstseen.py` replay synthetic CDX answers in
`tests/fixtures/http/wayback/`, generated by `uv run python -m tests.fixtures.wayback_fixtures`
(a test checks they are current). Real answers are recorded on a local machine, because cloud
sessions cannot reach `web.archive.org` (run from `skills/is-it-really-real/scripts/`, for
example with `uv run python`, so `irr_common` imports):

```python
from pathlib import Path
from irr_common.http import HttpClient
from irr_common.wayback import cdx_query_url

with HttpClient(Path(".irr-cache"), record_dir=Path("tests/fixtures/http/wayback-real")) as c:
    c.get(cdx_query_url("https://www.example.com/", digest=None))
```

Space requests one second apart (the Internet Archive answers bulk traffic with HTTP 429 since
2026-09) and check the recorded files as `tests/fixtures/http/README.md` asks before
committing. `uv run pytest -m live tests/test_firstseen.py` runs one public CDX query.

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
