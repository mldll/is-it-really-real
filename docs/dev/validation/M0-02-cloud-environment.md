# M0-02: Create the `irr-dev` cloud environment and confirm CI runs

- Status: done
- Prepared by: Claude, 2026-10-23
- Run by: Maintainer, 2026-10-23

## Purpose

Show that cloud sessions in `irr-dev` have the system tools later milestones need, that the
offline quality gate passes there, and that CI runs on GitHub.

## Prerequisites

The `irr-dev` environment configured as in `docs/dev/DEV-SETUP.md` section 1.

## Steps

1. Start a cloud session on this repository with `irr-dev`.
2. In the session: `exiftool -ver`, `ffmpeg -version`, `bash scripts/dev/verify.sh`.
3. On GitHub, open **Actions** and check the `ci` workflow on the latest push to `main`.

## What to check

- `exiftool -ver` and `ffmpeg -version` print versions (exit 0).
- `verify.sh` ends with `verify: all checks passed`.
- The `ci` workflow run on `main` is green.

## Results (filled in by the maintainer)

| Input | Expected | Observed | Pass? | Notes |
|---|---|---|---|---|
| `exiftool -ver` | prints a version | `12.76` | yes | |
| `ffmpeg -version` | prints a version | `6.1.1-3ubuntu5` (gcc 13, Ubuntu) | yes | |
| `bash scripts/dev/verify.sh` | all checks pass | ruff format/lint clean, mypy strict clean, 9 tests passed | yes | run before M0-03 merged |
| `ci` workflow on `main` | green | green (confirmed by the maintainer) | yes | the `verify` job also passed on PR #1 |

## Follow-ups

- Every `uv` call in cloud sessions warns that `UV_NATIVE_TLS` is deprecated in favour of
  `UV_SYSTEM_CERTS`. The variable is set by the cloud platform, not by this repository, and is
  harmless; noted in `docs/dev/DEV-SETUP.md`.
