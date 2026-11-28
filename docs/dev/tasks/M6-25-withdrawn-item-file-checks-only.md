# M6-25: A withdrawn item is checked only for its file (ADR-0031 section 1)

- Status: in-progress
- Tags: none. The rule was decided by the maintainer on 2026-11-28 (M6-12 F1). A maintainer-role session may merge
  when every EVIDENCE-RULES edit maps to ADR-0031 section 1 (`docs/dev/WORKFLOW.md`, "Merge policy").
- Depends on: M6-12 (results merged)
- Read first:
  - ADR-0031 section 1, and ADR-0030 sections 8 and 12;
  - EVIDENCE-RULES section 3 ("Withdrawn items"), 8.1 step 1 and section 9;
  - `scripts/irr_common/board_check.py` (`check_board`, `_check_evidence`, `_unclamped`, `spared_contradiction`);
  - `scripts/board.py` (`evidence withdraw`, the `STRENGTH_UNCLAMPED` and `GATES_CHANGED` hints);
  - the M6-12 runbook, "Projected verdicts (F1)".

## Goal

Make "withdraw it and add it again" recover a board whose item a rule change or a skill update made invalid.

Use case: in five tier-A copies of M6-12, the withdrawn M6-05 item kept its `STRENGTH_UNCLAMPED` violation
(keyless R2, keyless R3, keyed R3) or its `GATES_CHANGED` violation (both R8 runs), so `verdict` refused for good.
After this task, those five boards give their verdict directly.

## Deliverables

- `board_check._check_evidence`: on a withdrawn item, keep the file violations ADR-0031 section 1 lists:
  - `FILE_MISSING`, `FILE_OUTSIDE_RUN`, `FILE_CHANGED`;
  - `SCHEMA_CHANGED`, `BOARD_OUTPUT_CITED`;
  - `POINTER_UNRESOLVED`.

  Raise none of the counting violations:
  - `STRENGTH_UNCLAMPED`, `GATES_CHANGED`;
  - the origin rules, citation rules, detector rules, computed-source rules, `QUOTE_MISSING` and the item rule.

  The tags are still recomputed from the bytes and still feed the conflict check and the spared-contradiction
  list. Warnings are unchanged. Board-level checks (`TARGET_UNKNOWN`, `FAMILY_SPLIT`, merges) are unchanged. The
  docstrings say what a withdrawn item's check means and does not mean.
- `_unclamped` and `spared_contradiction` now also run for a withdrawn item that raises no file violation (today a
  counting violation skips them). A withdrawn item's spared contradiction still counts as the capture side in
  the conflict check, as a withdrawn item without violations already does today (ADR-0030 section 8: its tags
  count there). Pin this with a test.
- EVIDENCE-RULES, mapped to ADR-0031 section 1 in the PR body (Claude writes the wording):
  - section 3, "Withdrawn items": the checks a withdrawn item still raises;
  - section 9, "One skill version per run": the remedy is a new run or withdrawing the item and adding it again,
    and the one-version rule holds per active item;
  - section 9, `check`'s violation list: the remedies it names.
- ADR-0013 section 8: a pointer to ADR-0031 section 1 (amended remedy).
- `references/evidence-for-agents.md` (the `GATES_CHANGED` row, which says "start a new run", and withdraw and
  re-add) and the `board.py` hints of `GATES_CHANGED` and `STRENGTH_UNCLAMPED`. The `GATES_CHANGED` hint and the
  row give the re-run instruction of ADR-0031 section 1: run the script whose output the item cites again, onto a
  new path; withdraw the item; add it again, citing the new record. A new run stays the other remedy.

## Acceptance criteria

1. A board with an item at strength 20 that a clamp now limits to 2: the item withdrawn and the same item added
   at 2 gives no violation, and `verdict` gives the verdict of the board with the clamped item alone.
2. The same with stored gate tags that differ from the recomputed ones (the shape of R8's `GATES_CHANGED`, a
   skill update under the run): withdrawn, then added again, the new item stores the recomputed tags and the board
   gives its verdict.
