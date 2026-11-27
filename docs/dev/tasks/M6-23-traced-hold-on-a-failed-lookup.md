# M6-23: A failed lookup never removes the capture side of a conflict (ADR-0030 section 13)

- Status: ready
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

## Outcome

## Follow-ups
