# M3-18: `match.py` compares copies after area resampling, with a tone-mapped fallback

- Status: done
- Tags: none. This amends step 2 of ADR-0016 section 1 (how the overlap is compared); no
  threshold changes. The maintainer approved the whole method on 2026-11-03 in the M3-08
  re-check, ahead of the M3-08 run: the area resampling, the tone-mapped fallback and its
  safeguards.
- Depends on: M3-12
- Read first: ADR-0016 section 1 (with the M3-12 amendment),
  `skills/is-it-really-real/scripts/irr_common/align.py` (`compare`, `align_pair`,
  `_align_upright`, `_lays_over`, `_estimate`, `Comparison`, `Geometry`),
  `skills/is-it-really-real/scripts/irr_common/match_model.py` (`Alignment`),
  `skills/is-it-really-real/scripts/match.py` (`classify`, `alignment`, `thresholds`),
  `tests/test_match.py`, `tests/test_irr_common_align.py`,
  `tests/adversarial/test_match_m3_12_attacks.py`, `tests/fixtures/make_fixtures.py`,
  `docs/TESTING.md` (fixtures far from thresholds), `docs/dev/WORKFLOW.md` ("Windows check"), the
  helper in the appendix of `docs/dev/validation/M3-08-validate-provenance.md`

## Goal

The M3-08 cases were re-checked on 2026-11-03 with `main` at 080ea40 (M3-12 merged). Genuine
copies that fact-checks name scored under the PSNR thresholds for two reasons. Both are in step 2
(how the overlap is compared), not in the thresholds:

1. **Resampling.** For a `similarity` pair, `compare` warps the candidate into the subject's
   pixels with linear interpolation, after a fixed Gaussian blur (`RESAMPLE_SIGMA`, 1.2
   candidate pixels). When the candidate is several times larger than the subject, the warp
   skips pixels and aliases.
   - A 918 px screenshot against its 6616 px original: 26.4 dB, `different`.
   - A 373 px copy against a 2048 px original: 25.6 dB, `different`. The same copy scored
     31.9 dB (`crop`) against a 640 px resize of that original.
   - With the candidate first reduced by area averaging: 32.7 and 35.7 dB, `crop`.
2. **Tone.** The same photograph is published in renderings with other tones. Fitted maps
   (candidate onto subject, `a = gain * b + offset`):
   - gain 0.61, a rendering with much higher contrast and brightness: 12.5 dB;
   - gain 1.02, offset -8.9, a rendering about 6 levels brighter at mid-tones and also turned
     180 degrees: 27.8 dB. That is under the 28 dB floor, so the turned attempt did not even
     lay over.

   Compared after a global linear tone map: 30.3 and 30.6 dB, `crop`.

A prototype was built, checked on these pairs and on the offline suites, and attacked in two
review rounds. The safeguards below come from those reviews:

- a clipped, brightened copy became `edited`;
- different low-contrast scenes became `recompressed`;
- a pure resampled copy became `edited` once the area reduction was part of the main comparison.

After this task:

- **Today's comparison is tried first.** Every pair that gets a pixel class today keeps that
  class and its numbers.
- **Two fallbacks for pairs without a pixel class.** One reduces a much larger candidate by area
  averaging; the other maps its tones. They can only add `recompressed`, `resized` or `crop`,
  never `edited`.

Accepted and recorded flip sides:

- An edited copy that is also much larger, or whose tones also changed, stays as today (mostly
  unaligned), so its edit gives no `LOCAL_EDIT`.
- Today's own false `edited` on some pure resampled copies stays. It becomes a strict xfail for
  M4-00 (AC4).
- A copy matched through a fallback is a whole copy like any other. It can be the earliest copy
  behind `ORIGIN_TRACED` or `ORIGIN_AI`, since a tone or size change does not change what a
  picture shows. No gate reads `tone_gain`.

"Pixel class" below means `identical`, `recompressed`, `resized`, `crop` or `edited`. A "whole
class" is `recompressed`, `resized` or `crop`.

## Deliverables

