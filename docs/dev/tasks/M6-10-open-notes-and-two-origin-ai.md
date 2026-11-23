# M6-10: Open notes in every verdict and two-origin AI corroboration

- Status: done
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

- **`agent` is no origin.** The maintainer's option B reads "two distinct canonical origins, at
  least one outside"; an item of origin `agent` (the agent's own reading, real only on
  `observed` and `inferred` items, which are no gate items) would otherwise be a second origin
  on a synthetic board. It counts as none, as the replaced rule said ("never `agent`").
- **`NEAR_LIMIT_HOLD` keeps its exclusion.** Every item of the canonical origin of an item
  carrying it (any kind, target, direction) supplies no origin, as before: a withheld
  `ORIGIN_AI` must not become the second origin through another item of its page.
- **Which tests changed on purpose** (criterion 4), each now asserting the ADR-0029 rule, with
  a docstring that says so: `test_board_verdict.py` (`ORIGIN_AI` with a subject item, with
  `META_AI`, two `ORIGIN_AI` sites, two `META_AI` items of two origins; the note wording),
  `test_board_detectors.py` (watermark with an outside `META_AI` origin),
  `test_board_fetched_files.py` (a subject item as the second origin),
  `test_board_invariants.py` (I15 states the new rule), and the attacks
  `adversarial/test_board_m3_10_attacks.py` (a demoted `ORIGIN_AI` item, two AI-statement
  pages, a subject or tag-carrying second origin, the corroborators of a third origin),
  `adversarial/test_board_m4_07_attacks.py` (two watermark carriers, a weak carrier) and
  `adversarial/test_board_m4_14_attacks.py` (a held `ORIGIN_AI`: now `AI_GENERATED` unheld,
  no verdict held). No test of another rule changed; the golden reports and the walkthrough
  outputs gained `open:` notes and the new `missing:` wording, with no verdict changed.
- **Also changed on purpose:** `tests/test_report.py`
  (`test_section_4_lists_a_claim_left_unverified_under_a_decided_verdict`: the board's `open:`
  note replaces the report's own row; plus a test that a `source` claim keeps that row),
  `tests/test_record_case.py` (the round trip strips the hand-written variants) and
  `tests/test_skill_docs.py` (the key phrases of the replaced M6-04 sentence).
- **"Never repeats word for word"** is read literally: an `open:` note restates conditions a
  `missing:` note of an `UNVERIFIED` verdict also names (`open: H:ai_generated ... needs X`
  beside `missing: AI_GENERATED needs X`), but never as the same note; the open note says the
  question is open whatever the verdict, the missing note what the closest verdict lacks.
- **Monotone, with one exception** (review): an item carrying `NEAR_LIMIT_HOLD` removes its
  origin, so adding one can remove `AI_GENERATED`; EVIDENCE-RULES, ADR-0029, the docstring and
  `evidence-for-agents.md` say so. Uncited held rows do not count (the exclusion reads cited
  items), a gap stated in ADR-0029 "Consequences" for the maintainer.
- **The open note's items** are grouped by direction, kind and counted origin, not listed per
  ID: invariant I4 compares notes with the items renumbered.
- **The report** lists `open:` notes under "What is missing" with `report_text.OPEN_HINTS`; its
  own open-claim row (`CLAIM_OPEN_NOTE`) stays for an open `source` or `other` claim under a
  decided verdict, which gets no `open:` note. In mode `agent` the template's sections 1-4 are
  not in the appendix (ADR-0027), so there the notes are in `report.json` and the agent is told
  to cover them (`media-method.md`, "Writing the report"); modes `noted` and `strict` show them
  in `report.md`.
- **Cases.** The e2e-0002 variants were added by hand after recording (`record_case.py` writes
  none); the `/result/missing` checkpoints of the e2e cases were re-derived from their replays
  (the sessions' commands and evidence are unchanged), and every case's main verdict is the
  same as before.
- **The M6-04 reference sentence** on tagged items and the `ORIGIN_AI` page is replaced by the
  two-origin rule; its key-phrase test entry is replaced by "M6-10 open notes and two-origin AI".

## Outcome

Implemented as decided: `board_rules._ai_generated` (two distinct canonical origins, one
outside; `agent` and held origins none) and `_open_notes` (every verdict), the `open` note kind
with its hints in `report_model`, `report_build`, `report_text` and `report_render` (section 4
only), EVIDENCE-RULES 8.1 step 2, 8.3 "Open notes" and I15, ADR-0029 (accepted) with amendment
lines in ADR-0013, 0015, 0016 and 0021, the references, four e2e-0002 variants, and the
regenerated golden reports and walkthrough outputs. Tests: `tests/test_board_open_notes.py`
(criteria 1-3), `tests/test_cases.py` (1, 3, 5), the changed tests listed under "Decisions" (4),
`tests/adversarial/test_board_m6_10_attacks.py` (6). Deviations: in mode `agent` the open notes
are in `report.json` only (criterion 5 says every mode; the draft covers section 4, ADR-0027);
the "monotone" sentence carries the `NEAR_LIMIT_HOLD` exception; two gaps go to the maintainer
("Follow-ups").

## Follow-ups

- [ARCH] (maintainer) A held row counts only when cited: citing a flagged timeline row removes
  its origin, leaving it out keeps it (review); option: read the uncited `NEAR_LIMIT_HOLD` of
  the run's latest timelines too, as the conflict check does (ADR-0029 "Consequences").
- [ARCH] (maintainer) One site counted twice through a row without `page_origin_basis` (audit,
  ADR-0023 section 2.1's remaining gap, open under the replaced rule too); strict xfail
  `test_origin_ai_read_from_a_page_without_origin_basis_and_a_quote_of_it_are_one_site`.
- (any) Allowed by the rules as written, noted by the audit: a supporting gate item that says
  nothing about AI (a match row) can be the second origin; a strength-1.0001 quote can; a gate
  item citing a partial timeline counts as an origin though its tag does not.
