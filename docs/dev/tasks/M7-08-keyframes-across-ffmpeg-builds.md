# M7-08: Keyframe `change` and `fill` frames across ffmpeg builds

- Status: done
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

Measured on 2026-12-09 with `scripts/dev/keyframe_plan.py` (motion samples and plan per build) on the two
M7-06 videos: Windows ffmpeg 9.0.2 (gyan.dev) and `irr-validate:m706` (Ubuntu 24.04, ffmpeg 6.1.1-3ubuntu5).
bench-held-0010 is AV1 360x640 at 25 fps, 112.16 s (449 samples); bench-held-0011 is H.264 368x640 at 30 fps,
35.37 s (141 samples).

- **The suspects, measured.**
  - *Scaler defaults:* not the cause. The default `scale` flags are bicubic on both builds (default and
    `flags=bicubic` gave the same samples on each).
  - *`fps` rounding:* not the cause. Both builds give the same sample count, and the same frame per slot
    once the conversion is pinned.
  - *Decoding:* not the cause. Both builds decode the same luma (30 of 30 full frames identical on the AV1
    video, libdav1d 1.5.4 and 1.4.1, no film grain).
  - *The conversion to gray (the cause):* `format=gray` expands TV-range luma to full range, and ffmpeg 9.0.2
    does it by another formula than 6.1.1, which gives exactly (Y-16)*255/219. On bench-held-0010, luma 153
    gave 157 on Windows and 160 on Linux (up to 8 levels at full size); 98 % of the small frames' pixels
    differed, by up to 9 levels after scaling. On
    bench-held-0011 only 0.7 % differed, by 1. With the old chain, 12 and 24 samples got another shift, and a
    sample's sharpness differed by up to 2.1 % and 2.3 %.
  - *Near-ties in `sharpest_near` (the second cause):* on bench-held-0010, 942.19 against 940.23 (0.2 %)
    picked 34.25 s on Windows and 34.75 s on Linux, and 903.90 against 902.96 (0.1 %) picked 105.25 s
    against 105.0 s.
  - *Near-ties at the 0.7 threshold:* the change times of bench-held-0010 were already equal across builds.
    Those of bench-held-0011 differed because its shifts are noise (see Follow-ups), not because of a hair at
    the threshold.
- **Filter chain:** `fps=fps=<rate>:round=near,scale=128:128:flags=area+accurate_rnd+bitexact:in_range=pc:
  out_range=pc,format=yuv420p,extractplanes=y`. It stays in YUV, takes the luma plane as it is, and names
  the rounding, the scaler and the range.
  - Byte-identical small frames on the two builds for both videos and for synthetic H.264 (TV range, full
    range, 10-bit) and VP9 inputs. An RGB (libx264rgb) input differed on 0.18 % of pixels by 1 (its
    conversion to YUV).
  - Rejected alternatives:
    - `extractplanes=y` before the scaler: it fails on RGB-planar video ("Requested planes not available"),
      and gives 16-bit samples for 10-bit video.
    - `scale=...:in_range=pc:out_range=pc,format=gray`: it still differs on the bt709 AV1 video, by up to 9
      levels.
    - Any scaler after `format=gray`: the gray conversion itself differs.
  - `area` was chosen over bilinear and bicubic, which were equally byte-identical: it averages every source
    pixel, which suits an 8x downscale.
- **The margin (`SHARP_MARGIN` = 0.05; approved by the maintainer on 2026-12-09, before merging, as the spec
  requires; recorded in ADR-0023):**
  - The rule: the nearest sample (the earlier one on a tie of distance) stays unless the sharpest in the
    window is sharper by more than 5 %. Then the frame moves to the nearest sample within 5 % of the
    sharpest, so a near-tie between two sharp samples does not decide either.
  - Basis: 5 % is about twice the largest sharpness difference between builds before the pin (2.3 %), and
    25-50 times the two near-ties of M7-06.
  - Effect on the two videos: 9 of 35 `change`/`fill` frames of bench-held-0010 now stay at the nearest
    sample (the sharpest was 0.5-4.8 % sharper). The moves still made are 5-52 % sharper there and 1.3-26
    times on bench-held-0011 (motion blur), so blurred frames are still avoided.
- **The motion frames are TV-range luma, no longer stretched to full range.** Phase correlation normalises
  the cross-power, so shifts do not depend on contrast. Sharpness scales by the same factor in a whole video,
  so the margin compares the same ratios.
