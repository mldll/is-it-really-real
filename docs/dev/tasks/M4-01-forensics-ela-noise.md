# M4-01: `forensics.py`: error level analysis and noise residual

- Status: done
- Tags: none
- Depends on: M4-07
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (sections 1-5, 8),
  `docs/SCRIPT-CONTRACT.md`, `docs/ARCHITECTURE.md` (run directory, `irr_common` import
  allowlist), `match.py` and `irr_common/align.py` (OpenCV use, one thread, tool versions),
  `irr_common/media.py`, `irr_common/intake_model.py` (`IntakeFile`, `JpegFingerprint`,
  `KeyframesResult`), `.claude/skills/new-script/`

## Goal

`forensics.py` writes one `irr.forensics/1` record per subject with two methods: error level
analysis (`ela`) on JPEG files and the noise residual (`noise`) on every picture, each with
whole-picture statistics, at most 10 ranked regions and a map PNG. The record is citable as
`detector` evidence of origin `subject` and never yields a gate tag. M4-02 and M4-03 add two
methods to the same record.

## Deliverables

- `scripts/forensics.py` (PEP 723: numpy, opencv-python-headless==4.14.0.94, pillow, pydantic,
  and the dependencies of the `irr_common` modules it imports) with `--help` stating what a
  region does and does not mean.
- `irr_common/forensics_model.py` (pydantic only): the result models below.
- `irr_common/forensics.py`: pure functions per method on numpy arrays (no file I/O), the
  region extraction shared by all methods (`ranked_regions`).
- `irr_common/media.py`: `open_image_stored(path)`: the guarded decode of `open_image` without
  applying EXIF orientation (ELA and later JPEG methods need the stored 8 px grid).
- `irr_common/gates/forensics.py`: `register_origin("irr.forensics/1", "subject")`,
  `register_families(SCHEMA, ())`, `register_detector_families(SCHEMA, ("ela", "noise",
  "jpeg-dq", "copy-move"))`; no predicate. Added to `irr_common/gates/__init__.py`.
- `docs/ARCHITECTURE.md`: script inventory row (status), run directory (`forensics/`), code
  layout (`forensics_model.py`, `forensics.py`), import allowlist (OpenCV in
  `irr_common/forensics.py` too; `board.py` must not import it).
- `docs/DATA-SOURCES.md`: OpenCV row names `forensics.py` (already listed), Pillow's JPEG encoder
  (libjpeg-turbo build) as a source of last-digit differences.
- Tests `tests/test_forensics.py`, `tests/test_irr_common_forensics.py` and fixture builders in
  `tests/fixtures/forensics_fixtures.py` (synthetic pictures generated from fixed seeds; no
  committed media).

## Interface

```
forensics.py --run DIR [--file input/NAME] [--method ela|noise ...] [--out PATH]
```

- Reads `intake/intake.json`, which must be a recorded `irr.intake/1` output of this run whose
  `files` list the subject (path and sha256; exit 2 otherwise), and for a video subject the
  record's `irr.keyframes/1` output (recorded, traced; exit 2 otherwise). `--method` is
  repeatable; default every method this version implements. Envelope `inputs`: the subject
  file, `intake/intake.json`, and the keyframes record for a video.
- Output `forensics/forensics-<sha8>.json` (sha8 of the subject); maps
  `forensics/maps/<sha8>/<picture sha8>-<method>.png`, named with their sha256 in the record. An
  `--out` under `forensics/maps/` is refused (exit 4).
- Exit codes: 2 missing or unrecorded intake record, a subject not in it, changed subject or
  keyframe file, unknown method; 3 OpenCV missing; 4 `--out` rules; 0 also when every method is
  `not_applicable`.

Result (`ForensicsResult`):

