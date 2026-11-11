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

- **`region_too_large` cannot occur with today's block rule.** A block is flagged only above
  `3 x median + 8`, so it lies above the median block difference, and at most half the blocks
  do: the flagged share never exceeds `MAX_REGION` (0.5), and `Comparison.aligned` is false only
  for an overlap without a valid block. The reason is implemented as the spec defines it (more
  than 50 % flagged), tested with a constructed comparison, and a property test
  (`test_the_block_threshold_never_flags_more_than_half`) records the bound. The AC2 "large
  watermark" fixture (60 % of the frame inverted) gives several regions, so `pixels_differ`
  (`test_a_large_watermark_has_several_regions_not_one_too_large`). The same bound makes the
  "more than 50 % flagged" branch of ADR-0016 section 1 (and of `_align_upright`) inert. Whether
  `region_too_large` should mean something reachable (e.g. the bounding box of several regions)
  is a question for the maintainer (Follow-ups).
- An overlap without a whole block to compare gives `not_aligned` (nothing could be laid over and
  compared); `pixels_differ` also covers several separate regions (aligned, at most half flagged,
  no single local difference), the only case besides a low PSNR.
- `safeguard_rejected` is set when the tone-mapped comparison reaches a whole class and either
  the gain lies outside [0.5, 2.0] ("the tone fit refused") or ORB's support fails ("the spread
  rule refused"). The out-of-bounds map is computed only to give the reason; its result is never
  used. The area fallback's dropped refinement is not a safeguard of this kind.
- Video rows: when every keyframe gives `different`, the row reports the keyframe whose
  comparison got furthest (its reason latest in the order), so its `keyframe` and `alignment` can
  differ from before (keyframe 0 by tie-break); classes do not change. `no_keyframe_near` holds
  when no keyframe is within pHash 8 and dHash 10 (a flat keyframe or candidate has no pHash, so
  it is never near). A still subject never gets it.
  Consequence (review): a keyframe within the hash limits already gives `near_duplicate`, which
  outranks `different`, so with the spec's order every `different` row of a video is
  `no_keyframe_near`; the other reasons never show for videos (Follow-ups).
- `near_threshold` compares the unrounded deciding PSNR with the class floor, the unflagged PSNR
  with `FALLBACK_PSNR_DB` (28 dB; it adds nothing today since it equals the crop floor and lies
  2 dB under the others), and one region's area with `MIN_REGION`, all inclusive (`<= 1.5 dB`,
  `<= 0.002`), symmetric around the limit. `identical` is never marked. The thresholds dict lists
  `near_psnr_db`, `near_region` and `fallback_psnr_db`.
- Evidence audit: a candidate whose every pixel is clipped (a black-and-white copy) gave a NaN
  tone fit, which reached a "whole class" over NaN blocks and was then reported
  `safeguard_rejected`; `_tone_fit` now returns None without unclipped pixels or with a
  non-finite fit (as `_tone_map`'s bounds did before), so the reason is `pixels_differ`. B-135's
  fine-pattern case is an [ARCH] follow-up (strict xfails).
- B-135 runs the area-reduced comparison for a plain `edited` only when the relation is a
  `similarity` below scale 0.75; its `edited` is still never used.
- Variant (a): the requirement becomes `max(1, min(required, cells with subject detail))` for the
  outer and the inner grid each; subject detail comes from a separate ORB detection of the
  subject (`_subject_detail`), only when the variant is on, so today's path is unchanged.
  Variant (b): pool-adjacent-violators isotonic regression over the 256 candidate levels
  (unclipped pixels of the valid blocks), interpolated, clipped pixels as bounds as for the
  linear map; no gain bound; ORB support still required. Its `tone_gain`/`tone_offset` show the
  linear fit for information only.
- `match_variants.py` classifies through `match.classify` with an `align` shim whose
  `align_pair` carries the variant, so its "today" column is `match.py`'s class by construction.
  The variant (a) fixture is a 30 % textured strip on flat grey, darkened 0.6 (3 cells of
  detail); its classes are `near_duplicate` today (no pixel class, hashes close) and
  `recompressed` with (a).
- Gap fill splits the widest gap first (earliest on a tie), times rounded to 6 decimals; it stops
  at `max_frames` planned candidates, including scene frames. The old fill (25/50/75 % for fewer
  than 3 candidates in a video over 3 s) is gone, so a 3-5 s static video gets no fill frame and
  the M2-05 tests now expect one fill frame for 6 s videos.
- B-106 count (AC7), from the M3-08 runbook's thresholds and cases tables: of the 5 cited rows
  with recorded numbers (C1 aljazeera `crop` 32.86 dB, C1's third copy `crop` 29.69 dB, C4's
  engine copy `resized` 35.6 dB, C5 `crop` 51.85 dB, C6 `crop` 31.76 dB), 1 would carry
  `near_threshold`: C1's third copy, which is the row that changed class on Linux. C2's tone-
  fallback crops and C3's engine copies have no recorded PSNR.

## Outcome

## Follow-ups

- [ARCH] B-135 swaps every plain `edited` below scale 0.75 that the area-reduced comparison
  calls whole, not only aliasing: a fine zero-mean pattern (period 4 subject px) painted on the
  much larger copy is `edited` plainly and `crop` after area reduction and smoothing, so an edited
  copy gives `NEAR_DUP`/`EARLIER_COPY` instead of `LOCAL_EDIT` (strict xfails in
  `tests/adversarial/test_match_m4_12_attacks.py`; a same-scale similarity copy with the pattern
  is already `crop` since M3-03). Options: swap only when the plain region is aliasing-sized
  (below `MIN_REGION + NEAR_REGION`), or when the area-reduced comparison flags something where
  the plain region lay; or accept and list it under the accepted limits - by: M4-06 or M4-99.
- [ARCH] `region_too_large` cannot occur with today's block threshold (Decisions); decide whether
  it keeps its definition (reachable only if the block rule changes) or means something
  reachable, e.g. several regions whose bounding box covers more than half the overlap. The same
  bound makes ADR-0016's "more than 50 % flagged counts as not aligned" inert.
- [ARCH] For a video, every `different` row is `no_keyframe_near` (Decisions); decide whether
  `no_keyframe_near` should come after the pixel reasons, so a video row can say
  `safeguard_rejected` or `pixels_differ`.
- `safeguard_rejected` is read from the attempt `align_pair` returns; a safeguard that refused a
  discarded attempt (the second similarity of `_align_upright`, an orientation retry) shows as
  `pixels_differ`.
- `align._tone_map` is now used only by tests (`compare` uses `_tone_fit` and the bounds itself);
  fold it into `_tone_fit` callers or keep it as the tested definition.
- `SKILL.md`/references: tell the agent what `unmatched_reason` and `near_threshold` mean
  ("the report says so / shows it", ADR-0023 sections 4.1, 4.3) - by: M6-01, M6-02.
