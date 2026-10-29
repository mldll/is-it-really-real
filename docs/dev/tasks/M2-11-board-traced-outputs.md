# M2-11: Board accepts only traced outputs; one group per output; families and origins declared per schema

- Status: done (PR open until the maintainer approves the EVIDENCE-RULES change)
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
- **`SCHEMA_CHANGED`.** `cited_schema` is "checked by `check` like the hash"; a mismatch can only
  come from a hand edit of `board.json` (the bytes are unchanged, or `FILE_CHANGED` fires
  first), so it gets its own violation code rather than borrowing `FILE_CHANGED` or
  `GATES_CHANGED`. Documented in EVIDENCE-RULES section 9. A `computed` item without
  `cited_schema` fails the model (the board does not load); the "older skill version" message
  is given only when `cited_schema` is the missing field.
- **`cited_schema` for any envelope.** It is the schema of the cited `.json` file when that file
  parses as an `irr` envelope of any run, else None, so the origin rule and the schema group
  apply to an envelope of another run or a hand-written one too (stricter than tracing).
- **Untraced note channel.** The note for an untraced envelope with predicates goes into
  `GateEvaluation.warnings`, as the "output of another run" note does (ADR-0011 decision 4), so
  `check` reports it as a `PREDICATE_ERROR` warning. See Follow-ups for M2-12.
- **Board schemas cited as `computed`** are refused with "the board's own output" and reported
  as `OUTPUT_UNTRACED` (ADR-0011 decision 2: never recorded outputs); the run-ID check is
  skipped for them so that message wins.
- **Ledger lookup path.** `board_gates.untraced_reason` looks up `run.relative(run.path / file)`,
  the form `RunDir.write_output` records (M2-10 follow-up). A ledger that cannot be read
  (malformed, a link, oversized) traces nothing: refused at add time, `OUTPUT_UNTRACED` naming
  the ledger in `check`, never a crash.
- **Group labels** carry a prefix: `schema:<group>`, `file:<path>`; families and kinds never
  contain `:` except `ai-detector:<name>`, so the three forms cannot collide. `register_origin`
  takes `group=<schema>` (default the schema itself); the field in `irr.rank/1` keeps its name
  `family_or_kind`.
- **`register_families` / `register_origin` replace** an earlier declaration (needed to test a
  family removed after citing, AC6); both validate their arguments (ValueError).
- **One output, one family (maintainer decision, 2026-10-29, in the M2-11 review).** ADR-0011
  decision 5 keyed other `computed` items by cited file. The reviewer showed that this counts
  more than before: two outputs of one method from one origin (ln 400 instead of ln 20), a
  `computed` and a `detector` item of one family (+ln 3), and a second `exif` output from a
  merged origin corroborating `META_AI`. Joining groups that share either key (union) avoided
  that but was not monotonic: a bridging item merged two groups, so adding contradicting
  evidence could undo a contradiction (evidence-auditor). The maintainer chose the third option:
  the group key stays family-or-kind (plus `schema:<group>` for declared-origin schemas), and
  `computed` items citing the same output (same sha256, any path, any target) of a schema
  without a declared origin must name one family: refused at add time, `FAMILY_SPLIT` in
  `check`. B-024 is closed by the refusal instead of by grouping; the key depends on the item
  alone, so adding an item never joins or splits groups. EVIDENCE-RULES section 5 and I3 state
  it; walkthrough Q4 notes it.