- `irr_common/align.py`:
  - the area-reduced comparison;
  - the tone-mapped comparison;
  - the selection in `compare`;
  - `pixel_class(geo, cmp)`;
  - the PSNR floors;
  - new constants;
  - `Comparison.tone_gain` and `Comparison.tone_offset`.
- `irr_common/match_model.py`: `Alignment.tone_gain` and `Alignment.tone_offset`, and the
  docstring note on rounding.
- `match.py`:
  - `classify` uses `align.pixel_class`;
  - writes both new fields (`alignment()`);
  - `thresholds()` records the new constants;
  - `--help` text and docstrings (Interface 6).
- Tests:
  - in `tests/test_irr_common_align.py` and `tests/test_match.py`;
  - attacks in a new `tests/adversarial/test_match_m3_18_attacks.py`;
  - fixture recipes inline in the tests or in `tests/fixtures/make_fixtures.py`; record which
    under "Decisions".
- ADR-0016:
  - section 1, step 2 amended (Interface 1-4, the 2026-11-03 numbers, the accepted flip sides);
  - a second `Amended:` header line under the M3-12 one: dated 2026-11-03, approved by the
    maintainer in the M3-08 re-check.
- `docs/TESTING.md`, where it lists the match fixtures and attacks.
- M3-08 runbook (`docs/dev/validation/M3-08-validate-provenance.md`):
  - in the appendix helper `m3_08_tables.py`, a `tone` column in the match table (gain and
    offset, `-` when no map was used);
  - the helper's column list in step 2.5;
  - a `Tone (gain/offset)` column in the Results "Thresholds" table;
  - a line in "What to check" (thresholds): record each genuine copy matched through a
    fallback, and any unrelated picture that reaches a pixel class;
  - a note under "Conventions": the helper changed in M3-18, so save it again from the appendix
    before the run.
- Evidence-auditor run: match classes feed `NEAR_DUP`, `LOCAL_EDIT`, `EARLIER_COPY` and
  `ORIGIN_TRACED`.

## Interface

1. **Pixel class in one place.**
   `align.pixel_class(geo, cmp) -> Literal["recompressed", "resized", "crop", "edited"] | None`
   implements the pixel rows of ADR-0016's class table and is used by both `compare` and
   `match.classify`, so the table is defined once. It returns:
   - `None` when `cmp` is not `aligned`;
   - a whole class when there is no local difference (`regions == 0`, or one region with
     `area < MIN_REGION`) and `psnr_db` reaches the relation's floor:
     - `same_size`: `recompressed` at `PSNR_SAME_DB` (30) or more;
     - `scaled`: `resized` at `PSNR_SAME_DB` (30) or more;
     - `similarity`: `crop` at `PSNR_CROP_DB` (28) or more;
   - `edited` when `local_difference` and `psnr_unflagged_db >= PSNR_CROP_DB`;
   - `None` otherwise.

   `PSNR_SAME_DB` and `PSNR_CROP_DB` move from `match.py` to `align.py`; `match.py` reads them
   from there. `identical` (same sha256) and the hash classes stay in `classify`.
2. **Today's comparison first.** `compare(subject, candidate, geo)` first runs today's
   comparison unchanged ("plain"). When `pixel_class` gives it a class, it is returned. When it
   has no valid block (its early returns), it is returned too: no fallback is tried.
