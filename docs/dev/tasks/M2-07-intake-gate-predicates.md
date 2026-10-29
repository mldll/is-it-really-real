# M2-07: Gate predicates `C2PA_CAPTURE`, `C2PA_AI`, `META_AI`

- Status: ready
- Tags: none (finalises the conditions in `docs/EVIDENCE-RULES.md` section 7: the PR stays
  open until the maintainer approves)
- Depends on: M2-06, M2-11, M2-12
- Read first: `docs/decisions/0013-c2pa-and-metadata-gates.md` (all),
  `docs/decisions/0007-gate-items-and-tag-inputs.md`, `docs/EVIDENCE-RULES.md` (sections 7, 8,
  10), `irr_common/board_gates.py` (`GateContext`, strict mode), `irr_common/intake_model.py`,
  `docs/TESTING.md` ("Gate predicates in tests")

## Goal

The first production predicates: the board computes `C2PA_CAPTURE`, `C2PA_AI` and `META_AI`
from a cited `irr.intake/1` record, exactly as ADR-0013 defines them, and `irr.intake/1`
declares its families. From here an intake output can decide `AI_GENERATED` (with `C2PA_AI`),
take part in `AUTHENTIC_CAPTURE`, support time and place claims, and raise a conflict.

## Deliverables

- `irr_common/gates/intake.py` (new): `intake_tags(ctx: GateContext) -> frozenset[GateTag]`,
  registered for `irr.intake/1`; `register_families("irr.intake/1", {"c2pa", "metadata",
  "jpeg"})` and `register_origin("irr.intake/1", "subject")` (ADR-0011 decision 6). Imported by
  `irr_common/gates/__init__.py`. Imports pydantic models from `intake_model` and the data
  tables only (no c2pa, Pillow or numpy: `board.py`'s header stays as it is); hashes the
  bundled trust list and AI rules once per process for the version check below.
- `irr_common/gates/keyframes.py` (new): `register_origin("irr.keyframes/1", "subject")`, no
  predicates and no families (keyframes are samples, not measurements to cite as `computed`).
- `irr_common/intake_model.py`: helpers `signed_capture_times(summary) -> list[datetime]`,
  `haversine_m(lat1, lon1, lat2, lon2) -> float` (pure).
- `docs/EVIDENCE-RULES.md` section 7: the three rows state the final conditions (ADR-0013
  sections 1-5) and drop "finalised in the milestone's `-00` spec" for them.
- `docs/ARCHITECTURE.md` (`gates/` row names `intake.py`), `docs/TESTING.md` (strict mode now
  covers a production predicate).
- `tests/test_gates_intake.py`: table-driven tests on intake records written with
  `RunDir.write_output` and traced to a subject; one end-to-end test per tag through
  `board.py init` → `intake.py` (in-process, test CA passed to `read_c2pa`) →
  `board.py evidence add` → `board.py verdict`.

## Interface

Inputs the predicate uses (`ctx.target_object` must be the record at `/result/files/<i>`):

| Tag | Condition (ADR-0013) |
|---|---|
| `C2PA_AI` | `c2pa.validation_state == "Trusted"`; the `parentOf` chain from the active manifest (`relationship`, `parent_label`; at most 16 links) is complete, every manifest on it has empty `failure_codes`, and its root has a `c2pa.created` action with an AI-generated source type |
| `C2PA_CAPTURE` | `Trusted`; active manifest has a `c2pa.created` action with a capture source type; no AI-involved source type in any action of the active manifest or of any ingredient (any relationship); for a claim target, the claim-value match below |
| `META_AI` | `metadata.ai_declarations` non-empty; or a manifest store that is present and not `Trusted` in which a `c2pa.created` action has an AI-generated source type; or, in a `Trusted` store, a manifest with its own `failure_codes` and a `c2pa.created` action with an AI-generated source type (generative edits never count, ADR-0013 section 3) |

Claim-value match for `C2PA_CAPTURE` on a claim target (`ctx.target` starts with `C`):

- `TimeValue`: signed capture times = the `when` of every `c2pa.created` action of the active
  manifest plus `signed_capture.datetime_original` (with `offset_time_original` when it is in
  EXIF form); each must parse with a time zone; times without a zone, and values that do not
  parse, are ignored (never raised: a raise would be a predicate error); at least one must
  remain and all must lie in `[value.start, value.end]`.
- `PlaceValue` with `lat`/`lon`/`radius_m`: `signed_capture.gps_lat/gps_lon` present and
  `haversine_m(...) <= radius_m` (R = 6 371 008.8 m).
- Any other value (`None`, name-only place): no `C2PA_CAPTURE`.
- Hypothesis targets: no comparison.

Record checks before any tag: the record validates as `IntakeFile` (else raise: a predicate
error, ADR-0012); its `sha256` appears in the envelope's `inputs` with a path under `input/`
(else no tags); the envelope's `result.tools.trust_list_sha256` and `ai_rules_sha256` equal
those of the installed bundled files (else no tags: ADR-0013 section 8, so a skill update or an
intake run against other anchors changes the recomputed tags). A pointer other than `/result/files/<i>` (including none and `/result`): no
tags, no warning.

## Acceptance criteria

1. Table tests: each row of the table yields its tag, and each single condition removed (state
   `Valid` or `Invalid`, no `c2pa.created`, source type `negativeFilm`, an AI ingredient, a
   composite type) removes it; `compositeWithTrainedAlgorithmicMedia` yields neither C2PA tag.
   `C2PA_AI` holds for an AI root edited by a trusted editor (`parentOf`), and not for a real
   photo with an AI `componentOf` ingredient, a chain with an untrusted or invalid link, or a
   chain longer than 16 links (that photo gets no `C2PA_CAPTURE` either).
2. `META_AI` for each declaration rule, and for a `Valid` (untrusted) manifest whose
   `c2pa.created` action declares `trainedAlgorithmicMedia`; not for a `Trusted` one (that is
   `C2PA_AI`); not for an untrusted manifest that records only a generative edit
   (`c2pa.edited` with `trainedAlgorithmicMedia`, or `compositeWithTrainedAlgorithmicMedia`).
   A trusted generative edit, in either form, yields no tag at all in M2 and blocks
   `C2PA_CAPTURE` (`C2PA_AI_EDIT` comes with M3-00, backlog B-049).
3. A record with both a trusted capture and an AI declaration yields `C2PA_CAPTURE` and
   `META_AI` together; with M2-12 the board's integrity is `CONFLICT`.
4. Time claim: `when` inside `[start, end]` → tag; one minute outside → none; EXIF time without
   offset only → none; mixed (one inside, one outside) → none.
5. Place claim: 999 m from the centre with radius 1000 → tag; 1001 m → none; name-only → none;
   no signed GPS → none.
6. Event, source and other claims, and claims without a value: no `C2PA_CAPTURE`; hypothesis
   targets: tag without comparison.
7. Pointers `/result`, `/result/files/0/c2pa`, none: no tags, no warning; a malformed record at
   `/result/files/0` (missing `c2pa`): `PREDICATE_ERROR` and verdict `UNVERIFIED` (M2-12).
8. A record whose `sha256` is not among the envelope's subject inputs: no tags.
9. I9 holds: changing `why`, `family`, `origin`, `strength`, `direction` or `kind` never changes
   the tags (extend the Hypothesis test to `irr.intake/1` records).
10. End to end: AI-signed fixture + `computed` item (family `c2pa`, strength 20) for
    `H:ai_generated` → `AI_GENERATED`, confidence `medium` (Q3); capture-signed fixture cited for
    `H:authentic` and for a matching time claim (one item each, strength 20) → `AUTHENTIC`
    (the tag replaces the claim's second origin, 8.2);
    the same with the fixture read against the bundled lists (untrusted) → `UNVERIFIED`.
    The whole chain (`board.py init`, `intake.py`, `evidence add`, `verdict`) runs in-process
    with one monkeypatch of the anchor loader `irr_common.c2pa_trust.load_trust_anchors()`
    (M2-03; no c2pa import), which both `read_c2pa` and the predicate's expected
    `trust_list_sha256` use (both call it through the module attribute, never a `from` import,
    and the predicate's per-process hash cache is filled on first use, not at import); there is no second loader,
    environment variable or CLI flag for anchors (M2-03 criterion 9).
11. `board.py` imports no c2pa, Pillow or numpy when loading predicates (subprocess check of
    `sys.modules` after `board.py check`).
12. `evidence-auditor` run; successful attacks become tests.
13. A record whose `tools.trust_list_sha256` or `tools.ai_rules_sha256` differs from the
    installed files yields no tags; changing the bundled file after adding the item gives
    `GATES_CHANGED` in `check`.

## Out of scope

M3 and M5 tags. Contradicting tags from signed capture times (`docs/dev/IDEAS.md` I-002).

## Decisions

- **`GateContext.pointer`** (new field). The predicate must tag only `/result/files/<i>`, and the
  context had no pointer; I9 already lets tags depend on it. The two tests that pin the
  context's fields now include it.
- **Subject check on path and sha256.** The record's `path` and `sha256` must both appear as one
  entry of the envelope's `inputs`, under `input/` (the spec names the sha256; intake writes both).
- **Incomplete summaries give no C2PA tag** (M2-03 follow-up): `truncated`, `dropped > 0`, or a
  chain that cannot be walked (a fork, a cycle, more than 16 manifests). `META_AI` is not
  affected: a cut summary can only hide declarations.
- **Chain length:** at most 16 manifests, the active one included (a chain of 16 still gives
  `C2PA_AI`, 17 gives nothing; AC1). A `parentOf` ingredient without a manifest (M2-03
  `ingredients_without_manifest`) leaves the chain `open`: no `C2PA_AI` (the origin is
  unknown), but it does not block `C2PA_CAPTURE`.
- **`source-types.json` is not hashed into the record.** The predicate reads the installed sets
  when it evaluates, so a change of the sets changes the recomputed tags (`GATES_CHANGED`)
  without a third hash in `tools`.
- **Hash caching:** the AI-rules hash is cached per path, modification time and size; the trust
  hash per anchor text (`c2pa_trust.load_trust_anchors()` is called through the module on every
  evaluation). Both are filled on first use, never at import, so the anchor monkeypatch of the
  tests reaches `read_c2pa` and the predicate alike and AC13 can change the files under a run.
- **`AI_RULES_PATH`** is defined in `gates/intake.py` (`metadata.py` imports Pillow);
  `test_ai_rules_path_is_the_one_metadata_applies` pins it to `metadata.RULES_PATH`.
- **`irr.keyframes/1`** counts in the `irr.intake/1` group (`register_origin(..., group=...)`),
  as the M2-11 notes state, so quoting `keyframes.json` adds no second group.
- **`signed_capture_times`** never raises: a `when` or `DateTimeOriginal` without a zone or that
  does not parse is left out (an exception would be a predicate error, ADR-0012).

## Outcome

## Follow-ups
