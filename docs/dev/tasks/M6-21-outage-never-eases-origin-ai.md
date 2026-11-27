# M6-21: An archive outage never eases an AI verdict (ADR-0030 section 10)

- Status: done
- Tags: none (rule decided by the maintainer on 2026-11-25, option (a); wording R-9 approved word for word on
  2026-11-25: a maintainer-role session may merge when every EVIDENCE-RULES edit maps to ADR-0030 section 10,
  `docs/dev/WORKFLOW.md`, "Merge policy")
- Depends on: M6-14
- Read first: ADR-0030 section 10 and wording R-9; ADR-0025 amendment A5; ADR-0028 Q6; EVIDENCE-RULES section 7
  (`ORIGIN_AI`, `ORIGIN_TRACED`, `NEAR_LIMIT_HOLD` rows), 8.1 steps 1-2, section 9 (I14b-I14d);
  `scripts/irr_common/gates/firstseen.py` (`_earliest_tags`, `_withholds_origin_traced`, `_unavailable_holds_ai`),
  `scripts/irr_common/board_rules.py` (8.1 step 2 origins), `scripts/irr_common/report_text.py`

## Goal

Close the outage path the evidence-auditor found in M6-14: a whole-subject copy whose Wayback lookup failed lets a
later copy with an AI statement become the earliest copy and give `ORIGIN_AI`, so an outage can turn a real photo's
`ORIGIN_TRACED` into `AI_GENERATED` (ADR-0030 section 10, use case M1 agency credit / M2 repost saying "AI").

## Deliverables

- `gates/firstseen.py`: `/result/earliest` gives no `ORIGIN_AI` while a candidate with `may_be_earliest` is
  `unavailable`; it shows `NEAR_LIMIT_HOLD` instead when the earliest copy carries an AI statement. Module docstring
  and the `_unavailable_holds_ai` docstring follow.
- EVIDENCE-RULES: wording R-9 exactly (the `ORIGIN_AI` and `NEAR_LIMIT_HOLD` rows, invariant I14e).
- ADR-0025: an "amended by ADR-0030 section 10" note at amendment A5.
- `report_text.py`: the `NEAR_LIMIT_HOLD` description no longer says only "a row decided near a limit" (it also marks
  a copy of unknown order or a failed lookup); the verdict or report tells the person to run `firstseen.py` again
  once the archive answers when a hold comes from a failed lookup (reuse an existing note if one already says it).
- `references/reading-results.md` ("Rows near a limit", `NEAR_LIMIT_HOLD`): the new case in one clause.

## Acceptance criteria

1. The use case (gate level): candidates M1 (whole, `unavailable`, a credit) and M2 (whole, found, an AI statement):
   `/result/earliest` gives `NEAR_LIMIT_HOLD` and not `ORIGIN_AI`; with M1 found earlier, `ORIGIN_TRACED` as today.
2. The same with M1 carrying no statement: no `ORIGIN_AI`, `NEAR_LIMIT_HOLD`.
3. The use case (verdict level): a board citing M2's `ORIGIN_AI` item and a `read` quote of another domain saying
   the picture is AI: not `AI_GENERATED` (`UNKNOWN`), with the note; with the lookup succeeding (M1 earliest,
   credited): not `AI_GENERATED` either. A board whose AI rests on `C2PA_AI` is unchanged.
4. Without any `unavailable` whole-subject candidate, every tag and verdict is unchanged (the existing suites pass);
   an `unavailable` `edited` or `near_duplicate` candidate (not whole-subject) does not withhold `ORIGIN_AI`.
5. I14e as a property test over generated firstseen records: making a whole-subject candidate `unavailable` never
   adds `ORIGIN_AI` and never moves the verdict to `AI_GENERATED`.
6. EVIDENCE-RULES equals wording R-9; the `evidence-auditor` subagent run; offline only.

## Out of scope

`ORIGIN_TRACED` (already withheld, B-138 a); other gates' outage behaviour; retrying failed lookups inside
`firstseen.py`.

## Decisions

