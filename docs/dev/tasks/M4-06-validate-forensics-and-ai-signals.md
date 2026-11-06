# M4-06: [MAINTAINER] Measure false-positive rates on a mixed real/AI set

- Status: ready
- Tags: [MAINTAINER]
- Depends on: M4-01, M4-02, M4-03, M4-04, M4-05, M4-08
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md`,
  `docs/decisions/0022-intake-source-type-and-template-revisions.md`,
  `docs/dev/validation/README.md` (inputs, containers, privacy), `docs/VALIDATION.md` (M2, M3)

## Goal

Every provisional threshold of M4 is checked on real material on the maintainer's machine, so
the milestone closes with measured false-positive rates for each forensic method, the
watermark rules and (optionally) one detector plugin, and with the IPTC terms of ADR-0022 read
from the primary source. Claude prepares the runbook `docs/dev/validation/M4-06-*.md`; the
maintainer runs it and records the results.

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
2. `jpeg_dq` global: fraction of re-shared photos with `periodic` true (expected: most) and of
   camera originals (expected: few).
3. Watermarks: matches on real photos (expected: none; any match is a blocking finding), on
   SDXL and FLUX outputs before and after re-sharing, the smallest `bit_errors` on real photos
   per rule (margin to `max_bit_errors`).
4. Run times per method on the maintainer's machine for a 12 Mpx photo and a 1080p keyframe.
5. B-110: the IPTC Digital Source Type page read in a browser: definitions and dates of
   `minorHumanEdits`, `humanEdits`, `composite`, `compositeCapture`, `compositeSynthetic`
   (ADR-0022 decision 2 depends on the last one).
6. B-140: if a real C2PA file with ingredients is among the inputs, whether the SDK puts success
   codes in an ingredient manifest's `validation_status` next to `validation_results`.
7. Linux replay in the container (as M2-08, M3-08): statuses and region ranks equal to Windows,
   rounded scores within the documented variance.

## Acceptance criteria

1. The runbook exists with exact commands for Windows and the Linux container, a results table
   per measurement above, and the `windows` workflow run linked.
2. The maintainer's results are recorded in the runbook and the spec (`docs/dev/WORKFLOW.md`,
   "Real-data validation"), each threshold kept or changed with the numbers behind it.
3. A threshold change is a task with a spec before M4-99; I-011 (copy-move gate) is decided to
   stay parked, be taken up or be rejected with these numbers.

## Out of scope

Comparing detectors with each other; publishing per-image results (only rates and kinds).

## Decisions

## Outcome

## Follow-ups
