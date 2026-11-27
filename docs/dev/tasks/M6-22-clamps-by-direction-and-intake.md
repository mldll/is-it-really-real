# M6-22: Clamps by direction and for every intake citation (ADR-0030 section 12)

- Status: blocked
- Blocked by: the maintainer's approval of wording R-11 (ADR-0030, "Wording R-11"); the rule
  itself was decided on 2026-11-27
- Tags: none (a maintainer-role session may merge when every EVIDENCE-RULES edit maps to ADR-0030
  section 12 and wording R-11, `docs/dev/WORKFLOW.md`, "Merge policy")
- Depends on: M6-20
- Read first: ADR-0030 sections 7 and 12, wording R-11; EVIDENCE-RULES section 3 (clamps), section
  7 ("Claim-value match" of `C2PA_CAPTURE`), section 9 (`STRENGTH_CLAMPED`, `STRENGTH_UNCLAMPED`);
  `board_model.strength_clamp`, `board_evidence._apply_clamp`, `board_check._unclamped`,
  `gates/intake.py` (`_tags`, `_capture_matches`, `_bare_capture`), `intake_model.py`
  (`signed_capture_spans`, `signs_capture_time`, `signature_span`);
  `tests/adversarial/test_board_m6_20_attacks.py` (the two strict xfails)

## Goal

Close B-244, B-245 and B-246 with one rule: a clamp to 2 applies unless the cited record shows the
claim's value in the item's own direction. A signed capture time outside the claim keeps its weight
against the claim (no `AUTHENTIC` from two pages repeating a wrong day); an unsigned EXIF date or
GPS position under any family weighs at most 2; a row showing an earlier copy never supports a time
claim above 2.

## Deliverables

- `board_model.strength_clamp`: reads the direction and, for an item citing an `irr.intake/1`
  record, whether the record signs a value of the claim's kind (a new input, computed from the cited
  record, never from the agent's fields); the clamp reasons keep their codes (`no_earlier_copy`,
  `unsigned_value`) with texts that say the direction.
- `gates/intake.py`: one public function that says whether a record signs a value of a claim's kind,
  as wording R-11 defines it (the `C2PA_CAPTURE` conditions for `H:authentic`, then a usable signed
  capture time or signature-time stand-in for a time claim, a signed GPS position for a place claim
  with coordinates), shared by `evidence add` and `check`.
- `board_evidence._apply_clamp` and `board_check._unclamped`: the new inputs; the `Evidence` model
  validator accepts `unsigned_value` on any family citing an intake record (it checks today that
  the family is `c2pa`).
- EVIDENCE-RULES: wording R-11, word for word; `references/evidence-for-agents.md` and `SKILL.md`
  (the clamp lines and the recipes: unsigned metadata 2, a signed time against a claim 20); the
  report's clamp words; `board.py` help.
- The two strict xfails of `tests/adversarial/test_board_m6_20_attacks.py` pass; B-244, B-245,
  B-246 ticked with the merged rule as pointer.

## Acceptance criteria

1. (B-246) A `Trusted` capture with a signed `when` on 21 November, a time claim for 20 November,
   the `c2pa` item contradicting it at 20 and two pages supporting it at 5 and 4: the item keeps
   20 and the verdict is `UNVERIFIED`. The same record cited *for* the claim is clamped to 2. A
   record that signs no time (and no signature-time stand-in), or a store that is not `Trusted`,
   is clamped in both directions.
2. (B-244) The R8 board signed a day late with a page at 1.5: an item citing the intake record on
   the time claim is clamped to 2 as `computed` `metadata`, `computed` `jpeg`, `read` and
   `observed`/`inferred` above 2 where the cap allows; the verdict stays `UNVERIFIED`. With a dated
   page at 5 the claim is `SUPPORTED` and the verdict `AUTHENTIC` (medium). The same holds for a
   place claim and the file's unsigned GPS.
3. (B-245) A `firstseen` or `match` item carrying `EARLIER_COPY` or `FACTCHECK_MATCH` that supports a
   time claim is clamped to 2; one that contradicts keeps its strength (`OUT_OF_CONTEXT` on the
   one-row board stays). A `c2pa` item carrying `C2PA_CAPTURE` that contradicts the claim is
   clamped to 2.
4. M6-20's cases are unchanged: the R8 board is `AUTHENTIC` (medium); R3/R6-shaped tagless rows
   against a time claim are clamped; `STRENGTH_CLAMPED` names the reason; a hand edit that undoes a
   clamp is `STRENGTH_UNCLAMPED`.
5. The adversarial suites pass, the `evidence-auditor` subagent ran, and every EVIDENCE-RULES edit
   maps to ADR-0030 section 12 (the PR's "EVIDENCE-RULES edits" table).

## Out of scope

A contradiction tag for a signed time outside the claim (option (c) of section 12.1, parked); clamps
for claims of other kinds; signed GPS from other devices.

## Decisions

## Outcome

## Follow-ups
