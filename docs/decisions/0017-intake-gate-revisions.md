# 0017. Intake gates after real files: a signed generative edit is a manipulation, capture needs a clean store

- Status: accepted
- Approved: maintainer, 2026-10-30 (M3-00 review, all decisions as proposed)
- Date: 2026-10-30
- Amends: ADR-0013 sections 1-4
- Amended by: [ADR-0022](0022-intake-source-type-and-template-revisions.md), 2026-11-06 (section 1:
  `capture_compatible` without `minorHumanEdits`)
- Amended by: [ADR-0030](0030-rule-decisions-from-m6-05.md), 2026-11-25 (sections 6-7: the signature time of a capture
  manifest without ingredients or edits stands in for an unsigned capture time; unsigned C2PA
  values are clamped to strength 2; implemented by M6-20)

## Context

M2 shipped `C2PA_CAPTURE`, `C2PA_AI` and `META_AI` (ADR-0013); the M2-08 validation ran them on
12 real files, and the M2 audits left strict xfails. The backlog items due at M3-00:

- **B-049** (direction approved 2026-10-27): a gate tag `C2PA_AI_EDIT` for a trusted generative
  edit, accepted as a `MANIPULATED` gate. M2-08 found a real one: a Pixel 10 Pro photo re-signed
  by Google Photos (`Trusted`, `compositeWithTrainedAlgorithmicMedia`, action `c2pa.deleted`).
- **B-058:** source types are compared as exact URIs, so `https://…` or a trailing slash on a
  composite type keeps `C2PA_CAPTURE`. Strict xfail
  `test_capture_with_a_generative_edit_in_another_spelling_is_not_authentic`.
- **B-059:** only AI-involved types block `C2PA_CAPTURE`; a signed `compositeSynthetic` or
  `algorithmicMedia` edit of a capture still reaches `AUTHENTIC`. Strict xfail
  `test_capture_with_a_declared_synthetic_edit_is_not_authentic`.
- **B-060:** `C2PA_CAPTURE` ignores the health of the other manifests; a capture with a
  self-signed `parentOf` parent still reaches `AUTHENTIC`. Strict xfail
  `test_capture_listing_a_self_signed_parent_or_part_is_not_authentic`.
- **B-061:** a signed `DateTimeOriginal` with its own zone wins over a disagreeing
  `OffsetTimeOriginal`. Strict xfail
  `test_signed_exif_time_whose_offset_field_disagrees_does_not_match`.
- **B-052:** a `Trusted` AI picture whose summary is incomplete gets no AI tag at all.
- **B-066:** recorded validation failures of an ingredient without a manifest are never read.
- **B-051:** a manifest without a time stamp is validated against the reading date: the OpenAI
  sample of M2-08 reads `Invalid` (`signingCredential.expired`) although its signature and
  hashes verify, which ADR-0013 ("`Invalid` marks a broken signature or binding") does not
  describe and SCRIPT-CONTRACT section 7 (determinism) does not allow for.
- **B-050:** whether to bundle the C2PA interim trust list (ITL): in M2-08 every `Trusted`
  source was Google's, an Adobe export read `Valid` and OpenAI's `Invalid`.

The IPTC Digital Source Type vocabulary also defines `minorHumanEdits`, `humanEdits`,
`compositeCapture`, `algorithmicallyEnhanced`, `compositeSynthetic`, `algorithmicMedia`,
`digitalCreation`, `screenCapture`, `virtualRecording`, `dataDrivenMedia`, `negativeFilm`,
`positiveFilm` and `print` (terms to be re-checked against `cv.iptc.org` in M3-11, backlog
B-057).

## Decision

### 1. Source types are normalised, and capture needs only capture-compatible types

The readers (`c2pa_read`, and `metadata` for XMP) store every IPTC source type in one form:
`http://cv.iptc.org/newscodes/digitalsourcetype/<term>`, accepting `http` or `https`, any case in
the host, and a trailing slash; a bare term (`trainedAlgorithmicMedia`) gets the prefix. A value
that is not of that vocabulary is kept as it was. `data/c2pa/source-types.json` gains a set
`capture_compatible` = {`digitalCapture`, `computationalCapture`, `minorHumanEdits`}, and
`C2PA_CAPTURE` requires every source type of the store (every action of every manifest,
templates and refused actions included, `C2paResult.source_types`) to be in it. Any other type,
known or not (`humanEdits`, `compositeSynthetic`, an unknown URI), blocks the capture tag
(B-058, B-059). `humanEdits` blocks it too: a retouch with non-generative tools can remove or add
content, and nothing in the manifest says how much.

### 2. Capture needs a clean store

`C2PA_CAPTURE` also requires (B-060, B-066):

- the active manifest has no `parentOf` ingredient, with or without a manifest (a capture has
  no parent);
