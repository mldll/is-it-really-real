# M4-02: JPEG double-compression analysis (`jpeg_dq`)

- Status: ready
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

## Outcome

## Follow-ups
