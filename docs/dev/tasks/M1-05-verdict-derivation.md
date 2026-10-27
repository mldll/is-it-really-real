# M1-05: Status and verdict derivation

- Status: done
- Tags: none
- Depends on: M1-04
- Read first: `docs/EVIDENCE-RULES.md` (section 8, invariants I1, I2, I7, I10, I11),
  [ADR 0007](../../decisions/0007-gate-items-and-tag-inputs.md)

## Goal

A pure function derives integrity status, claim statuses, the final verdict, confidence, and
the justification (deciding gates and evidence IDs) from the board, exactly as specified.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/board_rules.py` (status and verdict part)
- `tests/test_board_verdict.py` (table-driven: one test per rule branch, using test-only gate
  predicates for `irr.test/1`)

## Interface

```python
IntegrityStatus = Literal["CONFLICT", "AI_GENERATED", "MANIPULATED", "AUTHENTIC_CAPTURE", "UNKNOWN"]
ClaimStatus = Literal["SUPPORTED", "CONTRADICTED", "UNVERIFIED"]
Verdict = Literal["AUTHENTIC", "OUT_OF_CONTEXT", "MANIPULATED", "AI_GENERATED", "UNVERIFIED"]
Confidence = Literal["high", "medium", "none"]

class GateUse(BaseModel): tag: GateTag; evidence_ids: list[str]; origins: list[str]

class VerdictReport(BaseModel):
    verdict: Verdict
    confidence: Confidence
    integrity: IntegrityStatus
    claims: dict[str, ClaimStatus]
    scores: dict[str, float]
    deciding_gates: list[GateUse]
    secondary_findings: list[str]      # e.g. "C2 CONTRADICTED by EARLIER_COPY (E4)" when verdict is AI_GENERATED
    notes: list[str]                   # e.g. conflict explanation, missing evidence hints

