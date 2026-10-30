# M3-11: Intake gate revisions: `C2PA_AI_EDIT`, clean capture stores, normalised source types

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer
  approves it)
- Depends on: M3-00
- Read first: `docs/decisions/0017-intake-gate-revisions.md` (all),
  `docs/decisions/0013-c2pa-and-metadata-gates.md`, `docs/EVIDENCE-RULES.md` (sections 7, 8.1),
  `irr_common/gates/intake.py`, `irr_common/c2pa_read.py`, `irr_common/metadata.py`,
  `irr_common/intake_model.py`, `data/c2pa/source-types.json`, `docs/VALIDATION.md` (M2 Intake),
  `tests/adversarial/test_gates_intake_attacks.py`

## Goal

Apply what M2-08 and the M2 audits showed (ADR-0017): a trusted signed generative edit becomes a
`MANIPULATED` gate (`C2PA_AI_EDIT`, B-049); `C2PA_CAPTURE` needs a clean store with only
capture-compatible, normalised source types and agreeing signed times (B-058 to B-061, B-066);
an AI declaration in a trusted but incomplete summary is `META_AI` (B-052); the documents
describe `Invalid` and the reading-date dependence correctly (B-051); the ITL decision is
recorded (B-050). Two small intake improvements ride along: the QuickTime creation time of
videos (B-053) and a check of the IPTC terms (B-057).

## Deliverables

- `irr_common/untrusted.py` or `c2pa_trust.py`: `normalise_source_type(value) -> str`
  (ADR-0017 section 1), used by `c2pa_read` for every action and template type and by
  `metadata` for XMP `DigitalSourceType`; `SOURCE_TYPE_RE` unchanged (it accepts both forms).
- `data/c2pa/source-types.json`: set `capture_compatible`; `c2pa_trust.load_source_types()`
  returns it.
- `irr_common/c2pa_read.py`: `ingredient_failure_codes` per manifest summary (recorded failures
  of manifest-less ingredients, B-066), added to the store's `failure_codes`.
- `irr_common/intake_model.py`: `C2paManifestSummary.ingredient_failure_codes`
  (default empty); `signed_capture_spans` drops an EXIF time whose own zone disagrees with
  `OffsetTimeOriginal` (B-061); `CaptureFields.quicktime_create_date` (B-053: exiftool
  `QuickTime:CreateDate`, UTC per the QuickTime format, RFC 3339; unsigned, no gate uses it).
- `irr_common/gates/intake.py`: `C2PA_CAPTURE` conditions of ADR-0017 sections 1-3;
  `C2PA_AI_EDIT` (section 4); `META_AI` for a trusted incomplete summary (section 5).
- `irr_common/board_model.py`: `GateTag.C2PA_AI_EDIT`; `irr_common/board_rules.py`: 8.1 step 3
  accepts `LOCAL_EDIT` or `C2PA_AI_EDIT`; EVIDENCE-RULES 8.3 step 0 lists `C2PA_AI_EDIT` among
  the tags a predicate error can lose.
- `intake.py`: `intake.md` shows the QuickTime creation time and, for a generative edit, whether
  it is on the provenance chain.
- `docs/EVIDENCE-RULES.md` section 7 (rows `C2PA_CAPTURE`, `META_AI`, new `C2PA_AI_EDIT`; intake
  bullets) and 8.1 step 3; `docs/SCRIPT-CONTRACT.md` section 7 (the reading-date exception,
  ADR-0017 section 6); `docs/decisions/0013-...` gets "Amended by ADR-0017" in its header
  (content unchanged); `data/c2pa/README.md` (ITL: stays out, revisited at M6-05).
- B-057: compare the terms of `ai-metadata.json` and `source-types.json` and the list in
  ADR-0017 "Context" with <http://cv.iptc.org/newscodes/digitalsourcetype/>; if the site is not
  reachable from the session, the PR says so and the check moves to M3-08's runbook.
- Tests: `tests/test_gates_intake.py` (tables for each new condition), the four strict xfails of
  B-058 to B-061 turn into passing tests, `tests/test_irr_common_c2pa.py` (normalisation,
  `ingredient_failure_codes`), `tests/test_irr_common_metadata.py` (QuickTime time, normalised
  XMP types), `tests/test_board_verdict.py` (`C2PA_AI_EDIT` → `MANIPULATED`).

## Interface

`C2PA_AI_EDIT` (ADR-0017 section 4): `Trusted`, not `truncated`, `dropped == 0`, chain state
`complete` or `open`, and a manifest on the chain with a generative edit such that every manifest
from the active one to it has no `failure_codes` (and no `ingredient_failure_codes`).
Generative edit: an action whose type is in `ai_involved - ai_generated`, or an action other than
`c2pa.created` whose type is in `ai_generated`.

`C2PA_CAPTURE` adds: every type in `source_types` (normalised) is in `capture_compatible`; the
active manifest's `ingredients_without_manifest` and its manifest ingredients contain no
`parentOf`; no manifest of the store has `failure_codes` or `ingredient_failure_codes`.

## Acceptance criteria

1. `https://cv.iptc.org/newscodes/digitalsourcetype/compositeWithTrainedAlgorithmicMedia/` and
   the bare term are stored normalised; the B-058 xfail passes (no `C2PA_CAPTURE`).
2. A trusted capture with `humanEdits`, `compositeSynthetic`, `algorithmicMedia` or an unknown
   URI gets no `C2PA_CAPTURE`; with `minorHumanEdits` it does (B-059 xfail passes).
3. A trusted capture with a `parentOf` ingredient (with or without manifest), an ingredient
   manifest with failures, or a manifest-less ingredient with recorded failures gets no
   `C2PA_CAPTURE` (B-060 xfail passes; B-066).
4. Disagreeing `DateTimeOriginal` zone and `OffsetTimeOriginal` → the EXIF time is not used;
   with only that time, a time claim gets no `C2PA_CAPTURE` (B-061 xfail passes).
5. `C2PA_AI_EDIT` for: a trusted store whose active manifest has a `c2pa.edited` action with
   `trainedAlgorithmicMedia`; one with `compositeWithTrainedAlgorithmicMedia` on `c2pa.deleted`
   (the M2-08 Google Photos shape); an edit on a parent on the chain. Not for: an untrusted
   store, a cut summary, a broken chain, a failing manifest between the active one and the edit,
   an edit only in a `componentOf` ingredient.
6. Board: `C2PA_AI_EDIT` on a supporting `H:manipulated` gate item above `T` → `MANIPULATED`;
   an AI root plus a later edit → `C2PA_AI` and `C2PA_AI_EDIT` → `AI_GENERATED`.
7. A trusted store with a `c2pa.created` AI action and `dropped > 0` → `META_AI`, no `C2PA_AI`
   (B-052).
8. `QuickTime:CreateDate` of the video fixture appears as `capture.quicktime_create_date` and in
   `intake.md`; the Pillow fallback leaves it None.
9. Every existing intake test still passes or is updated with the reason in the PR (expected:
   none of the M2-08 shapes changes its tags; P2 has only `computationalCapture`).
10. `evidence-auditor` run; successful attacks become tests.

## Out of scope

Bundling the interim trust list (ADR-0017 section 7), a new validation state for expired
certificates (section 6), region or size conditions for `C2PA_AI_EDIT`.

## Decisions

## Outcome

## Follow-ups