```json
{
  "subject": {"path": "input/x.jpg", "sha256": "..."},
  "pictures": [
    {
      "path": "input/x.jpg", "sha256": "...", "keyframe": null,
      "width": 4000, "height": 3000, "coordinates": "stored",
      "methods": {
        "ela": {
          "status": "ok", "reason": null,
          "params": {"quality": 90, "subsampling": "4:2:0", "block": 16, "z_min": 6.0, "min_blocks": 4},
          "summary": {"block_median": 3.1, "block_mad": 0.9, "flagged_fraction": 0.004, "scale": 1.0},
          "regions": [{"rank": 1, "x": 1024, "y": 304, "width": 416, "height": 96,
                       "score": 9.31, "area_fraction": 0.0033, "direction": "high"}],
          "map": {"path": "forensics/maps/1a2b3c4d/1a2b3c4d-ela.png", "sha256": "..."}
        },
        "noise": {"status": "ok", "...": "..."}
      }
    }
  ],
  "tools": {"numpy": "...", "opencv": "4.14.0", "pillow": "...", "libjpeg": "..."}
}
```

`pictures` holds the subject image, or each keyframe of a video subject in keyframe order
(`keyframe` its index, `path` the PNG). The agent cites `/result/pictures/<i>/methods/<name>`
as kind `detector`, family `ela` / `noise` (`jpeg-dq` and `copy-move` later), origin `subject`.
`methods` keys use `_` (`jpeg_dq`, `copy_move`); families use `-`. Numbers are rounded to 4
significant digits in `result` (determinism across builds is asserted on rounded values).
Coordinates are in stored pixels (`coordinates: "stored"`, before EXIF orientation), so a
region lines up with the 8 px JPEG grid; intake's orientation lets M6 map them.

**Regions** (`ranked_regions(z, block, sign, z_min, min_blocks)`): 4-connected components of
blocks with `z >= z_min` (or `<= -z_min` for `direction: "low"`), at least `min_blocks` blocks;
score = mean |z| of the component; bounding box in pixels; ranked by score, then area, then
`y`, `x`; at most 10. Partial blocks at the right and bottom edges are left out.

**`ela`** (applies to a picture whose intake record has `jpeg.is_jpeg` true and at most 40 Mpx;
else `not_applicable` with `not a JPEG` / `over 40 Mpx`):
1. Decode the stored pixels as RGB (`open_image_stored`); re-encode with Pillow JPEG
   `quality=90`, `subsampling=2` (4:2:0), no `optimize`, no EXIF/ICC; decode again.
2. Per pixel: the largest absolute channel difference; per 16 px block: the mean.
3. `z = (block - median) / (1.4826 * MAD + 0.5)` over the picture's blocks; regions with
   `z_min` 6, `min_blocks` 4, direction `high` only.
4. Map: one grey pixel per block, `clip(z, 0, 12) * 255 / 12`, 8-bit PNG.

Rationale: quality 90 is the common ELA setting and lies above most social-media qualities;
the robust z-score compares a block with the rest of the same picture, so an image re-saved
many times (uniform error) gives no region; z 6 and 4 blocks (a 32x32 px area) keep isolated
edge blocks out. All three are provisional and measured in M4-06.

**`noise`** (applies to every decodable picture; above 40 Mpx on an area-reduced copy to at most
40 Mpx, `summary.scale` < 1, regions mapped back to full-size pixels):
1. Luminance `L` = Pillow `convert("L")` (ITU-R 601 integer weights); residual
   `r = L - medianBlur(L, 3)` (int16).
2. Low-gradient pixels: the Sobel magnitude (3x3) of a Gaussian-blurred copy of `L` (sigma 2,
   so the gradient follows the scene, not the noise being measured) at most the median of that
   magnitude **within the pixel's own 32 px block**, and `5 < L < 250` (clipped pixels left
   out). A per-block median keeps about half of every block whatever its noise level; a
   picture-wide threshold would drop nearly every pixel of a noisier area (M4-00 review: with
   Sobel on the unblurred `L`, a patch at sigma 8 in a sigma-2 picture keeps about 4 % of its
   pixels).
3. Per 32 px block with at least 256 such pixels: `sigma = 1.4826 * median(|r|)`, floored at
   0.25; other blocks (mostly clipped) are undefined.
4. `z = (ln sigma - median) / (1.4826 * MAD + 0.05)` over the defined blocks; regions with
   `z_min` 3, `min_blocks` 4, in both directions (`high`: noisier than the rest, `low`:
   smoother).
5. Map: an 8-bit grey PNG with alpha, `128 + clip(z, -6, 6) * 127 / 6`, alpha 0 for undefined
   blocks.