- no manifest of the store has failure codes, and no ingredient without a manifest has
  recorded failures (new field `ingredient_failure_codes` on each manifest summary: the codes
  its parent recorded for its manifest-less ingredients, also added to the store's
  `failure_codes`).

### 3. Signed times must agree

A signed EXIF `DateTimeOriginal` that carries its own zone and an `OffsetTimeOriginal` that
gives a different offset are both left out of the signed capture times (B-061), as a time
without a zone is today. The `c2pa.created` action's `when` is unaffected.

### 4. `C2PA_AI_EDIT`: a signed generative edit is a manipulation

New tag `C2PA_AI_EDIT` from `irr.intake/1` (pointer `/result/files/<i>`, computed with the other
three): a `Trusted` store with a whole summary (neither `truncated` nor `dropped`) whose
`parentOf` chain is not broken (complete or open, ADR-0013 section 2), in which a manifest on the
chain records a generative edit (an action with a type in `ai_involved` but not in
`ai_generated`, or an action other than `c2pa.created` with a type in `ai_generated`), and the
manifests from the active one down to that manifest have no failure codes.

EVIDENCE-RULES 8.1 step 3 accepts it: `MANIPULATED` when `score(H:manipulated) >= T` and a
supporting gate item for `H:manipulated` carries `LOCAL_EDIT` or `C2PA_AI_EDIT`. No region or
size condition: C2PA region-of-interest assertions are rare, and a signed generative removal
(Google Photos' `c2pa.deleted` with a composite type) is a content change whatever its size.
A store with both an AI-generated root and a later generative edit gets `C2PA_AI` and
`C2PA_AI_EDIT`; `AI_GENERATED` takes precedence (8.3). A generative edit already blocks
`C2PA_CAPTURE` (decision 1), so the two never come from one record. The other half of B-049, a
signed capture together with `LOCAL_EDIT` from matching, is a conflict pair (ADR-0016
section 4).

### 5. A trusted AI declaration in an incomplete summary is `META_AI`

In a `Trusted` store whose summary is cut or partly refused, a visible `c2pa.created` action
with an AI-generated type yields `META_AI` (B-052): the store says "AI-generated" and only the
completeness check withholds `C2PA_AI`; a cut can hide a failure, never add a declaration.

### 6. Validation depends on the reading date; `Invalid` is broader than a broken signature

No gate changes for B-051: an `Invalid` store yields no C2PA tag and its AI declaration is
`META_AI`, as before. The documents are corrected: `Invalid` also covers a signing certificate
that expired without a trusted time stamp, and SCRIPT-CONTRACT section 7 states the exception
that C2PA validation results depend on the bundled trust lists and on the reading date, which
is the envelope's `created_at`. Two intake runs of one file across a certificate's expiry can
therefore differ; within a run they cannot.

### 7. The interim trust list stays out

B-050: not bundled, for the reasons of `data/c2pa/README.md` (C2PA asks validators to keep ITL
signers apart; `allowed.pem` holds certificates of named individuals). The ITL would not change
the OpenAI sample (an expired certificate without a time stamp) and only one real `Valid` file
(Adobe) was seen. Revisited with the M6-05 counts (new backlog line).

## Consequences

- EVIDENCE-RULES section 7 (the `C2PA_CAPTURE` and `META_AI` rows, a new `C2PA_AI_EDIT` row, the
  intake bullets) and 8.1 step 3 change; `GateTag` gains `C2PA_AI_EDIT`. Implemented by M3-11;
  the four strict xfails of B-058 to B-061 become passing tests.
- Fewer `C2PA_CAPTURE` tags: a capture store that also declares `humanEdits` or lists a parent no
  longer reaches `AUTHENTIC` through C2PA. None of the M2-08 files is affected (P2 has only
  `computationalCapture`).
- `irr.intake/1` gains `ingredient_failure_codes` (optional, default empty) and normalised source
  types; the major version stays (no field is removed or changes meaning for records written
  before, which a new run re-measures anyway: one skill version per run).
- Changing `source-types.json` changes the tags it feeds; as before the sets are read at
  evaluation, so an update under a run is `GATES_CHANGED`.

## Alternatives considered

- **Block capture only on AI-involved types plus a list of known synthetic types:** an unknown or
  misspelled type would still pass; an allowlist fails closed.
- **Allow `humanEdits` with a capture:** most published photos are retouched; but the manifest
  does not bound the retouch, and `AUTHENTIC` from C2PA alone should mean an unaltered capture.
- **A size or region condition for `C2PA_AI_EDIT`:** needs region-of-interest assertions that
  real files rarely carry; a small generative removal can still change what a picture shows.
- **A new validation state for "expired without time stamp":** would make the record depend on
  an interpretation the SDK does not provide; the failure code already says it.
- **Bundling the ITL as a weaker tier:** needs a second trust level through the result model and
  the gates, for one real file seen so far.