- **B-297 stays in the backlog.** Recording ffmpeg's version in `match.py`'s `tools` needs `ffmpeg_version`
  moved from `keyframes.py` into `irr_common`, and the 5.1 minimum adds an exit path to `match.py`. That is
  not small, and `match.py`'s sampled frames are out of scope.
- **`scripts/dev/keyframe_plan.py`** is kept as developer tooling: `plan` writes one build's samples and plan,
  and `compare` diffs two. M7-11 can use it; `docs/TESTING.md` lists it with the other measuring tools.

## Outcome

- **Times on both builds (AC1).** Recomputed on copies of the two M7-06 runs, with `keyframes.py --out
  m708/keyframes.json`:

  | Video | Before (Windows / Linux) | After (Windows / Linux) |
  |---|---|---|
  | bench-held-0010 | 33 / 34 frames | 36 / 36: first 1, scene 1, change 11, fill 23; 1 duplicate dropped on each |
  | bench-held-0011 | 16 / 14 frames | 13 / 13: first 1, scene 4, change 7, fill 1; none dropped |

  After the fix, times, reasons and perceptual hashes are equal on both builds; only PNG bytes differ.
  M7-11 expects exactly this.
- **Frame counts against M7-06.** They differ from the M7-06 Windows keyframes on both videos, because the
  motion frames changed. Runs made before M7-08 keep their keyframes. The verdicts cite those, so a replay
  compares against the run's own keyframes.
- **Remaining differences** are listed in `docs/dev/validation/README.md`, "Comparing the platforms":
  - a video stored as RGB (its conversion to YUV);
  - a frame at the `--dedupe` distance (deduplication reads the PNGs, which each build converts to RGB).

  `first` and `scene` frames come from the decoded video; only deduplication at the `--dedupe` distance can
  drop a scene frame on one build only.
- **Tests (AC2-AC4):**
  - The filter string is pinned.
  - The motion pass keeps the luma unchanged (TV-range values stay), and an RGB video gets samples.
  - `sharpest_near`: a near-tie keeps the nearest sample; a clear winner replaces it; ties go to the nearer,
    then the earlier.
  - A drift a hair from 0.7 (89 px against 89.6) gives the same change time under one grey level of noise.
  - A plan is unchanged when every sample's sharpness is perturbed by up to a quarter of the margin.
  - Changed expectations in the existing tests (AC4):
    - The envelope's `params` gain `sharp_margin`.
    - `tests/test_m6_19_frames_alignment.py` gets another synthetic video. Its fill keyframe sat on a
      cross-fade, where the sample 0.25 s earlier was 2.6 % sharper. The old rule took that sample (3.0 s),
      the margin keeps 3.25 s, and the copy at 5.04 s then matched that keyframe as `near_duplicate`, so
      the precondition "the keyframes alone do not find the copy" failed. Moving the copy time worked only
      in a band of a few hundredths of a second. The video now has a cut to a fourth scene at 2 s, then a
      fade into the third scene: its keyframes are `first` and `scene` frames only (the test asserts it),
      so they no longer depend on where fill frames go. The copy is at 3.75 s. `match.py` is unchanged.
- **Docs:**
  - ADR-0023 (amendment of 2026-12-09, section 4.6);
  - `keyframes.py`'s docstring ("Meaning") and `motion_filter`;
  - `docs/ARCHITECTURE.md` (script inventory);
  - `docs/dev/validation/README.md`.

## Follow-ups

- **Phase correlation on fast or busy motion is noise.** On bench-held-0011, bicubic and area scaling on one
  build gave other shifts for 72 of 141 samples, often by tens of pixels. Its `change` frames follow a random
  walk, not a pan. They are now the same on every build, but they mark no real drift. Option: accept a shift
  only when the correlation peak stands out from the next one, or sample faster than 4 per second. To be
  weighed with the M7-06 videos (backlog).
- **A sample's time is up to half a sample period early.** `fps=...:round=near` keeps the last input frame
  of each output slot, so the sample labelled 0.0 s is the frame at 0.12 s of a 25 fps video. Pass 2 then
  extracts the first frame at or after the labelled time, which can be another frame than the one measured.
  The same on every build. Option: label each sample by its frame's own time (backlog).
- B-297 unchanged (see Decisions).
- `tests/test_browsersearch.py::test_results_that_never_settle_are_read_at_the_deadline` failed once in a
  full local run (5 page reads within the 0.2 s deadline, more than 5 required). It passed 3 times out of 3
  alone, so it is a timing flake under load, unrelated to keyframes (backlog).
