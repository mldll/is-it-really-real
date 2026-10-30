# M3-03: `match.py` candidate comparison, classes and difference masks

- Status: ready
- Tags: none
- Depends on: M3-02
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
- `irr_common/perceptual.py`: `is_flat(image) -> bool` and `phash` returning None for a flat
  picture (B-054; `intake.py` records `phash: null` from then on, `ImageInfo.phash` becomes
  optional).
- `irr_common/gates/match.py`: `register_families("irr.match/1", {"match"})`; the `NEAR_DUP`
  predicate is M3-06, the origin resolver M3-09.
- Synthetic fixtures in `tests/fixtures/make_fixtures.py`: the camera picture resized,
  recompressed at quality 60, cropped to 50 % and rotated 1°, with a local paste of 3 % area, with
  a global colour shift, a flat grey picture, an unrelated picture.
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
    psnr_db: float  # luminance over the overlap, 2 decimals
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
    page_url: str | None  # the fetch item's `found_on`: the page of the revsearch
    # candidate the image came from; None for a bare image URL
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

Thresholds (ADR-0016 section 1, module constants with the ADR named in their comment): PSNR
30 dB (`recompressed`, `resized`), 28 dB (`crop`), aspect tolerance 1 %, crop overlap 20-95 %,
rotation 2°, ORB 2000 features, RANSAC reprojection 3 px with a fixed OpenCV RNG seed (0) and
at least 25 inliers, block 16 px at 512 px long side, block threshold 3 x median + 8, region
0.5-50 %, pHash <= 8, dHash <= 10, flat AC/DC energy below 1e-6.

## Acceptance criteria

1. Each synthetic fixture gets its class: same file `identical`; quality-60 copy
   `recompressed`; resized `resized`; 50 % crop rotated 1° `crop`; local paste `edited` with a
   mask, bbox around the paste and area within ±0.5 % of the pasted share; unrelated
   `different`; a global colour shift `recompressed` or `resized`, never `edited` (the median
   term discounts it).
2. Flat pictures (B-054): a flat grey candidate has `phash_distance: null`, `flat: true`, and
   never `near_duplicate`; the same grey re-encoded is `recompressed`; `perceptual.phash`
   returns None for it and `intake.py` writes `phash: null`.
3. A candidate the hashes call similar but that cannot be aligned (a mirrored copy) is
   `near_duplicate`.
4. Video subject: candidates are compared with each keyframe; the best class and its keyframe
   index are recorded.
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

## Out of scope

Dates and the earliest copy (M3-04), gate predicates (M3-06), learned embeddings (CLIP, DINOv2:
optional re-ranking, not in M3), video-to-video matching (candidates are still images).

## Decisions

## Outcome

## Follow-ups