3. **Area-reduced fallback** (relation `similarity` with `geo.scale < AREA_SCALE_MAX` only; new
   constant, 0.75).
   - `c_w, c_h` are the width and height of the candidate array that `compare` receives. For a
     turned or mirrored attempt, `align_pair` passes the upright copy, and `geo.scale` is the
     similarity scale of that upright copy to the subject.
   - The candidate is reduced with `cv2.INTER_AREA` to
     `size = (max(1, round(c_w * geo.scale)), max(1, round(c_h * geo.scale)))`.
   - The transform is adjusted to the reduced candidate:
     - column 0 of the matrix is divided by `size[0] / c_w`;
     - column 1 is divided by `size[1] / c_h`;
     - column 2 is unchanged.

     This leaves a shift of `(1/f - 1) / 2` original candidate pixels, which is `(1 - f) / 2`,
     about 0.4 subject pixels at `f = 0.2`. In review, a half-pixel-exact correction improved
     two of four readings of the AC1 recipe and worsened two, so it is not added.
   - Then the existing smoothing (`RESAMPLE_SIGMA` on both pictures), warp, footprint and
     erosion run with the adjusted matrix.
   - It is returned when `pixel_class` gives it a **whole** class. Its `edited` is never used:
     a pure resampled copy can show one small aliasing region.
   - `geometry`, `_similarity` and the recorded geometry (scale, rotation, overlap,
     `covers_subject`, inliers) do not change. Only the pixels compared do.
4. **Tone-mapped fallback.** Tried when neither plain nor area-reduced gave a class to return.
   It works on the area-reduced pixels when Interface 3 applies, else on the plain ones.
   - **The fit.** On the cut, reduced overlap, over the pixels of valid blocks (as float64):
     - `gain = std(a) / std(b)` (population standard deviation);
     - `offset = mean(a) - gain * mean(b)`.

     `b` is the unmapped candidate, so there is one pass. The fallback is skipped when
     `std(b) == 0`, or when `gain` is outside `[TONE_GAIN_MIN, TONE_GAIN_MAX]` (new constants,
     0.5 and 2.0; the genuine pairs measured 0.61 to 1.02). The gain is positive by
     construction, so an inverted picture is never mapped onto the subject.
   - **The comparison.** `b` is replaced by `clip(gain * b + offset, 0, 255)`. Then the block
     differences, flags, regions, area and both PSNRs are computed as today.
   - **Used only when** `pixel_class` gives it a **whole** class **and** ORB supports the
     geometry. Check the class first; call `_estimate` only when that holds, which keeps the
     cost off unrelated pairs.
   - **ORB support.**
     - For `similarity`, the geometry already has at least `MIN_INLIERS` inliers.
     - For `same_size` and `scaled`, `_estimate(subject, candidate)` must return a transform
       with:
       - at least `MIN_INLIERS` inliers;
       - a rotation within `MAX_ROTATION_DEG`;
       - a scale within `SUPPORT_TOLERANCE` (new constant, 0.02) of `geo.scale` (1.0 for
         `same_size`; `(sx + sy) / 2` for `scaled`);
       - a translation within `SUPPORT_TOLERANCE` of the subject's width (x) and height (y).

     This keeps different low-contrast scenes (fog, dusk), which lay over by their gradient
     alone, out of the fallback.
   - Otherwise the plain comparison is returned. `_lays_over` and the retries of `align_pair`
     see whichever comparison `compare` returns.
5. **Record.**
   - `Comparison` gains `tone_gain: float = 1.0` and `tone_offset: float = 0.0`, with defaults
     because its early returns construct it positionally. They hold the map of the comparison
     returned: 1.0 and 0.0 unless the tone fallback was returned.
   - `Alignment` gains `tone_gain: float = 1.0` and `tone_offset: float = 0.0`:
     - `tone_gain` is rounded to 3 decimals;
     - `tone_offset` is rounded to 1 decimal with `+ 0.0`, as `rotation_deg` is, so that no
       `-0.0` appears.

     Both have defaults, so earlier records validate and the schema stays `irr.match/1` (as
     `quarter_turns` and `mirrored` in M3-12). Update the model's docstring note on rounding.
   - `psnr_db` is the PSNR of the comparison returned.
   - `thresholds()` adds `area_scale_max`, `tone_gain_min`, `tone_gain_max` and
     `support_tolerance`.
6. **Hashes, classes, thresholds**: unchanged.
   - The `match.py` docstring and `--help` say what a pixel class now does not mean: it does not
     say the copies have the same tones or the same size.
   - `tone_gain` and `tone_offset` say how the candidate's tones were mapped before the
     comparison.
   - An edited copy that is also much larger, or whose tones also changed, is not recognised
     as an edit.

## Acceptance criteria

