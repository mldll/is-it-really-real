# M3-10: Board rules for the provenance tags (conflict pair, `ORIGIN_AI` corroboration)

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer
  approves it)
- Depends on: M3-09
- Read first: `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (sections 3, 4),
  `docs/EVIDENCE-RULES.md` (sections 7, 8.1, 10), `irr_common/board_rules.py`,
  `tests/test_board_verdict.py`, `tests/test_board_invariants.py`

## Goal

The verdict rules that use the M3 tags, before their predicates exist (M3-06), so the
predicates land on final rules (the order M2-12 → M2-07 followed in M2):

- `ORIGIN_TRACED` together with `C2PA_AI`, `ORIGIN_AI` or `META_AI` on any items is `CONFLICT`
  (backlog B-037), like `C2PA_CAPTURE` with them; and `C2PA_CAPTURE` together with `LOCAL_EDIT`
  is `CONFLICT` (the rest of B-049, ADR-0016 section 4).
- `ORIGIN_AI` decides `AI_GENERATED` only with corroboration from another outside canonical
  origin, under the same rule as `META_AI` (ADR-0016 section 3, ADR-0015 section 6).
- EVIDENCE-RULES section 7 rows for `NEAR_DUP`, `LOCAL_EDIT` (now from `irr.firstseen/1`),
  `EARLIER_COPY` (24 hours, time claims with a value only, B-043), `ORIGIN_TRACED` and
  `ORIGIN_AI` (no linked `read` item, B-015) state the conditions of ADR-0016 and drop
  "finalised in the milestone's `-00` spec"; walkthrough Q8 records the final 24 hours.

## Deliverables

- `irr_common/board_rules.py`: the conflict check reads `C2PA_CAPTURE` or `ORIGIN_TRACED`
  against `C2PA_AI`, `ORIGIN_AI`, `META_AI`, and `C2PA_CAPTURE` against `LOCAL_EDIT`; the
  conflict note names the pair;
  8.1 step 2 treats `ORIGIN_AI` like `META_AI` (each needs another supporting gate item with an
  outside canonical origin different from every `META_AI` and `ORIGIN_AI` item's).
- `docs/EVIDENCE-RULES.md` sections 7, 8.1 (steps 1, 2), 10 (I15: `ORIGIN_AI` without an outside
  corroboration never yields `AI_GENERATED`; I1 and I11 restated for the new pair);
  `docs/BOARD-WALKTHROUGH.md` (Q8 closed; Q10 extended to the second pair; demo output
  regenerated if a scenario changes).
- `scripts/dev/board_demo.py`: the stand-in predicates for M3 tags follow ADR-0016 (for example
  `LOCAL_EDIT` on the firstseen stand-in).
- Tests in `tests/test_board_verdict.py` (both pairs, every kind, corroboration cases) and
  `tests/test_board_invariants.py` (I15; the generator emits `ORIGIN_TRACED` and `ORIGIN_AI`).

## Interface

Conflict pairs (8.1 step 1, any items of any kind, target, direction and strength):

| Capture side | Against |
|---|---|
| `C2PA_CAPTURE` | `C2PA_AI`, `ORIGIN_AI`, `META_AI`, `LOCAL_EDIT` |
| `ORIGIN_TRACED` | `C2PA_AI`, `ORIGIN_AI`, `META_AI` |

Note text: `conflict: <capture tag> (E<n>) and <other tag> (E<m>) are shown by the cited
evidence; the verdict is UNVERIFIED until one is explained` (the existing wording, with the
pair's tags).

## Acceptance criteria

1. `ORIGIN_TRACED` on a supporting `H:authentic` item plus `META_AI` on any item → integrity
   `CONFLICT`, verdict `UNVERIFIED` with a note naming `ORIGIN_TRACED` and `META_AI`; the same
   with the AI tag on an `observed` or strength-1 item (8.0 exception).
2. `ORIGIN_AI` alone above `T` → integrity `UNKNOWN`, not `AI_GENERATED`; with a second
   supporting gate item of another outside origin → `AI_GENERATED`; with a second item of origin
   `agent`, `subject` or the `ORIGIN_AI` item's own origin → not.
3. `C2PA_AI` alone still decides `AI_GENERATED` (unchanged).
4. I15 holds on generated boards; I1-I14 still hold.
5. The section 7 table matches ADR-0016 word for word in conditions; a test pins the table's
   tag set to `GateTag` (as today).
6. `C2PA_CAPTURE` on any item plus `LOCAL_EDIT` on a supporting `H:manipulated` gate item above
   `T` → `CONFLICT`, not `MANIPULATED`.

## Out of scope

The predicates themselves (M3-06), `C2PA_AI_EDIT` in 8.1 step 3 (M3-11).

## Decisions

## Outcome

## Follow-ups
