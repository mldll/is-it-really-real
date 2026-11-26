# M6-19: Video frames and alignment stability (ADR-0030 sections 4-5)

- Status: ready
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

## Outcome

## Follow-ups