1. **Resampling.** This recipe gives `crop`, `regions == 0` and `psnr_db >= 40`. On `main` at
   080ea40 it is not a pixel class (measured: 7 regions, 33.5 dB); write the test first and see
   it fail there.

   ```python
   cam = Image.open(media.camera).convert("RGB")  # 1024x768
   big = cam.resize((4096, 3072), Image.BICUBIC).filter(ImageFilter.GaussianBlur(3))
   big.save(tmp / "big.jpg", "JPEG", quality=90)
   big = Image.open(tmp / "big.jpg").convert("RGB")  # decoded
   w, h = big.size
   crop = big.crop((w // 10, h // 10, w - w // 10, h - h // 8))
   small = crop.resize((round(crop.width / 5), round(crop.height / 5)), Image.LANCZOS)
   small.save(tmp / "small.jpg", "JPEG", quality=90)  # subject; candidate: big
   ```

   The recipe sits close to an edge. In review, its neighbours were not aligned by ORB (quality
   92, factor 4.8) or gave 4 regions (blur 3.5). If it fails on Linux CI while it passes on
   Windows (or the reverse), choose a smoother recipe that keeps these margins on both, and
   record it and its neighbours under "Decisions". Do not loosen the assertions.
2. **Tone.** Each of these copies of `camera.jpg` (changed in RGB, clipped to 0-255, saved as
   JPEG at quality 92) is `recompressed` against `camera.jpg` through the tone fallback. For the
   first two, the map is close to the inverse of the change (gain within 5 %, offset within 3
   levels):
   - pixel values times 0.6: `tone_gain` about 1.67;
   - minus 20 levels: `tone_offset` about +20;
   - contrast 1.3 about 128 (`(x - 128) * 1.3 + 128`): `tone_gain` between 0.70 and 0.85.
     About 14 % of the channel values clip, which bends the fit away from the exact inverse
     (0.77); the prototype measured 0.81. Contrast 1.2 is already `recompressed` plain
     (31.8 dB), so it would not test the fallback.

   A crop of the times-0.6 copy (the `crop.jpg` recipe applied to it) is `crop`.
3. **Today's comparison first.** Every class in the `tests/test_match.py` class table, and
   every other existing test, is unchanged, PSNR bands included: `brighter.jpg` still lays over
   plain, at about 34 dB. `tone_gain` is 1.0 and `tone_offset` 0.0 wherever plain or
   area-reduced is returned.
4. **Attacks**, in `tests/adversarial/test_match_m3_18_attacks.py`. None may be `edited` unless
   it is `edited` on `main`. Except where a bullet allows it, none may reach a pixel class that
   it does not reach on `main`.
   - **Brightened and clipped.** `camera.jpg` and `crop.jpg` with pixel values times 1/0.6 and
     times 1.4: not `edited`. A whole class is allowed (the prototype gave `crop` for the
     times-1.4 crop).
   - **Inverted.** The inverted camera (`255 - x`) stays unaligned.
   - **Out of bounds.** A copy with contrast 0.3 about 128 (gain 3.3 would be needed) is
     unmapped (`tone_gain` 1.0) and not a pixel class.
   - **Low-contrast scenes.** The subject is the `fog()` recipe of
     `tests/adversarial/test_match_m3_12_attacks.py` with seed 11 (ramp 190 to 90). The
     candidates are seed 22 with ramps 170 to 110 and 220 to 60 (same direction). They stay
     unaligned. The existing M3-12 strict xfail (same ramp, mirrored) stays as it is. If it
     starts to pass, stop and report it to the maintainer; do not change the marker.
   - **Pastes on a tone-changed copy.** On `camera.jpg` times 0.7, paste `make_scene(778, ...)`
     pixels into the rectangle at (128, 96), sized to 5 % and to 30 % of the frame (width and
     height scaled by the square root of the share), and save as JPEG at quality 92. Not
     `edited`, and not a pixel class.
   - **The same pastes without a tone change.** `edited`, with `tone_gain` 1.0 and
     `tone_offset` 0.0.
   - **Pure reductions.** The AC1 recipe with factor 2, 3, 5 and 5.2, blur 0 and 3, and quality
     75 and 90. Never `edited` where `main` is not.
   - **Today's false `edited` on pure reductions.** In review, blur 3 with factor 3 was
     `edited` on `main`, with both files (big and small) at quality 75 and with both at 90:
     one region of 0.54 %, against `MIN_REGION` 0.5 %. This task keeps that result, since
     today's pixel classes are kept. Pin it, with both files at the same quality, as a
     **non-strict** xfail (`strict=False`, as M3-12 did for its 0.59 % Linux margin). Use this
     `[ARCH]` reason for M4-00: "a pure resampled copy can show one aliasing region and is
     `edited` (margin 0.04 points above `MIN_REGION`, so another OpenCV build may not flag
     it); option: prefer a whole class from the area-reduced comparison over a plain
     `edited`".
