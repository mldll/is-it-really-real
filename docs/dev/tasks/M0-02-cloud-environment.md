# M0-02: Create the `irr-dev` cloud environment and confirm CI runs

- Status: done
- Tags: [MAINTAINER]
- Depends on: M0-01
- Read first: `docs/dev/DEV-SETUP.md`

## Goal

Cloud sessions can install system tools and reach the services later milestones need, and CI
runs on every push.

## Steps for the maintainer

1. At claude.ai/code, open the environment selector and create an environment named `irr-dev`
   with the network access, allowed domains and setup script from `docs/dev/DEV-SETUP.md` section 1.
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

The maintainer created `irr-dev`. In a session on it, `exiftool -ver` printed `12.76`,
`ffmpeg -version` printed `6.1.1-3ubuntu5`, and `scripts/dev/verify.sh` passed. The maintainer
confirmed the `ci` workflow is green on `main`. Results: `docs/dev/validation/M0-02-cloud-environment.md`.

## Follow-ups

- Cloud sessions print a `UV_NATIVE_TLS` deprecation warning from `uv`; it comes from the
  platform's environment, is harmless, and is documented in `docs/dev/DEV-SETUP.md` section 2.
