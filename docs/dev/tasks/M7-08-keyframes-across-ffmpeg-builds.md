# M7-08: Keyframe `change` and `fill` frames across ffmpeg builds

- Status: ready
- Tags: none (a change of keyframe selection, not of a board rule). Two limits:
  - Deliverable 1 and acceptance criterion 1 need the two M7-06 videos and the `irr-validate` image, which exist
    only on the maintainer's machine: a local session there does them. The tests use synthetic videos only.
  - A new margin in `sharpest_near` amends ADR-0023 section 4.6 ("the sharpest sample within 0.5 s"): propose the
    margin with its measured basis and stop for the maintainer's approval before merging, and record the
    amendment in the ADR.
- Depends on: M7-06 (results merged)
- Read first:
  - the M7-06 runbook, "Linux replay" (the finding);
  - `skills/is-it-really-real/scripts/keyframes.py` (`motion_samples`, `change_times`, `sharpest_near`,
    `plan_candidates`, `fill_gaps`);
  - ADR-0023 section 4.6 (fill and change frames, as amended on 2026-11-13);
  - `docs/dev/validation/README.md`, the expected platform differences;
  - backlog B-297 (no ffmpeg version in `match.py`'s `tools`).

## Goal

The same video gives the same keyframe times on every supported platform, or the docs say exactly which times may
differ and why.

Use case (M7-06 step 7): the Linux replay of the two held-out videos gave the same scene frames as Windows (ffmpeg
9.0.2), but other `change` and `fill` frames (Ubuntu 24.04's apt ffmpeg):
- bench-held-0010: 33 frames on Windows, 34 on Linux (34.25 s only on Windows; 34.75 s and 105.0 s only on Linux);
- bench-held-0011: 16 vs 14 (6 times only on Windows, 4 only on Linux).

The validation README lists keyframe bytes and hashes as expected differences, not times or counts. The verdicts
held, because the replay matched against the keyframes the evidence cited. But a fresh run on another build samples
other frames, so a copy found in one place may be missed in the other.

## Deliverables

1. **Find the cause** with the two M7-06 videos, in the Linux container (`irr-validate`) and on Windows. Write a
   small script outside the skill that prints, per build, the motion samples (`time_s`, `dx`, `dy`, `sharpness`)
   and the planned times. Expected suspects:
   - the scaler of `scale=128:128` (the default `flags` differ between ffmpeg versions);
   - the `fps` filter's rounding of sample times;
   - near-ties in `change_times` (the 0.7 drift threshold) and in `sharpest_near` (the sharpest sample within
     0.5 s).

   Record the numbers in the task's Decisions.
2. **Fix what can be pinned:**
   - an explicit scaler in the motion pass (for example `scale=128:128:flags=area`) and explicit `fps` rounding;
   - in `sharpest_near`, a frame replaces the nearer one only when it is sharper by a stated margin, so tiny
     build-dependent differences keep the planned time (ties go to the nearer, then the earlier).

   Keep ADR-0023's thresholds (0.7 of the frame, 5 s gaps, 0.5 s window).
3. **What cannot be pinned is documented:**
   - `keyframes.py`'s docstring ("Meaning");
   - the expected differences in `docs/dev/validation/README.md`: which reasons (`change`, `fill`) may differ in
     time or count between ffmpeg builds, and that `first` and `scene` frames must not;
   - `docs/ARCHITECTURE.md` where keyframes are described.
4. **The ffmpeg version** is already recorded by `keyframes.py` (`ffmpeg_version`) and intake. B-297 (no ffmpeg
   version in `match.py`'s `tools`) may be closed here too, if it is small.
5. A test with a synthetic pan whose drift is a hair from the 0.7 threshold, and one with two samples of nearly
   equal sharpness: the planned times are stable under a perturbation below the stated margins.

## Acceptance criteria

1. On the two M7-06 videos, the Linux container and Windows give the same `first` and `scene` times (as before).
   They also give the same `change` and `fill` times, or the remaining differences are listed in the validation
   README with their cause. The task's Outcome records the before and after counts.
2. The motion pass names its scaler and rounding explicitly; a unit test pins the filter string.
3. `sharpest_near` keeps the planned time unless a sample is sharper by the margin; tests for a near-tie and a clear
   winner.
4. Existing keyframe tests pass, or each changed expectation is explained in the PR.

## Out of scope

- Changing ADR-0023's thresholds or the number of frames.
- Matching across builds (`match.py`'s sampled frames): B-297 stays a backlog item unless deliverable 4 covers it.

## Decisions

## Outcome

## Follow-ups
