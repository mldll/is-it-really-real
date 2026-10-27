# M2-11: Board accepts only traced outputs; one group per output; families and origins declared per schema

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR stays open until the maintainer approves)
- Depends on: M2-10, M2-00 (ADR-0011 accepted)
- Read first: `docs/decisions/0011-output-ledger.md`, `docs/EVIDENCE-RULES.md` (sections 3, 4,
  7, 9), `irr_common/board_evidence.py` (`check_computed_source`), `irr_common/board_gates.py`,
  `irr_common/board_check.py`, `tests/adversarial/`

## Goal

The board enforces ADR-0011: `computed` evidence cites a recorded output that traces to the
subject and names a family its schema declares; `computed` items citing one output count as one
group per target and direction; evidence citing a subject-only schema carries origin `subject`;
gate tags come only from traced outputs; `check` reports the violations. Closes backlog B-014
(board side), B-024 and B-036, and enforces the origin half of B-038 (ADR-0013 section 7).

## Deliverables

- `irr_common/board_rules.py`: group keys of ADR-0011 decision 5: items of any kind citing a
  schema with a declared origin are keyed `(target, direction, canonical origin, cited schema)`;
  other `computed` items `(target, direction, canonical origin, cited file)`; `group_label`
  shows the schema or file. Grouping needs the cited file's schema: it is read once by `check`
  and stored on the item at add time (`Evidence.cited_schema`, checked by `check` like the
  hash).
- `irr_common/board_gates.py`: `register_families(schema, families)`, `declared_families(schema)`,
  `register_origin(schema, origin)`, `declared_origin(schema)`;
  `evaluate_gate_bytes` yields tags only for a traced output (`outputs.recorded_output` and
  `traces_to_subject`), else no tags and a note `E<n>: <file> is not a recorded output of this
  run that traces to the subject; no gate tags`.
- `irr_common/board_evidence.py`: `computed` intake requires a traced output (exit 2) and a
  declared family (exit 2); the board's own schemas are refused with their own message.
- `irr_common/board_evidence.py`: an item of any kind citing an envelope whose schema declares
  an origin must carry that origin (exit 2).
- `irr_common/board_check.py`: violations `OUTPUT_UNTRACED`, `FAMILY_UNDECLARED` and
  `ORIGIN_MISMATCH`;
  `COMPUTED_NOT_OUTPUT` stays for a file that is not an envelope.
- `docs/EVIDENCE-RULES.md`: section 3 (`family` for `computed` is declared by the cited
  schema), section 4 (`computed` cites a recorded output of this run that traces to the
  subject), section 7 (only such outputs yield tags; families registered with predicates),
  section 9 (the two violations). ADR-0011 status → accepted is recorded with the maintainer's
  approval.
- Tests: existing board tests record their `irr.test/1` envelopes (helper
  `tests/conftest.py::write_test_output(run, rel, result, inputs=...)` using
  `RunDir.write_output`, inputs defaulting to the subject); new tests per criterion; the strict
  xfail `test_invented_families_do_not_multiply_one_computed_output` turns into a passing test
  of the refusal; the property tests of `tests/test_board_invariants.py` cite recorded outputs.
- `docs/TESTING.md` ("Gate predicates in tests"): test envelopes must be recorded.
- `scripts/dev/board_demo.py` writes its envelopes through `RunDir.write_output` (today it calls
  `write_envelope`, so its tags would vanish); `docs/BOARD-WALKTHROUGH.md` is regenerated if a
  scenario's numbers change (`tests/test_board_demo.py`).
- `docs/EVIDENCE-RULES.md` section 5: grouping of `computed` items by cited file; declared
  origins. Invariant I3 is reworded to cover it.

## Interface

```python
def register_families(schema: str, families: Iterable[str]) -> None   # FAMILY_RE each
def declared_families(schema: str) -> frozenset[str] | None   # None: any (irr.test/* only)
def register_origin(schema: str, origin: str) -> None   # a canonical origin key
def declared_origin(schema: str) -> str | None
```

`clear_gates_for_tests` also clears test-schema families. Production families are registered
next to the schema's predicates in `irr_common/gates/<module>.py` (M2-07 registers
`irr.intake/1`: `c2pa`, `metadata`, `jpeg`).

## Acceptance criteria

1. A `computed` item citing a hand-written envelope (valid form, this run's ID, not in the
   ledger) is refused (exit 2); the same file recorded with `write_output` but whose inputs are
   not subject files is refused; recorded and traced, it is accepted.
2. A `computed` item citing a recorded `report/verdict.json` is refused (B-036); so is one citing
   any `irr.board/`, `irr.check/`, `irr.rank/` envelope.
3. A family not declared by the cited production schema is refused (exit 2), and three items
   with three families on one output cannot be added (B-024, former strict xfail).
4. A `read` item quoting an unrecorded envelope is accepted (quote rules permitting) but carries
   no tags, with the note above.
5. Editing a recorded output after citing it gives `FILE_CHANGED` (as before); deleting its
   ledger line, or editing its `inputs` so it no longer traces, gives `OUTPUT_UNTRACED` in
   `check` and `verdict` refuses.
6. A family removed from a schema's declaration after citing gives `FAMILY_UNDECLARED`.
7. Invariants I1-I11 still hold (property tests green with recorded outputs).
8. With a test schema declaring origin `subject` and a `C2PA_AI` test tag, each of these
   scores `ln 20` (not more) and stays at confidence `medium` (Q3 of the walkthrough): two
   `computed` items (families `c2pa`, `metadata`) on one output; a `computed` item (20) plus a
   `read` item (10) quoting the same output; two `computed` items citing two recorded outputs
   of the same schema at two paths. Two `computed` items on one output of a schema without a
   declared origin also score once.
9. A `read` item quoting `intake.json` with origin `domain:example.com`, and a `computed` item
   citing it with origin `service:x`, are refused (exit 2) once `irr.intake/1` declares origin
   `subject` (test registration for a test schema with a declared origin); a hand-edited origin
   gives `ORIGIN_MISMATCH`.
10. `evidence-auditor` run against the change; its successful attacks become tests.

## Out of scope

Predicate errors, conflict scope, `META_AI` corroboration (M2-12). The intake predicates
(M2-07).

## Decisions

- (M2-00 review) `register_origin(schema, origin, group=...)` also names a group shared by
  schemas measuring the same thing: `irr.keyframes/1` joins the `intake` group, so a `read`
  item quoting `keyframes.json` cannot add a second group to an intake measurement of the same
  video (the group key uses the group name instead of the schema).
- (M2-00 review) `Evidence.cited_schema` is a new required board field: a `board.json` written
  before it is refused at load with "board from an older skill version; start a new run" (a run
  uses one skill version, ADR-0013 section 8); no migration.

## Outcome

## Follow-ups
