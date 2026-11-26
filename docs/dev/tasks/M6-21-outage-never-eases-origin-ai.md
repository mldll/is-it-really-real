# M6-21: An archive outage never eases an AI verdict (ADR-0030 section 10)

- Status: ready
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

## Outcome

## Follow-ups
