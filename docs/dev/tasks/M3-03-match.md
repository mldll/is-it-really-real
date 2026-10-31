# M3-03: `match.py` candidate comparison, classes and difference masks

- Status: done
- Tags: none
- Depends on: M3-02, M3-09
- Read first: `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (sections 1, 5),
  `irr_common/perceptual.py`, `irr_common/media.py`, `irr_common/fetch_model.py` (M3-02),
  `docs/SCRIPT-CONTRACT.md` (sections 1, 7, 9), `docs/TESTING.md` ("Synthetic media fixtures")

## Goal

Compare the subject with every fetched candidate image and say, by fixed rules, how they relate:
the same file, the same picture re-encoded, resized or cropped, the same picture with a local
change, or different (ADR-0016 section 1). The result is what `NEAR_DUP` is computed from
(M3-06) and what `firstseen.py` dates (M3-04). It measures pictures only; it says nothing about
which copy came first.

## Deliverables

- `scripts/match.py` (new CLI), `irr_common/match_model.py` (pydantic only), and
  `irr_common/align.py` (new: ORB features, RANSAC similarity transform, PSNR, block difference
  map; OpenCV and numpy). OpenCV (`opencv-python-headless`, pinned exactly) joins
  `pyproject.toml`, the `irr_common` import allowlist (`tests/test_irr_common_imports.py`) and the
  header of `match.py`; `board.py` does not load `align.py`.
- `irr_common/perceptual.py`: `is_flat(image) -> bool` (B-054); `phash` is unchanged
  (keyframe deduplication and the intake and keyframes records keep a hash for every picture).
- `irr_common/gates/match.py`: `register_families("irr.match/1", {"match"})` and the origin
  resolver with group `irr.match/1` through M3-09's `register_origin_resolver` (a candidate →
  `domain:` of its page fetch item's final URL; anything else None) and merge links (at
  `/result`: every pair of distinct resolved origins of two `NEAR_DUP`-class candidates,
  ADR-0015 section 5). The `NEAR_DUP` predicate is M3-06.
- Synthetic fixtures in `tests/fixtures/make_fixtures.py`: the camera picture resized,
  recompressed at quality 60, cropped to 50 % and rotated 1°, with a local paste of 3 % area, with
  a global brightness shift of +5 levels, a flat grey picture, an unrelated picture; each kept far
  from the thresholds (the classes must not change between OpenCV builds on Linux, Windows and
  macOS).
- Tests `tests/test_match.py`, `tests/test_irr_common_align.py`.
- Docs: ARCHITECTURE (inventory, `match/` in the run directory, the OpenCV import note),
  DATA-SOURCES (OpenCV row: version, licence Apache-2.0).

## Interface

```
match.py --run DIR --fetch PATH [--fetch PATH ...] [--file input/<name>] [--out PATH]
```

- Each `--fetch` is a recorded `irr.fetch/1` output of this run; its items of kind `image` with
  `outcome: fetched` are the candidates (at most 200 per call, in the order of the fetch files
  and their items). Candidates whose body is not a decodable image are listed with class
  `undecodable`.
- The subject: the `--file` image, or for a video every keyframe listed by its
  `keyframes.json` (each candidate is compared with each keyframe; the best class wins, the
  keyframe index is recorded).
- `inputs`: the subject file, `intake/intake.json`, each `keyframes.json` used, each `--fetch`
  envelope (B-047). Thumbnails are never used.
- Writes `match/match-<sha8>.json` (default `--out`) and, per `edited` candidate, a mask
  `match/diffs/<candidate sha8>.png` (white = flagged blocks) listed in the result with sha256.

```python
MatchClass = Literal[
    "identical",
    "recompressed",
    "resized",
    "crop",
    "edited",
    "near_duplicate",
    "different",
    "undecodable",
]


class Alignment(BaseModel):
    relation: Literal["same_size", "scaled", "similarity"]
    scale: float  # candidate -> subject, 4 decimals
    rotation_deg: float  # 2 decimals
    overlap: float  # share of the larger picture covered, 4 decimals
    covers_subject: bool  # the subject lies inside the candidate
    psnr_db: float  # luminance over the overlap (unflagged blocks for `edited`), 2 decimals
    inliers: int


class LocalDifference(BaseModel):
    area: float  # share of the overlap, 4 decimals
    bbox: tuple[int, int, int, int]  # in subject pixels: x, y, w, h
    blocks: int
    mask: InputRef  # match/diffs/<sha8>.png


