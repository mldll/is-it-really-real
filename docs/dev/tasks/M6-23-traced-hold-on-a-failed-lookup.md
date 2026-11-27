# M6-23: A failed lookup never removes the capture side of a conflict (ADR-0030 section 13)

- Status: done
- Tags: none (rule decided by the maintainer on 2026-11-27, option (a), after PR #161; a maintainer-role session
  may merge when every EVIDENCE-RULES edit maps to ADR-0030 section 13, `docs/dev/WORKFLOW.md`, "Merge policy")
- Depends on: M6-21
- Read first: ADR-0030 sections 10 and 13; ADR-0023 (B-138 a, b); EVIDENCE-RULES section 7 (`ORIGIN_TRACED`,
  `ORIGIN_AI`, `NEAR_LIMIT_HOLD` rows, "Rows near a limit"), 8.1 steps 1-2 (the conflict pairs, "Every latest
  timeline of the run"), section 9 (I14c, I14e); `scripts/irr_common/gates/firstseen.py` (`_earliest_tags`,
  `_withholds_origin_traced`, `_whole_unavailable`, `_unavailable_holds_ai`), `scripts/irr_common/board_gates.py`
  (`GateTag`), `scripts/irr_common/board_rules.py` (8.1 step 1 pairs), `scripts/irr_common/board_timeline.py`,
  `scripts/irr_common/report_text.py` (`TAG_NEVER_A_GATE`, `NEAR_LIMIT_HOLD_LOOKUP`, the conflict note's reason
  texts); `tests/adversarial/test_board_m6_21_attacks.py` (the strict xfail)

## Goal

Close B-250: a failed archive lookup that withholds `ORIGIN_TRACED` (B-138 a) must not remove the capture side of a
conflict. Use case: a credited first publication (M1) cited at `/result/earliest` conflicts with the subject's
`META_AI` (`CONFLICT`); when M1's lookup fails, `META_AI` and one outside page give `AI_GENERATED`. With a new
capture-side hold, `TRACED_HOLD`, the board stays `CONFLICT`, and I14e's first sentence ("An archive lookup that
failed never makes `AI_GENERATED` easier to reach") holds for every AI tag, not only `ORIGIN_AI`.

## Deliverables

- `board_gates.GateTag.TRACED_HOLD`, never a gate (as `NEAR_LIMIT_HOLD`): no verdict, no gate, no origin role.
- `gates/firstseen.py`: `TRACED_HOLD` where ADR-0030 section 13 places it:
  1. at `/result/earliest` when the earliest copy meets every `ORIGIN_TRACED` condition and only the failed-lookup
     clause of B-138 a withholds it;
  2. at `/result/earliest` and at `/result/candidates/<i>` when a whole-subject candidate whose lookup failed
     carries an attribution and would meet the `ORIGIN_TRACED` conditions as the earliest copy apart from those its
     unknown date decides (page basis `engine` or `listed`, no AI statement, not `mirrored`, not flagged, no video
     subject).
  Module docstring and the new helpers' docstrings say what the tag means and does not mean.
- `board_rules.py` (8.1 step 1): `TRACED_HOLD` on a cited item forms the pairs `ORIGIN_TRACED` forms, and also
  pairs with `NEAR_LIMIT_HOLD`; it is not read from uncited timelines (`board_timeline.py` unchanged: the uncited
  reading stays conflict-side). The conflict note gives it a reason text (a credited copy whose archive lookup
  failed may be the first publication).
- EVIDENCE-RULES: a `TRACED_HOLD` row in section 7; the 8.1 step 1 pair table and its sentence; "Rows near a limit"
  if it lists the holds; I14e amended or a new invariant so that it states the capture side too; every edit mapped
  to ADR-0030 section 13 in the PR body. Claude writes the wording (merge policy since 2026-11-26).
- Report: `TAG_NEVER_A_GATE["TRACED_HOLD"]`, and the `NEAR_LIMIT_HOLD_LOOKUP`-style reason (run `firstseen.py`
  again when the archive can be reached) on a row whose cited timeline has a failed lookup.
