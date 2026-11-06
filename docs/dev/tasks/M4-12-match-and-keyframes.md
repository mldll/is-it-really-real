# M4-12: `match.py` and `keyframes.py` after M3 (ADR-0023 section 4)

- Status: ready
- Tags: none
- Depends on: M4-10
- Read first: `docs/decisions/0023-provenance-rule-decisions-from-m3.md` (section 4),
  `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (section 1), `match.py`,
  `irr_common/align.py`, `irr_common/match_model.py`, `keyframes.py`, `docs/VALIDATION.md` (M3),
  `tests/adversarial/test_match_m3_12_attacks.py`, `test_match_m3_18_attacks.py`, the M3-08
  runbook (`git show ed1fba2:docs/dev/validation/M3-08-validate-provenance.md`, match table and
  "Linux")

## Goal

A row that `match.py` cannot confirm as the same photo says why, a pure size reduction is not
an edit, a class decided near its limit is marked, video keyframes cover scenes joined by
pans, and the maintainer has a measurement tool for the two loosenings M4-06 decides on. No
threshold or safeguard changes.

## Deliverables

- `match.py`, `match_model.py`, `irr_common/align.py`:
  - **B-134:** every row of class `different` gets `unmatched_reason`: `not_aligned`,
    `pixels_differ`, `region_too_large`, `safeguard_rejected` (a fallback reached a class that the
    spread rule or the tone fit refused) or `no_keyframe_near` (video: the candidate's best
    perceptual-hash distance to every keyframe is above the near-duplicate limits); other classes
    `null`. When several apply, the first in this order wins: `no_keyframe_near`, `not_aligned`,
    `safeguard_rejected`, `region_too_large`, `pixels_differ`. The stdout summary and `--help` say
    "`different`: not confirmed as the same photo (reason)".
  - **B-135:** for a candidate whose relation scale is below 0.75, a whole class from the
    area-reduced comparison is preferred over a plain `edited`.
  - **B-106:** `near_threshold: true` when the deciding PSNR lies within 1.5 dB of the class's
    limit (30 or 28 dB, and the fallback limit) or the flagged region within 0.2 percentage
    points of 0.5 %; else false. Only rows with a pixel class (`identical` to `edited`) are
    flagged; `different` and `near_duplicate` rows are always false. The board reads neither
    field.
- `keyframes.py`: **B-105** maximum-gap fill: after scene and first frames are planned, while two
  consecutive planned times lie more than `MAX_GAP_S = 5.0` apart, a fill frame at the middle of the
  gap is added (reason `fill`), until no gap exceeds it or `max_frames` candidates are planned; the
  video's duration bounds the last gap (the gap from the last planned frame to the end counts, so a
  video with only frame 0 planned is filled along its whole length); the existing 25/50/75 % fill is
  replaced by it; deduplication by perceptual hash runs after, as today. `params` records
  `max_gap_s`.
- `scripts/dev/match_variants.py` (developer tooling, not in the skill): compares pairs of
  pictures with today's rules and with two variants for M4-06 (B-134): (a) the spread rule
  counting only grid cells where the subject's overlap has detail (at least `SUPPORT_CELL_INLIERS`
  ORB keypoints of the subject), (b) a monotone non-linear tone curve (isotonic fit of candidate
  to subject luminance on the valid blocks) instead of the linear map. It prints one table row per
  pair (class today, with a, with b, PSNR, cells) and writes nothing into runs. The variants are
  parameters of the `align` functions with today's values as defaults, so the skill's behaviour
  does not change.
- `docs/VALIDATION.md` (M3 section): **B-136** "Accepted limits" list (clustered inliers on
  tone-changed copies, edits in clipped highlights, the contrast-1.3 margin, a centre watermark
  with corner logos, a wide patterned border). **B-137** other parts: the two strict xfails'
  reasons name ADR-0023 section 4.5 and the trigger "a real case".
- `docs/DATA-SOURCES.md` OpenCV row: the Windows/Linux difference (up to 1.3 dB, M3-08) and the
  `near_threshold` flag. `docs/ARCHITECTURE.md`: `match.py` and `keyframes.py` rows.
- Tests: `tests/test_match.py`, `tests/test_irr_common_align.py`, `tests/test_keyframes.py`,
  `tests/test_match_variants.py`; a synthetic pan video fixture (generated with ffmpeg in the
  test: a wide seeded picture panned across over 30 s, five distinct areas).

## Interface

`unmatched_reason: Literal["not_aligned", "pixels_differ", "region_too_large",
"safeguard_rejected", "no_keyframe_near"] | None`, `near_threshold: bool`; both additive with
defaults (`null`, `false`), so `irr.match/1` stays major 1.

## Acceptance criteria

1. `test_a_pure_reduction_blurred_and_reduced_three_times_is_not_edited` (non-strict xfail,
   B-135) passes on every parameter and loses its marker. The non-strict B-106 xfail
   `test_a_turned_or_mirrored_crop_has_no_local_difference` is rewritten to accept either
   outcome on the parameters that differ between OpenCV builds, provided the row is then
   `near_threshold: true` (the documented variance), and loses its marker.
2. Each `unmatched_reason` is produced by a fixture: unrelated pictures (`not_aligned`), a heavy
   recolour (`pixels_differ`), a large watermark (`region_too_large`), a tone-changed copy with
   clustered inliers (`safeguard_rejected`), a video candidate far from every keyframe
   (`no_keyframe_near`).
3. `near_threshold`: a recompressed copy at 30.8 dB is flagged, at 32.0 dB not; a region of
   0.62 % flagged, 0.8 % not.
4. The synthetic pan video: keyframes cover all five areas (each area's centre within 3 s of a
   keyframe), at most `max_frames`; a static 60 s video keeps at most 3 frames after
   deduplication; a video with hard cuts keeps its scene frames.
5. No existing class changes on the match fixtures (regression), except the B-135 pair.
6. `scripts/dev/match_variants.py` on test pairs: today's column equals `match.py`'s class;
   variant (a) accepts a fixture with a textureless half that today's rule rejects; variant (b)
   accepts a gamma-1.8 rendering that the linear map rejects.
7. The B-106 count (ADR-0023 section 4.3): the PR body lists how many rows cited in M3-08
   (from the runbook's recorded numbers) would carry `near_threshold`.
8. `evidence-auditor` run on the B-135 change (it moves classes that feed `NEAR_DUP` and
   `LOCAL_EDIT`); successful attacks become tests or backlog items.

## Out of scope

Changing a threshold or safeguard, the two B-137 xfails, the board (M4-11, M4-13).

## Decisions

## Outcome

## Follow-ups
