# M2-08: [MAINTAINER] Validate intake on real photos, AI images and a video

- Status: awaiting-maintainer
- Tags: [MAINTAINER]
- Depends on: M2-07
- Read first: `docs/dev/validation/README.md`, `docs/dev/WORKFLOW.md` ("Windows check",
  "Real-data validation"), `docs/decisions/0013-c2pa-and-metadata-gates.md`

## Goal

Real media behave as the synthetic fixtures say: metadata, C2PA states, AI declarations, JPEG
fingerprints and keyframes come out right on real files, on native Windows and on Linux, and
the false-negative cost of ADR-0013 section 1 (genuine signed files that are not `Trusted`) is
measured.

## Deliverables

Claude: run the `windows` workflow on `main` and link it; write the runbook
`docs/dev/validation/M2-08-validate-intake.md` (template in `docs/dev/validation/README.md`);
merge it and stop. The maintainer runs it and fills in the results.

The runbook covers, each on native Windows (Claude Code) and on Linux (Cowork or a cloud
session):

1. `doctor.py` on a fresh Windows machine without exiftool and ffmpeg: the winget hints are
   printed, and after following them `doctor.py` is green (backlog B-012).
2. `board.py init` + `intake.py` on:
   - a phone photo without C2PA (EXIF time and GPS as expected, JPEG quality plausible);
   - a photo with a C2PA capture manifest, if one is available (a camera or phone that signs
     captures); record its validation state and signer;
   - AI images with C2PA from at least two generators that sign their output; record which
     reach `Trusted` with the bundled lists and which only `Valid`;
   - a PNG from a local diffusion front-end (parameters chunk) and a picture with IPTC
     `DigitalSourceType` written by an editing tool;
   - a screenshot or re-saved copy of a signed image (the manifest is expected to be gone);
   - a phone video of at least 20 s with scene changes (keyframe count and spacing look right).
3. The same files with exiftool removed from PATH (Pillow fallback): which fields go missing.
4. Time per file for intake (to set expectations in `SKILL.md`, M6-01).

Inputs are the maintainer's own media or files published by the generators' providers; the
results table names the kind of file and the source, never personal data, and no media is
committed.

## Acceptance criteria

1. The runbook lists exact commands for both platforms, what to look at in `intake.md` and
   `intake.json`, and a results table with a `Platform` column.
2. The `windows` workflow run on `main` is green and linked in the runbook.

## Out of scope

Verdicts on real cases (M3 and M6 validations).

## Decisions

- **Gate tags are part of the runbook.** Besides `intake.md`, each input gets one `evidence add`
  whose `gates ...` line shows the tags M2-07 computes, so the validation also covers the
  predicate on real files. This is not a verdict; verdicts are out of scope.
- **Pillow fallback in the same run** (`--out intake/intake-pillow.json`), with exiftool hidden
  by filtering PATH for one terminal, so nothing has to be uninstalled. The video is skipped
  there when winget's shim folder also holds ffmpeg.
- **A second table for signed files** (source, platform, state, signer, summary complete, gate)
  gives the ADR-0013 section 1 false-negative count and the M2-07 cost of incomplete
  summaries directly.

- **The Windows check found two defects first** (the first Windows run since M2-05 and M2-06):
  newer ffmpeg builds read `-autorotate 1` as a flag and an output named `1` (keyframes failed
  on Windows), and a test file name used `|`, which Windows refuses. Fixed in PR #49
  (`fix/windows-ffmpeg-autorotate`) before the runbook, as WORKFLOW "Windows check" requires.

## Outcome

- Runbook `docs/dev/validation/M2-08-validate-intake.md` prepared; the `windows` workflow run on
  `main` is linked in it. Waiting for the maintainer to run it and fill in the results.

## Follow-ups
