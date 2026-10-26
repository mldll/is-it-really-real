# M1-05: Status and verdict derivation

- Status: ready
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
   claims do not block it (invariant I10).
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

## Outcome

## Follow-ups
