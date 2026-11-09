# M4-06: [MAINTAINER] Measure false-positive rates on a mixed real/AI set

- Status: ready
- Tags: [MAINTAINER]
- Depends on: M4-01, M4-02, M4-03, M4-04, M4-05, M4-08, M4-12
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md`,
  `docs/decisions/0022-intake-source-type-and-template-revisions.md`,
  `docs/dev/validation/README.md` (inputs, containers, privacy), `docs/VALIDATION.md` (M2, M3)

## Goal

Every provisional threshold of M4 is checked on real material on the maintainer's machine, so
the milestone closes with measured false-positive rates for each forensic method, the
watermark rules and (optionally) one detector plugin. Claude prepares the runbook
`docs/dev/validation/M4-06-*.md`; the maintainer runs it and records the results.

## Deliverables

- Runbook `docs/dev/validation/M4-06-validate-forensics-and-ai-signals.md` (Claude, after the
  `windows` workflow on `main` is green and linked): commands, what to look at, results tables.
- Results recorded by the maintainer; follow-ups as backlog items or new tasks.

## Interface (the set and the measurements)

Inputs in `validation-media/M4-06/` (git-ignored), described in the results by kind only:

| Group | Count | Kinds |
|---|---|---|
| Real, original | >= 30 | phone (two makes), a camera, night and indoor shots, a screenshot, scanned print |
| Real, re-shared | >= 15 | the same photos after one messaging app and one social platform (recompressed, resized) |
| Real, edited by the maintainer | >= 10 | clone-stamp, splice from another photo, generative fill, a pasted text label |
| AI-generated | >= 20 | SDXL and FLUX run locally with their reference watermark, plus whatever hosted generators the maintainer uses (C2PA or not), each also after one re-share |
| Videos | >= 3 | one phone video, one re-shared, one generated |

Per file: `board.py init`, `intake.py`, `forensics.py`, `aigen.py` (and one detector plugin if
the maintainer chooses one; its name, version and licence are recorded). Measured:

1. Per forensic method: fraction of real originals and of re-shared photos with at least one
   region (the false-positive rate of the provisional thresholds); for edited photos, whether
   the edit overlaps a top-3 region; the threshold that would give at most 10 % false positives
   on real originals, and what it does to the edited set.
2. `jpeg_dq` (global reading only since the ADR-0021 amendment of 2026-11-09): fraction of
   re-shared photos with `periodic` true (after M4-02's public-photo check: high after a save
   at a higher quality, low after a lower quality or a resize) and of camera originals
   (expected: few).
2a. **I-016, JPEG ghost regions (parked).** `uv run python scripts/dev/ghost_variants.py
   validation-media/M4-06/<group>/*.jpg --json validation-media/M4-06/ghosts-<group>.json` for the originals, the
   re-shared and the edited photos: fraction of originals and of re-shared photos with at least
   one region, and for edited photos whether the edit lies in a top-3 region. Ghost regions
   return to `forensics.py` only on the trigger written in I-016.
3. Watermarks: matches on real photos (expected: none; any match is a blocking finding), on
   SDXL and FLUX outputs before and after re-sharing, the smallest `bit_errors` on real photos
   per rule (margin to `max_bit_errors`).
4. Run times per method on the maintainer's machine for a 12 Mpx photo and a 1080p keyframe.
5. B-110 follow-through: on any real file declaring one of the composite or retired source
   types, which tag intake gives (the IPTC terms themselves were read in M4-00, ADR-0022).
6. B-140: if a real C2PA file with ingredients is among the inputs, whether the SDK puts success
   codes in an ingredient manifest's `validation_status` next to `validation_results`.
7. Linux replay in the container (as M2-08, M3-08): statuses and region ranks equal to Windows,
   rounded scores within the documented variance.
8. **B-134, two match loosenings (ADR-0023 section 4.1).** On the M3-08 and M3-16 cases'
   files (the named and engine copies kept on the maintainer's machine) plus look-alike pairs
   the maintainer collects (neighbouring frames of one ISS time-lapse, two photos of similar
   skies, fog or dusk scenes of different places), M4-12's measurement switches report for each
   pair: (a) the spread rule counting only grid cells where the subject has detail, (b) a
   monotone non-linear tone curve instead of the linear map. Results table: per pair, the class
   today, with (a), with (b), and whether it is the same photo by the fact-check or by eye.
   Each loosening is adopted (a task with a spec before M4-99) only if no look-alike or
   neighbouring frame reaches a pixel class with it; otherwise `docs/dev/IDEAS.md` I-015 stays
   parked with the numbers.
9. **B-105, keyframes on the pan video** (the M3-08 35.6 s phone video, five scenes): number of
   keyframes and scenes covered with M4-12's maximum-gap fill (expected about 8 frames over all
   five scenes, against 4 frames over 2 before).
10. **B-106 flag:** how many rows cited in the M3-08 replays carry `near_threshold: true`, and
    whether any verdict differed between Windows and Linux among the unflagged ones.

## Acceptance criteria

1. The runbook exists with exact commands for Windows and the Linux container, a results table
   per measurement above, and the `windows` workflow run linked.
2. The maintainer's results are recorded in the runbook and the spec (`docs/dev/WORKFLOW.md`,
   "Real-data validation"), each threshold kept or changed with the numbers behind it.
3. A threshold change, or an adopted B-134 loosening, is a task with a spec before M4-99; I-011 (copy-move gate) is decided to
   stay parked, be taken up or be rejected with these numbers.

## Out of scope

Comparing detectors with each other; publishing per-image results (only rates and kinds).

## Decisions

## Outcome

## Follow-ups
