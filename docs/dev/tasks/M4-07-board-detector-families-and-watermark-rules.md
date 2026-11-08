# M4-07: Board: detector families, declared origins for every schema, `WATERMARK_AI` rules

- Status: done
- Tags: none
- Depends on: M4-00 (ADR-0021 accepted)
- Read first: `docs/decisions/0021-forensic-and-ai-generation-signals.md` (sections 1, 2, 6),
  `docs/EVIDENCE-RULES.md` (sections 3-5, 7, 8.1, 8.3, 9, 10), `irr_common/board_gates.py`,
  `irr_common/board_evidence.py` (`AI_DETECTOR_PREFIX`, family checks), `irr_common/board_rules.py`
  (conflict pairs, `AI_GENERATED` gate), `docs/TESTING.md`

## Goal

The board enforces the M4 rules before any M4 schema exists (rules before predicates, as M3-10
before M3-06): forensic families can only be `detector` evidence, a schema says which detector
families it measures, every production schema derives the origin of what it says, and the tag
`WATERMARK_AI` counts exactly like `META_AI`. After this task `forensics.py` and `aigen.py` only
register their declarations and predicate.

## Deliverables

- `irr_common/board_evidence.py`: `DETECTOR_FAMILIES = frozenset({"ela", "noise", "jpeg-dq",
  "copy-move"})` next to `AI_DETECTOR_PREFIX`; a family in that set or with that prefix requires
  kind `detector` (exit 2, message `family <f> is detector output: use --kind detector`), for
  every schema including `irr.test/*` and for files that are not envelopes.
- `irr_common/board_gates.py`:
  - `register_detector_families(schema, families)` and `declared_detector_families(schema)`;
    a family entry ending in `:*` (`ai-detector:*`) admits every family with that prefix.
  - At add time and in `check`: a `detector` item citing an envelope of a production schema
    (not `irr.test/*`) must name one of its declared detector families, else refused (exit 2) and
    `FAMILY_UNDECLARED`; a production schema without detector families cannot be cited as
    `detector`. Items citing files that are not envelopes are unchanged.
  - B-094: a `read` item quoting a recorded output of a production schema that declares neither
    an origin nor a resolver is refused (`READ_NOT_FETCHED`, message names the schema).
  - **Detector-only schemas** (ADR-0021 section 2): a production schema with declared detector
    families and no `computed` families can be cited only by `detector` items; any other kind
    is refused at add time (exit 2) and reported by `check` as `DETECTOR_ONLY`.
  - **Detector targets** (ADR-0021 sections 3 and 7, maintainer 2026-11-06): an item of family
    `ela`, `noise`, `jpeg-dq` or `copy-move`, or a `detector` item citing `irr.forensics/1` or a
    file under `forensics/maps/`, must have target `H:manipulated` and direction `supports`; an
    item of family `ai-detector:*`, or citing `irr.detectors/1` or a file under
    `aigen/plugin-input/`, must have target `H:ai_generated` and direction `supports`. Any other
    target or direction is refused at add time (exit 2) and reported by `check` as
    `DETECTOR_TARGET`.
  - `READ_REFUSED_SCHEMAS` gains `irr.forensics/1`, `irr.aigen/1` and `irr.detectors/1` (the
    names are fixed here, before the schemas exist).
  - `all_registered_schemas()`: every schema with any registration (predicates, families,
    detector families, origin, resolver, merge links), for the repository test below.
- `irr_common/board_evidence.py` (origins) and `board_rules.py` (labels): a `detector` item
  citing a file that is not an envelope but lies under one of the paths of ADR-0021 section 2's
  table carries the derived origin `subject` and that row's group label: `input/`,
  `intake/thumbs/`, `intake/keyframes/` and `search/upload/` → `schema:irr.intake/1`;
  `forensics/maps/` → `schema:irr.forensics/1`; `aigen/plugin-input/` → `schema:irr.aigen/1`.
  The origin is filled in when `--origin` is left out, a different given origin is refused
  (`ORIGIN_MISMATCH` in `check`). It is a new derived-origin step 4 in EVIDENCE-RULES section 5
  (detector items only), before the `agent` step, which becomes 5; `observed` and `inferred`
  items keep `agent`. The paths are compared case-insensitively on the run-relative path.
