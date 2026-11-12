# M4-06: [MAINTAINER] Measure false-positive rates on a mixed real/AI set

- Status: done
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

- **Measurement helpers are committed dev tools, not runbook appendices** (unlike M3-08 and
  M3-16). The rates need the skill's own region code (the sweep recomputes ELA and noise z
  grids with `irr_common.forensics`), so the helper lives next to `ghost_variants.py` and
  `match_variants.py`, with tests: `scripts/dev/forensics_batch.sh` (one run per file and an
  `index.tsv` of runs, exits and times; bash, so the same loop runs in Git Bash and in the
  container) and `scripts/dev/forensics_rates.py` (`tables`, `sweep`, `ghosts`, `compare`,
  `pairs`, `rematch`, `near`, `keyframes`, `c2pa`). Documented in `docs/TESTING.md`.
- **Edit boxes** are sidecars `<stem>.edit.txt` (`x y w h` per line, stored pixels); "an edit
  under a top-3 region" means a region of rank 1-3 (copy-move: the top 3 pairs, either end)
  shares a positive area with an edit box.
- **The 10 % threshold** is reported as the smallest grid value (ELA z_min 6-20, noise z_min
  3-10, each with `min_blocks` 4 and 8; copy-move minimum inliers 8-64 on verified pairs) that
  leaves at most 10 % of originals with a region; the decision rule offered to the maintainer
  (change only when that value keeps at least half the edit hits) is in the runbook.
- **"Documented variance"** (measurement 7) is read as ADR-0021, "Consequences", and the README's
  "Comparing the platforms": statuses, region boxes and ranks, `periodic`, copy-move pairs and
  watermark matches must be equal; rounded numbers may differ and are listed. Video keyframes
  are paired by position, since their bytes differ by ffmpeg build.
- **Gate tags for measurement 5** are read with `board.py evidence add` on intake's record
  (as M2-08); in Git Bash such calls need `MSYS_NO_PATHCONV=1`, because Git Bash rewrites the
  `/result/...` pointer into a Windows path (found while dry-running the runbook).
- **Dry run.** Steps 2-7 and the helper commands ran on Windows on a synthetic set (three
  textured JPEGs, their resized re-saves, the ELA fixture with its edit box, the SDXL, FLUX and
  SDXL q90 watermark fixtures, an 8 s test video): every step exited 0, the sweep reproduced
  the records, `WATERMARK_AI` was printed for the SDXL fixture. The container steps (11) were
  not dry-run: Docker was not running on the preparing machine; they reuse the README's image
  with the extra warm-up and archive path.

- **Reviewer (blocking, fixed):** `near` read `evidence` from the top of `board.json`, which is
  an `irr.board/1` envelope with the evidence under `result`, so every case would have shown 0
  cited rows; the test now starts from a board `board.py init` wrote. Also taken from the review:
  reverse-search rows are left out of `near` (only `irr.match/1` and `irr.firstseen/1` rows),
  the cited class is shown next to the re-run class, `compare` reports a method or watermark
  check present on one platform only, the sweep uses the same denominators as `tables` (files
  whose record measured the method), `jpeg_dq` rates are split by re-share route, `tables`
  names the file closest to 12 Mpx for the timing step (so no `intake.md` of a private input
  needs opening), the ghost step's glob takes `.JPG`/`.jpeg`, and the C2PA reader reports a
  file without a store instead of failing.