5. **Record.**
   - `tone_gain` and `tone_offset` are present in every `alignment`.
   - Records written before this task validate.
   - `thresholds` lists the four new constants.
   - Two runs on the same inputs give the same record. The determinism test includes the
     times-0.6 copy; the AC1 pair has its own subject, so add a second determinism run for it.
6. ADR-0016 section 1 states Interface 1-4 and the accepted flip sides. `match.py --help` says
   what a pixel class does not mean (Interface 6).
7. Regression case `ooc-0001` and every offline test pass (`verify.sh`). The `windows` workflow
   is run on the branch and linked in the PR, by one of the methods in `docs/dev/WORKFLOW.md`,
   "Windows check": `gh workflow run windows.yml --ref task/M3-18` where `gh` exists, the GitHub
   MCP tool, or REST with that `ref`.

## Out of scope

- Threshold changes (PSNR, `MIN_REGION`, inliers, overlap): M4-00 decides them with the M3-08
  numbers.
- `edited` through a fallback, which needs a fit robust to pasted regions and a way to tell
  aliasing from an edit. The same goes for non-linear tone curves (histogram matching gained
  about 2 dB more on the real pairs but maps more freely), per-channel colour, and local tone
  changes.
- Reducing the subject when the subject is the larger picture: the reduction of the overlap to
  `REDUCED_SIDE` already averages it.
- Several small separate regions on a genuine copy (one M3-08 case, measured with today's
  comparison: 3 regions, 0.7 % in all, `near_duplicate`; an earlier prototype that reduced every
  pair gave 5 regions), and small copies that ORB does not align at all (in review, 21 of 40
  synthetic reduced copies): both are measured in M3-08 and decided in M4-00.

## Decisions