- `irr_common/board_rules.py`: `WATERMARK_AI` added wherever `META_AI` is a member: the
  `AI_GENERATED` gate with outside corroboration (8.1 step 2: the corroborating item's canonical
  origin differs from that of every item carrying `META_AI`, `ORIGIN_AI` or `WATERMARK_AI`), the
  conflict pairs (`C2PA_CAPTURE` and `ORIGIN_TRACED` against `WATERMARK_AI`), the conflict note.
- `docs/EVIDENCE-RULES.md`: section 3 (`family` row: detector families; the refused-at-add
  list gains a forensic family on another kind, a `detector` item naming an undeclared detector
  family, and the B-094 `read`), section 4 (forensic
  families are `detector`), section 7 (`register_detector_families`; table rows for
  `WATERMARK_AI`, M4, produced from `irr.aigen/1` at `/result/pictures/<i>/watermarks/<j>`; the
  forensic schema has no tags), 8.1 steps 1-2, 8.3 step 0 (the list of tags a predicate error can
  hide), section 5 (the new derived-origin step 4 and its group labels; the declared origins of
  `irr.forensics/1`, `irr.aigen/1` and `irr.detectors/1`, the last counting in the
  `irr.aigen/1` group, in the "Declared origins" and "Grouping" paragraphs, written here before
  the schemas exist; detector-only schemas; the sentence "the agent names the origin" for a
  `read` item quoting a schema without either no longer applies to production schemas), 9
  (`FAMILY_UNDECLARED` for detector items, the new violations `DETECTOR_ONLY` and
  `DETECTOR_TARGET`), section 4 again (the detector targets),
  10 (I1, I11 and I15 name `WATERMARK_AI`; I13 names the B-094 refusal and the three new
  `read`-refused schemas; I14 names the subject files;
  new **I16**: an item of family `ela`, `noise`, `jpeg-dq`, `copy-move` or `ai-detector:*`, or
  citing a detector-only schema, is never anything but `detector`; new **I17**: an item of a
  forensic family supports `H:manipulated` and an item of family `ai-detector:*` supports
  `H:ai_generated`, never another target or direction, so neither can contradict
  `H:authentic` or support it).
- `docs/BOARD-WALKTHROUGH.md`: no worked case changes (none uses the new tag); one line under
  the `META_AI` case says that `WATERMARK_AI` counts the same.
- Tests: `tests/test_board_evidence.py`, `tests/test_board_rules.py`, `tests/test_board_check.py`
  extended; the property tests of I1, I2, I11, I15 gain `WATERMARK_AI` (through an `irr.test/1`
  predicate that emits it); a new property test for I16; a repository test that every schema in
  `all_registered_schemas()` and every `SCHEMA` constant of the skill's scripts, outside
  `irr.test/*`, has a declared origin or a resolver.
- Existing tests that sample `detector` items citing production schemas change with the rule:
  `tests/test_gates_intake.py` (around line 843) and `tests/test_gates_firstseen.py` (around
  line 295) draw kinds that include `detector`; they keep their property for the other kinds
  and gain a case that the `detector` item is refused. Tests that add `ela` (or other forensic
  family) items to claims or other targets change with the detector-target rule:
  `tests/test_board_gates.py` (around line 416), `tests/test_board_traced_outputs.py` (around
  lines 246 and 493), `tests/test_board_fetched_files.py` (around line 303) and
  `tests/adversarial/test_board_m3_09_attacks.py` (around line 419). Each changed test is listed
  in "Decisions" with the reason.

## Interface

```python
def register_detector_families(schema: str, families: Iterable[str]) -> None: ...
def declared_detector_families(schema: str) -> frozenset[str] | None: ...
```

