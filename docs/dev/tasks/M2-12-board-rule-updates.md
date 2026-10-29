# M2-12: Board rules for the first predicates (predicate errors, conflict scope, META_AI corroboration, pointers)

- Status: done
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

- **Predicate errors reach `derive_verdict` through `CheckResult.predicate_errors`** (a
  property: the IDs of the `PREDICATE_ERROR` warnings), not a third element of
  `check_board`'s return tuple, so the ten callers that unpack `(result, tags)` stay as they are.
- **Untraced notes are not predicate errors** (M2-11 follow-up). `GateEvaluation` now carries
  predicate errors in `warnings` and the notes for an envelope of another run or one that is not
  a traced output in a new `notes` field; `check` reports the notes as the new warning
  `UNTRACED_ENVELOPE`. Otherwise a `read` item quoting an injected or untraced envelope would
  force `UNVERIFIED` while its tags are known to be none. A pointer that no longer resolves stays
  a predicate error (its tags are unknown; `POINTER_UNRESOLVED` stops the verdict anyway).
  `test_read_item_quoting_an_unrecorded_envelope_is_accepted_without_tags` now expects
  `UNTRACED_ENVELOPE`.
- **What the board would say** under a predicate error: the usual secondary findings (statuses
  that hold but did not decide) plus one finding naming the verdict the computed tags alone would
  give, with its confidence and gates (`the computed tags alone give AUTHENTIC (medium
  confidence) by ...; the gate tags of E3 are unknown`). The `missing:` notes start with
  "every verdict needs the predicate errors fixed", like a conflict's. Predicate-error IDs not on
  the board are ignored, as tags for unknown IDs are.
- **`META_AI` corroboration, literal reading of ADR-0013 section 7:** the corroborating item's
  canonical origin must differ from that of *every* `META_AI` item, so two `META_AI` items of two
  origins no longer corroborate each other (`test_two_meta_ai_items_need_a_third_origin`). In
  production only `irr.intake/1` yields `META_AI`, all with origin `subject`, so this changes
  test-schema boards only and can only withhold a verdict.
- **Pointer rule** before the run-ID and tracing checks: a pointer outside `/result` gives no
  tags and no note at all, whatever the envelope (ADR-0013 section 5, "no tags and no warning").
- **Conflict note wording:** "are shown by the cited evidence" (was "by computed or read
  evidence"); `not counted:` notes on weak items with a conflict tag now say "(it still counts
  for the conflict check)".
- **EVIDENCE-RULES section 9** also states that hand-deleted evidence or merges are not detected
  (the optional B-042 clause) and lists the two new warnings.

## Outcome

- Status: done. The maintainer approved the `docs/EVIDENCE-RULES.md` changes (sections 4, 7,
  8.0, 8.1, 8.3, 9, 10), including the warning `UNTRACED_ENVELOPE` and the "every `META_AI`
  item" reading of the corroboration rule, on 2026-10-29 (PR #46).
- `derive_verdict(board, tags, predicate_errors)` with 8.3 step 0; conflict check over every
  item; `META_AI` corroborated from another canonical origin; pointer rule for all schemas;
  `CheckResult.predicate_errors`; warning `UNTRACED_ENVELOPE`; `GATES_CHANGED` names a skill
  update and the remedy. `board.py verdict` passes the errors on.
- Docs: EVIDENCE-RULES, ADR-0007 line, walkthrough Q6/Q9/Q10 and regenerated demo output,
  TESTING (I1-I12), ARCHITECTURE inventory.
- Tests: `tests/test_board_verdict.py`, `tests/test_board_invariants.py` (I1 and I11 follow the
  wider conflict check; I12 new), `tests/test_board_gates.py` (pointer rule),
  `tests/test_board_cli_check_verdict.py` (AC1 end to end, AC6, untraced note),
  `tests/test_board_traced_outputs.py`; the B-018 strict xfail passes.
- Reviewer: approve, no blocking findings; the doc and docstring nits were fixed.
- Evidence auditor (`tests/adversarial/test_board_m2_12_attacks.py`): two successful attacks,
  both fixed in `board_gates.py`. A `frozenset` subclass hiding a plain-string tag from iteration
  passed `_is_tag_set` (now exact types only). A predicate raising a `BaseException` such as
  `asyncio.CancelledError` crashed `check` (now every exception but `KeyboardInterrupt` is a
  predicate error). Three findings allowed by the rules as written are strict xfails (see
  Follow-ups). The pointer, conflict, subject-only corroboration and I12 attacks held.

## Follow-ups

- [ARCH] (M3-00) An upstream re-run can turn a predicate error into `UNTRACED_ENVELOPE`: a `read`
  item quoting an output traced through an intermediate output has a predicate error since it
  was added; re-running the intermediate script breaks the trace, the tags become "known none"
  (stored and recomputed both empty, so no `GATES_CHANGED`) and the verdict is released. Strict
  xfail `test_upstream_rerun_turns_a_predicate_error_into_an_untraced_note`. Option: a predicate
  error, or an untraced note on an item whose output traced when it was added, stays blocking
  until a new run.
- [ARCH] (M3-00, with B-013 and B-027) `META_AI` corroboration accepts any other origin, also
  `agent` (a `read` item quoting a note the agent wrote) and an origin typed on a copy of the
  intake envelope wrapped in another `.json` (no `cited_schema`). ADR-0013 section 7 names "a
  page, account or service". Strict xfails
  `test_meta_ai_corroborated_by_the_agents_own_note` and
  `test_meta_ai_corroborated_by_a_wrapped_copy_of_the_intake_envelope`. Option: corroboration
  needs an attributable source (a traced fetch output, B-027), or excludes origin `agent`.
- (any) An envelope with a UTF-8 BOM or under a non-`.json` name yields no tags and no
  `UNTRACED_ENVELOPE` note; warnings only, the verdict is unaffected (auditor).
