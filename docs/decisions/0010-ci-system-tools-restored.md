# 0010. CI installs exiftool and ffmpeg again: Ubuntu packages on Linux, Chocolatey on Windows

- Status: accepted
- Approved: maintainer, 2026-10-27 (Chocolatey packages as the Windows source); 2026-10-28
  (versions `exiftool 13.59.0` and `ffmpeg 9.0.2`, the gyan.dev essentials build, in M2-09's PR)
- Date: 2026-10-27
- Amended: maintainer, 2026-11-13 ([0024](0024-ci-modes-and-local-gate.md) decision 6: cloud
  sessions require the tools too)
- Supersedes: [0005](0005-ci-system-tools.md); decides option 8 of
  [0006](0006-windows-runtime-support.md)

## Context

ADR-0005 removed exiftool and ffmpeg from CI because Ubuntu's Azure package mirror stalled the
install step, and asked M2-00 to bring them back before M2 tests that need the tools are merged.
ADR-0006 deferred the same question for the Windows workflow (option 8). Milestone M2 makes the
tools central: `intake.py` reads metadata with exiftool, `keyframes.py` extracts video frames
with ffmpeg and ffprobe. Without them in CI, every test of those code paths skips there, and a
skipped test hides a regression until the next cloud session or `[MAINTAINER]` run.

Facts checked on 2026-10-27 (runner image readmes in `actions/runner-images`):

| Image | ffmpeg / ffprobe | exiftool | Perl | Notes |
|---|---|---|---|---|
| `ubuntu-24.04` (20261023) | not installed | not installed | 5.38 | `ubuntu-latest` moves to Ubuntu 26.04 between 2026-10-19 and 2026-11-19 (runner-images issue 14748) |
| `windows-2025` (20261021) | not installed | not installed | 5.42 | winget not listed |
| `windows-2022` (20261022) | not installed | not installed | 5.32 | winget not listed |

- The latest majors of the actions run on Node.js 24: `actions/checkout@v7` and
  `astral-sh/setup-uv@v10` (both `using: node24` in their `action.yml`). The workflows still use
  `checkout@v4` and `setup-uv@v6` on Node.js 20 (backlog B-011).
- Users install the tools with apt or Homebrew on Linux and macOS, and with
  `winget install --id OliverBetz.ExifTool -e` and `winget install --id Gyan.FFmpeg -e` on
  Windows (`doctor.py` hints, ADR-0006). The Chocolatey packages `exiftool` and `ffmpeg` install
  the same upstream builds (exiftool.org's Windows executable, gyan.dev's ffmpeg build), and each
  package pins the upstream download's SHA-256, which Chocolatey checks before installing.
- The mirror stalls of ADR-0005 were not measured again: no workflow installs packages today.

## Decision

1. **Linux job (`ci`):** restore option A of ADR-0005 (commit `3cf0d87`): Ubuntu's signed
   `libimage-exiftool-perl` and `ffmpeg` (`--no-install-recommends`) downloaded once per runner
   image into the Actions cache and installed with `dpkg -i`. Pin the image to `ubuntu-24.04`
   instead of `ubuntu-latest`, so the cache key and the tool versions change only when the
   repository chooses (a deliberate bump, like any pinned dependency), not during GitHub's
   label migration.
2. **Windows job (`windows`):** install the Chocolatey packages `exiftool` and `ffmpeg` at pinned
   versions (`choco install <pkg> --version <v> -y --no-progress`), with a step time limit. Pin
   the image to `windows-2025`. Before the first run the maintainer checks the two package
   pages on community.chocolatey.org (upstream URL and checksum) and approves the versions; the
   implementing task records them in the workflow with a comment naming the upstream source.
3. **Required in CI, optional elsewhere:** tests that need a tool keep their `skipif`, but a
   shared helper (`tests/conftest.py`, `requires_tool("exiftool")`) turns the skip into a
   failure when `IRR_REQUIRE_TOOLS=1`. Both workflows set it, so a missing tool fails CI
   instead of silently skipping; cloud sessions and local runs without a tool still skip.
   (Amended by ADR-0024: since CI runs only some tiers on a private repository, cloud sessions
   set `IRR_REQUIRE_TOOLS=1` too; only local runs without a tool still skip.)
4. **Version floor:** the jobs print each tool's version; the skill's own minimum versions are
   enforced by the scripts (exiftool from M2-02), not by CI.
5. **Node 24 actions (B-011):** both workflows move to `actions/checkout@v7` and
   `astral-sh/setup-uv@v10` in the same change. (M2-09: setup-uv publishes no moving `v10` tag,
   only full versions, so the workflows pin `v10.3.2`; the cache actions move to
   `actions/cache/restore@v6` and `actions/cache/save@v6`, also Node.js 24.)
6. **If a pinned Chocolatey version stops installing** (upstreams such as exiftool.org keep
   only current builds, so an old package's download can disappear): the Windows job fails at
   the install step; the fix is a version bump reviewed like the first choice (the maintainer
   checks the new package's source and checksum). Tool-dependent Windows coverage is missing
   until then; the Linux job is unaffected.
7. **If the Linux mirror stalls again** (two cache-miss runs in a week time out): switch the
   Linux job to option B of ADR-0005 (own release mirror with pinned checksums), which needs the
   maintainer to verify and upload the builds; no other fallback is automatic.

Implemented by task M2-09, which must merge before any M2 test that needs a tool.

## Consequences

- CI covers the exiftool and ffmpeg code paths on Linux and, at milestone ends, on Windows with
  the same Windows builds that users install through winget.
- A runner image bump needs one good download per image (Linux cache miss); the job limit
  (10 minutes for the download step) turns a stall into a failed run rather than a 45-minute
  hang, and a re-run usually succeeds (ADR-0005 measurements).
- The Windows workflow gets slower (Chocolatey downloads ffmpeg, about 100 MB, on every run; no
  cache because it runs a few times per milestone). Estimated 2-4 minutes per run instead of
  35 s; the implementing task records the measured time in `docs/TESTING.md`.
- Trust rests on Ubuntu's package signatures (Linux) and on the checksums in two Chocolatey
  community packages that the maintainer reviewed (Windows). Neither installs anything into the
  skill folder; users still install the tools themselves.
- Pinned images need a deliberate bump when GitHub retires them (announced months ahead).

## Alternatives considered

- **Keep tools out of CI (ADR-0005 option C).** Rejected: M2's central code paths would be
  tested only in cloud sessions, where a reviewer does not see the run.
- **Own release mirror for both platforms now (option B).** The most robust, but it needs the
  maintainer to download, verify and upload GPL ffmpeg builds before M2 can start; kept as the
  fallback for the Linux job.
- **exiftool from its git repository at a pinned commit, run with the runner's Perl.** Content
  is pinned by the commit hash and Perl is preinstalled everywhere, but on Windows the script
  has no `.exe`, so `shutil.which("exiftool")` finds nothing unless a `.bat` wrapper is added,
  and Python runs `.bat` files through `cmd.exe`, whose argument quoting differs from the
  executable users install. CI would test a path no user has.
- **ffmpeg from the `imageio-ffmpeg` wheel (PyPI, hash-pinned by `uv.lock`).** Fast and
  verifiable, but the wheel ships `ffmpeg` without `ffprobe`, which `keyframes.py` uses.
- **`ubuntu-latest` and `windows-latest`.** Rejected for this job: the labels move to new
  images without notice to the repository, which changes tool versions and empties the cache.