Rationale: a pasted or regenerated area often carries another noise level than its
surroundings; the median filter residual on low-gradient pixels measures sensor and compression
noise rather than texture; the log makes "twice as noisy" and "half as noisy" symmetric.
Provisional; measured in M4-06.

OpenCV runs with `cv2.setNumThreads(1)`; no randomness is used.

## Acceptance criteria

1. A synthetic picture (seeded texture) whose background was saved at quality 60, with a
   128x96 px patch pasted from the uncompressed source, then saved at 95 (so the patch was
   compressed once, the background twice with a coarser first step): `ela` ranks a region
   overlapping the patch (IoU >= 0.5) first; the same picture without the patch has no region.
   The qualities are a starting point: if the method shows no contrast on them, the test
   records the pair that does and "Decisions" says why; the no-patch control then uses that
   same pair and must still give no region.
2. A synthetic picture with noise sigma 2 and a 160x160 px patch at sigma 8: `noise` ranks a
   `high` region overlapping the patch first; a patch blurred to sigma below 0.5 gives a `low`
   region; the unpatched picture has no region.
3. A PNG subject: `ela` is `not_applicable` (`not a JPEG`), `noise` is `ok`.
4. A video subject (synthetic, through `intake.py` and `keyframes.py`): one picture per
   keyframe, `ela` `not_applicable`, `noise` `ok`; a changed keyframe PNG is exit 2.
5. A picture over 40 Mpx (generated lazily, or the limit patched down in the test): `ela`
   `not_applicable`, `noise` on a reduced copy with `scale` < 1 and regions in full-size
   pixels.
6. EXIF orientation 6 on a JPEG: regions are reported in stored pixels, `coordinates: "stored"`.
7. Determinism: two runs give byte-identical `result` on one machine; tests compare region
   boxes and rounded scores, never map bytes across platforms.
8. Envelope: schema `irr.forensics/1`, `inputs` as above, maps not in the output ledger, each
   map's sha256 in the record; `--out forensics/maps/x.json` exit 4.
