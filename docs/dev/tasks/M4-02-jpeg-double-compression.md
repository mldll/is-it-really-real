# M4-02: JPEG double-compression analysis (`jpeg_dq`)

- Status: done
- Tags: none
- Depends on: M4-01
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (sections 3-5),
  `docs/dev/tasks/M4-01-forensics-ela-noise.md` (result model, regions), `irr_common/jpegfp.py`
  and `JpegFingerprint` in `irr_common/intake_model.py` (quantisation tables)

## Goal

`forensics.py` gains the method `jpeg_dq` (family `jpeg-dq`) with two readings of a JPEG file:
a **global** one, whether its luminance DCT coefficients show the periodic histogram that a
second compression at another quality leaves, and a **local** one, JPEG ghosts: areas whose
compression history differs from the rest of the picture. The global reading is informational
(every re-shared photo is double-compressed); only the local reading gives regions.

## Deliverables

- `irr_common/forensics.py`: `dct_histogram_periodicity(...)`, `jpeg_ghosts(...)`, and
  `ranked_regions` generalised to a boolean mask with a score array (M4-01's z-score form calls
  it).
- `forensics_model.py`: `JpegDqSummary`, `DctFrequency`.
- `forensics.py`: method `jpeg_dq` (default on).
- Tests extended in `tests/test_forensics.py` and `tests/test_irr_common_forensics.py`;
  synthetic fixtures built from seeded pictures saved with Pillow at fixed qualities.

## Interface

Applies to a picture whose intake record has `jpeg.is_jpeg` true, an 8-bit luminance
quantisation table (table 0, the one the first component uses), at most 40 Mpx; else
`not_applicable` (`not a JPEG`, `no luminance table`, `over 40 Mpx`). Keyframes: always
`not_applicable`.

**Global** (`summary`):
1. Decode the luminance plane without colour conversion (Pillow `draft("YCbCr", size)`, band
   0), stored orientation.
2. For every full 8x8 block on the stored grid, the orthonormal 2-D DCT-II of `Y - 128`
   (numpy, a fixed 8x8 matrix as in `perceptual._dct_matrix`); divide each coefficient by the
   luminance table's step for its position (natural order; intake's table order is checked in
   the implementation) and round: the coefficients as the last compression quantised them.
3. For the first 15 AC positions in zigzag order: the histogram `h(v)` of `|d|` for
   `v = 0..V`, `V = 32`, over blocks; a position with fewer than 1000 non-zero values is
   undefined.
4. Periodicity of a position: `h' = h[1:] - moving_average_3(h[1:])`; the largest magnitude of
   the real FFT of `h'` at frequencies 2..V/2, divided by `sum(h[1:])`; `period` = `len(h')`
   divided by that frequency, rounded to 0.1.
5. `summary`: `frequencies` (zigzag index, step, period, score; undefined ones with
   `score: null`), `periodicity` (median score of the defined positions), `periodic`
   (`periodicity >= 0.15`, provisional), `blocks`.

**Local** (JPEG ghosts, Farid 2009, `regions`):
1. Re-encode the stored RGB pixels with Pillow at qualities 50, 55, ..., 95 (`subsampling=2`, no
   `optimize`); per pixel the mean squared channel difference; per 16 px block the mean `D_q`.
2. Per block, normalise the curve `D_q` to [0, 1] (`(D - min) / (max - min)`; a flat curve is
   undefined). A **ghost** is a local minimum at a quality below 90 whose depth (the smaller rise
   to its two neighbours on the curve) is at least 0.1. The block's ghost quality is the lowest
   such quality, or none.
3. Blocks whose luminance standard deviation is below 2 are undefined (no ghost is readable in
   flat areas).
4. The dominant ghost quality is the most frequent value (none included) among defined blocks;
   ties go to the lower quality, with none last.
5. Flagged blocks: defined, ghost quality differs from the dominant one. Regions: components of
   at least 4 flagged blocks; score = mean depth of the component's ghosts (1.0 for a block
   without a ghost inside a picture whose dominant quality has one, so a pasted area without the
   background's history scores high); `direction: "differs"`.
