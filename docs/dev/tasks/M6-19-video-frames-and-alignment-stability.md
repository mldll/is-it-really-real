# M6-19: Video frames and alignment stability (ADR-0030 sections 4-5)

- Status: done
- Tags: none (rules decided and wording approved in M6-11; a maintainer-role session may merge when every
  EVIDENCE-RULES edit maps to ADR-0030 sections 4-5, `docs/dev/WORKFLOW.md`, "Merge policy")
- Depends on: M6-11, M6-18 (the overlay test comes before this task's near-limit flag)
- Read first: ADR-0030; M6-11 R-4, R-5; EVIDENCE-RULES `EARLIER_COPY`, "Rows near a limit"; `scripts/match.py`,
  `scripts/irr_common/align.py`, `perceptual.py`, `media.py`, `keyframes.py`; ADR-0023 sections 3.9 and 4.3

## Goal

Implement R-4 (a candidate that matches no keyframe is compared with frames sampled around the nearest keyframe;
a match to such a frame counts) and R-5 (deterministic refinement of the alignment; small `edited` rows near a
limit). On M6-05's shapes: R7's 2015 frame between keyframes is matched; R1's deciding copy is the same class on
Windows and Linux.

## Deliverables

- `match.py`: for a video subject, a candidate matching no keyframe is compared with frames every 0.25 s within 2 s
  of the keyframe nearest by perceptual hash (at most 17), decoded with ffmpeg into the run (`match/frames/`; list-form
  arguments, no shell, a timeout per call as for keyframes); the best is kept with `frame_time_s`, `sampled_from`;
  same thresholds and flags. Cost bound documented.
- `align.py`: least-squares refinement on the RANSAC inliers (deterministic), classes decided on the refined
  transform; the near-limit flag for `edited` rows that are not overlay rows (M6-18) with a difference of at most
  1.5 % while the rest meets its copy class's limit.
- ADR-0023 gets "amended by ADR-0030 sections 4-5" notes.
- EVIDENCE-RULES: the approved wording of R-4 and R-5.
- `references/reading-results.md`: sampled frames and the new flag.

## Acceptance criteria

1. (R7) A synthetic video whose frame at t lies between keyframes and a candidate equal to that frame: matched (a copy
   class), `frame_time_s` within 0.25 s of t, and `EARLIER_COPY` from the firstseen row.
2. A candidate unlike every frame: no sampled match, and at most 17 extra comparisons per candidate.
3. Alignment: on a fixture pair the refined transform is identical (to 1e-6) across two RANSAC seeds; the M3/M4
   matching fixtures keep their classes (or a documented, reviewed change).
4. (Linux replay of R1) A pair with a 1 % residual difference away from the border whose rest is above the `crop`
   limit: `edited` with `near_threshold: true`, no `LOCAL_EDIT`, no `EARLIER_COPY`.
5. A border logo of 1.5 % or less (the R2 shape) is an overlay row (`near_duplicate`), not flagged.
6. The Linux suite (container) and the Windows suite agree on the classes of the matching fixtures.
7. EVIDENCE-RULES carries the approved wording of R-4 and R-5, and every other edit maps to ADR-0030 sections 4-5
   (the PR's "EVIDENCE-RULES edits" table); the `evidence-auditor` subagent run.

## Out of scope

Keyframe extraction changes (B-105 era); fact-check rules (M6-18).

## Decisions

- **"Matches no keyframe"** = the best keyframe outcome is `different` (an `edited` or hash-only
  `near_duplicate` keyframe row is a match). Only then are frames sampled.
- **Sampled times:** the keyframe's `pts_s` + k x 0.25 s for k = -8..8 without 0 (16 frames; 17
  with the keyframe's own, compared already), inside `[0, duration)`. A decoded frame whose
  bytes equal a keyframe's is not compared again. `frame_time_s` is the time asked for (the
  frame is the first at or after it, within one frame interval).
- **Which sampled frame is kept:** the first class of ADR-0016's table, then a row not near a
  limit, then the highest deciding PSNR, the smallest hash distances, the earliest time. With
  no sampled copy the keyframe row (`different`, its reason) is kept unchanged.
- **Row fields:** `keyframe: null`, `sampled_from`, `frame_time_s` and also `sampled_frame`
  (the PNG's path and sha256, as masks are referenced): optional fields, the schema stays
  `irr.match/1`; a validator ties the three together and requires `keyframe` null.
- **Cost bound:** at most 16 extra comparisons per candidate; frames are decoded once per call
  and time (at most 16 per keyframe some candidate is nearest to), one ffmpeg call each with a
  60 s timeout, 600 s for all decodes of a call (exit 3 beyond). ffmpeg is looked up only when a
  frame is needed: a missing one is exit 3 then, never for a still or a video whose candidates
  all match a keyframe.
- **ffmpeg guards** moved to `irr_common/video_frames.py` (`DEMUXERS`, `INPUT_GUARD`, unchanged;
  `keyframes.py` re-exports them) so both scripts read only the subject file the same way;
  `keyframes.py`'s own extraction is not changed (out of scope).
- **Board consequences of "counts as a keyframe match does" (section 4):** a row with
  `sampled_from` makes the record a video's for `ORIGIN_TRACED` (B-127), and two rows link
  (B-098) only for the same keyframe and `frame_time_s` (the same frame, whichever keyframe each
  row was sampled near: evidence-auditor finding); `firstseen.py` copies
  both fields to its rows and earliest copy, and the predicate checks them. The two
  EVIDENCE-RULES sentences that named `keyframe` alone (the `ORIGIN_TRACED` video clause, the
  B-098 link sentence) name the sampled frame too.
- **RANSAC seeds (AC3):** OpenCV's RANSAC draws its samples with an RNG of its own, which
  `cv2.setRNGSeed` does not reach (measured: identical results for seeds 0-7). A seed is
  simulated by the order of the matched points: two orders gave transforms 0.54 px apart on the
  rotated crop fixture, and the refined transform is identical. The refinement is a closed-form
  least-squares similarity (centred sums, numpy only), refitted on the inliers of all matches
  until the inlier set is stable (at most 20 rounds); fewer than 25 inliers give no geometry.
- **Small residual (R-5):** "its copy class's limit" = the whole class of the pair's relation:
  30 dB for `same_size` and `scaled`, 28 dB for `similarity`. Decided after the overlay test,
  only for an `edited` row (`align.small_residual`, `NEAR_EDIT_AREA` 0.015).
- **AC6** (the Windows suite agrees on the matching fixtures' classes) cannot run in a Linux
  container; it is part of M6-12's release checks (the Windows suite). On Linux every M3/M4
  matching fixture keeps its class and flag (the synthetic edit, 2 % of the overlap, stays
  `edited` unflagged).

- **A flagged outcome never gives way to an unflagged edit** (evidence-auditor finding): when the
  chosen sampled frame is `edited` while the keyframes' outcome or a sampled frame's is a
  flagged `different` (another build can class it as a copy), the row keeps `near_threshold`,
  so it gives no `LOCAL_EDIT` another build would not give ("Rows near a limit", B-106).
- **The nearest keyframe** (reviewer finding): a flat keyframe (a black first frame) has no
  pHash; it ranks after every keyframe with one, so it never wins over the keyframe the copy
  shows. Frames are decoded from `0:V:0` (the first video stream that is not cover art).
- **Hardening:** `TimelineCandidate` and `Earliest` tie `sampled_from` and `frame_time_s` as
  `MatchCandidate` does (both or neither, `keyframe` null with them, non-negative).

## Outcome

`match.py` samples frames every 0.25 s within 2 s of the nearest keyframe for a video candidate
that matches no keyframe (`FrameSampler`, `irr_common/video_frames.py`, `match/frames/`; rows
`sampled_from`, `frame_time_s`, `sampled_frame`), copied by `firstseen.py` and read by the board
as a video row. `align.py` refines RANSAC's transform by least squares (`refine_similarity`) and
flags small `edited` residuals (`small_residual`). EVIDENCE-RULES carries R-4 and R-5 plus two
consequential sentences (section 4); ADR-0023 has the amendment notes. Deviation: AC6 (Windows)
moves to M6-12; the RANSAC "seed" of AC3 is simulated by the match order (Decisions).

## Follow-ups

- [ARCH] (evidence-auditor, strict xfail `test_held_a_small_residual_row_withholds_the_same_tags_on_either_build`):
  a flagged small-residual `edited` row archived first does not withhold `LOCAL_EDIT` of a later
  `edited` row ("Rows near a limit" lets only a flagged `different` row withhold as a copy), so
  that row gives `LOCAL_EDIT` on the build where the copy is `edited` and not where it is `crop`.
  Should a small-residual row count as a copy wherever copies withhold?
- [ARCH] (evidence-auditor, strict xfail `test_held_an_edited_keyframe_row_is_checked_against_the_frames_between_keyframes`):
  "matches no keyframe" is read as "the best keyframe outcome is `different`"; a frame between
  keyframes that differs from the nearest keyframe by motion in one region stays `edited` and can
  give `LOCAL_EDIT`. Should `edited` and hash-only keyframe rows also be compared with sampled
  frames, the better class kept? (Related, reviewer: a sampled frame lies up to 0.125 s from the
  copy's real frame, so motion in that gap can read as an unflagged `edited` row.)
- [ARCH] (evidence-auditor): `match/frames/` is not in the subject-file origin table of
  EVIDENCE-RULES section 5 step 4; a detector item citing a sampled frame gets an agent-named
  origin (the stated cost "a copy placed elsewhere", bounded by the detector cap ln 5). Adding
  `match/frames/` with group `schema:irr.intake/1` would be the consistent amendment.
- Pre-existing (evidence-auditor): `match.best` over keyframes lets an unflagged `edited` keyframe
  beat a flagged `different` one, the pattern fixed here for sampled frames.
- (reviewer) `match.py` `tools` records no ffmpeg version, and no 5.1 minimum is checked for frame
  decoding; a sampled frame's bytes depend on the ffmpeg build (as keyframes' do, recorded by
  intake).
- AC6 (the Windows suite agrees on the matching fixtures' classes, the refinement included) is
  checked in M6-12's release checks (Windows suite).
