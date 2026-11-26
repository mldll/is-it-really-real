# M6-20: C2PA signature time, strength floor and clamps (ADR-0030 sections 6-7)

- Status: ready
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

## Outcome

## Follow-ups