def derive_verdict(board: Board, tags: Mapping[str, frozenset[GateTag]]) -> VerdictReport
```

`tags` maps evidence ID to its (recomputed) gate tags. The function performs no I/O.

Gate items (EVIDENCE-RULES 8.0, ADR-0007): a gate is satisfied only by a tag on a `computed` or
`read` item with the status's target in the gate's direction; the conflict check considers tags
on every `computed` or `read` item. `deciding_gates` lists gate items only. A tag that did not
count gets a note naming the items and the reason, e.g. "E1-E3 carry EARLIER_COPY for C1 but are
observed; cite the file as computed or read evidence".

"What is missing" notes for `UNVERIFIED`: for each verdict that came closest (highest relevant
score), state which gate or which threshold was not met, e.g. "OUT_OF_CONTEXT needs a
contradicting item with EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH for claim C1".

## Acceptance criteria

1. Every branch of EVIDENCE-RULES 8.1-8.4 has at least one test that reaches it and one that
   misses it by exactly one condition (e.g. score just below `T`, gate missing, second origin
   missing).
2. Precedence holds: AI gate + contradicted claim -> `AI_GENERATED` with the contradiction in
   `secondary_findings`; `CONFLICT` -> `UNVERIFIED` with a conflict note.
3. `AUTHENTIC` requires every `time`, `place` and `event` claim `SUPPORTED`; `source`/`other`
   claims do not block it (invariant I10). Since ADR-0008 at least one such claim is required.
4. Confidence: `high` needs two distinct canonical origins (or a C2PA tag) among the deciding
   gate items and |score| >= 2T; `medium` otherwise when the gate holds; `none` for `UNVERIFIED`.
5. `UNVERIFIED` reports always contain at least one "missing" note.
6. Same board and tags always give an identical `VerdictReport` (sorted lists, stable order).
7. Gate items (I11): the ADR-0007 board (three `observed` items from three origins contradicting
   C1, each carrying `EARLIER_COPY`, score −3.30) gives `UNVERIFIED` with a note; the same file
   as one `computed` item gives `OUT_OF_CONTEXT`. For every gate, the tag on an item of a weak
   kind, of another target or of the other direction does not satisfy it. A `C2PA_AI` tag on a
   `read` item for any target still triggers `CONFLICT` with a `C2PA_CAPTURE` gate item.

## Out of scope

CLI output and violation checks (M1-06).

## Decisions

1. **Tags come only from the `tags` argument.** Stored `gate_tags` are ignored; an item missing
   from `tags` has none, IDs not on the board are ignored (`derive_verdict` docstring).
2. **`GateUse` gains `target`** (an `OUT_OF_CONTEXT` verdict can rest on several claims, and
   `AUTHENTIC` lists the `C2PA_CAPTURE` gates of its claims) **and `corroborated_by`** (for
   `META_AI`: the other supporting gate items in a group other than a `META_AI` item's).
   Deviation from the Interface; docstring of `GateUse`.
3. **`META_AI` corroboration** (8.1 step 2): satisfied when the supporting gate items for
   `H:ai_generated` (computed/read, section 8.0) form at least two groups (section 5 key:
   canonical origin, family-or-kind) and one of them carries `META_AI`. Two `META_AI` items in
   two groups corroborate each other. Implemented literally: one intake output cited twice under
   two invented families would also pass; that is the M2-00 family check (M1-04 follow-up,
   strict `xfail` `test_invented_families_do_not_multiply_one_computed_output`), not a change
   of this rule.
4. **"Supporting groups of kind computed/read" from two origins** (8.2) is read as "supporting
   gate items from two distinct canonical origins": groups split by origin, and a group's
   `kind` field (its strongest item) can be `detector` while it holds a `computed` item.
5. **Confidence (8.4).** The items that satisfy a gate are the tag carriers in
   `deciding_gates` plus `META_AI`'s corroborating items; "a C2PA tag" is `C2PA_CAPTURE` or
   `C2PA_AI` among the deciding tags. Deciding score: the hypothesis score for
   `AI_GENERATED`/`MANIPULATED`; for `OUT_OF_CONTEXT` each contradicted claim is rated on its
   own and the best rating wins (one contradiction decides); for `AUTHENTIC` the lowest of
   score(H:authentic) and the time/place/event claim scores; its deciding gate items are those
   of the `H:authentic` gate and the claims' `C2PA_CAPTURE` gates (reviewer: AC4 counts every
   deciding gate item).
6. **Secondary findings**: every status condition that holds but did not decide (the
   `AI_GENERATED`, `MANIPULATED` or `AUTHENTIC_CAPTURE` condition, contradicted claims), also
   under `CONFLICT`, in the form `C2 CONTRADICTED by EARLIER_COPY (E4)` /
   `H:manipulated meets MANIPULATED by LOCAL_EDIT (E3)`.
7. **Notes** carry a prefix: `conflict:`, `not counted:`, `missing:`. `not counted:` covers a
   tag on a weak-kind item, on a gate item where that tag decides nothing (wrong target or
   direction, `C2PA_CAPTURE` on an event claim), or for a target not on the board; items with
   the same reason share a note. `NEAR_DUP` gets no note: no gate uses it anywhere.
8. **"Closest" verdicts for `missing:` notes**: relevant scores are score(H:ai_generated),
   score(H:manipulated), the most negative claim score negated, and the lowest of
   score(H:authentic) and the time/place/event claim scores. All verdicts at the highest
   relevant score report every condition they miss, in precedence order. Under `CONFLICT` a
   `missing:` note always asks for the conflict to be resolved.
9. **Thresholds are decided on exact likelihood ratios** (`board_rules.likelihood_ratios`):
   score >= T is a ratio >= 10, score <= -T a ratio <= 1/10, |score| >= 2T a ratio >= 100 or
   <= 1/100, with strengths taken as the exact values of the stored floats. The evidence-auditor
   showed that the float score (a sum of rounded logarithms) misses a ratio of exactly 10
   (strengths 2 and 5) and reaches T with a ratio just below 10 (7.3 × 1.36986301369863).
   `TargetScore.score` stays the displayed value; `missing:` notes show the score and the ratio.
   This supersedes the M1-04 follow-up "use `TargetScore.score` for thresholds". A ratio
   that 10 digits would round onto a threshold it misses prints as "just below 10" (second
   auditor pass).

## Outcome

`irr_common/board_rules.py` gains `derive_verdict` (sections 8.0-8.4 with ADR-0007),
`VerdictReport`, `GateUse` and `likelihood_ratios` (exact ratios for every threshold
comparison; `score_targets` shares its grouping). Tests: `tests/test_board_verdict.py` (by AC,
tags computed by an `irr.test/1` predicate) and `tests/adversarial/test_board_verdict_attacks.py`
(evidence-auditor). Deviations: `GateUse` gains `target` and `corroborated_by` (Decision 2);
thresholds compare exact ratios instead of `TargetScore.score` (Decision 9).

## Follow-ups

- (M2-00 [ARCH]) Unsigned `META_AI` with a corroborating group gives `AI_GENERATED` (even
  `high`) over a `C2PA_CAPTURE` gate item for `H:authentic`, because 8.1 step 1 only makes
  `C2PA_AI`/`ORIGIN_AI` conflict with a capture. Decide whether that is a `CONFLICT` or blocks
  `AI_GENERATED`. Strict `xfail`
  `test_unsigned_ai_metadata_does_not_override_a_signed_capture_manifest`.
  → Decided 2026-10-27: `CONFLICT` (ADR-0008); the test passes.
- (M1-08 [ARCH]) 8.3 step 5 holds vacuously without time, place or event claims: one
  `C2PA_CAPTURE` item gives `AUTHENTIC` with the claimed context untested. Strict `xfail`
  `test_authentic_needs_a_checked_context_claim`.
  → Decided 2026-10-27: `AUTHENTIC` needs at least one context claim (ADR-0008); the test
  passes.
- (M2-00) The `C2PA_CAPTURE` predicate must check the manifest's capture time or place
  against the claim's value, since 8.2 lets that tag alone make a time or place claim
  `SUPPORTED`.

- (M1-08, [ARCH] question) An item of strength 1.0 contributes ln 1 = 0 to a score but still
  supplies the second origin for `SUPPORTED`, the `META_AI` corroboration and the second
  origin for `high` confidence (literal reading of 8.1, 8.2, 8.4; locked in by
  `test_ai_generated_meta_ai_with_another_group`). Decide whether a group must contribute more
  than 0 (or some minimum) to count as an origin. The same applies to the tag carrier itself: a
  computed `EARLIER_COPY` item of strength 1.0 plus three observed items (−3.30) gives
  `OUT_OF_CONTEXT` with all the weight from observed items.
  → Decided 2026-10-27: gate items need a strength above 1 (ADR-0008).