- **Board outputs are never evidence, of any kind** (evidence-auditor: a `read` item quoting
  `report/verdict.json` raised the next verdict's confidence). ADR-0011 decision 2 says board
  schemas are "never recorded outputs for evidence purposes"; the board refuses any item citing
  one (exit 2) and `check` reports `BOARD_OUTPUT_CITED`.
- **`cited_schema` from content, any file name** (evidence-auditor: an intake envelope saved as
  `.txt` escaped its schema group and origin rule). Cited files up to `MAX_TEXT_BYTES` are kept
  (`read_cited_file(keep_small=True)`) and parsed when they start with `{`; only `.json`
  envelopes yield tags or can be `computed`.
- **Second audit.** A UTF-8 BOM no longer hides an envelope's schema; a cited file over
  `MAX_TEXT_BYTES` that starts like JSON is refused (exit 4), since its schema cannot be read
  (media never starts with `{`); the invariant generator writes the item number into every
  envelope, so no two generated items cite identical bytes (it had generated boards intake
  refuses under "one output, one family"). Edited copies of an output (a header line, an extra
  key) still escape: strict xfail, follow-up below.
- **An envelope of another run cited as `computed`** is `OUTPUT_UNTRACED`, not
  `COMPUTED_NOT_OUTPUT` (ADR-0011 decision 4 keeps that code for a file that is not an envelope
  at all; reviewer).
- **The demo** gained `irr.test/2` (declared origin `subject`) for its intake stand-in
  (scenarios 3 and 5 cite one output under two families); numbers unchanged, three transcript
  lines differ.
- **Test helpers.** `tests/conftest.py`: `write_test_output` (spec), `record_test_file` (exact
  bytes, recorded), `gate_tags_in_temp_run` (tags of a board built without a run, as `check`
  computes them). The invariant generator gained a form for a declared-origin schema
  (`irr.test/2`); its "no predicate" form uses `irr.test/9`, since a production schema without
  declared families can no longer be cited as `computed`.

## Outcome

- The board enforces ADR-0011: `computed` cites a recorded output that traces to the subject
  with a declared family; only traced `.json` outputs yield tags; items citing a declared-origin
  schema carry its origin and count as one `schema:<group>` group; board outputs are never
  evidence. `check` adds `OUTPUT_UNTRACED`, `FAMILY_UNDECLARED`, `FAMILY_SPLIT`,
  `ORIGIN_MISMATCH`, `BOARD_OUTPUT_CITED`, `SCHEMA_CHANGED`.
- Deviation (maintainer decision in review): "one output, one family" replaces ADR-0011's
  per-file group key for schemas without a declared origin; the key stays family-or-kind.
- Beyond the spec: `BOARD_OUTPUT_CITED`, `SCHEMA_CHANGED`, `FAMILY_SPLIT`, `cited_schema` from
  content for any file name, refusal of large JSON-like cited files.
- Tests: `tests/test_board_traced_outputs.py`, `tests/adversarial/test_board_traced_outputs_attacks.py`
  (two audits), migrated board tests and property tests; walkthrough regenerated.

## Follow-ups

- (M2-12) The note for an untraced envelope (and for an envelope of another run) is a
  `PREDICATE_ERROR` warning. Once ADR-0012 makes every predicate error force `UNVERIFIED`, a
  `read` item quoting an injected or untraced envelope would block the verdict and the report
  would say the tags are unknown, although they are known to be none. Give these notes their
  own warning code, or exclude them from the predicate errors passed to `derive_verdict`.
- (M2-12) Until M2-12 requires another canonical origin for `META_AI` corroboration, a
  `computed` item of another family from the same origin corroborates it (8.1 step 2 as
  written). No production predicate yields `META_AI` before M2-07.
- (M3-00, M4-00) "One output, one family" bounds a schema without a declared origin to one
  family per output; two runs of a script at two paths (different bytes) may still be cited
  under two declared families. A schema measuring several things of the subject should declare
  origin `subject` (schema group); one measuring outside sources should declare one family.
- (any) `untraced_reason` reads the ledger twice per item and `check` calls it up to twice per
  `computed` item (O(items x ledger), ledger capped at 16 MiB); cache the latest records per
  `check` if boards grow (reviewer).
- (any) `declared_families` accepts any family for `irr.test/*` in production too; harmless
  without a forged ledger line, but a production guard could refuse test schemas outright
  (reviewer).
- [ARCH] (M3-00) `cited_schema` comes from exact envelope parsing: a copy of a subject output
  with any edit that keeps its text (a header line, an extra key, a wrapper, a trailing NUL)
  is not recognised, so a `read` item quoting it escapes the declared origin and schema group
  (`META_AI` alone reached `AI_GENERATED`, `high`). Strict xfail
  `test_an_edited_copy_of_a_subject_output_cannot_corroborate_the_subject`. Closing it needs a
  rule, e.g. a quote matching text of a recorded subject output inherits its origin.
- (M3-00, M4-00) "One output, one family" covers `computed` items only and same bytes only: two
  recorded runs of a multi-family schema without a declared origin (different `created_at`)
  cited as two families, plus a `detector` item of a third family and a `read` item, reached a
  ratio of 1200 from one measurement of one origin. Schemas measuring the subject should
  declare origin `subject` (schema group covers every kind).
- Spec-permitted, from the audit: for a schema without a declared origin the origin of
  `computed` and `read` items is still typed by the agent, so one output cited as `computed`
  from `subject` and as `read` from `domain:x` is two origins (backlog B-013/B-030).
