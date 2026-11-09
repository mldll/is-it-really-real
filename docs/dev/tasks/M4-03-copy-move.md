# M4-03: Copy-move detection (`copy_move`)

- Status: done
- Tags: none
- Depends on: M4-01
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (sections 3-5),
  `docs/dev/tasks/M4-01-forensics-ela-noise.md`, `irr_common/align.py` (ORB/RANSAC, seeds, one
  thread), backlog B-106 (OpenCV builds differ between platforms)

## Goal

`forensics.py` gains the method `copy_move` (family `copy-move`): pairs of areas inside one
picture that are copies of each other (moved, possibly scaled or turned), each with its source
and target box, the transform, the number of matching keypoints and a correlation check, and a
mask PNG. It runs on every picture, keyframes included.

## Deliverables

- `irr_common/forensics.py`: `copy_move_pairs(gray, ...)`.
- `forensics_model.py`: `CopyMovePair` (inside the method's `summary`) and region rows for both
  areas of each pair.
- `forensics.py`: method `copy_move` (default on).
- Tests and seeded fixtures (a textured picture with a block copied elsewhere; with scaling 1.2
  and rotation 15 degrees; a picture of a repeated tile pattern for the known false positive).

## Interface

Applies to every decodable picture; pictures with a longest side above 2048 px are analysed on
an area-reduced copy (`summary.scale`), boxes reported in full-size stored pixels.

1. Grey levels (`convert("L")`); OpenCV SIFT (`cv2.SIFT_create(nfeatures=8000)`, other
   parameters default), `cv2.setNumThreads(1)`, `cv2.setRNGSeed(0)`.
2. Brute-force L2 matching of the descriptors against themselves, `k = 10` nearest (the first
   is the keypoint itself). **g2NN** (Amerini et al. 2011): walk the sorted distances
   `d_1 <= d_2 <= ...` of the other keypoints and keep each `d_i` while `d_i / d_{i+1} < 0.5`.
   Drop pairs whose keypoints lie within 32 px of each other (analysed scale), and keep each
   unordered pair once (sorted by keypoint index).
3. Clustering: repeatedly fit `cv2.estimateAffinePartial2D` (RANSAC, reprojection threshold
   3 px, 2000 iterations, confidence 0.995) on the remaining pairs, each pair first ordered by
   keypoint index; accept a transform with at least 8 inliers, scale in
   [0.5, 2], translation at least 32 px; remove its inliers; at most 5 transforms.
   **Canonical orientation** of an accepted transform: if its scale is below 0.99, it is
   inverted (source and target swap), so `scale >= 0.99`; at a scale in [0.99, 1.01] the
   orientation is chosen so that the larger component (by magnitude) of the translation from
   source to target is positive (the target lies right of or below the source along the main
   direction of the move; a tie between the components goes to `x`). The method cannot tell which area is
   the original; "source" and "target" only name the two ends of the transform.
4. Verification: warp the source box onto the target box with the transform and compute the
   zero-mean normalised correlation of the grey levels inside the inliers' convex hull;
   `verified` when it is at least 0.8.
5. `summary.pairs`: per accepted transform the source and target boxes (inliers' bounding
   boxes), `inliers`, `scale`, `rotation_deg`, `translation`, `correlation`, `verified`; ranked by
   `verified`, then `inliers`, then correlation. `regions`: two rows per pair (`direction:
   "source"`, `"target"`, the same rank), score = inliers.
6. Mask: an 8-bit PNG at analysed scale, 255 inside the convex hulls of the pairs' inliers.

Rationale: keypoint matching inside one picture survives the scaling, turning and
recompression that block-matching methods miss, and runs in seconds; the thresholds (0.5
ratio, 8 inliers, 32 px, 0.8 correlation) are the usual settings of the method and provisional,
measured in M4-06. Known limits, stated in `--help`: repeated objects and textures (windows,
tiles, crowds, text) give pairs that are not edits; areas without texture (sky, walls) are
copied without being seen.

## Acceptance criteria

1. A seeded textured picture with a 120x120 px block copied 200 px to the right (same row):
   one `verified` pair; by the canonical orientation (translation `x` about +200) its source box
   overlaps the original (IoU >= 0.5) and its target box the copy.
2. The copy scaled 1.2 and turned 15 degrees: a pair is found with `scale` within 0.05 of 1.2
   (the canonical orientation never reports the inverse 0.83) and `rotation_deg` within 2
   degrees of 15 (counter-clockwise positive in image coordinates; the test fixes the sign
   convention once), its target box on the copy.
3. The same picture without the copy: no pair.
4. A picture of a repeated tile pattern: pairs may be found; the test records the count and
   asserts only that the result is deterministic (the false positive is documented, not
   hidden).
5. A flat picture: SIFT finds too few keypoints, `status: "ok"`, no pair.
6. A 4000x3000 px picture is analysed at `scale` < 1 and its boxes come back in full-size
   pixels.
7. A video subject: `copy_move` per keyframe.
8. Determinism on one machine (byte-identical `result`); tests compare boxes with IoU and
   rounded numbers only (B-106).
9. Board: `detector` items of family `copy-move` citing `/result/pictures/<i>/methods/copy_move`
   are accepted, no tags.

## Out of scope

Block-based copy-move (flat areas; `docs/dev/IDEAS.md` I-011 names it with the gate question),
splicing from another picture (ELA and noise cover it in part; JPEG ghosts are switched off,
ADR-0021 amendment of 2026-11-09), any gate.

## Decisions

- **Review fixes.** A RANSAC fit whose refinement leaves fewer than 8 candidate pairs ends the
  walk (an empty set would otherwise raise in OpenCV and fail the method); `CopyMovePair.inliers`
  is at least 8.

- **One copy, one transform.** Step 3 orders each pair by keypoint index before RANSAC, so the
  pairs of one copy come in both orders (A -> B and B -> A), and the second half would come back
  as a second, inverse transform (the same copy twice after canonical orientation). After
  RANSAC accepts a transform, every remaining pair that fits it in either order (3 px) joins its
  candidates, swapped where needed; the transform is fitted again (same RANSAC settings, seed 0)
  on the oriented candidates, and its inliers are those within 3 px of the refit. All
  candidates are removed from the remaining pairs whether or not the transform is accepted; a
  transform outside the scale range or below 32 px of shift does not count towards the 5, and
  the walk stops when RANSAC finds fewer than 8 inliers.
- **Canonical orientation by inversion.** A transform with scale below 0.99 is replaced by its
  exact inverse (`cv2.invertAffineTransform`), so `scale >= 0.99` holds without a second fit.
  At a scale in [0.99, 1.01] the orientation follows the **centroid shift of the inliers**
  (target minus source), which is exactly antisymmetric under swapping the ends; the matrix's
  own translation is not (it depends on the rotation about the image origin), so near a
  diagonal both orders could have a positive larger component.
- **`translation`** is that centroid shift in full-size pixels (what "moved by" means to a
  reader and to the evidence image of M6-03), not the matrix's translation column; `rotation_deg`
  is `atan2(-m10, m00)` in degrees, counter-clockwise positive as displayed, the sign of
  `cv2.getRotationMatrix2D` (the AC2 test pastes with that function at +15 and reads +15). The
  32 px minimum translation is checked on the same shift at analysed scale.
- **g2NN details.** The keypoint itself is removed from its 10 neighbours by index (not by
  dropping the first neighbour: an exact copy has distance 0 too, and its order against the
  keypoint itself is not defined). A ratio is "below 0.5" as `d_i < 0.5 * d_(i+1)`, so 0 / 0
  fails; the last neighbour has no next distance and is never kept.
- **Verification.** The whole analysed picture is warped by the transform (bilinear, constant
  border) and compared with itself inside the target inliers' convex hull, where the warp has
  source pixels (a warped mask of ones). Correlation is 0.0 when undefined (fewer than 2 pixels
  or no variance); `verified` is decided before rounding.
- **Ranking ties** after `verified`, inliers and correlation go to the source's `y`, `x`, then
  the target's.
- **Regions.** Two rows per pair (source, then target) with the pair's rank and `score` = the
  pair's inliers (exact, not rounded); `area_fraction` is the box's share of the picture's
  pixels. `MethodResult` now accepts repeated ranks (each rank equals the previous or the next
  integer); `ForensicPicture` checks per method that `copy_move` regions are exactly the pairs'
  boxes and that the other methods keep strictly consecutive ranks with `high` / `low` only.
- **Reduction.** Above a 2048 px longer side the grey picture is area-reduced (`INTER_AREA`) to
  a longer side of 2048 (sizes rounded); `summary.scale` is the nominal `2048 / longer side`,
  boxes are mapped back with the ratio of the actual sizes and rounded outward, the mask stays
  at analysed scale. Grey levels are Pillow's `convert("L")` (`luminance`), as for `noise`.
- **Fixtures.** The fine texture of M4-01 gives about 20 SIFT keypoints inside a 120 px block,
  most cut by its edge (5 g2NN pairs on the AC1 copy). The copy-move fixtures use a coarser
  seeded texture (white noise blurred at 1.5, 3 and 6 px, summed), on which SIFT keeps its 8000
  keypoints: AC1 gives one pair of 104 inliers, correlation 1.0; AC2 65 inliers, scale 1.2,
  15.01 degrees, correlation 0.999; the 4000x3000 picture (saved at quality 95) 19 inliers.
- **AC4 tiles.** The tiled fixture is a 256 px tile repeated 4 x 3 times with Gaussian noise
  (sigma 2) and one save at quality 90: 5 pairs, all verified (correlation 0.998), each a shift
  of whole tiles (OpenCV 4.14.0, Linux). Exact tiles give no pair at all (every keypoint has
  several neighbours at distance 0, and g2NN keeps none); 64 and 128 px tiles give none either.
  The test asserts only that the reading repeats.
- **Run time.** SIFT with 8000 keypoints and the 8000 x 8000 brute-force match take about 2 s
  per picture at 1024x768 and about 3 s at the 2048 px analysed size (one thread).
- **Default on, every picture.** `copy_move` has no `not_applicable` status: a flat or tiny
  picture is `ok` with no pair (fewer than 2 keypoints skip the matching) and an empty mask.

## Outcome

`forensics.py` gains `copy_move` (family `copy-move`, default on, every picture and keyframe):
`irr_common/forensics.py` `copy_move_pairs` (SIFT, g2NN, RANSAC similarity clustering,
correlation check, mask PNG), models `CopyMovePair` / `CopyMoveSummary` / `PairBox` in
`irr_common/forensics_model.py`, two region rows per pair. Thresholds as specified. Deviation:
pairs that fit an accepted transform in the other keypoint order join it and the transform is
refitted, so one copy gives one pair; orientation at scale ~1 and `translation` use the inliers'
centroid shift (see Decisions; both documented in the docstrings).

## Follow-ups

- (M4-06) g2NN as specified keeps neighbours only while each ratio is below 0.5 starting at
  `d_1 / d_2`, so an area stamped twice or more (three or more similar instances) gives
  `d_1 ~ d_2` and no match at all; only a single copy is found. Amerini et al. intend the walk
  to stop at the jump between the copies and the rest. M4-06 should check clone-stamped
  photos; a change of the rule needs a spec.
- (M4-06) Keypoint bounding boxes are inset from the copied area by the descriptor radius
  (the AC1 boxes are 101x102 px for a 120 px block); the evidence image (M6-03) may want them
  grown by the keypoints' sizes.
- (done after the merge, `fix/forensics-parallel-reuse`) Run time on videos: intake keeps at
  most 40 keyframes (`keyframes.DEFAULT_MAX_FRAMES`; 400 is only the schema's limit), about
  3.5 s each at 1920x1080 on one thread. Keyframes are now measured in worker processes
  (`--jobs`) and results of earlier records of the run are reused; further steps are parked as
  `docs/dev/IDEAS.md` I-017.
- (any) Untested paths: the ranking of several pairs (verified first), a pair below the
  correlation threshold, and the 32 px pair drop and minimum-translation rejection on their
  own; the model does not check the ranking order or the orientation rule its docstring states
  (reviewer, non-blocking).
- (M4-06) The tiled-pattern test asserts only determinism, so the documented false positive
  (5 pairs on this fixture) could vanish on another build without a test noticing (B-106).
- (M4-99) ADR-0021 section 5 says "RANSAC affine transforms"; the method fits similarity
  transforms (`estimateAffinePartial2D`). Align the wording at milestone close.