9. Exit 2 for a missing, unrecorded or other-subject `intake/intake.json`; exit 3 with OpenCV
   hidden (as `match.py`'s test does).
10. Board: a `detector` item citing `/result/pictures/0/methods/ela` with family `ela` is
    accepted with origin `subject` (derived), yields no tags and no warning; as `computed`, as
    `observed`, and as a `read` item quoting a string of the record (`not_applicable`, a
    reason) it is refused (detector-only schema, M4-07), and as a `detector` item for any
    target or direction other than supporting `H:manipulated` (`DETECTOR_TARGET`, M4-07); two such items (`ela`, `noise`) for one target and direction count as one group.
11. `board.py` does not import OpenCV, numpy or Pillow (the existing `sys.modules` check covers
    `gates/forensics.py`).
12. stdout summary at most 25 lines; it states "regions are places to look at, not evidence of
    manipulation on their own".

## Out of scope

`jpeg_dq` (M4-02), `copy_move` (M4-03), any gate tag, evidence images (M6-03), real-photo
thresholds (M4-06).

## Decisions

- **AC1 qualities kept (60, then 95).** The pair shows contrast on a fine seeded texture
  (blurred white noise, sigma 0.6 px, 15 grey levels, on a smooth colour field;
  `tests/fixtures/forensics_fixtures.py`): every block of the 128x96 patch has z >= 8.8, and the
  same picture without the patch has a largest z of 2.1, so no region. The procedural scene of
  `make_fixtures.make_scene` (flat areas with sharp shapes) was not used: its median ELA block
  is 0.09 grey levels and its edges reach z 25 with and without the patch, the false positive
  ADR-0021 section 5 lists for edges.
- **Region numbers.** `area_fraction` is the component's blocks over the picture's whole blocks
  (the bounding box's share for a rectangular region; on a reduced copy, of the reduced grid).
  `noise` ranks its `high` and `low` regions together and keeps 10 in all. Ties after score and
  block count go to the smaller `y`, then `x`.
- **Statuses.** `not_applicable` reasons are `not a JPEG`, `over 40 Mpx` and `smaller than one
  block` (no whole 16 px block for `ela`, no whole 32 px block for `noise` after any reduction).
  A picture whose blocks are all undefined for `noise` (clipped) is `ok` with
  `defined_fraction` 0, no region and a fully transparent map. `failed` (reason: the error,
  at most 300 characters) is an OpenCV error or a MemoryError inside one method; the other
  methods still run.
- **Recorded parameters.** `params` lists every constant a method used (also `mad_floor`,
  `max_pixels`, and for `noise` the median kernel, blur sigma, minimum pixels, sigma floor and
  clip levels), so a record states the numbers it was made with. Summary keys: `ela`
  `block_median`, `block_mad`, `flagged_fraction`, `scale`; `noise` `sigma_median`, `log_mad`,
  `defined_fraction`, `flagged_fraction`, `scale` (docstring of `irr_common/forensics.py`).
- **Low-gradient median per block** is taken over all pixels of the block (clipped ones
  included); the clip test then removes clipped pixels from the kept set.
- **Pillow in `irr_common/forensics.py`.** The ELA re-save and the map PNGs are encoded there in
  memory, so its import allowlist is OpenCV, numpy and Pillow; only `forensics.py` imports it.
- **Bands.** Both methods process 8 block rows at a time (`noise` with 16 rows of context above
  and below, more than the blur and Sobel radii) to bound memory on 40 Mpx pictures; a test
  checks that bands give the same block sigmas as one pass.
- **Inputs.** The subject is `--file` or the board's only subject file (as `match.py`). An
  intake record of another run is exit 2. For a video, the keyframes record is the path intake
  recorded for the subject (`IntakeFile.keyframes`); a video measured with `--no-keyframes` is
  exit 2. `--method` uses argparse choices (exit 2 for others); `selected` also refuses unknown
  names for callers of `run_forensics`.
- **Failures stay one picture's.** A `failed` reason is collapsed to one line (OpenCV messages
  span several), so the stdout summary keeps its line count; no memory for one picture's RGB
  pixels fails every method of that picture, not the run (reviewer findings).
- **Tool versions.** `tools.libjpeg` is `libjpeg-turbo <version>` when Pillow reports it, else
  `libjpeg <version>`.
- **Tests were written alongside a prototype** that checked the spec's parameters on the
  fixtures before the code was final; each criterion has a test in `tests/test_forensics.py`
  (script and board) or `tests/test_irr_common_forensics.py` (functions).

## Outcome

`forensics.py` writes `irr.forensics/1` (`forensics/forensics-<sha8>.json`, maps under
`forensics/maps/<sha8>/`) with `ela` and `noise` on the subject's stored pixels or each keyframe;
the methods and `ranked_regions` live in `irr_common/forensics.py`, the models in
`irr_common/forensics_model.py`, the stored-pixel decode in `irr_common/media.py`
(`open_image_stored`), the board declarations in `irr_common/gates/forensics.py`. No deviation
from the spec's methods or thresholds; the AC1 quality pair is the spec's (see Decisions). The
test fixtures of `test_board_detectors.py` and the M4-07 attacks now restore the production
registration of `irr.forensics/1` after each test.

## Follow-ups

- (M4-06) The noise sigma is quantised: the residual is an integer, so `median(|r|)` moves in
  steps of 0.5 and sigma in steps of 0.74. On a photo whose noise lies near a step, neighbouring
  blocks differ by ln 1.5 = 0.41 while the MAD of ln sigma can be 0, so z = 0.41 / 0.05 = 8 and
  four such blocks form a region. The fixtures have MAD 0 and all blocks on one step. M4-06
  should count false `noise` regions from this; a finer estimator (an interpolated median or
  the mean of |r|) is the likely remedy.
- (B-154, any) `--out` may name an input the script reads (`intake/intake.json`, the keyframes
  record) and overwrite it, as for `match.py`; a `RunDir.output_path` rule for inputs belongs
  with B-154.
- (any) Inputs are hashed and then opened again (the intake and keyframes records, keyframe
  PNGs), so a file changed in between is not seen; the same pattern as the other scripts.
- (M5-00) `tests/test_board_traced_outputs.py` uses `irr.context/1` as a production schema
  without registrations; M5 registers it, so the test then needs another unregistered name.
