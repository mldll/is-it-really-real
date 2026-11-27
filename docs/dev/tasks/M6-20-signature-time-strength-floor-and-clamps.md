# M6-20: C2PA signature time, strength floor and clamps (ADR-0030 sections 6-7)

- Status: done
- Tags: none (rules decided and wording approved in M6-11; a maintainer-role session may merge when every
  EVIDENCE-RULES edit maps to ADR-0030 sections 6-7, `docs/dev/WORKFLOW.md`, "Merge policy")
- Depends on: M6-11
- Read first: ADR-0030; M6-11 R-6, R-7, B-228; EVIDENCE-RULES 8.0, section 4 (clamps), "Claim-value match";
  `scripts/irr_common/gates/intake.py`, `intake_model.py` (`signed_capture_spans`), `c2pa_read.py`
  (`signature_time`), `board_evidence.py`, `board_rules.py`; `references/evidence-for-agents.md`

## Goal

Implement R-6 (the signature time of a camera capture matches a time claim as an upper bound) and R-7 (gate items
need strength at least 1.5; clamps to 2 for `match`/`firstseen` items against time claims that carry neither
`EARLIER_COPY` nor `FACTCHECK_MATCH`, and for unsigned C2PA values), and add
the place guidance of G21. On M6-05's shapes: R8's `Trusted` Pixel capture supports its day; inflated strengths in
R3, R6, R8 are clamped, so G12's sentence (M6-15) states honest ratios.

## Deliverables

- Intake gate: the claim-value match of `C2PA_CAPTURE` uses `signature_time` when the active manifest signs no
  capture time, only for a capture manifest as defined (capture type, no `parentOf` ingredient); place unchanged.
- Board: gate item and independent origin at strength >= 1.5; the two clamps to 2 with `STRENGTH_CLAMPED` and the
  reason; the strict xfail `test_strength_just_above_one_adds_no_weight_and_decides_nothing` becomes passing.
- EVIDENCE-RULES: the approved wording of R-6 and R-7 (B-228, ticked by M6-11, gets the merged rule as its pointer).
- Every other place that says "strength above 1" follows the floor: the open notes' and `missing:` wording
  (`board_rules.py`, `report_text.py`), `docs/BOARD-WALKTHROUGH.md`, `cases/*/case.json` expectations, the references.
- ADR-0007, ADR-0008, ADR-0013 and ADR-0017 get "amended by ADR-0030 sections 6-7" notes.
- `references/evidence-for-agents.md`: a place claim can rest on a landmark identified in the picture (`observed`
  crop), a page documenting the landmark's location (`read`) and the file's GPS (`computed`, unsigned); strengths
  table notes the floor and clamps.

## Acceptance criteria

1. (R8) A synthetic `Trusted` capture manifest with no signed capture time and a signature time inside a claim's day:
   `C2PA_CAPTURE` on the time claim; with the signature time outside: none; with a `parentOf` ingredient: none.
2. An R8-shaped board (that capture, a place claim supported by a `computed` GPS item and a `read` landmark page)
   gives `AUTHENTIC` (medium).
3. (B-228) `nextafter(1, 2)` and 1.4 items are no gate items and no origins; 1.5 is (the former strict xfail passes).
4. (R3, R8) A `match` or `firstseen` item against a time claim that carries neither `EARLIER_COPY` nor
   `FACTCHECK_MATCH` is clamped to 2 and reported; one carrying either tag is not. A `c2pa` item on a time or place
   claim without `C2PA_CAPTURE` for it is clamped to 2; one with the tag is not.