- `references/reading-results.md` (holds), `references/evidence-for-agents.md` if it lists conflict pairs,
  `docs/ARCHITECTURE.md` (the `gates/firstseen.py` line).
- The strict xfail `test_i14e_a_failed_credited_first_copy_turns_conflict_into_ai_generated` passes as a plain test
  (xfail marker removed); B-250 ticked with the merged rule as pointer.

## Acceptance criteria

1. The use case: M1 (whole, `unavailable`, credited, page basis `engine`) and M2 (whole, found, an AI statement or
   none), the earliest copy cited for `H:authentic`, the subject's `META_AI` and an outside page saying AI:
   `CONFLICT`, as with M1's lookup answered; the conflict note names `TRACED_HOLD` against `META_AI`.
2. M1 the only candidate (no earliest copy): an item citing `/result/candidates/<i>` of M1 carries `TRACED_HOLD`
   and the board above is `CONFLICT`.
3. Placement 1: a credited dated earliest copy beside an `unavailable` `edited` row, overlay row or whole-subject
   row gives `TRACED_HOLD` (not `ORIGIN_TRACED`); beside a dated earlier `edited` row (B-138 b, no outage), a
   mirrored earliest copy, a page-less one or a video subject, it gives neither.
4. Section 10's use case without `META_AI` (M2 says AI and holds, M1 failed and credited), the earliest copy cited:
   `CONFLICT` (`TRACED_HOLD` against `NEAR_LIMIT_HOLD`), never `AI_GENERATED`.
5. `TRACED_HOLD` satisfies no gate: with two outside pages for `H:authentic` and the claim, no
   `AUTHENTIC_CAPTURE`; a timeline that only shows it, uncited, changes no verdict.
6. Without any `unavailable` candidate every tag and verdict is unchanged (the existing suites pass; a property test
   against the predicate with the new placements switched off).
7. I14e as a before/after property over generated records and boards (AI tag `ORIGIN_AI`, `META_AI` or
   `WATERMARK_AI`; the earliest copy cited or not): making a whole-subject, `edited` or overlay candidate
   `unavailable` never moves the verdict to `AI_GENERATED` (the auditor's 126-shape property passes without
   exception).
8. The `evidence-auditor` subagent run; offline only.

## Out of scope

Reading capture-side tags of uncited timelines; retrying failed lookups in `firstseen.py`; B-138 b (a dated earlier
`edited` row is a known order, not an outage).

## Decisions

- The maintainer confirmed on 2026-11-27 (after PR #162) that `TRACED_HOLD` pairs with `NEAR_LIMIT_HOLD` (ADR-0030
  section 13), and that M6-23 lands before M6-12.
- `GateTag.TRACED_HOLD` is defined in `board_model.py` (re-exported by `board_gates`, which the spec names); it sits after `NEAR_LIMIT_HOLD` in the enum and in the EVIDENCE-RULES section 7 table
  (`test_gate_tags_are_exactly_the_rules_table`). `gates/firstseen.py` splits `_withholds_origin_traced` into
  `_order_withholds` (B-138 b, video) and `_outage_withholds` (B-138 a); `_traced_held` places the tag;
  `_could_trace` lists the conditions placement 2 needs. A failed `different` row flagged near a limit is
  whole-subject for `may_be_earliest` but flagged, so it never gives the hold.
- 8.1 step 1: one new entry in `board_rules._CONFLICT_PAIRS` (`TRACED_HOLD` against the AI tags and
  `NEAR_LIMIT_HOLD`); `UNCITED_CONFLICT_TAGS` unchanged, so an uncited record's `TRACED_HOLD` is not read.
- Report: `TAG_NEVER_A_GATE["TRACED_HOLD"]` already says to run `firstseen.py` again (the tag only comes from a
  failed lookup). `references/evidence-for-agents.md` now says the capture side counts only on a cited item and to
  cite a credited copy's own row when there is no earliest copy.
