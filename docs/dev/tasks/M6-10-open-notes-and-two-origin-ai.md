# M6-10: Open notes in every verdict and two-origin AI corroboration

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md` sections 8.1 and 8.3: the PR waits for the
  maintainer)
- Depends on: M6-04
- Read first: `docs/dev/tasks/M6-04-dogfooding-and-recorded-runs.md` ("Decisions", "Follow-ups");
  `docs/EVIDENCE-RULES.md` sections 8.1 (step 2), 8.2, 8.3 and the notes; ADR-0013 section 7,
  ADR-0015 section 6, ADR-0016 section 3, ADR-0021 section 6 (the corroboration rule this task
  replaces); `skills/is-it-really-real/scripts/irr_common/board_rules.py` (`_ai_generated`,
  `_unverified_notes`, the `_Check` of each status); `irr_common/report_model.py` (`NoteKind`),
  `irr_common/report_build.py`, `irr_common/report_text.py` (the hints of "What is missing");
  `references/reading-results.md` ("Verdict notes"), `references/evidence-for-agents.md` (gate
  table); `cases/e2e-0001` to `cases/e2e-0003`

## Goal

The M6-04 dogfooding sessions showed two gaps, and the maintainer decided both on 2026-11-23:

1. **Open notes (option C).** `board.py verdict` writes `missing:` notes only for an
   `UNVERIFIED` verdict, and then only for the verdict(s) whose relevant score is closest. So a
   run asked "is this really from Geneva this afternoon?" that ends `UNVERIFIED` explains what
   `AI_GENERATED` and `MANIPULATED` lack and nothing about the time and place claims (e2e-0003);
   an `OUT_OF_CONTEXT` verdict says nothing about the claims it leaves open (e2e-0001); and an
   `H:ai_generated` score over T without its corroboration leaves integrity `UNKNOWN` with no
   note (e2e-0002, round 1). Every verdict now also lists what would decide each open claim and
   each hypothesis that reached T without its gate.
2. **Two-origin AI corroboration (option B).** Today a weak AI tag needs a supporting gate item
   from an outside origin that no item carrying `META_AI`, `ORIGIN_AI` or `WATERMARK_AI` has.
   The verdict then depends on what the agent cites: on the e2e-0002 recordings, the watermark
   with a `read` quote of the gallery page is `AI_GENERATED`, and adding the timeline's
   `ORIGIN_AI` of the same page (a true item) turns it into `OUT_OF_CONTEXT`. The rule becomes
   monotone, like `SUPPORTED`: the supporting gate items for `H:ai_generated` come from at least
   two distinct canonical origins, at least one of them outside.

## Deliverables

- **ADR-0029** (`docs/decisions/0029-open-notes-and-two-origin-ai.md`), status `accepted`
  (decided by the maintainer on 2026-11-23): both rules, the options weighed (M6-04 PR
  discussion: notes A keep, B per-claim notes, C per-claim and threshold notes, D report only;
  corroboration A keep, B two origins, C stricter, cited or not), and the stated cost of B: the
  open watermark payload plus a page that says "made with AI" are two origins, so an
  `AI_GENERATED` from them is as strong as those two sources; the same was already reachable
  through a `read` quote. It amends the four ADR sections above.
- **`docs/EVIDENCE-RULES.md` 8.1 step 2:** `AI_GENERATED` holds when `score(H:ai_generated) >=
  T` and a supporting gate item carries `C2PA_AI`, or a supporting gate item carries `META_AI`,
  `ORIGIN_AI` or `WATERMARK_AI` and the supporting gate items for `H:ai_generated` come from at
  least two distinct canonical origins, at least one of them outside (`domain:`, `account:`,
  `service:`). An item carrying `NEAR_LIMIT_HOLD` still corroborates nothing (its origin does not
  count among the two). Two readings of one file (origin `subject`) stay one origin.
- **`docs/EVIDENCE-RULES.md` 8.3, notes:** a new note kind `open:`, written for every verdict:
  - one per `time`, `place` or `event` claim whose status is `UNVERIFIED`: what `SUPPORTED`
    needs and what `CONTRADICTED` needs, from the existing `_Check` texts, with the claim's
    current gate items and origins (`open: C2 (place) is UNVERIFIED: SUPPORTED needs ...;
    CONTRADICTED needs ...`);
  - one per hypothesis whose score is at or beyond T while its status does not hold (an AI tag
    without its corroboration, a manipulation score without `LOCAL_EDIT`): the condition it
    misses;
  - an `UNVERIFIED` verdict keeps its `missing:` notes; an `open:` note never repeats one of
    them word for word.
  Notes change nothing else: no verdict, status, score or gate depends on them.
- **Code:** `board_rules.py` (`_ai_generated` origin count; the `open:` notes in the verdict),
  `irr.verdict/1` notes (kind added where the schema names kinds), `report_model.NoteKind`
  `open`, `report_build`/`report_text`: "What is missing" lists `missing:` and `open:` notes, each
  with its fixed hint (an open time, place or event claim: "an earlier copy, an independent
  source or a signed capture would settle it", worded in `report_text`).
- **References:** `evidence-for-agents.md` gate table (the two-origin rule replaces the M6-04
  sentence on tagged items and the `ORIGIN_AI` page), `reading-results.md` ("Verdict notes":
  `open:`), `media-method.md` ("Writing the report": open notes go under "What is missing");
  key-phrase tests in `tests/test_skill_docs.py`.
- **Cases:** `cases/e2e-0002` gains the variants of the M6-04 demonstration (each with the
  earlier copy, the observation and the weather item): `watermark-only` (`OUT_OF_CONTEXT`,
  integrity `UNKNOWN`), `watermark-origin-ai` (`AI_GENERATED`), `watermark-gallery-quote`
  (`AI_GENERATED`), `all-gallery` (`AI_GENERATED`). The `/result/missing` checkpoints of the
  e2e cases are updated to the new notes (the sessions' commands are unchanged; record the
  update under "Decisions"); `docs/BOARD-WALKTHROUGH.md` cases whose notes change are re-run.

## Acceptance criteria

1. On the e2e-0002 recordings the four variants reach the verdicts above (the case's variants
   through `tests/test_cases.py`): adding a true supporting item never removes `AI_GENERATED`.
2. `META_AI` with `WATERMARK_AI` (both `subject`) is not `AI_GENERATED`; `ORIGIN_AI` with a
   `read` quote of the same domain is not; an item carrying `NEAR_LIMIT_HOLD` does not supply
   the second origin (tests in `tests/test_board_gates.py` or a new module).
3. e2e-0003's verdict lists an `open:` note for C1 and C2 naming what `SUPPORTED` and
   `CONTRADICTED` need; e2e-0001's `OUT_OF_CONTEXT` lists `open:` notes for its place and event
   claims; a board with `H:ai_generated` at T and no outside origin lists the `open:` note that
   names the missing origin.
4. No verdict, status, confidence or deciding gate of any existing test or case changes, except
   those the new corroboration rule changes on purpose (listed in the PR).
5. `report.json` (`/result/missing`) and `report.md` "What is missing" show the open notes with
   their hints in every mode.
6. The `evidence-auditor` subagent tries to reach `AI_GENERATED` with one outside source or with
   one file read twice, and to make an `open:` note change a verdict; every success becomes a
   failing test.

## Out of scope

Any other rule of 8.1 or 8.2; the report wording follow-ups of M6-04 (`docs/EVIDENCE-RULES.md`
named in `report.md`, "B-100", the evidence image numbering), which are separate backlog items.

## Decisions

## Outcome

## Follow-ups
