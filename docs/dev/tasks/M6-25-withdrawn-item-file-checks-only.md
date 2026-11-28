# M6-25: A withdrawn item is checked only for its file (ADR-0031 section 1)

- Status: done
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

## Outcome

`board_check._check_evidence` checks a withdrawn item only for its file (`WITHDRAWN_FILE_CODES`, eight codes), plus
`GATES_CHANGED` when a stored tag is lost. The re-run instruction is in the `GATES_CHANGED` message, `SKILL.md`, the
agent reference and the `board.py` help. What a withdrawn item still contributes reads only checked values: the
hold's derived origin (`withdrawn_origins`), the spared test's recomputed tags without family, and no report
quote. Beyond the spec, four rounds of the evidence-auditor led to three maintainer decisions on 2026-11-28 (the
untraced-output codes, the lost-tag rule, the hold's unknown origin), now in ADR-0031 section 1. Tests:
`tests/test_board_withdrawn_checks.py`, `tests/adversarial/test_board_m6_25_attacks.py`.

## Follow-ups

- B-256 (the final audit): hand edits of a withdrawn spared contradiction's direction, target or pointer remove
  its capture side with no violation. The board equals one the CLI reaches, or a hand deletion of the item
  (section 9). The strict xfail
  `test_a_withdrawn_spared_contradictions_identity_fields_do_not_hide_the_conflict` pins it. The final audit was
  cut short by a usage limit after this finding.

- B-255 (the re-audit, C, pre-existing): an `inferred` or `observed` item carrying `NEAR_LIMIT_HOLD` withholds only
  `agent`, since `required_origin` gives those kinds `agent` first; the strict xfail
  `test_a_hold_withholds_its_files_origin_whatever_the_citing_kind` pins it. Backlogged by the maintainer on
  2026-11-28.

- A re-add under another family than the withdrawn item's is refused (`FAMILY_SPLIT` counts withdrawn
  items). Leaving withdrawn items out of `family_splits` would need a decision (ADR-0031 keeps board-level checks).

## Out of scope

Withdrawing an item twice or superseding it (still refused); board-level checks.

## Decisions

- **Two more kept codes** (decided by the maintainer on 2026-11-28, after the M6-25 audit, finding 3):
  `OUTPUT_UNTRACED` and `COMPUTED_NOT_OUTPUT`. A record that no longer traces to the subject, or is no
  envelope, yields no tags (B-093). The audit re-ran an upstream script onto the path of a withdrawn item's
  record's input: its `ORIGIN_AI` vanished and `CONFLICT` became `AUTHENTIC_CAPTURE` without a violation.
  ADR-0031 section 1 now lists both. The strict xfail
  `tests/adversarial/test_board_m6_25_attacks.py::test_an_upstream_re_run_does_not_empty_a_withdrawn_items_conflict_tags`
  is a plain test. A computed-source `FAMILY_UNDECLARED` stays dropped (it does not change the tags).
- **The report shows no quote of a withdrawn item** (the final audit, blocking). `QUOTE_MISSING` is dropped on a
  withdrawn item, but `report.py` offered every item's quote to `{{quote:E<n>}}` and printed it in the evidence
  table as untrusted page text. So a hand-edited quote put any words into the report past the wording check.
  `report.py` now offers no quote of a withdrawn item (`{{quote:E<n>}}` is refused as for an item without a quote),
  and `report_build` leaves its quote out of the evidence row. No rule changes: page text is shown only where
  `check` verified it. Test: `test_a_withdrawn_items_unchecked_quote_never_reaches_the_report_as_page_text`.
- **A lost tag keeps `GATES_CHANGED`** (decided by the maintainer on 2026-11-28, after the M6-25 re-audit, B). A
  withdrawn `inferred` (or `read`, `observed`, `detector`) item citing an output whose upstream input was re-run onto
  its path gets no tags (B-093), and only `GATES_CHANGED` caught it. A withdrawn item now keeps `GATES_CHANGED` when
  its recomputed tags lack a stored tag; the message says why and names a new run as the remedy. Gained tags (R8)
  still recover. ADR-0031 section 1 and EVIDENCE-RULES section 3 state it. Test (was a strict xfail):
  `test_an_upstream_re_run_does_not_empty_a_withdrawn_inferred_items_conflict_tags`.
- **The spared test differs between an active and a withdrawn item** (the final review, non-blocking).
  `evidence add` accepts a family on an `inferred`, `read` or `observed` item. Such an item of family `match` or
  `firstseen` contradicting a time claim with an intake record that signs a value outside it is not spared while
  active (clamp (1)), but is spared once withdrawn (no family), so withdrawing it can add a `CONFLICT`. This is
  stricter, not looser, and follows 8.1 step 1's text ("a contradicting item that clamp (2) spares"). The active
  path reads `clamp_reason is None`, an older divergence, unchanged here.
- **The spared test ignores a withdrawn item's family** (the re-audit, A, blocking). `strength_clamp` reads the
  family: `match` or `firstseen` on a time claim adds the `no_earlier_copy` clamp, which takes the capture side
  away. A withdrawn item's family is no longer checked, so the spared test gets a copy without it. The item is then
  spared at least as often, which only adds a conflict. Test:
  `test_a_withdrawn_spared_contradictions_family_does_not_hide_the_conflict`.
- **`withdrawn_origins` in ID order** (the re-audit, D): `check --json` sorts keys as text, so the run facts read
  back from it are ordered by ID number (`_by_number`), equal to `check_board`'s.
- **The spared test reads the recomputed tags** (the audit, finding 1, blocking). `spared_contradiction` read the
  stored `gate_tags` through `clamp_reason`. With `GATES_CHANGED` dropped for a withdrawn item, stored
  `C2PA_CAPTURE` hid its spared contradiction: `CONFLICT` became `OUT_OF_CONTEXT`. `_check_evidence` now passes a
  copy carrying the recomputed tags (equal to the stored ones for an active item without violations). Test:
  `test_a_withdrawn_spared_contradictions_stored_tags_do_not_hide_the_conflict`.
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
- **The hold of a withdrawn item withholds its derived origin** (reviewer, round 1, blocking). The verdict reads
  one stored field of a withdrawn item: the origin its `NEAR_LIMIT_HOLD` removes from `AI_GENERATED`'s
  two-origin corroboration (8.1 step 2, `board_rules._ai_generated`). With `ORIGIN_MISMATCH` dropped, a hand
  edit of that origin (or a skill update that changes its derivation) would move the hold and make
  `AI_GENERATED` reachable. `check_board` now returns each withdrawn item's derived origin
  (`CheckResult.withdrawn_origins`, `RunFacts.withdrawn_origins`), and the hold reads it (`_View.hold_origin`):
  - the origin `required_origin` derives;
  - the stored one where the agent chooses it (as for an active item);
  - None where none can be derived, and then no item counts among the two origins.

  This raises no violation and only lowers or keeps a verdict (confirmed by the maintainer on 2026-11-28, now in
  ADR-0031 section 1).
  EVIDENCE-RULES section 3 states it. Tests: `test_a_withdrawn_holds_edited_origin_moves_nothing` and
  `test_a_withdrawn_hold_whose_origin_cannot_be_derived_holds_every_origin`. Every other read of a withdrawn
  item in the verdict uses its recomputed tags (the conflict check, the shown `C2PA_AI_EDIT`), or its spared
  contradiction, which only adds a capture side.
- AC7's property: the active controls of AC4 (each rule family still raised on an active item), AC6's grid over a
  withdrawn item's counting fields, and the full suite unchanged apart from the two tests above.
- Tests: `tests/test_board_withdrawn_checks.py` (AC1 to AC8).
