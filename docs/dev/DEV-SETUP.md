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
open-meteo.com
developers.google.com
ifcncodeofprinciples.poynter.org
ifcn-cop-prod-server-8q9x7.ondigitalocean.app
www.sgdsn.gouv.fr
www.snopes.com
fullfact.org
www.stopfake.org
voxukraine.org
factcheck.afp.com
www.reuters.com
apnews.com
www.politifact.com
leadstories.com
maldita.es
correctiv.org
```

`cv.iptc.org` and `iptc.org` serve the IPTC Digital Source Type vocabulary that the C2PA source
types follow (`data/c2pa/source-types.json`, ADR-0022); they were added on 2026-11-06 (M4-00).
The M5 hosts were added on 2026-11-13 (M5-00): `open-meteo.com` and `developers.google.com`
(the documentation of the weather and Fact Check Tools APIs), `ifcncodeofprinciples.poynter.org`
and `ifcn-cop-prod-server-8q9x7.ondigitalocean.app` (the IFCN signatories list and the API its
page loads, for `data/factcheckers.json`), and four fact-check sites whose pages serve the
ClaimReview fixtures of M5-03 (`www.snopes.com`, `fullfact.org`, `www.stopfake.org`,
`voxukraine.org`), then seven more verified fact-checkers from several regions and languages
(`factcheck.afp.com`, `www.reuters.com`, `apnews.com`, `www.politifact.com`, `leadstories.com`,
`maldita.es`, `correctiv.org`). Saving the environment's settings form with a stale host list
can drop hosts; the session-start hook names any listed host the environment refuses. The IFCN API host is a deployment name that may change: when it does, read the
new one from the signatories page's script and update both lists.
`scripts/dev/refresh_factcheckers.py` rebuilds `skills/is-it-really-real/data/factcheckers.json`
from that API once per milestone (M5-03): run it without arguments in a session that reaches the
host, read what it prints (dropped websites, publishers whose domain holds no word of their name,
whose reviews may live on another domain: add those to
`scripts/dev/factchecker-review-domains.json` with a review URL that shows it), then save the
answer trimmed with `--trim` as the new `tests/fixtures/http/factcheck/ifcn/` fixture and run the
tests (an entry of `data/factcheck-sites.json` that is no longer listed is removed with it). A
language id the list starts to use must first be added to `scripts/dev/ifcn-languages.json` from
the language table in the signatories page's script; the refresh stops rather than guess a code.
`scripts/dev/refresh_networks.py` rebuilds `skills/is-it-really-real/data/influence-networks.json`
(M9-05) offline from a saved text of annex 1 of VIGINUM's Portal Kombat report: download the PDF
named in `data/README.md` (from `www.sgdsn.gouv.fr`, which answered the cloud session on
2026-12-19), save its text with `pdftotext -layout`, run the script with `--from <text>` and
`--retrieved <date>`, and run the tests. It keeps the project-written entries of the current
file; those are edited by hand, each with the public report that names the domain.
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

**Environment variables:**

```
IRR_REQUIRE_TOOLS=1
```

It makes a test that needs a missing exiftool or ffmpeg fail instead of skip, so a broken setup
script cannot hide a code path while CI runs only the static checks
([ADR 0024](../decisions/0024-ci-modes-and-local-gate.md)). An environment without it still
works: `verify.sh` sets it for its own run and prints a `NOTE`, and the session-start hook
prints a `NOTE` at every session start until it is added. API keys (from M5) are added as
network secrets on the environment, never as plain variables and never in the repository.

`irr-dev` was created and validated in M0-02 (`docs/VALIDATION.md`).

**Contributors** (collaborators with write access, `docs/dev/WORKFLOW.md`, "Working in
parallel") create the same `irr-dev` environment in their own Claude account with the settings
above. Environments are per account and are not shared. Sessions are started on this repository
and `main`, and begin with `/next-task`.

## 2. What happens at session start

`.claude/hooks/session-start.sh` runs `uv sync --frozen` in cloud sessions, reports missing
system tools and a cloud environment without `IRR_REQUIRE_TOOLS=1` (`scripts/dev/check_env.sh`),
reports a failed check on the newest commit of `main` (`scripts/dev/main_check.sh`), and prints
the session's role, the claimed tasks and the next published task (`scripts/dev/claim.sh`). A
`PreToolUse` hook (`.claude/hooks/guard-workflow-runs.sh`) blocks starting or changing GitHub
workflows from a session (`docs/dev/WORKFLOW.md`, "Checks").

`uv` may warn that `UV_NATIVE_TLS` is deprecated in favour of `UV_SYSTEM_CERTS`. The variable is
set by the cloud platform (for its HTTPS proxy), not by this repository; the warning is harmless.

## 3. Local machine (for live tests and real-data validation)

Requirements: Python 3.14 (uv fetches it when it is not installed), [uv](https://docs.astral.sh/uv/),
git, exiftool, ffmpeg; from M3 also Google Chrome, Microsoft Edge or Playwright's Chromium for
`browsersearch.py`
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
PowerShell, or set `MSYS_NO_PATHCONV=1` (M3-08). `board.py` also reads the rewritten form back
when the pointer resolves, and prints a note (M6-13).

Pinned libraries with a reason (M3): OpenCV is `opencv-python-headless==4.14.0.94`, because
4.12.0.88 caps numpy below 2.3 and would downgrade numpy; its ORB and RANSAC results differ in
the Windows and Linux builds of one release (M3-08: PSNR up to 1.3 dB, one class change;
B-106), which is why `match.py`'s classes rely on margins. Playwright is `==1.64.0` in `browsersearch.py`'s header,
`pyproject.toml` and `browser_find.PLAYWRIGHT_VERSION`; a test keeps the three equal and checks
that no other script header carries the pin.

Settings files and tests (M6-08): the skill reads the person's settings from their variables
(`IRR_REPORT`, `IRR_JUDGEMENT`, and `IRR_CLAIMS_REPORT`, `IRR_CLAIMS_JUDGEMENT` for a claims
run), an `irr.toml` in the working directory and
`~/.config/is-it-really-real/config.toml` (ADR-0027
section 7). Tests never read the developer's own: the loader takes its environment, home and
working directory from a `SettingsContext` parameter, and the autouse fixture
`isolated_settings` in `tests/conftest.py` points the default context at an empty sandbox under
pytest's temporary directory, clears the setting variables, points `XDG_CONFIG_HOME` and
`APPDATA` into the sandbox (for scripts run as subprocesses) and fails any test that reads a
settings file outside pytest's temporary directory. A test that runs Python as a subprocess
passes `cwd=` (a tmp directory), so the script finds no `irr.toml` of the checkout
(`tests/test_settings.py` checks every such call; `-I -c` and `-m` runs are exempt). A test that
needs a file writes it under `tmp_path` and passes its own context. `/irr.toml` is git-ignored,
so a personal project file in the checkout is never committed.

Real-data validation: real inputs stay in the git-ignored `validation-media/<task-id>/`, and the
Linux run for private inputs uses a local container, so that step also needs Docker
(`docs/VALIDATION.md`, "Method").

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

### Dogfooding (M6-04)

A Claude Code session in this repository can run the skill from the working tree:

```bash
uv run python scripts/dev/dogfood.py install    # copy skills/is-it-really-real/ to .claude/skills/
uv run python scripts/dev/dogfood.py remove     # delete the copy
```

The copy (`.claude/skills/is-it-really-real/`, git-ignored) is a plain copy, not a link, so it
works on Windows; a session started after `install` lists the skill and runs its scripts from
the copy, so run `install` again after every change to the skill folder (a session already
running keeps the old copy). To record what the session runs, start it with
`IRR_COMMAND_LOG=<file>` set (one file per run); offline against a case's recordings, also set
`IRR_OFFLINE=1` and `IRR_HTTP_FIXTURES=cases/<id>/recorded`. `scripts/dev/record_case.py`
turns the run and the log into a regression case (`docs/TESTING.md`, "Regression cases"). A
dogfooding session follows `SKILL.md` alone: it reads nothing of the repository outside the
skill folder, and the person's answers to the questions at the start are given to it in advance.

## 4. Continuous integration

`.github/workflows/ci.yml` runs `scripts/dev/verify.sh` in the tier that the repository variable
`CI_MODE` selects (`docs/dev/WORKFLOW.md`, "Checks"; [ADR 0024](../decisions/0024-ci-modes-and-local-gate.md)):
while it is `private` (or unset), only `--static` on pushes to `main`; when it is `public`,
`--fast` on pull requests and pushes to `main`. The maintainer can run any tier by hand (Run
workflow, input `tier`). CI is offline like the local verify run; the static tier installs no
system tools.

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
the same way); only the maintainer starts it, as one way to run a milestone's release checks
(`docs/dev/WORKFLOW.md`, "Checks"). Its job limit is 45 minutes (its tests took 1,292 s with
`pytest -n auto` on 2026-12-19, M9-03), the Linux job's 30.