3. A withdrawn item whose file changed, went missing or lies outside the run, whose schema changed, that cites a
   board output, or whose pointer no longer resolves still gives its violation (one test per code:
   `FILE_CHANGED`, `FILE_MISSING`, `FILE_OUTSIDE_RUN`, `SCHEMA_CHANGED`, `BOARD_OUTPUT_CITED`,
   `POINTER_UNRESOLVED`).
4. A withdrawn item raises none of the dropped families: one test per family (origin, citation, detector,
   computed-source, `QUOTE_MISSING`, the item rule), each with an active control that still raises it.
   `TARGET_UNKNOWN` and `FAMILY_SPLIT` still fire on a withdrawn item.
5. A withdrawn item's tags count in the conflict check as recomputed, never as stored. A withdrawn `ORIGIN_AI` item
   beside a cited `C2PA_CAPTURE` gives `CONFLICT` whether or not it would raise `STRENGTH_UNCLAMPED`. A withdrawn
   item whose stored tags differ feeds its recomputed tags. A timeline it cites still withholds `AUTHENTIC`.
6. A withdrawn item's spared contradiction counts as the capture side in the conflict check (a test), and no
   verdict becomes easier to reach (a before/after property).
7. No board without withdrawn items changes its check result or verdict: the existing suites pass unchanged, plus
   a property test over generated boards.
8. The `GATES_CHANGED` message names the three steps of the re-run instruction and a new run as the other remedy
   (a test on the message). AC2 has a variant that follows the instruction: the script runs again onto a new
   path, and the re-added item cites the new record.
9. The `evidence-auditor` subagent is run, and nothing blocking remains. Offline only.

## Follow-ups

- A re-add under another family than the withdrawn item's is refused (`FAMILY_SPLIT` counts withdrawn
  items). Leaving withdrawn items out of `family_splits` would need a decision (ADR-0031 keeps board-level checks).

## Out of scope

Withdrawing an item twice or superseding it (still refused); board-level checks.

## Decisions

- The kept codes are one set, `board_check.WITHDRAWN_FILE_CODES`, filtered by code after every check ran. So a
  `BOARD_OUTPUT_CITED` that `check_citation` raises (a file under `report/`) stays, as one that
  `check_board_output` raises does. Warnings of a withdrawn item stay (`PREDICATE_ERROR` keeps the verdict
  `UNVERIFIED` while its tags are unknown, the safe side, since they count in the conflict check).
- `_unclamped` never runs for a withdrawn item. `spared_contradiction` runs when no file violation remains, so a
  withdrawn spared contradiction with changed stored tags still counts as the capture side (AC6). Before, the
  counting violation skipped it, and the verdict was refused anyway.
- The `GATES_CHANGED` message names both remedies and the cited file: "run the script that wrote <file> again onto
  a new path (--out), withdraw E<n> and add it again citing the new record, or start a new run (ADR-0031 section
  1)". `STRENGTH_UNCLAMPED`'s message already said "withdraw it and add it again".
- `FAMILY_SPLIT` still counts withdrawn items (a board-level check, ADR-0031 section 1). An item whose family the
  rules no longer accept can therefore be added again only under the withdrawn item's family; under another one,
  `evidence add` refuses it. Follow-up below.
- Tests changed because ADR-0031 section 1 changes what they pin:
  - `tests/adversarial/test_board_m6_20_attacks.py::test_a_withdrawn_clamped_item_cannot_be_unclamped_by_hand`
    now asserts no violation and an unchanged verdict (the hand edit gains nothing), where it asserted
    `STRENGTH_UNCLAMPED`;
  - `tests/test_board_cli_check_verdict.py::test_predicate_error_after_add_is_gates_changed_naming_a_skill_update`
    has the new message ending.
- AC7's property: the active controls of AC4 (each rule family still raised on an active item), AC6's grid over a
  withdrawn item's counting fields, and the full suite unchanged apart from the two tests above.
- Tests: `tests/test_board_withdrawn_checks.py` (AC1 to AC8).
