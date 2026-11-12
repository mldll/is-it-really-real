# M4-15: `forensics.py` continuous noise estimator; `keyframes.py` one keyframe per scene

- Status: ready
- Tags: none (decisions approved by the maintainer on 2026-11-12, M4-06 decisions C and D)
- Depends on: M4-06
- Read first: `docs/dev/validation/M4-06-validate-forensics-and-ai-signals.md` (tables 1, 1b
  and 9), `docs/dev/tasks/M4-01-forensics-ela-noise.md` (Follow-ups: quantised sigma),
  `docs/decisions/0021-forensic-and-ai-generation-signals.md` (section 5),
  `docs/decisions/0023-provenance-rule-decisions-from-m3.md` (section 4.6),
  `irr_common/forensics.py` (`noise_sigmas`, `noise`), `keyframes.py`

## Goal

`noise` regions mean something on real photos, and a panning video gets a keyframe in every
scene. M4-06 found `noise` regions on 36 of 43 camera originals, every one from the quantised
sigma (the median of integer residuals takes few values, so `log_mad` is 0 and one step scores
|z| 8 to 36); no threshold from 3 to 10 helps. It found 8 keyframes over 4 of the 5 scenes of
the M3-08 pan video: every frame but the first is a `fill` frame 4.4 s apart, the scene between
two of them is missed and one frame is blurred mid-pan.

## Deliverables

- `irr_common/forensics.py`: the block sigma from a continuous estimator (the mean of |r| of the
  kept pixels scaled to a Gaussian sigma, or an interpolated median; chosen by measurement and
  recorded), so `log_mad` is 0 only on truly uniform pictures. `noise`'s z_min and min_blocks
  re-chosen with `scripts/dev/forensics_rates.py sweep` on the M4-06 set (local) for at most
  10 % of originals; if no value reaches it, `noise` reports `not_applicable` with reason
  "quantised noise" when the spread is at its floor (the fallback the maintainer approved).
- `keyframes.py`: a cumulative-change trigger (per-frame scene scores summed since the last
  keyframe; a keyframe when the sum reaches a threshold), the existing scene and gap-fill rules
  kept; for a `fill` or cumulative frame, the sharpest decoded frame within 0.5 s (variance of
  the Laplacian) instead of the exact time; reasons gain `change`. Deduplication and
  `--max-frames` as before.
- ADR-0021 amendment (section 5, the noise estimator and thresholds) and ADR-0023 amendment
  (section 4.6), approved 2026-11-12; `docs/ARCHITECTURE.md` or the scripts' docstrings where
  the behaviour is described.
- Tests: synthetic pictures whose noise sits between quantisation steps (no region from the
  estimator alone; a real noise change still flagged); a synthetic pan video across distinct
  scenes (one keyframe per scene, none mid-pan when a sharper frame is near).

## Acceptance criteria

1. On a synthetic picture with uniform noise between two quantisation steps, `noise` gives no
   region and `log_mad` above the floor; a pasted patch with twice the noise is still a region.
2. On the M4-06 set (local, recorded in this spec): `noise` flags at most 10 % of originals at
   the chosen thresholds, and the edit hits are stated; otherwise the `not_applicable` fallback
   is in place and its rate is stated.
3. A synthetic pan across N distinct scenes joined by pans gets a keyframe in each scene; a
   fill or change frame is the sharpest within 0.5 s.
4. On the M3-08 pan video (local): all five scenes covered, no keyframe blurred mid-pan where a
   sharp frame lies within 0.5 s; recorded in this spec.
5. `verify.sh` green; `reviewer` reports nothing blocking.

## Out of scope

`ela`, `copy_move` and `jpeg_dq` thresholds (kept by M4-06); video `copy_move` speed (fix PR).

## Decisions

## Outcome

## Follow-ups
