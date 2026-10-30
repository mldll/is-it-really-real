# M2-08: [MAINTAINER] Validate intake on real photos, AI images and a video

- Status: done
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
- **P2 came from Wikimedia Commons.** No signing camera was at hand and no maker publishes a
  clean sample. Commons keeps uploads byte for byte, so Pixel 10 originals there still carry their
  manifests. The first candidate turned out to be a Photoshop export and stayed in the signed-files
  table as an Adobe signer.
- **Linux ran in a local container, approved by the maintainer.** The inputs are private and a
  cloud session does not have them. Ubuntu 24.04 as in CI, code from `HEAD`, `--network none`,
  inputs mounted read-only. Recipe and comparison rules: `docs/dev/validation/README.md`; ADR-0006
  option 7 extended.
- **`validation-media/<task-id>/` replaces the ad hoc `test_img/` folder**, so that later
  `[MAINTAINER]` tasks have one documented place for local inputs (`.gitignore`,
  `docs/dev/validation/README.md`, `docs/dev/WORKFLOW.md`).
- **Doctor rows rest on the maintainer's own test**, plus a simulation with the tools hidden from
  PATH; `winget show` finds both IDs.
- **V1 accepted by the maintainer with its limits:** the phone video is one continuous shot, so
  one keyframe per scene is shown only on a synthetic file with hard cuts.
- **Two defects became M2-13; the rest stay follow-ups.** Only the false `incomplete` summaries
  can cost gate tags on genuine files (neither file here lost one), and M2-03 asked to widen
  `ACTION_RE` if real files need it.

## Outcome

- Run on 2026-10-30 on native Windows and in an Ubuntu 24.04 container, on 12 files; results and
  findings are in `docs/dev/validation/M2-08-validate-intake.md`.
- `C2PA_CAPTURE`, `C2PA_AI` and `META_AI` each fired on real files, as ADR-0013 expects, and both
  platforms agree on every field the gates read.
- False-negative count (ADR-0013 section 1): 3 of 5 signed sources reach `Trusted`, all of them
  Google's; Adobe reads `Valid` and OpenAI `Invalid`.
- Incomplete summaries (M2-07): 2 of 5 have `dropped` above 0, none is `truncated`.
- One comparison failed: `image/phash` of solid-colour pictures differs across platforms, marked
  `Fail` on the Linux D2 row and noted on the Linux D1, V1 and Pillow rows.
- Deviations: no fresh-machine doctor run by Claude, no real pan across scenes, and Linux is a
  container on a WSL2 kernel, not a native machine.

## Follow-ups

For M2-99 to move to the backlog. Details are in the runbook's "Follow-ups".

- [ARCH] Revisit the interim trust list with these numbers (M2-03 decision 1,
  `skills/is-it-really-real/data/c2pa/README.md`): only Google's sources reached `Trusted`, but
  only Adobe is `Valid`, so "several real signers" is not clearly met. Check whether Adobe and
  OpenAI's signer are on it; A2 would stay `Invalid` either way. By: M3-00.
- [ARCH] A manifest without a time stamp is validated against the reading date, so a genuine file
  can change state when its certificate ends (A2 reads `Invalid`, `signingCredential.expired`).
  This sits badly with `docs/SCRIPT-CONTRACT.md` section 7, and ADR-0013 describes `Invalid` as a
  broken signature or binding. Decide how to treat it. By: M3-00.
- `capture` reads `ExifIFD:DateTimeOriginal` only, so a phone video shows no capture time although
  `QuickTime:CreateDate` is in `tags` and `creation_time` in `keyframes.json`. By: M3-00.
- `phash` of a flat picture is rounding noise (the M2-01 follow-up, now measured): it differs
  across platforms and between grey levels. `match.py` must not read it as a hash. By: M3-00.
- A real signed composite exists for B-049: a Pixel 10 Pro photo re-signed by Google Photos
  (`Trusted`, `compositeWithTrainedAlgorithmicMedia`, action `c2pa.deleted`). By: M3-00.
- Repeat V1 with a real pan across distinct scenes. By: M3-08.
- `metadata summary` reads "incomplete: 0 value(s) refused or cut" when a value was cut, because
  the count leaves out cut values. By: any.
- `run_tool` on Windows (M2-02): no leftover processes after these runs, but no tool timed out, so
  the kill path was not exercised. By: any.
- `test_generated_boards_reach_every_verdict[OUT_OF_CONTEXT]` failed once in a full local Windows
  run, with no code changed, and the message was not kept. It then passed in a full run, 3 reruns
  and under 40 values of `PYTHONHASHSEED`; the cause is unknown. By: any.

Answered here, nothing left to do: B-012; M2-04 (six real JPEGs, no `parse_error`); M2-07 (the
counts above); I-002 stays parked (no recycled media was tested); the exiftool tag difference and
the allowed differences are in `docs/dev/validation/README.md`; the other runbook wording items go
with the runbook.