Detector-family match: `family in declared` or any `p` in `declared` with `p.endswith(":*")`
and `family.startswith(p[:-1])` and `len(family) > len(p) - 1`.

## Acceptance criteria

1. `computed`, `read`, `observed` or `inferred` with family `ela`, `noise`, `jpeg-dq`,
   `copy-move` or `ai-detector:x` is refused at add time (exit 2), also citing an `irr.test/1`
   envelope or a plain file; as `detector` it is accepted.
2. A `detector` item citing an `irr.intake/1` record is refused (intake declares no detector
   families); citing an `irr.test/1` envelope it is accepted with any family; citing a file that
   is not an envelope it is accepted as before.
3. A schema registered (in a test) with detector families `ela`, `ai-detector:*` accepts
   `ela` and `ai-detector:foo`, refuses `noise` and `ai-detector:` (empty name); `check`
   reports `FAMILY_UNDECLARED` when the registration changes under a board.
4. A `read` item quoting a recorded output of a schema outside `irr.test/*` that a test
   registers with a predicate but neither an origin nor a resolver (for example
   `irr.fixture/1`) is refused; the repository check, run against such a registration, reports
   it. `clear_gates_for_tests` removes only `irr.test/*`, so such a test removes its
   registration in a fixture teardown (and a test asserts that it is gone afterwards).
5. `WATERMARK_AI` on a supporting gate item for `H:ai_generated` with score >= T: without an
   outside item → not `AI_GENERATED`; with a `domain:` item whose origin differs → `AI_GENERATED`;
   with a `domain:` item whose origin equals that of a `META_AI` item → not.
6. `WATERMARK_AI` together with `C2PA_CAPTURE` or `ORIGIN_TRACED` on items of any kind, target,
   direction and strength → `CONFLICT`; the note names both tags and items.
7. A predicate error on an item whose tags would include `WATERMARK_AI` → `UNVERIFIED` (8.3
   step 0) with the standard note.
8. Invariants I1, I2, I11, I15 and I16 hold under the property tests (`hypothesis`, the suite's
   default profile); I3 and I4 unchanged.
9. A `detector` item citing `input/<subject>`, a file under `forensics/maps/` or
   `aigen/plugin-input/` (created in the test) with `--origin domain:example.com` is refused;
   without `--origin` it gets `subject`. A `detector` item on a map and one citing a recorded
   test record registered as `irr.forensics/1` (fixture registration, cleaned up as in
   criterion 4) for one target and direction count as **one** group; a map plus a subject file
   count in two groups (`irr.forensics/1`, `irr.intake/1`), both of origin `subject`.
10. A schema registered in a test with detector families and no `computed` families: `read`
    (quoting a string of its record), `observed` and `inferred` items citing it are refused
    (`DETECTOR_ONLY` in `check` when the registration changes under a board); a `read` item
    quoting a recorded output of a schema named `irr.forensics/1`, `irr.aigen/1` or
    `irr.detectors/1` is refused (`READ_NOT_FETCHED`).
11. Boards written before this task load and `check` unchanged unless they hold one of the
    refused combinations (then `FAMILY_UNDECLARED`, `DETECTOR_ONLY`, `READ_NOT_FETCHED`, or
    `ORIGIN_MISMATCH` for a `detector` item with a typed origin on one of the subject paths, as
    the rules say).
12. Detector targets: an `ela` item contradicting `H:authentic`, supporting `H:authentic`, or
    targeting a claim is refused; supporting `H:manipulated` it is accepted. An
    `ai-detector:x` item supporting `H:authentic` or contradicting `H:ai_generated` is refused;
    supporting `H:ai_generated` accepted. The same for `detector` items citing a map under
    `forensics/maps/` or a copy under `aigen/plugin-input/`. A board holding such an item from
    before the rule gets `DETECTOR_TARGET`. Worked case: a signed capture for `H:authentic`
    (strength 20) with supported context claims stays `AUTHENTIC` whatever forensic items the
    board holds (I17).
13. `evidence-auditor` run on the change; every successful attack becomes a test or a backlog
    item.

## Out of scope

