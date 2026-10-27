# M1-07: Invariant and adversarial test suite

- Status: ready
- Tags: none
- Depends on: M1-06
- Read first: `docs/EVIDENCE-RULES.md` (section 10), `.claude/agents/evidence-auditor.md`

## Goal

Every invariant of the evidence rules is protected by property-based tests, and an adversarial
review has tried to break the board.

## Deliverables

- `tests/test_board_invariants.py`: one Hypothesis property test per invariant I1-I11, using
  generated boards (claims, evidence of all kinds, origins, merges, test-schema files with and
  without gate tags; weak-kind items carrying tags included, ADR-0007; items of strength 1
  carrying tags and boards without time, place or event claims included, ADR-0008)
- `tests/adversarial/` populated by the `evidence-auditor` subagent
- Fixes to board code for any broken invariant (rules themselves unchanged)

## Acceptance criteria

1. Each invariant I1-I11 has a named property test (`test_I1_...` to `test_I11_...`) with at least
   200 examples (`@settings(max_examples=200)`), deterministic via a fixed database/seed in CI.
2. The `evidence-auditor` subagent has run; its report is summarised under "Outcome" with the
   list of attacks tried; all its tests pass after fixes.
3. Line coverage of `irr_common/board*` and `scripts/board.py` is at least 95%.
4. The full suite still runs in under 60 seconds.

## Out of scope

Changing `docs/EVIDENCE-RULES.md`. If an invariant seems wrong, stop and raise it with the maintainer
as an `[ARCH]` question.

## Decisions

## Outcome

## Follow-ups
