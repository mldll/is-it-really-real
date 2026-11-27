# M6-22: Clamps by direction and for every intake citation (ADR-0030 section 12)

- Status: done (wordings R-11, R-11b and R-11c approved by the maintainer on 2026-11-27)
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

- **One computation for `evidence add` and `check`.** Whether a record signs a value is a
  function the schema registers (`board_gates.register_signed_value`; `gates.intake.signs_value`),
  read from the cited bytes through `board_gates.signs_claim_value` and combined with the item's
  fields in `board_evidence.clamp_reason`; `check` runs it inside `_check_evidence`, where the
  bytes are, and only for an item without another violation (a `GATES_CHANGED` item is not
  re-clamped from stale tags). `signs_claim_value` answers False for an envelope of another run,
  one that is not a traced output (as its tags are empty; M6-22 audit), a pointer that cannot be
  followed, or any error: then the clamp applies, which only lowers a strength.
- **"Would carry `C2PA_CAPTURE` for `H:authentic`"** is `gates.intake._signed_capture`, every
  `C2PA_CAPTURE` condition but the claim-value match, refactored out of `_tags` (no change to the
  tags).
- **AC2's `observed`/`inferred` items are vacuous:** an `observed` item cites a picture only
  (`OBSERVED_NOT_PICTURE`), never `intake.json`, and `inferred` is capped at 2.
- **An `observed` item of family `c2pa` on a picture** (M6-20's clamp by family) is no longer
  clamped: R-11 keys the clamp on the cited schema. It stays capped at 3 and is never a gate. A
  board from M6-20 that stored `clamp: unsigned_value` on such an item no longer loads (the model
  checks the cited schema); runs are short-lived and the skill version is one per run.
- **Wording R-11b** (approved by the maintainer on 2026-11-27, after this task's first
  evidence-auditor run found four cases R-11 kept against its own principle; ADR-0030 section
  12.4). "Every one outside the claim" is read strictly: when the manifest signs a capture time
  the match cannot use (no zone, or zones that disagree, B-061), not every signed time is known
  to lie outside, so the record signs no contradiction (`intake_model.all_capture_spans` returns
  None). A signed GPS position counts against a place claim when its haversine distance exceeds
  `radius_m`. `INTAKE_GROUP_SCHEMAS` is spelled in `board_model` (which cannot import the
  registry) and a test keeps it equal to the registered intake origin group.
- **Wording R-11c** (approved by the maintainer on 2026-11-27, after the re-audit; ADR-0030
  section 12.5). (A) is a run fact like `no_exiftool`: `check` lists the spared contradictions
  (`CheckResult.signed_contradictions`, `board_evidence.spared_contradiction`, computed only for
  an item without a violation) and `derive_verdict` reads them as showing `C2PA_CAPTURE` in
  `_conflict` only (no gate reads them); a withdrawn item counts too, as the conflict check reads
  every item. (B) is a keyword of `strength_clamp` (`one_subject_file`). (C) compares the
  reading's notes with `intake_model.NOTE_EXIFTOOL_ERROR` (a test keeps it equal to
  `metadata.NOTE_EXIFTOOL_ERROR`; the gate module may not import Pillow). Gap 6 of the re-audit
  (a non-subject input of a hand-written envelope) is pre-existing: B-247, strict xfail kept.
- **Not changed:** EVIDENCE-RULES section 9's `STRENGTH_UNCLAMPED` text ("by the tags its file
  shows now", "ADR-0030 section 7"); the check now also reads the signed value. R-11 and R-11b
  did not cover it: a wording follow-up.
- **Re-wrapped** the EVIDENCE-RULES section 3 paragraph that R-11 joined onto an existing line (no
  wording change).

## Outcome

The clamps of EVIDENCE-RULES section 3 follow wording R-11 as amended by R-11b and R-11c:
`board_model.strength_clamp` reads the direction, the cited schema (the intake group) and whether
the record signs values of the claim's kind outside it (`gates.intake.signs_value`, registered
through `board_gates.register_signed_value`); `evidence add` and `check` share
`board_evidence.clamp_reason`; a spared contradiction counts as `C2PA_CAPTURE` in the conflict
check (`RunFacts.signed_contradictions`). B-244, B-245 and B-246 closed. Deviation: two more
wording rounds (R-11b, R-11c) after the evidence-auditor runs, each approved by the maintainer.
Tests: `tests/test_m6_22_clamps.py`, `tests/adversarial/test_board_m6_22_attacks.py`.

## Follow-ups

- B-247 [ARCH]: an envelope input that is not a subject file of the board gets intake tags
  (pre-existing; a hand-written envelope).
- B-248 [ARCH]: an uncited second reading of the same file with `C2PA_AI_EDIT` does not stop a
  kept contradiction (needs two differing readings of one file).
- B-249: the conflict note does not say why a contradicting item counts as the capture side.
- EVIDENCE-RULES section 9's `STRENGTH_UNCLAMPED` text still reads "by the tags its file shows
  now" and "ADR-0030 section 7" (a wording follow-up for the maintainer).
