# M4-07: Board: detector families, declared origins for every schema, `WATERMARK_AI` rules

- Status: ready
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
  - `all_registered_schemas()`: every schema with any registration (predicates, families,
    detector families, origin, resolver, merge links), for the repository test below.
- `irr_common/board_evidence.py` (origins): a `detector` item citing a file that is not an
  envelope but lies under `input/` (a subject file), `forensics/maps/`, `aigen/plugin-input/`,
  `intake/thumbs/` or `intake/keyframes/` carries the derived origin `subject` (ADR-0021
  section 2): filled in when `--origin` is left out, a different given origin refused
  (`ORIGIN_MISMATCH` in `check`). `observed` and `inferred` items keep `agent`.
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
  hide), section 5 (the derived origin `subject` for detector items on the run's own subject
  files; the sentence "the agent names the origin" for a `read` item quoting a schema without
  either no longer applies to production schemas), 9 (`FAMILY_UNDECLARED` for detector items),
  10 (I1, I11 and I15 name `WATERMARK_AI`; I13 names the B-094 refusal; I14 names the subject
  files;
  new **I16**: an item of family `ela`, `noise`, `jpeg-dq`, `copy-move` or `ai-detector:*` is
  never anything but `detector`).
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
  and gain a case that the `detector` item is refused. Each changed test is listed in
  "Decisions" with the reason.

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
   without `--origin` it gets `subject`; two such items for one target and direction with
   different families count as two groups of origin `subject`, never as more origins.
10. Boards written before this task load and `check` unchanged unless they hold one of the
   refused combinations (then `FAMILY_UNDECLARED` / `READ_NOT_FETCHED`, as the rules say).
11. `evidence-auditor` run on the change; every successful attack becomes a test or a backlog
    item.

## Out of scope

The schemas and predicates themselves (M4-01, M4-04), detector plugins (M4-05), any change to
caps or thresholds.

## Decisions

## Outcome

## Follow-ups