class MatchCandidate(BaseModel):
    id: str  # "M1", "M2", ... in input order
    image: InputRef  # the fetched image file
    fetch: InputRef  # the irr.fetch/1 envelope that lists it
    candidate: CandidateRef | None  # the fetch item's `candidate` (revsearch sha256 + ID)
    page_url: str | None  # final URL of the same candidate's page fetch item, if fetched
    # (same `candidate` in the same irr.fetch/1 envelope); never a URL typed in an import list
    image_url: str  # final URL of the image fetch
    cls: MatchClass  # JSON key "class"
    keyframe: int | None
    phash_distance: int | None  # None when either picture is flat
    dhash_distance: int
    alignment: Alignment | None
    local_difference: LocalDifference | None
    flat: bool


class MatchResult(BaseModel):
    subject: InputRef
    candidates: list[MatchCandidate]
    thresholds: dict[str, float]  # the ADR-0016 values used, by name
    tools: dict[str, str]  # numpy, opencv, pillow versions (B-055)
```

Classes follow ADR-0016 section 1 in three steps: geometry (relation, inliers, overlap,
`covers_subject`) without looking at differences; the local difference on the aligned overlap;
then the first class of the table whose condition holds, PSNR for `edited` taken over the
unflagged blocks only. For a video subject a candidate keeps the first class of that table any
keyframe reaches (the table's order is the ranking).

Thresholds (ADR-0016 section 1, module constants with the ADR named in their comment): PSNR
30 dB (`recompressed`, `resized`), 28 dB (`crop`, `edited`), aspect tolerance 1 %, similarity
overlap at least 20 %,
rotation 2°, ORB 2000 features, RANSAC reprojection 3 px with a fixed OpenCV RNG seed (0) and
at least 25 inliers, block 16 px at 512 px long side, block threshold 3 x median + 8, region
0.5-50 %, pHash <= 8, dHash <= 10, flat AC/DC energy below 1e-6.

## Acceptance criteria

1. Each synthetic fixture gets its class: same file `identical`; quality-60 copy
   `recompressed`; resized `resized`; 50 % crop rotated 1° `crop`; local paste `edited` with a
   mask, bbox around the paste and area within ±0.5 % of the pasted share; unrelated
   `different`; the +5 brightness shift `recompressed`, never `edited` (the median term
   discounts it). The 50 % crop has `covers_subject` false when the candidate is the crop, true
   when the subject is.
2. Flat pictures (B-054): a flat grey candidate has `phash_distance: null`, `flat: true`, and
   never `near_duplicate`; the same grey re-encoded is `recompressed`; `perceptual.phash` and the
   keyframes deduplication are unchanged (a black-frame video still deduplicates).
3. A candidate the hashes call similar but that cannot be aligned (a mirrored copy) is
   `near_duplicate`.
4. Video subject: candidates are compared with each keyframe; the class that comes first in the
   table and its keyframe index are recorded.
5. Tracing: `inputs` list the subject, intake and each fetch envelope; the output traces to the
   subject; each candidate names its fetch envelope and image file with sha256 (B-047).
6. A non-image body, or one over the pixel limit, is `undecodable`, not an exit.
7. Determinism: two runs on one machine give the same `result`; classes and rounded numbers are
   asserted, not bytes across platforms (OpenCV builds differ).
8. `--help` states what a class means and does not mean: `edited` says the two pictures differ
   in one region, not which one was changed; `different` does not prove the candidate is
   unrelated.
9. Exit codes: 2 for a `--fetch` file that is not a recorded `irr.fetch/1` output, 3 when OpenCV
   is not installed (with the install hint), 4 for a refused `--out`.
10. A candidate whose page was not fetched has `page_url: null`, and the resolver gives None for
    it (an item citing it is refused by the board, M3-09).
11. Two imports from two engines, both with a candidate `K1` (one on site A, one on site B),
    fetched in one or two fetch envelopes: each image is joined with its own page and resolves
    to its own domain.

## Out of scope

Dates and the earliest copy (M3-04), gate predicates (M3-06), learned embeddings (CLIP, DINOv2:
optional re-ranking, not in M3), video-to-video matching (candidates are still images).

## Decisions

- **Geometry fallback.** `align.align_pair` tries `same_size` and `scaled` first, since they need
  no features. It falls back to an ORB+RANSAC similarity transform when the cheap overlap does
  not agree: more than 50 % flagged, or a PSNR of the unflagged blocks below 28 dB, the lowest
  any aligned class accepts. The similarity transform is used when it agrees better. Without
  this, a central crop, which keeps the aspect ratio, would be `scaled` and never `crop`.
- **Smoothing before a similarity warp (for the maintainer).** Warping resamples the candidate,
  and on the 1° rotated crop that leaves about four isolated flagged blocks at sharp edges
  (about 0.6 % in total, four regions), which would make a real crop `different`. Both pictures
  are therefore smoothed alike (Gaussian, σ = `align.RESAMPLE_SIGMA` = 1.2 px) before a
  `similarity` comparison; `same_size` and `scaled` pairs are not smoothed. With it the rotated
  crop has no flagged block. Every 8-connected flagged region still counts, as ADR-0016 says.
  - An earlier draft dropped regions under 0.5 % instead. The reviewer showed that this lets
    six to twenty small separate edits pass as `recompressed`; that draft was withdrawn.
  - "No local difference" reads the ADR literally: no region, or one region below 0.5 % (not a
    local difference). Two or more regions give no aligned class, however small
    (`test_several_small_separate_edits_are_not_recompressed`). A one-region edit below 0.5 % is
    therefore `recompressed`, `resized` or `crop`: an edit of under 0.5 % of the picture is not
    detected, as the ADR's minimum implies.
- **`near_duplicate` as the fallback.** It is the class whenever no aligned row applies, for
  example a same-size blurred copy whose PSNR fails, not only when geometry fails; this reads
  ADR-0016's "not aligned" as "no aligned class".
- **Fixtures:**
  - **AC3:** a mirrored copy is far by both hashes (dHash about 39), so it cannot be
    `near_duplicate`. The hash-close, unalignable fixture is the camera picture blurred (radius
    6) and stretched to 90 % height; the mirror is tested as `different`.
  - **AC1 paste:** the existing 128 px `edited` fixture is used (2.08 % of the picture, on the
    block grid, area exact) instead of a new 3 % paste.
  - **50 % crop:** 71 % of each side, i.e. half the area, of the camera picture rotated 1°,
    cropped inside the rotated frame (no black corners).
- **Model:**
  - `Alignment.psnr_db` is None for an infinite PSNR (equal pixels), since JSON has no infinity.
  - `dhash_distance` is None for `undecodable` candidates.
  - `alignment` is recorded whenever a geometry was found, also for `different` and
    `near_duplicate` pairs.
- **PSNR and blocks** are measured on the overlap reduced to 512 px (INTER_AREA), the same
  arrays as the block comparison.
- **Join rules:**
  - A candidate's page is the first `page` item with the same `candidate` in the same fetch
    envelope.
  - `image_url` is the image item's final URL (its requested URL when none).
  - More than 200 candidate images is exit 2 (split the call).
- **Candidate files:** a fetched image whose file is missing or changed is exit 2 (the fetch
  output no longer describes the run). A body that does not decode, or exceeds the pixel limit,
  is `undecodable`.
- **OpenCV.** OpenCV is pinned to 4.14.0.94: 4.12.0.88 caps numpy below 2.3 and would downgrade
  numpy 2.5. The import goes through an `Any`-typed handle in `align.py`, because OpenCV's stubs
  fail `mypy --strict`. `cv2.setNumThreads(1)` and seed 0 make results repeat on one machine.

- **Audit fix:** a candidate's page is only a `page` item without `found_on`. fetch.py sets
  `found_on` on the item it requested as the candidate's image URL; HTML served there is not
  the candidate's page (`test_a_page_requested_as_the_image_url_is_not_the_candidates_page`).

## Outcome

- **`match.py`:** writes `irr.match/1` with eight classes, alignment, masks for `edited`, and
  tracing to the subject, intake, keyframes and fetch outputs.
- **`irr_common/align.py`:** OpenCV, numpy.
- **`match_model.py`:** pydantic only.
- **`perceptual.is_flat`.**
- **`gates/match.py`:** family `match`, a resolver in the `irr.match/1` group, and merge links.
- **New fixtures:** a rotated half-area crop, a brightness shift, flat grey and its re-encode,
  a blurred stretched copy, and a mirror.
- **OpenCV 4.14.0.94** is pinned in `pyproject.toml` and the script header.
- **Reviewer:** one blocking finding, small separate edits passing as `recompressed`. It is
  fixed by counting every region and smoothing similarity pairs instead.
- **Evidence-auditor:** 1 real gap (fixed), 3 rule questions as strict xfails (B-096 to B-098),
  and 43 attacks that hold.

## Follow-ups

- **B-096 to B-098:** rule questions from the audit, [ARCH] for the maintainer.
- **Mask paths:** `match/diffs/<candidate sha8>.png` is shared by all subjects of a board.
  Running match.py for a second subject overwrites a mask recorded by the first (reviewer
  note); prefix the subject's sha8 when multi-subject boards are used.
- **Off-grid paste:** add a paste fixture off the block grid, to test bbox and area where
  blocks are cut.
- **Memory:** `compare` warps candidates to the subject's full size; align on reduced copies
  if large subjects make M3-08 slow.
- **Intake record:** `match.py` checks only that `intake/intake.json` is a recorded output, not
  that it lists this subject (tracing holds through the subject input).
