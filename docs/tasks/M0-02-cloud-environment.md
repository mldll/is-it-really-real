# M0-02: Create the `irr-dev` cloud environment and confirm CI runs

- Status: ready
- Tags: [USER]
- Depends on: M0-01
- Read first: `docs/DEV-SETUP.md`

## Goal

Cloud sessions can install system tools and reach the services later milestones need, and CI
runs on every push.

## Steps for the User

1. At claude.ai/code, open the environment selector and create an environment named `irr-dev`
   with the network access, allowed domains and setup script from `docs/DEV-SETUP.md` section 1.
2. Start a cloud session on this repository with `irr-dev` and send:
   `Run exiftool -ver, ffmpeg -version, and bash scripts/dev/verify.sh; report the results.`
3. On GitHub, open the repository's **Actions** tab and confirm the `ci` workflow ran on the latest
   push to `main` and passed. If GitHub asks to enable Actions for the repository, enable them.

## Acceptance criteria

1. In an `irr-dev` session, `exiftool -ver` and `ffmpeg -version` print versions.
2. `bash scripts/dev/verify.sh` passes in that session.
3. The `ci` workflow is green on `main`.

## Blocks

M2-01 onwards need exiftool and ffmpeg in cloud sessions. M0-03 to M1-08 can proceed in the
default environment.

## Outcome

(filled in after the User confirms)
