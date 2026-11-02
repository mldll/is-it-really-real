# M3-12: `match.py` aligns copies turned by a quarter turn or mirrored

- Status: ready
- Tags: none
- Depends on: M3-03
- Read first: ADR-0016 section 1, `skills/is-it-really-real/scripts/irr_common/align.py`,
  `skills/is-it-really-real/scripts/match.py`, `tests/test_match.py`,
  `tests/test_irr_common_align.py`, `tests/fixtures/make_fixtures.py`

## Goal

Recycled pictures are often republished turned by 90 or 180 degrees, or mirrored. Preparing
M3-08 found this for two of five copies that fact-checks name: the Typhoon Maysak picture (180
degrees against the nasa.gov copy) and the Six Flags picture (90 degrees). Today such a copy is
`different`: `align.py` rejects any similarity transform turned by more than 2 degrees, and ORB
features do not match a mirror image. After this task, a copy turned by a quarter turn (within
the same 2 degrees) or mirrored is aligned and classed like any other copy, and the match record
says how it was turned. The maintainer approved this on 2026-11-02 (M3-08 review), ahead of the
M3-08 run, so that the run measures the fixed behaviour.

## Deliverables

- `irr_common/align.py`: quarter turns accepted; a mirrored retry; `Geometry.mirrored`.
- `irr_common/match_model.py`: `Alignment.mirrored`.
- `match.py`: help text and docstrings (no class rule changes).
- Tests in `tests/test_irr_common_align.py` and `tests/test_match.py`; fixtures for turned and
  mirrored copies in `tests/fixtures/make_fixtures.py`.
- ADR-0016 section 1 amended (dated, with the maintainer's approval); `docs/ARCHITECTURE.md` or
  other durable docs where they state the 2 degree limit.

## Interface

- A similarity transform is accepted when its rotation is within `MAX_ROTATION_DEG` (2 degrees)
  of 0, 90, 180 or -90 degrees. `rotation_deg` keeps the measured angle (for example 179.98).
- When the direct attempt gives no aligned pair (`align_pair` returns None, or a comparison that
  is not aligned), the candidate mirrored left to right is tried the same way. A mirrored result
  is used only when it aligns; then `Geometry.mirrored` is True. The direct attempt is always
  tried first, so results do not change for pairs that align today.
- `Alignment.mirrored: bool` is written for every aligned candidate (False unless mirrored).
- Classes are unchanged. A turned or mirrored copy has the relation `similarity`, so a whole one
  is classed `crop` with `covers_subject` true (it can be the earliest copy). An orientation
  change is not a local difference and never gives `edited` by itself.

## Acceptance criteria

1. Copies of the camera fixture turned by 90, 180 and 270 degrees (whole frame, recompressed)
   are classed `crop`, with `rotation_deg` within 2 degrees of 90, 180 or -90 and
   `covers_subject` true; a central crop of a turned copy is `crop` too.
2. The mirrored fixture (`mirrored.jpg`) is classed `crop` with `mirrored` true; a mirrored and
   turned copy aligns too.
3. A copy turned by 10 or 45 degrees is not aligned (no `alignment`; `near_duplicate` only by
   hashes, else `different`).
4. An unrelated picture, mirrored or turned, stays `different`.
5. An edited copy (one pasted region) that is also turned or mirrored is classed `edited`.
6. `alignment.mirrored` is present and False for directly aligned candidates; two runs on the
   same inputs give the same record.
7. ADR-0016 section 1 states the quarter turns and the mirrored retry, and the help text of
   `match.py` no longer says a mirror lands on `different`.

## Out of scope

Other angles beyond 2 degrees of a quarter turn; perspective changes; any threshold change
(PSNR, inliers, overlap: M3-08 measures them for the next milestone's kickoff).

## Decisions

## Outcome

## Follow-ups