- **Sub-pixel refinement of the area-reduced comparison (maintainer, 2026-11-03, in this task;
  amends Interface 3).** The spec's AC1 recipe (factor 5) failed on the Linux build: ORB laid
  it over with a false rotation of 0.46 degrees and a translation several pixels off (8 regions,
  24.2 dB plain, 25.3 dB area-reduced). Measured on 23 reductions (factor 3 to 5.2, blur 0 and 3,
  quality 75 and 90), `crop` from the area-reduced comparison: ORB's transform as specified 7;
  with the half-pixel-exact mapping only 1 (ORB's error, 0.2 to 6 px, swamps the 0.4 px term:
  the spec's "not added" was right for that term alone); exact transform with the half-pixel
  mapping 23 of 23 (about 53 dB). The maintainer chose to resolve it in M3-18:
  - the half-pixel-exact mapping onto the reduced candidate's pixel centres;
  - `_refine`: affine ECC of the warped candidate onto the subject, smoothed as for the warp,
    reduced to `ECC_SIDE` 1024, coarse to fine over `ECC_LEVELS` 3 (`pyrDown`), 100 iterations,
    eps 1e-6 per level; a correction that does not converge, or moves a subject corner by more
    than `REFINE_MAX_SHARE` (2 %) of the subject's longer side, is dropped. Measured moves: 0.4
    to 6.4 px on a 656 px subject (at most 1 %). Euclidean ECC (no scale) reached 18 of 23 and
    left the factor-5 recipes failing, since ORB's scale was off by 0.5 %; affine reached 26 of
    27 (the 27th is the plain `edited` kept by Interface 2).
  - Only the pixels compared change; `Geometry` and the record do not. AC1 uses the spec's
    recipe (factor 5).
- **Maintainer approvals during M3-18 (2026-11-03):** the sub-pixel refinement; the trimmed
  tone fit and clipped pixels as bounds; the inlier spread rule for every relation, accepting
  that a tone-changed copy whose inliers cluster stays unmatched
  (`test_a_much_larger_darker_copy_with_clustered_inliers_stays_unmatched`: a much larger copy
  times 0.6, 37 inliers in one cell). The relative `SUPPORT_TOLERANCE` reading confirmed.
- **Second evidence audit (on ab0926d), and the maintainer's decisions on it (2026-11-03):**
  - A dodge over more than half the frame (55-60 %, +15 levels) defeated the trimmed fit: the
    two residual groups widened the 3-MAD window to keep both. Fixed: the window is at most
    `TONE_TRIM_MAX` 8 levels (`BLOCK_OFFSET`). The four dodge cases, the faint paste hidden by a
    dodge and its end-to-end `AUTHENTIC` hold.
  - The affine ECC absorbed a 2-3 % squeeze of the subject. Fixed: a refinement whose
    candidate-to-subject map has singular values further apart than `ASPECT_TOLERANCE` is
    dropped. The 26-of-27 refinement result is unchanged.
  - A publisher's overlay (four corner logos; a TV logo and ticker) on two different foggy
    scenes passed the 4-cell rule. Maintainer: add the inner-area rule. Inliers must also
    cover `SUPPORT_INNER_CELLS` 2 cells of a 3x3 grid of the overlap without its outer
    `SUPPORT_INNER_BAND` 15 %. Measured inner cells: overlays 0-1 (band 0.10 still let them
    reach 3-4); genuine tone-changed copies 3-7 (the sparsest, a darker crop, 3). The centre
    cell alone was too fragile (exactly 3 inliers on the darker crops). Not covered: a large
    centre watermark together with corner logos.
  - A bright object in a sky blown out in a brighter copy is not seen (clip bounds).
    Maintainer: accept and record as an information limit; pinned by
    `test_a_bright_object_in_a_sky_blown_out_in_a_brighter_copy_is_not_seen`. A dark object
    there is still flagged.
- **Tone fit, from the evidence-auditor (blocking).** Fitted over every valid block, the map
  absorbed low-amplitude local edits (a rectangle brightened by 15 levels over 15 %, on copies
  times 0.9, 0.7, minus 10; two such edits on an unchanged copy; an edited subject against its
  larger original; end to end, `AUTHENTIC` through `ORIGIN_TRACED` from a darker original of
  an edited subject): the pulled offset raised the median block difference, so the edit was no
  longer flagged. Fix: the fit is refitted `TONE_FIT_ROUNDS - 1` (2) times without the pixels
  whose residual is beyond `TONE_TRIM` (3) robust standard deviations (1.4826 x MAD, floor 1
  level) of the median residual. All five attacks hold.
- **Clipped pixels as bounds (follows from the trimmed fit).** Trimmed, the fit is exact, and
  the clipped highlights of the contrast-1.3 copy (AC2) were flagged as 2 regions (0.65 %).
  Candidate pixels with luminance at or beyond `TONE_CLIP_LOW` 2 / `TONE_CLIP_HIGH` 253 are left
  out of the fit and count as equal where the subject lies beyond the mapped clip level (a
  blown-out pixel bounds the original's value). Contrast 1.3: `recompressed`, gain 0.782, one
  region of 3 blocks of 768 (0.39 %; a fourth block would cross `MIN_REGION`); contrasts 1.35,
  1.4, 1.5 and times 1.2 the same. Partial clipping in one channel is not visible in
  luminance; it is what leaves those 3 blocks.
- **Inlier spread, from the evidence-auditor (was a strict xfail).** A semi-transparent
  watermark shared by two different foggy scenes gave about 260 ORB inliers on itself and the
  tone map laid the gradients over (`recompressed`). ORB support now needs the inliers spread
  over at least `SUPPORT_CELLS` 4 cells (`SUPPORT_CELL_INLIERS` 3 each) of a 3x3 grid of the
  overlap's bounding box, for every relation (a similarity used to rely on its inlier count).
  The test now holds. A shared overlay around the whole frame (a border) is not covered.
- **`SUPPORT_TOLERANCE` is relative** (maintainer, 2026-11-03): the ORB scale within 2 % of
  `geo.scale`, the translation within 2 % of the subject's width and height of the geometry's.
- **Every new constant is in `thresholds()`**, beyond the four the spec lists: `ecc_*`,
  `refine_max_share`, `support_cells`, `support_cell_inliers`, `support_inner_band`,
  `support_inner_cells`, `tone_fit_rounds`, `tone_trim`, `tone_trim_max`, `tone_clip_low`,
  `tone_clip_high`.
- **Fixture recipes inline in the tests**, not in `tests/fixtures/make_fixtures.py`:
  `resampled_pair` and `changed` in `tests/test_irr_common_align.py` (imported by
  `tests/test_match.py` and the attack file). The 4096 px copy is large and only these tests use
  it.
- **Attacks compare with the plain comparison in the same process** (`without_fallbacks`
  swaps `align.compare` for the comparison before M3-18), so "not a pixel class it does not
  reach on `main`" holds on any OpenCV build.
- **The area-reduced overlap without a valid block** (not reachable for a similarity laid over
  with 20 % overlap, but handled): the area fallback is skipped and the tone fallback works on
  the plain pixels.
- **The plain path is unchanged bit for bit** (`_overlap` + `_blocks` as before; tested by
  `test_pairs_with_a_plain_class_are_not_tone_mapped`).
- The low-contrast attack has a precondition test (the tone map alone lays the 170-110 fog pair
  over); it skips on a build where the tone map does not reach a whole class there.
- Today's false `edited` (factor 3, blur 3): on Linux `edited` at quality 90 (xfail) and not at
  75 (xpass), which the non-strict marker allows. The area-reduced comparison now gives this
  pair `crop` with no region (54 dB), which supports the M4-00 option in its reason.

## Outcome

`irr_common/align.py`: `pixel_class` holds the pixel rows of the class table; `compare` keeps
today's comparison first and adds the area-reduced fallback (with the half-pixel-exact mapping
and an affine ECC refinement, `_refine`) and the tone-mapped fallback (trimmed fit, clipped pixels
as bounds, ORB support with inliers spread over the overlap and its inner area), both limited to
whole classes. `match.py` records `tone_gain`/`tone_offset` and every new constant. Deviations
from the spec, all approved by the maintainer during the task: the refinement and half-pixel
mapping (Interface 3), and the audit fixes to Interface 4 (see "Decisions"). AC1 uses the spec's
recipe. Windows: run 41725247615 green on ab0926d.

## Follow-ups

- M4-00 (`[ARCH]`, with the M3-08 numbers): today's false `edited` on a pure reduction (factor
  3, blur 3) is kept by Interface 2; the area-reduced comparison now gives that pair `crop`
  with no region (54 dB), so "prefer a whole class from the area-reduced comparison over a plain
  `edited`" is a measured option (non-strict xfail in the attack file).
- M4-00: accepted limits to measure on real copies: tone-changed copies whose ORB inliers
  cluster (the much larger darker copy), edits hidden beyond a candidate's clip, and the
  contrast-1.3 copy's margin (3 flagged blocks of 768; partial clipping in one channel is not
  visible in luminance).
- M4-00: overlays the support rules do not cover: a large centre watermark together with corner
  logos; a strong, wide patterned border (the audit found it passed only at alpha 0.8, 80 px).
- Reviewer, non-blocking, not done: the tone fit's population standard deviation (`ddof=0`) and
  its valid-block mask have no test of their own; low impact.