5. The adversarial suites pass; the `evidence-auditor` subagent run; EVIDENCE-RULES carries the approved wording
   of R-6 and R-7, and every other edit maps to ADR-0030 sections 6-7 (the PR's "EVIDENCE-RULES edits" table).

## Out of scope

Signed GPS from other devices; the trust list (B-229).

## Decisions

- **"Signs no capture time"** (R-6) means: no `c2pa.created` action with a `when` and no EXIF
  `DateTimeOriginal` in any form (`intake_model.signs_capture_time`). A zone-less `DateTimeOriginal`,
  or one whose zone disagrees with `OffsetTimeOriginal` (B-061), is a signed capture time the match
  cannot use; the signature time does not stand in for it (the stricter reading: a manifest that
  signs a time the match rejects is not silent about the time).
- **"Ingredients or edits"** (R-6): the signature time matches only for an active manifest with no
  ingredient of any relationship (with or without a manifest) and no action other than
  `c2pa.created` (`gates.intake._bare_capture`). `C2PA_CAPTURE` for `H:authentic` keeps the
  ADR-0017 conditions (a `componentOf` ingredient or an edit action still gives it there). The
  Pixel camera manifests seen in M2-08 hold one `c2pa.created` action and no ingredients.
- **Placement of the R-6 text in EVIDENCE-RULES.** The approved sentence is copied word for word,
  but placed at the end of the time-claim clause (after "... or that does not parse is left out")
  instead of directly after the parenthesis "(each `c2pa.created` action's `when`, ...)": there it
  would have split the clause's verb "lies in `[start, end]`" from its subject.
- **The clamps are applied at add time** (`board_evidence._apply_clamp`), from the tags just
  computed, as the kind-cap clamp is: the stored item keeps strength 2, `strength_requested` and
  the reason (`Evidence.clamp`: `no_earlier_copy`, `unsigned_value`); `check` reports
  `STRENGTH_CLAMPED` with the reason, and the report's evidence table shows it. Since `check`
  refuses stored tags that differ from the recomputed ones (`GATES_CHANGED`), the stored clamp
  stays consistent. A hand edit of `board.json` that raises a clamped strength again is the new
  violation `STRENGTH_UNCLAMPED` (EVIDENCE-RULES section 9): the model can check the kind caps but
  not tags. The clamp reads the family whatever the kind and direction, as the wording says; a
  requested strength at or below 2 is stored unchanged.
- **Wording of the floor in notes.** `missing:` and `open:` notes say "strength at least 1.5";
  `not counted:` keeps "at strength 1, which adds no weight" for strength 1 and says "which is
  below the gate floor 1.5" for a strength in between; `WEAK_ONLY` says "items of strength below
  1.5".
- **Landmark recipe** (G21): `observed` crop (no origin, shown in the report), `read` page 5,
  `computed metadata` GPS 2, as the existing unsigned-metadata recipe gives 2: the page and the file
  are two origins with ratio 10. The R8 test board uses these strengths.
- Tests whose defaults happened to cite a tagless `match` item on a time claim at 8
  (`tests/test_board_gates.py`) now default to strength 2; two tests that asserted the old
  behaviour (a corroborator of 1.0001, `test_board_m3_10_attacks.py`; the signed-capture edit
  table, `test_gates_intake.py`) assert the new one.

## Outcome

R-6 in `gates/intake.py` (`_capture_matches`, `_bare_capture`) with `intake_model.signs_capture_time`
and `signature_span`; R-7's floor as `board_model.GATE_FLOOR` (read by `board_rules` `gate_items`,
`not counted:` notes, `WEAK_ONLY`), the clamps as `board_model.strength_clamp` and `Evidence.clamp`,
applied at add time (`board_evidence._apply_clamp`), reported by `check` (`STRENGTH_CLAMPED` with the
reason; `STRENGTH_UNCLAMPED` for a board that undoes one) and in the report's evidence table. The
B-228 strict xfail passes. Deviation: the R-6 sentence sits at the end of the time-claim clause
(Decisions). Tests: `tests/test_m6_20_signature_time.py`, `tests/test_m6_20_strength.py`,
`tests/adversarial/test_board_m6_20_attacks.py` (23 holds, 4 strict xfails).

## Follow-ups

- B-244 [ARCH]: the `unsigned_value` clamp names family `c2pa` only; an item of family `metadata`
  or `jpeg` on the same intake record keeps 20 (the R8 board signed a day late reaches `AUTHENTIC`).
  Pre-existing; for the maintainer before M6-12.
- B-245 [ARCH]: the clamp exemptions ignore the direction (a row with `EARLIER_COPY` supporting a
  time claim keeps 20; `AUTHENTIC` stays withheld by B-100).
- Non-blocking (reviewer, display only): when the kind cap is already 2 (`inferred`),
  `STRENGTH_CLAMPED` names the cap, not the R-7 reason.