- Two existing tests encoded the A5 reading that R-9 replaces ("a failed AI copy beside a dated AI earliest
  copy keeps `ORIGIN_AI`"): `test_a5_a_dated_ai_earliest_copy_keeps_origin_ai_and_its_gate_role`
  (`tests/adversarial/test_board_m5_05_attacks.py`) and
  `test_a_dated_ai_earliest_copy_keeps_origin_ai_beside_an_unavailable_one`
  (`tests/test_board_uncited_timelines.py`). Both now assert `NEAR_LIMIT_HOLD` alone, as R-9 says ("never while a
  whole-subject candidate of the record ... is `unavailable`"); renamed accordingly.
- The withholding test reuses `firstseen_model.may_be_earliest` (`_whole`), the set R-9 lists. Only
  `archive_status: unavailable` counts as an outage; `none` and `digest_mismatch` are answers (as for A5).
- `_unavailable_holds_ai` covers both A5 and section 10 (one predicate for "a failed lookup where an AI
  statement may name the earliest copy"); the hold is added only where `ORIGIN_AI` is absent, as before. A flagged
  earliest copy with an AI statement also holds under section 10 (it held already through B-106 when flagged).
- Report: `TAG_NEVER_A_GATE["NEAR_LIMIT_HOLD"]` now reads "a row decided near a limit, a copy of unknown order or a
  failed archive lookup; ...". No existing note said "run `firstseen.py` again" for a hold (the one existing hint
  is for the `AUTHENTIC` time-claim note), so a new reason `NEAR_LIMIT_HOLD_LOOKUP` replaces it on an evidence row
  whose cited timeline has an `unavailable` candidate. An uncited holding timeline shows only in the conflict note,
  which has no per-timeline hint (unchanged).
- New tests: `tests/test_board_outage_origin_ai.py` (AC1-AC5; the verdict-level I14e property is marked `slow`, the
  gate-level one is not) and `test_m6_21_a_hold_from_a_failed_lookup_says_to_run_firstseen_again` in
  `tests/test_report.py`.

## Outcome

`gates/firstseen.py` gives no `ORIGIN_AI` at `/result/earliest` while a whole-subject candidate (`may_be_earliest`)
is `unavailable`, and shows `NEAR_LIMIT_HOLD` instead when the earliest copy carries an AI statement
(`_whole_unavailable`, `_unavailable_holds_ai`; docstrings follow). EVIDENCE-RULES carries wording R-9 exactly (the
two rows and I14e), ADR-0025 A5 notes the amendment, `ARCHITECTURE.md` and `references/reading-results.md` name the
case, and the report's hold reason names a failed lookup and, for a cited timeline with one, says to run
`firstseen.py` again. Tests: `tests/test_board_outage_origin_ai.py`, `tests/test_report.py`, and the auditor's
`tests/adversarial/test_board_m6_21_attacks.py` (one strict `[ARCH]` xfail, see Follow-ups). No deviation from the
spec.

## Follow-ups

- [ARCH] (evidence-auditor) I14e's first sentence ("An archive lookup that failed never makes `AI_GENERATED` easier
  to reach") is wider than its mechanism: a cited credited earliest copy (`ORIGIN_TRACED`) and `META_AI` of the
  subject give `CONFLICT`; when that copy's lookup fails, B-138 a withholds `ORIGIN_TRACED`, nothing holds it on the
  capture side, and `META_AI` plus an outside page give `AI_GENERATED` (section 10's own use case with `META_AI` in
  place of `ORIGIN_AI`; it needs the agent to cite the credited copy, since an uncited `ORIGIN_TRACED` never forms a
  conflict). Options: a capture-side hold for a withheld `ORIGIN_TRACED`, or narrowing I14e's first sentence to
  `ORIGIN_AI`. Strict xfail `test_i14e_a_failed_credited_first_copy_turns_conflict_into_ai_generated` in
  `tests/adversarial/test_board_m6_21_attacks.py`. Decided by the maintainer on 2026-11-27: option (a), a
  capture-side hold `TRACED_HOLD` (ADR-0030 section 13, B-250); task M6-23.
- (reviewer, non-blocking) The I14e property generators flag every `different` row (an unflagged `different` row is
  not a timeline row); overlay rows were added to the generator after review.
