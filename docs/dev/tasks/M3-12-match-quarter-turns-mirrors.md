# M3-12: `match.py` aligns copies turned by a quarter turn or mirrored

- Status: done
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
  of 0, 90, 180 or -90 degrees. As built, `rotation_deg` is the angle left after the candidate
  is turned upright (at most 2 degrees); the turn itself is `quarter_turns`.
- When the direct attempt gives no aligned pair (`align_pair` returns None, or a comparison that
  is not aligned), the candidate mirrored left to right is tried the same way. A mirrored result
  is used only when it aligns; then `Geometry.mirrored` is True. The direct attempt is always
  tried first, so results do not change for pairs that align today.
- `Alignment.mirrored: bool` is written for every aligned candidate (False unless mirrored).
- Classes are unchanged. A turned or mirrored copy has the relation `similarity`, so a whole one
  is classed `crop` with `covers_subject` true (it can be the earliest copy). An orientation
  change is not a local difference and never gives `edited` by itself.
- As built (see "Decisions"): the candidate is turned upright and mirrored back before steps 1
  and 2, so a whole turned copy keeps the class of an upright one (`recompressed`, `resized`);
  `Alignment.quarter_turns` (0-3, counter-clockwise) is written beside `mirrored`.

## Acceptance criteria

1. Copies of the camera fixture turned by 90, 180 and 270 degrees (whole frame) get the class of
   their upright copy (`recompressed`, `resized`) with `quarter_turns` 1, 2 or 3 and
   `covers_subject` true; a crop of a turned copy is `crop` (amended as built, see Decisions).
2. The mirrored fixture (`mirrored.jpg`) is classed as its upright copy (`recompressed`) with
   `mirrored` true; a mirrored and turned copy aligns too.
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

- **Upright before classifying (deviation from the interface sketched above).** ORB finds the
  quarter turn; the candidate is then turned upright (`np.rot90`) and aligned again with the
  unchanged steps 1 and 2. The class is then the one an upright copy would get: a 180-degree
  whole copy is `recompressed`, not `crop`. The record gains `quarter_turns` beside `mirrored`.
  AC1 and AC2 are tested in that form (`tests/test_match.py`,
  `test_turned_copies_get_the_class_of_their_upright_copy`, and the mirrored fixture is now
  `recompressed`). Gate tags do not change: every such class is a near-duplicate class.
- **Record compatibility.** `Alignment.quarter_turns` (0) and `Alignment.mirrored` (False) have
  defaults, so records written before this task still validate. Nothing that read a record
  before breaks, so this is not a breaking change in the sense of `docs/SCRIPT-CONTRACT.md` and
  `irr.match/1` stays major 1.
- **Fixtures.** Turned and mirrored copies are made inside the tests from the existing fixtures
  (Pillow `transpose`, `np.rot90`), not added to `make_fixtures.py`: one line each, and no new
  file in the session fixture set.
- **Evidence-auditor.** Turned and mirrored copies now get near-duplicate classes, so they can
  give `NEAR_DUP` and `EARLIER_COPY` and become the earliest copy; the auditor runs on this
  change (runbook review, 2026-11-02).
- **When the extra attempts run.** Only when the candidate as it is does not lay over the
  subject (no relation, more than 50 % flagged, or unflagged PSNR below 28 dB, the lowest PSNR
  any aligned class accepts), so results for pairs that align today are unchanged. An unrelated
  candidate then costs about four ORB estimates per subject picture instead of one (the quarter
  turn estimate and the similarity inside each retry, as it is and mirrored), plus a block
  comparison for each retry ORB lays over.
- **Choosing among retries (evidence-auditor, real gap fixed).** Of the retries that lay over,
  the one with the smallest flagged area wins, then the higher unflagged PSNR, then turned
  before mirrored. Taking the first one made a pure mirror of a nearly symmetric picture (a
  reflection in water) `edited` through a 180-degree turn: one region flagged, which is the
  orientation, not an edit, and `LOCAL_EDIT` followed.

## Outcome

- Built as specified, with the as-built deviations under "Decisions": classes of the upright
  copy, `quarter_turns`, and the best of several retries.
- Evidence-auditor: one real gap, fixed (see "Decisions"); `tests/adversarial/test_match_m3_12_attacks.py`
  holds 37 attacks that failed and 3 strict xfails for the maintainer, listed under "Follow-ups".
- Reviewer: one blocking finding fixed (the determinism test now runs a mirrored and a turned
  copy); its non-blocking notes applied.

## Follow-ups

Rule questions for the maintainer (strict xfails in `tests/adversarial/test_match_m3_12_attacks.py`),
to decide in M4-00 with the M3-08 numbers:

- A pure mirror of a picture that is symmetric left to right with one detail on its middle line
  lays over as it is with one region: `edited` (pixels cannot tell "mirrored" from "that region
  edited"); the retries never run for it.
- A mirrored copy can be the earliest copy, so a credited original gives `ORIGIN_TRACED` and
  `AUTHENTIC` to a subject that is its mirror image; no gate reads `mirrored`.
- Low-contrast pictures (fog, dusk) of different scenes reach 30 dB (already upright; the
  mirrored retry adds the opposite orientation), so `EARLIER_COPY` can rest on a different photo.

Cross-platform margin, found by CI on the PR: on Linux (OpenCV 4.14.0.94 manylinux build) the
1-degree crop turned 180 degrees and re-encoded at quality 92 flags one region of 0.59 % of the
overlap, just above `MIN_REGION` (0.5 %), so that pure turn would be `edited`; native Windows
flags none. Kept visible as a non-strict xfail
(`test_a_turned_or_mirrored_crop_has_no_local_difference`). For M4-00, with the M3-08 margins
on real copies: `MIN_REGION`, or a wider footprint erosion for similarity pairs.

Also noted by the reviewer: a nearly symmetric picture whose mirror lays over as it is with one
region stays `edited` (the first question above); M3-08 records any such case.