6. Map: grey per block, quality 50 -> 0 ... 95 -> 255, alpha 0 for no ghost or undefined.
7. `params`: qualities, block size, depth minimum, flat limit; `summary.dominant_ghost`.

Rationale: both readings are the textbook methods (Popescu and Farid 2004 for histogram
periodicity; Farid 2009 for ghosts) and need only Pillow and numpy; the ghost reading compares
areas of one picture, which is the manipulation signal, while the global one only says the
file was compressed twice. Every number above is provisional and measured in M4-06.

## Acceptance criteria

1. A seeded picture saved once at quality 85: `periodic` false; saved at 60, then at 85:
   `periodic` true, and at least half of the defined positions report a period within 0.5 of
   the ratio of the two steps of that position (or its inverse, whichever the method yields;
   the test fixes which).
2. A background saved at 60 then 90 with a 128x128 px patch pasted from the uncompressed source
   before the second save: the top region overlaps the patch (IoU >= 0.5); `dominant_ghost` is 60.
3. The same picture without the patch: no region.
4. A flat (single-colour) JPEG: every block undefined, no region, `status: "ok"`.
5. PNG subject, keyframes and a JPEG without table 0: `not_applicable` with the reasons above.
6. A progressive JPEG gives the same `periodic` reading as its baseline twin (same tables).
7. Determinism and rounding as in M4-01; the method adds at most 3 s on a 12 Mpx picture in CI
   (measured, recorded in "Decisions"; a slower result is a follow-up, not a failure).
8. Board: `detector` items of family `jpeg-dq` citing `/result/pictures/<i>/methods/jpeg_dq`
   are accepted and grouped with the record's other methods.
9. `--help` and the summary say that `periodic` means "compressed at least twice", which nearly
   every shared photo is, and that ghost regions are places to look at.

## Out of scope

Non-aligned double compression (grid shifts), chroma planes, estimating the first quality as
a number for the report, any gate.

## Decisions

- **Ghost parameters kept; the AC2-3 background is the finer texture.** With the spec's
  numbers (depth 0.1, flat limit 2, 16 px blocks, first save 60, second 90), the plain
  twice-saved picture gives false ghost regions on most synthetic backgrounds: 20 to 94
  regions on 11 of 13 backgrounds tried (first written as 12 of 13, a miscount of the same
  run: two backgrounds had no region) (the `make_scene` picture and textures of 0.6-2.5 px
  and 8-30 grey levels). Many blocks keep the minimum at 60, but its rise to 65 is under 0.1 of
  a curve whose range quality 50 dominates. The fine texture of amplitude 8
  (`forensics_fixtures.ghost_jpeg`, seed 3) gives one region on the patch (IoU 1.0) and none
  without it; across seeds 1-6 it gives a false region on the plain picture for 2 of 6. A
  depth of 0.05 clears those six seeds but still leaves 4 to 71 false regions on the other
  backgrounds, so it was not taken: the numbers stay the spec's, for M4-06 to measure (see
  Follow-ups).
- **AC1 period:** the method yields the first step over the second (60's step / 85's), not its
  inverse; on the seeded texture 11 of 15 positions lie within 0.5 of that ratio and the
  median score is 0.97 (twice) against 0.02 (once).
- **Histogram details.** The 3-point moving average pads `h[1:]` with its edge values (the spec
  does not say how the ends are handled); values above 32 fall in no bin; the FFT frequency
  is searched over 2..16 inclusive. A position is undefined below 1000 non-zero values, with
  `period` and `score` both null.
- **Luminance table.** `jpeg_dq` applies when intake records an 8-bit table 0 for the file;
  Pillow's frame header must also give table 0 to the first component, and Pillow's table
  must equal intake's (converted from zigzag to natural order with `jpegfp.ZIGZAG`;
  `test_the_luminance_table_is_read_in_natural_order`), else `no luminance table` or, for a
  differing table, `failed`. A CMYK or YCCK JPEG, and one coded as R, G, B planes (Adobe
  transform 0, or components named R, G, B; reviewer finding: its `draft("YCbCr")` decode
  fails), has no luminance plane: `media.open_jpeg_luma` returns None and the method is
  `no luminance table`. A luminance plane that does not decode is `failed`; the other methods
  still run.