- **Windows check:** run 28 on `main` failed only in
  `test_a_script_error_in_a_worker_keeps_its_exit_code_and_hint` (Pillow's message holds the
  Windows path with backslashes; fixed by #105). Runs 29 and 30 then hit the workflow's
  25-minute job timeout; the maintainer had it raised to 40 minutes (#107). Run 32 on `main` at
  `1e1b170` is green and linked in the runbook.

## Outcome

Run by the maintainer with a local Claude session on 2026-11-12 (`main` at `89c20c6`, Windows 11
and the Linux container); results, decisions and follow-ups in the runbook. In short: `ela` 2 %
and verified `copy_move` pairs 7 % of 43 originals; `noise` 84 %, every region from the quantised
sigma; no watermark match on any of 104 real pictures and 72 keyframes, `WATERMARK_AI` on all 9
matched AI outputs; every C2PA gate tag as ADR-0017/0022 expect; Linux equal on 154 of 155 files;
B-134 (b) recovers 2 fact-check copies with no look-alike passing; 8 keyframes over 4 of 5 scenes;
B-106's BBC copy still changes class between platforms unflagged.

### Maintainer's decisions (2026-11-12)

- Kept: `ela` z_min 6, `copy_move` 8 inliers, `jpeg_dq` 0.15 (the iPhone 6 caveat goes to
  `docs/VALIDATION.md`), every watermark `max_bit_errors`. Parked: I-011 (copy-move gate), I-016
  (JPEG ghosts), B-134 (a).
- [ARCH], approved: (A) B-106: `near_threshold` also covers the admission of the tone-mapped
  fallback, and a row near a limit gives no gate tag (ADR-0023's alternative of section 4.3);
  first a diagnosis of the admission check that fails on Linux. (B) B-134 (b), the monotone tone
  curve, adopted after (A), with about 50 look-alike test pairs that must all stay `different`.
  (C) `noise`: a continuous sigma estimator (mean of |r| or an interpolated median), re-measured
  on this set; reporting `not_applicable` for quantised noise only if that misses 10 %. (D)
  B-105: a cumulative-change keyframe trigger and the sharpest frame near each fill time.
- Bugs, approved: the Windows `\\?\` path race in `RunDir.resolve_inside`, the XMP display in
  `forensics_rates.py tables`, the edit-hit rule (a region covering most of the picture is not
  a hit), and the slow video `copy_move` (profile, then fix).
- Delivery: one fix PR for the bugs; (A) and (B) in task M4-14 (it changes
  `docs/EVIDENCE-RULES.md`, so its PR waits for the maintainer); (C) and (D) in task M4-15; both
  before M4-99.

## Follow-ups

- (any) `tests/test_check_inline_deps.py::test_real_repository_passes_quickly` (M0-07 AC4, under
  2 s by wall clock) took 2.41 s on the Windows runner (run 29, Python 3.11) and 2.57 s in a
  local Windows gate run under load, against about 1.15 s on an idle machine; a re-run of the
  job was used for the green check. Consider timing with `time.process_time()` or a budget
  that names the platform; changing the criterion is the maintainer's call.
- (M4-06 review, non-blocking, kept) `near` pairs the re-run match rows with the cited ones by
  candidate id (same `--fetch` list, same order); the runbook asks to note any row whose cited
  class differs from the new one, which is how a broken pairing would show.
- (fix PR) `RunDir.resolve_inside`: `Path.resolve()` on Python 3.14 on Windows can return a
  `\\?\`-prefixed path while another process creates the folder; strip it before the check.
- (fix PR, done) `forensics_rates.py tables` shows XMP source types as a dict; edit-hit rule
  with a maximum region share (`MAX_HIT_SHARE`, a quarter of the picture).
- (M4-99, profiled in the fix PR) Video `copy_move` time (26-94 s for 16 keyframes of 1080p):
  per keyframe SIFT about 1 s and the brute-force 10-NN match of 8,000 descriptors 2-4.7 s on
  one thread. An exact vectorised k-NN (float64 matrix product) gave the same g2NN pairs on
  20 of 20 pictures but was not faster on the maintainer's machine (86 s against 72 s), so
  nothing changed. Faster options change results and need a decision with numbers: fewer
  features per keyframe (`CM_FEATURES` for keyframes), or an approximate (FLANN) match.
- (M4-14) B-106 blind spot and B-134 (b), as decided above.
- (M4-15) Noise estimator and keyframe trigger, as decided above.
- (M4-99) For `docs/VALIDATION.md`: the rates above, the iPhone 6 `jpeg_dq` caveat, the
  `copy_move` difference at the inlier floor between platforms, no file with `composite` or
  `humanEdits` source types found (measurement 5 rows not available), the C2 AutoWeek copy not
  comparable (robots).