The schemas and predicates themselves (M4-01, M4-04), detector plugins (M4-05), any change to
caps or thresholds.

## Decisions

- **`DETECTOR_FAMILIES` and `is_detector_family` live in `irr_common/board_model.py`**, next to
  `AI_DETECTOR_PREFIX` (where that constant already is), and `board_evidence.py` and
  `board_gates.py` import them. The `Evidence` model keeps refusing only `ai-detector:*` on
  another kind, so a board written before this task with a forensic family on another kind
  still loads; `check` reports it as `FAMILY_UNDECLARED` (as the spec's AC11 codes allow).
- **One function, `board_evidence.check_detector_rules`**, applies the detector rules in a
  fixed order (kind, detector-only, declared detector family, target) at add time and in
  `check`, raising `DetectorRuleError` with the `check` code. At add time it runs right after
  the board-output check, so a detector item on a production schema without detector families
  is `FAMILY_UNDECLARED` before its origin is looked at.
- **Detector-only** applies to any schema with a registered detector family and no registered
  `computed` family, `irr.test/*` included when a test registers one (a test schema without
  registrations stays open).
- **`forget_schema_for_tests(schema)`** removes every registration of one schema and returns
  it, and `restore_schema_for_tests` puts it back, for tests that register production-like names
  (`irr.fixture/<n>`, `irr.forensics/1`): once M4-01 registers `irr.forensics/1`, the tests'
  stand-in registrations no longer delete the production one (review finding).
  `clear_gates_for_tests` removes only `irr.test/*`, as before.
- **Detector targets judge the family and the cited file separately**
  (`board_gates.detector_targets` returns every target a rule requires): an `ai-detector:*`
  item on a forensic map, or a forensic family on a plugin copy, can support neither hypothesis
  (review finding: the first version returned on the family and let a map count as AI evidence).
- **Detector family entries** are families in canonical spelling (also an exact
  `ai-detector:<name>`) or the one prefix entry `ai-detector:*`; `noise:*` and the like are
  refused, since no family can match them (review finding).
- **Order of refusals:** the detector rules run before the origin rules, so once M4-01
  registers `irr.forensics/1` as detector-only, a `read` item quoting it is `DETECTOR_ONLY`, not
  `READ_NOT_FETCHED` (both refuse; AC10's `READ_NOT_FETCHED` holds while the schema has no
  registration, as tested).
- **AC11 side effect:** a `detector` item of an older board citing a file under `input/` (or
  another subject path) with origin `subject` raises no violation, but its group label changes
  from its family to `schema:irr.intake/1`, so it now shares a group with intake's `computed`
  items and the target's score can change. This follows the new grouping rule.
- **The repository test** (`tests/test_board_detectors.py`, `schemas_without_origin`) covers
  every schema in `all_registered_schemas()` and every `*SCHEMA = "irr..."` constant of a
  top-level script (it asserts that the scan finds `irr.intake/1`, `irr.fetch/1` and
  `irr.match/1`, so it cannot pass by reading nothing), excluding
  `irr.test/*`, the board's own schemas (never evidence) and `irr.doctor/1`: `doctor.py`
  prints its envelope and writes no file (`run_id` null), so it can never be a recorded output
  of a run. Today nothing else lacks an origin or resolver.
- **Derived-origin step 4** applies only to files that are not envelopes; a cited envelope
  under one of the paths (`intake/keyframes/<sha8>/keyframes.json`) keeps its schema's origin.
- **New tests** are in `tests/test_board_detectors.py` (AC1-AC12, I16 and I17 as one property
  test over `check_detector_rules`, the repository test) rather than spread over
  `test_board_evidence.py`, `test_board_rules.py` and `test_board_check.py`.
- **Changed existing tests**, each because the item it filed is now refused:
  - `tests/test_board_evidence.py`: the `ela` item of AC1 contradicted `H:manipulated`, now it
    supports it; the accepted `ai-detector:hive.v2` item of
    `test_ai_detector_family_needs_kind_detector` targeted `C1`, now `H:ai_generated`.
  - `tests/test_board_cli_check_verdict.py`: an `ela` detector item for `H:ai_generated` is now
    `ai-detector:x`; an `ela` detector item for `H:authentic` is now family `pixel-stats` (the
    tests check weak-only warnings, not forensic families).
  - `tests/test_board_gates.py` (I9 context test), `tests/test_board_fetched_files.py`
    (`ORIGIN_MISMATCH` of a detector item), `tests/test_board_traced_outputs.py` (computed on
    an undeclared production schema; computed and detector of one family in one group),
    `tests/adversarial/test_board_m3_09_attacks.py` (typed origin on a fetched page): family
    `ela` is now `pixel-stats`, a non-detector family, so each test keeps checking what it was
    written for.
  - `tests/adversarial/test_board_m3_09_attacks.py` (copy of a fetch output),
    `tests/adversarial/test_board_m3_03_attacks.py` and `test_board_m3_04_attacks.py`
    (unresolved pointers for every kind; one candidate counts once): a `detector` item citing
    `irr.fetch/1`, `irr.match/1` or `irr.firstseen/1` is now refused as `FAMILY_UNDECLARED`
    before its origin, and the tests assert that refusal for the `detector` kind.
  - `tests/test_board_invariants.py`: the generator keeps detector-family items on their only
    target and direction (as intake would); `WATERMARK_AI` joins the test's conflict, AI and
    support-gate sets (I1, I2, I11) and I15's corroborated tags; I9 draws only families that do
    not fix the target, since the target can change tags.
  - `tests/test_gates_intake.py` and `tests/test_gates_firstseen.py` need no change: their I9
    properties build items with the model and evaluate tags only; the matching refusal (a
    `detector` item citing `irr.intake/1`, `irr.match/1` or `irr.firstseen/1`) is
    `test_a_detector_item_citing_a_production_record_without_detector_families_is_refused`.
- **`docs/BOARD-WALKTHROUGH.md`**: the output blocks were regenerated because three notes now
  name `WATERMARK_AI`; no worked case, score or verdict changed.

## Outcome

The board enforces the M4 rules before the M4 schemas exist:
- detector families (`ela`, `noise`, `jpeg-dq`, `copy-move`, `ai-detector:*`) are `detector`
  evidence only;
- schemas declare detector families (`register_detector_families`), and detector-only schemas
  are cited only by `detector` items;
- detector output supports only its own hypothesis, with family and file judged separately;
- `detector` items on files about the subject derive origin `subject` and their schema's group;
- `read` cannot quote a production schema without an origin or resolver (B-094) nor the M4
  records;
- `WATERMARK_AI` counts exactly like `META_AI`.

`docs/EVIDENCE-RULES.md` sections 3, 4, 5, 7, 8.1, 8.3, 9 and 10 state the rules (I16, I17 new).

AC13: the evidence-auditor ran (`tests/adversarial/test_board_m4_07_attacks.py`, 16 cases).
- It found that a forensic map cited with an AI-detector family (and a plugin copy with a forensic
  family) was accepted for the other hypothesis, and passed `check` on an older board; the
  review fix closes all three (they pass now).
- It found one rule gap, which needs a maintainer decision (strict xfail, B-156).
- Everything else held: path case, family spellings, BOM copies of a detector-only record,
  copies of a forensics record, B-094 on older boards, `WATERMARK_AI` corroboration and
  conflicts on weak items.

## Follow-ups

- B-156 [ARCH] (strict xfail): a `detector` item of a non-detector family on the subject file
  or on a copied map, or an `observed` item on a map, can still contradict `H:authentic`; two
  such items take `AUTHENTIC` from a signed capture. For the maintainer, by M4-01.
- ADR-0021 section 7 says an item of any kind citing `irr.detectors/1` or a copy under
  `aigen/plugin-input/` has the AI-detector target; EVIDENCE-RULES and the code bind `detector`
  items only (an `observed` item on the plugin copy is the subject, so harmless). Align the
  ADR wording or the rule (with B-156).