- **Decoding.** `media.open_jpeg_luma` decodes with `draft("YCbCr", size)` (the plane before
  colour conversion) under the same pixel guard as `open_image`; a greyscale JPEG gives its
  only plane.
- **Dominant ghost ties:** most frequent, then the lower quality, "no ghost" last. With no
  defined block the dominant is none and nothing is flagged. The map greys are
  `round((q - 50) * 255 / 45)`.
- **Summary type.** `MethodResult.summary` is a number map for `ela` and `noise` and a
  `JpegDqSummary` for `jpeg_dq` (checked by `ForensicPicture`); it also records
  `ghost_defined_fraction` and `ghost_flagged_fraction`. `params` lists every constant,
  `qualities` as a list (`ParamValue` admits a list of integers).
- **Speed (AC7).** On this cloud container (4 vCPUs), a 12 Mpx picture takes 3.1 s for
  `jpeg_dq` (global reading 0.15 s; ghosts 3.0 s, of which 2.0 s are Pillow's ten encode and
  decode round trips), after the block differences moved to integer arithmetic (from 5.8 s).
  `ela` and `noise` take 0.6 s each. Slightly over the 3 s target: a follow-up.

## Outcome

`forensics.py` runs `jpeg_dq` by default: the global reading
(`dct_histogram_periodicity`, `JpegDqSummary.periodic`) and JPEG ghosts (`jpeg_ghosts`,
regions `differs`, map `<picture sha8>-jpeg_dq.png`) in `irr_common/forensics.py`, with
`mask_regions` as the shared region step; models `DctFrequency` and `JpegDqSummary`; the
luminance plane from `media.open_jpeg_luma`. No deviation from the spec's numbers; the ghost
parameters give false regions on most synthetic backgrounds (Decisions), so AC2-3 use one
background where the mechanism shows. 12 Mpx: 3.1 s (target 3 s, follow-up).

## After the merge: JPEG ghosts switched off (maintainer, 2026-11-09)

The maintainer asked for a real-photo check of the local reading after this task merged
(PR #94). On 16 public real test photos the specified ghost rule marked areas of 11 of 16
untouched originals and 15 of 16 re-shares, and found the pasted area in 9 of 16 splices made
for it, with other regions on 14 of those 16; a redesign (I-016) removed most false regions
but still flagged other areas on 12 of 16 photos saved at 60 then 90. The maintainer chose to
switch ghost regions off: `jpeg_dq` keeps the global reading only (no regions, no map; the
ghost parameters, `JpegDqSummary.dominant_ghost` and the two ghost fractions are gone), on
branch `fix/jpeg-ghosts-off`. The full numbers and the reasons are in ADR-0021's "Amendment of
2026-11-09"; the redesign and its trigger are `docs/dev/IDEAS.md` I-016, measured with
`scripts/dev/ghost_variants.py` in M4-06. This makes AC2 and AC3 (ghost regions) and the
ghost decisions above historical, and changes AC4 (no ghost blocks to be undefined: a flat
JPEG is simply not periodic) and AC9's wording (no ghost regions to describe); their tests were
rewritten. `jpeg_dq` now needs one whole 8x8 block (before: one 16 px block), so a JPEG of
8-15 px is measured instead of `not_applicable`. AC7's speed follow-up is resolved (the global reading takes
about 0.15 s on 12 Mpx).

## Follow-ups

- (done 2026-11-09) JPEG ghost regions: measured on real photos and switched off (section
  above); the redesign is I-016.
- (obsolete 2026-11-09) The AC2-3 ghost tests are gone with the ghost regions.
- (done 2026-11-09) ADR-0021 section 5 updated by its amendment.
- (resolved 2026-11-09) Speed: without ghosts `jpeg_dq` takes about 0.15 s on 12 Mpx.
