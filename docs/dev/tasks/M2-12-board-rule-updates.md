# M2-12: Board rules for the first predicates (predicate errors, conflict scope, META_AI corroboration, pointers)

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer approves)
- Depends on: M2-11, M2-00 (ADR-0012 and ADR-0013 accepted)
- Read first: `docs/decisions/0012-predicate-errors-unverified.md`,
  `docs/decisions/0013-c2pa-and-metadata-gates.md` (sections 5-8), `docs/EVIDENCE-RULES.md`
  (sections 4, 7, 8, 9, 10), `docs/BOARD-WALKTHROUGH.md` (Q9, Q10),
  `irr_common/board_rules.py`, `irr_common/board_check.py`, `irr_common/board_gates.py`

## Goal

Before the first production predicate lands, the board rules handle what real predicates make
possible: a failing predicate turns the verdict into `UNVERIFIED` (B-020), the conflict check
reads items of every kind (B-018), `META_AI` needs corroboration from another origin (B-038),
tags come only from pointers inside `/result` (B-016), `GATES_CHANGED` explains a skill
version change (B-035), and the rules text matches the code (B-042).

## Deliverables

- `irr_common/board_rules.py`: `derive_verdict(board, tags, predicate_errors=frozenset())`;
  step 0 of 8.3 (any predicate error → `UNVERIFIED`, confidence `none`, statuses still derived,
  integrity and claim findings as secondary findings, one `predicate error:` note per item);
  conflict check over every item (8.0 exception widened); `META_AI` corroboration from another
  canonical origin (8.1 step 2).
- `irr_common/board_check.py`: `check_board` returns the IDs with predicate errors (from the
  `PREDICATE_ERROR` warnings) alongside the tags; `board.py verdict` passes them on. The
  `GATES_CHANGED` message adds: "if the skill was updated during this run, predicates or their
  data changed; start a new run".
- `irr_common/board_gates.py`: a pointer that is not None, `/result` or under `/result/` yields
  no tags and no warning (all schemas).
- `docs/EVIDENCE-RULES.md`: 8.0 exception (every kind), 8.1 steps 1-2, 8.3 step 0, section 7
  (pointer rule; predicates see the target claim's value, `GateContext.claim_value`, not the
  board's claims: B-042), section 4 (quotes come from `.txt` or `.json` only; `.html` and `.md`
  are refused; `fetch.py` stores visible text as `.txt`: B-042), section 9 (predicate errors
  make the verdict `UNVERIFIED`; one skill version per run), section 10 (new invariant I12;
  I11 reworded for the conflict exception). Optionally, the section 9 rationale on hand-deleted
  evidence (B-042, last clause).
- `docs/decisions/0007-gate-items-and-tag-inputs.md`: one line under "Decision" noting that
  ADR-0012/0013 extend it (the "board's claims" wording is superseded by `claim_value`).
- `docs/BOARD-WALKTHROUGH.md`: Q10 decision updated to "decided in ADR-0013"; regenerate the
  demo output if any scenario changes (`tests/test_board_demo.py` keeps it in sync).
- Tests: `tests/test_board_verdict.py`, `tests/test_board_invariants.py` (I12),
  `tests/adversarial/` (the B-018 strict xfail becomes a passing test).

## Acceptance criteria

1. A board where a `META_AI` item's predicate raises (test predicate) and which would otherwise
   be `AUTHENTIC` yields `UNVERIFIED`, confidence `none`, `integrity` as derived, a
   `predicate error: E<n> ...` note, and the AUTHENTIC findings as secondary findings; `check`
   exits 0 and `verdict` writes the file (B-020).
2. Property test I12: on generated boards with at least one predicate error the verdict is
   `UNVERIFIED`.
3. `C2PA_CAPTURE` and `META_AI` on `observed` or `detector` items (any target, direction,
   strength) yield integrity `CONFLICT` (former strict xfail
   `test_signed_capture_and_ai_metadata_stop_the_verdict_whatever_kind_cites_them`).
4. `META_AI` from origin `subject` plus a supporting `read` item from origin `subject` (same or
   other file, other group) is not `AI_GENERATED`; with the corroborating item from
   `domain:example.com` it is (B-038).
5. Pointers `/params`, `""` and `/inputs/0` on a tagging test envelope yield no tags and no
   warning; `/result` and `/result/x` yield tags (B-016).
6. The `GATES_CHANGED` message names a skill update as a possible cause (B-035).
7. Invariants I1-I11 keep holding; the walkthrough demo test passes.
8. `evidence-auditor` run; successful attacks become tests.

## Out of scope

Production predicates (M2-07). Ledger enforcement (M2-11). B-019 (strength margin, M6-05).

## Decisions

## Outcome

## Follow-ups
