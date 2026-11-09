# M4-03: Copy-move detection (`copy_move`)

- Status: ready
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

## Outcome

## Follow-ups
