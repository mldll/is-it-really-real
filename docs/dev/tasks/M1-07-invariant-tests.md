# M1-07: Invariant and adversarial test suite

- Status: in-progress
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

- **I9 was broken in code; fixed.** Predicates received every claim on the board
  (`GateContext.claims`), so another claim's value could change an item's tags, contrary to I9
  ("only the cited file, the pointer and the target claim's value"). `evaluate_gate_bytes` now
  passes only the target claim (an empty mapping for a hypothesis); the field name stays, so
  predicates keep their interface. This matches section 7 ("the board's claims (for the target
  claim's value)"); the rules are unchanged. Found by `test_I9_...`; docstrings in
  `irr_common/board_gates.py` say so.
- **Determinism:** a Hypothesis profile `ci` (derandomised, no example database) is loaded in
  `tests/conftest.py` when `CI` is set, for every property test in the suite. Locally the
  default profile keeps exploring new examples. Documented in `docs/TESTING.md`.
- **One generator for all invariants:** a board starts from a template that meets one verdict
  (or none) and gets up to six random items; `test_generated_boards_reach_every_verdict`
  (Hypothesis `find`) proves every verdict is reached, so no property holds vacuously. Expected
  outcomes are written from the rules in the test (gate places, conflict tags, the 8.2
  conditions), not imported from `board_rules`.
- **Test-local readings of invariants:**
  - I3: copies of an existing item (same kind and family, an origin in the same merged set) at
    strengths up to the group's maximum change no score or ratio; above it they count as one
    item at their maximum; every group's contribution is at most ln of its maximum. Copies keep
    the base item's kind: a `computed` item joining a `detector` group of the same family moves
    weight out of the detector aggregate cap by design (`_split`), which can raise the score
    without the group exceeding its maximum.
  - I4: two ways. Reordering the board's lists (evidence, merges, claims, merges declared from
    the other side) gives a byte-identical report; adding the same items in another order (other
    IDs) gives the same verdict, statuses, scores and gates once IDs are renamed back.
  - I5: mutations are delete, append, flip one byte, truncate, replace by a directory, grow past
    the size limit (lowered to 64 KiB in the test so the file stays small), and replace by a
    symlink to an identical copy outside the run (skipped where symlinks cannot be created);
    each on any cited file of an item or an origin merge, after a clean `check`.
  - I6: random documents (`.txt`, `.md`, `.json` envelopes) with Unicode variants (fullwidth
    digits, curly quotes, dashes); quotes absent after normalisation are refused, including
    quotes found only in `params` or across two string values; quotes cut from the file as whole
    words are accepted (control).
  - I11: removing every tag that cannot satisfy a gate where it is (weak kind, strength 1, wrong
    target or direction), but keeping conflict tags on `computed`/`read` items, leaves verdict,
    confidence, integrity, statuses, scores, deciding gates and secondary findings unchanged.
- **Coverage tests** for intake refusals not reached before: an unreadable cited file
  (`os.open` failing) and a symlink loop (`tests/test_board_evidence.py`).

## Outcome

## Follow-ups