- Tests changed because section 13 changes what they pin (the hold beside a failed credited copy): exact tag sets
  now include `TRACED_HOLD` in `tests/test_board_timeline.py::test_origin_traced_rows` (the three
  `unavailable-*` cases), `tests/adversarial/test_board_m3_13_attacks.py` (both cases),
  `tests/adversarial/test_board_m5_05_attacks.py` (`credited-earliest`, and
  `test_a5_the_hold_satisfies_no_capture_gate`, now `CONFLICT` from the two holds on one item, still no gate),
  `tests/test_board_outage_origin_ai.py` (the `credit` cases: `CONFLICT`, verdict `UNVERIFIED` as before), and
  `tests/adversarial/test_board_m6_21_attacks.py` (the gate-level shapes with a credited failed row; the strict
  xfail is now a plain test, and the 126-shape I14e property holds with no exemption, citing a credited row when
  there is no earliest copy). `tests/test_board_invariants.py`'s written-out 8.1 step 1 oracle gained the new
  pair.
- The AC7 property cites the same credited copy before and after the outage (the earliest copy; without one, the
  credited row whose lookup failed). A random run found that citing another credited row instead (a partial crop
  that could never trace) leaves no hold, so `META_AI` and an outside page give `AI_GENERATED`: the stated cost
  of section 13 (the capture side counts only where the agent cites it, as for an uncited `ORIGIN_TRACED`), not a
  new path; `references/evidence-for-agents.md` tells the agent to cite the credited copy's own row.
- Reviewer: the AC6 property no longer patches `_traced_held` (equal by construction); it asserts that no pointer
  shows `TRACED_HOLD` without a failed lookup. The B-138 b guard of placement 1 has its own case
  (`earlier-edited-and-an-outage`).

## Outcome

`GateTag.TRACED_HOLD` (never a gate) shows where a failed archive lookup withholds or may withhold `ORIGIN_TRACED`:
placement 1 at `/result/earliest` (only B-138 a's failed-lookup clause withholds the credited earliest copy's tag)
and placement 2 at `/result/earliest` and the candidate's own row (a credited whole-subject candidate that could
trace has a failed lookup) (`gates/firstseen._traced_held`). 8.1 step 1 reads it on cited items with the pairs of
`ORIGIN_TRACED`, `NEAR_LIMIT_HOLD` included (`board_rules._CONFLICT_PAIRS`). EVIDENCE-RULES (section 7 row, 8.1
step 1, I14e), the report's tag reason, `references/reading-results.md`, `references/evidence-for-agents.md` and
`ARCHITECTURE.md` follow. The M6-21 strict xfail is a plain test, and the I14e shape property holds with no
exemption. Tests: `tests/test_board_traced_hold.py`, `tests/adversarial/test_board_m6_23_attacks.py` (74 hold, 3
strict xfails for two questions, see Follow-ups). No deviation from the spec.

## Follow-ups

- B-251 (evidence-auditor, rule gap) `TRACED_HOLD` pairs with every `NEAR_LIMIT_HOLD`, also an edit-side one (an
  `edited` row of unknown order, ADR-0028 Q6), while section 13 reasons that the hold there stands for a withheld
  `ORIGIN_AI` and `ORIGIN_TRACED` does not pair with `LOCAL_EDIT`. A credited earliest copy beside a failed `edited`
  row, cited, with an independent `LOCAL_EDIT`, gives `CONFLICT` (note: "an AI tag says...") where it gave
  `MANIPULATED`; it only lowers. Strict xfail
  `test_rule_gap_an_edited_rows_outage_turns_manipulated_into_an_ai_conflict`.
- B-252 (evidence-auditor, [ARCH]) When the outage leaves no earliest copy (a lone credited copy, or remaining copies
  that tie), a citation of `/result/earliest` is refused without naming the failed credited row, and the uncited
  row's `TRACED_HOLD` is not read: `META_AI` and an outside page give `AI_GENERATED` unless the agent cites the row.
  Options: a refusal hint naming the row, or reading an uncited `TRACED_HOLD` at such a row when the record has no
  earliest copy. Strict xfail `test_arch_an_outage_that_leaves_no_earliest_copy_drops_the_cited_capture_side`.
- Not attacked (auditor): a `TRACED_HOLD` from a partial timeline (B-099; by reading, the partial filter removes only
  `ORIGIN_TRACED`, `ORIGIN_AI`, `LOCAL_EDIT`), and boards saved before M6-23 (`GATES_CHANGED` expected).
