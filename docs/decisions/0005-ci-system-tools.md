# 0005. CI installs no system tools until M2

- Status: superseded by [0010](0010-ci-system-tools-restored.md)
- Date: 2026-10-23
- Revisit: at M2-00 (milestone M2 adds tests that need exiftool and ffmpeg), or earlier if a
  test that needs a system tool must run in CI.

## Context

CI (`.github/workflows/ci.yml`, GitHub-hosted `ubuntu-latest` runners) installed exiftool and
ffmpeg with `apt-get` before running `scripts/dev/verify.sh`. Between M0-04 and M0-06 the install
step repeatedly took 30-45 minutes or hit its time limit, while the tests themselves take about
10 seconds.

Measurements from the CI logs (runs 9-22, 2026-10-23):

- `apt-get update` (package catalogs, 12.5 MB) is always fast: 1-6 s.
- Package downloads (exiftool: 7 packages, 4.2 MB; ffmpeg: 87 packages, 62.8 MB) come from the
  same host, `azure.archive.ubuntu.com` (priority 1 in the runner's `/etc/apt/apt-mirrors.txt`;
  `archive.ubuntu.com` and `security.ubuntu.com` follow). On good runs they arrive at about
  25 MB/s (3 s); on bad runs at about 40 kB/s (exiftool alone 1 min 46 s, one 9 MB package
  3 min). The transfer never stops completely, so apt's inactivity timeout and retries
  (`Acquire::http::Timeout`, `Acquire::Retries`) do not trigger.
- Good and bad runs alternate at random, including re-runs of the same commit. Regions seen:
  eastus (good), westus3 (bad); not enough data to tie it to a region.

What was tried (all in git history):

| Change | PR / commit | Result |
|---|---|---|
| Job and step time limits, apt retries and timeouts, ffmpeg `--no-install-recommends` | #5 | Stalls now fail after 10 min instead of 45; slow transfers are not retried |
| Cache the downloaded `.deb` files in the Actions cache, install with `dpkg -i` | #7 (`3cf0d87`) | Works when the cache exists (job 33 s); creating it needs one good download per runner image, and the first push run on `main` failed to create it |
| Download tools from third-party GitHub releases (static ffmpeg) | not merged | Refused: unverified third-party binaries; no checksum could be pinned from the cloud session |

When this decision was made, no test needed exiftool, and one test needed ffmpeg
(`tests/test_fixtures.py`, the synthetic video fixture), and it skips when ffmpeg is missing.

## Decision

CI installs no system tools. `verify.sh` runs without exiftool and ffmpeg, and tests that need
them skip (they must use a `skipif` on `shutil.which`, as `tests/test_fixtures.py` does). Those
tests still run in the cloud environment (`irr-dev` setup script installs both tools,
`docs/dev/DEV-SETUP.md`) and on local machines.

## Consequences

- CI is fast (about 1 minute) and no longer depends on Ubuntu's package mirror.
- CI does not cover code paths that call exiftool or ffmpeg. Today that is one video fixture
  test. From M2 this gap grows quickly, so M2-00 must choose one of the options below before M2
  tests that need the tools are merged.
- A test that needs a tool and does not skip without it fails CI immediately, which makes the
  gap visible instead of silent.

## Options for bringing system tools back (for M2-00)

Pick based on how often the mirror still stalls at that time. Before choosing, check the
"Measurements" above against a fresh run (the download step from #7 printed the mirror list
and one `Get:` line per package with its host and size).

### A. Ubuntu packages with an Actions cache (restore #7)

The workflow from commit `3cf0d87` (`git show 3cf0d87:.github/workflows/ci.yml`): cache key
`apt-debs-v1-$ImageOS-$ImageVersion-exiftool-ffmpeg`; on a miss `apt-get install --download-only
-o Dir::Cache::archives=~/apt-debs`, then `actions/cache/save`; every run `sudo dpkg -i
~/apt-debs/*.deb` (not `apt-get install` on the files: apt then looks for the repository version
and tries to download it).

- Packages are signed by Ubuntu and checked by apt on download; installs from the cache are not
  re-checked, so trust rests on only this repository's workflows writing its cache.
- The cache lives in GitHub's Actions cache storage for the repository (Actions tab, Caches);
  caches created on `main` are readable by all branches and PRs, caches created in a PR only by
  that PR. Unused caches are evicted after 7 days; 10 GB per repository.
- Weakness: every new runner image (about weekly) needs one good download, and a stall then
  blocks CI until a re-run succeeds.

### B. Own GitHub release mirror with pinned checksums (most robust)

1. Once per tool version, download the build from upstream and verify it against the upstream
   checksum or signature (for example BtbN FFmpeg-Builds `checksums.sha256`; exiftool from
   `github.com/exiftool/exiftool` verified by tag commit).
2. Upload the verified files as assets of a release in a repository the maintainer controls (for
   example tag `tools-ffmpeg-7.1`). Release assets are not part of git history and stay until
   deleted. Do not commit binaries to git: ffmpeg+ffprobe are 80-150 MB (GitHub refuses files
   over 100 MB without LFS, and every version stays in every clone).
3. The workflow pins each asset's URL and SHA-256, refuses any mismatch, and keeps the files in
   the Actions cache (option A's mechanism) so most runs do not download at all.

Where the release lives:

| Location | Works | Notes |
|---|---|---|
| This repository | yes, public or private | `GITHUB_TOKEN` reads the repository's own releases; tool releases clutter the product's Releases page |
| Separate public repository (for example `irr-ci-tools`) | yes | no token needed; cleanest |
| Separate private repository | yes, with setup | `GITHUB_TOKEN` is scoped to the current repository, so a read-only fine-grained token or GitHub App token is needed as a secret |

Licence: full static ffmpeg builds are GPL; publishing them in a public repository is
redistribution and needs the licence text and a pointer to the corresponding source.

Agent sessions: the cloud session's safety checks refused downloading unverified third-party
binaries. The maintainer verifies and approves the source and checksums first (for example by running
`sha256sum` locally) before an agent writes the workflow.

### C. Keep tools out of CI permanently

Only if M2 tests can be written so that tool-dependent parts are covered by recorded outputs
(for example stored `exiftool -j` output) and the real tools are exercised in the cloud
environment and `[MAINTAINER]` validation only. Weakest coverage; listed for completeness.

## Alternatives considered

- **Keep option A now.** Rejected for M0/M1: it protects nothing that is tested today, and its
  weekly cache refresh failed on the first try.
- **Point apt at a different mirror.** Not chosen: the slow transfers came from the first-choice
  Azure mirror itself, and other mirrors' speed from GitHub's runners is unmeasured.
- **Third-party static builds without our own mirror.** Rejected: binaries from individual
  maintainers without an independently verified checksum, and some upstreams (BtbN) delete old
  builds after a few weeks, so pinned URLs break.
