# M1-03: Gate predicate registry

- Status: done
- Tags: none
- Depends on: M1-02
- Read first: `docs/EVIDENCE-RULES.md` (sections 7 and 10, invariant I9)

## Goal

Gate tags are computed by the board from the content of cited files through predicates registered
per output schema. The agent cannot set or influence tags except by citing real files.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/board_gates.py`
- `skills/is-it-really-real/scripts/irr_common/gates/__init__.py` (imports all production
  predicate modules; none exist yet)
- Tag computation wired into `add_evidence` and available for recomputation
- `tests/test_board_gates.py` (registers test-only predicates for schema `irr.test/1` inside
  the tests, never in production code)

## Interface

```python
class GateTag(StrEnum):
    C2PA_CAPTURE, C2PA_AI, META_AI, NEAR_DUP, LOCAL_EDIT, EARLIER_COPY,
    ORIGIN_TRACED, ORIGIN_AI, CONTEXT_CONTRA, FACTCHECK_MATCH     # exactly the EVIDENCE-RULES table

@dataclass(frozen=True)
class GateContext:
    schema: str
    document: Mapping[str, Any]        # read-only view of the cited envelope
    target_object: Any                 # object at the evidence pointer (or the whole result)
    target: str                        # evidence target ID
    direction: str
    kind: str
    claims: Mapping[str, Claim]        # read-only
    # deliberately NOT included: why, family, origin, strength (invariant I9)

GatePredicate = Callable[[GateContext], frozenset[GateTag]]

def register_gate(schema: str, predicate: GatePredicate) -> None   # several per schema allowed
def clear_gates_for_tests() -> None                               # used only by tests
def compute_gate_tags(evidence: Evidence, run: RunDir, board: Board) -> frozenset[GateTag]
```

Rules:

- Only files that parse as an `irr` envelope (`read_any_envelope`) can yield tags; anything else
  yields an empty set.
- A predicate raising an exception yields an empty set **and** a board warning (never a crash,
  never a tag).
- A predicate returning a value that is not a `frozenset[GateTag]` raises a programming error in
  tests (fail fast), and yields no tags at runtime.
- Tags are stored on the evidence when added and recomputed from current files by `check` and
  `verdict` (M1-06); stored and recomputed tags must agree, otherwise `check` reports a violation.

## Acceptance criteria

1. A registered test predicate produces its tags for evidence citing an `irr.test/1` file, and
   no tags for evidence citing a non-envelope file or an unregistered schema.
2. Two predicates for one schema contribute the union of their tags.
3. Changing `why`, `family`, `origin` or `strength` of otherwise identical evidence never changes
   its tags (property test with Hypothesis).
4. The predicate receives the object at the evidence's pointer; a pointer to a different array
   element yields that element's tags.
5. An exception inside a predicate yields no tags and a warning naming the schema.
6. `GateContext.document` and `claims` cannot be mutated by predicates (mutation attempt raises).
7. Production code registers no predicates for `irr.test/1`.

## Out of scope

Real predicates (registered by the milestones that create their schemas).

## Decisions

- **All or nothing per document.** If any predicate for the cited document raises or returns a
  wrong type, the item gets no tags from it (not the union of the others) plus one warning per
  failing predicate. A partial result could keep `C2PA_CAPTURE` while losing the `C2PA_AI` that
  would make it a conflict. Module docstring of `board_gates`.
- **Warnings channel.** `evaluate_gates` / `evaluate_gate_bytes` return `GateEvaluation(tags,
  warnings)`; `compute_gate_tags` (spec interface) returns the tags only. `add_evidence` appends
  the warnings to `AddResult.notes`, which `board.py evidence add` prints. M1-06 maps them to
  `PREDICATE_ERROR`.
- **Same bytes.** Tags at add time are computed from the bytes that were hashed
  (`evaluate_gate_bytes`), so every cited `.json` file is now read in full at add time and is
  refused over `MAX_TEXT_BYTES` (16 MiB, exit 4) like other checked files. Added
  `envelope.parse_any_envelope` (bytes variant of `read_any_envelope`, same validation).
- **Envelope of this run only.** An envelope whose `run_id` is not the board's yields no tags and
  a warning, like `computed` evidence (M1-02). Only `.json` files are considered.
- **Read-only context.** `document` and `target_object` are deep read-only views
  (`MappingProxyType`, tuples); `claims` is a `MappingProxyType` of frozen claims. Without a
  pointer `target_object` is the envelope's `result`. A pointer that no longer resolves at
  recomputation yields no tags and a warning.
- **Strict mode.** "Wrong return type raises in tests" is a module flag
  (`strict_gates_for_tests`) that `tests/conftest.py` turns on for the session; off at runtime.
- **Test cleanup.** `clear_gates_for_tests` removes only `irr.test/*` registrations, so
  production predicates (imported lazily from `irr_common.gates`) survive test cleanup.
- **No `direction` or `kind` in `GateContext` (deviation from the interface above; approved
  by the maintainer 2026-10-26, ADR-0007, I9 reworded).** Both are
  chosen by the agent, and I9 allows tags to depend only on file content, pointer and claim
  values; the evidence-auditor showed a predicate could flip a tag with them
  (`tests/adversarial/test_board_gates_attacks.py`). `target` stays: it selects the claim whose
  value applies. Rules that need direction or kind (section 8) check them in M1-05.
- **Failures never escape.** A predicate raising `SystemExit` is caught like any exception (it
  would otherwise end `evidence add` with exit 0 and nothing written). An envelope written with
  the model's field name `schema_` instead of `schema` is not an envelope
  (`envelope.check_any_envelope`); `computed` intake uses the same check.
- **Stored tags typed.** `Evidence.gate_tags` is `list[GateTag]` (was any upper-case name), so a
  board with an unknown tag no longer loads. `GateTag` lives in `board_model` (the model needs
  it) and is re-exported by `board_gates`. `board.py` summaries show `gates <TAGS>`.

## Outcome

`irr_common/board_gates.py` (registry, read-only `GateContext`, `evaluate_gate_bytes`,
`evaluate_gates`, `compute_gate_tags`, strict mode for tests) and the empty `irr_common/gates/`
package; `GateTag` in `board_model.py` types `Evidence.gate_tags`. `add_evidence` tags new items
from the hashed bytes and reports predicate warnings; `board.py` summaries show `gates ...`.
Deviation: `GateContext` has no `direction` or `kind` (I9, see Decisions). Tests:
`tests/test_board_gates.py`, `tests/adversarial/test_board_gates_attacks.py`.

## Follow-ups

- [ARCH] Envelopes can be forged: an agent-written `.json` with this run's `run_id` and a real
  schema yields tags (as `computed` intake accepts it, M1-02). Decide how an output is tied to a
  script run before the first production predicate (M2-00). → Decided 2026-10-26: backlog
  B-014 (output ledger and subject binding).
- M1-05: count gate tags only from items whose kind can carry them (`computed`/`read`), or I1/I2
  can break when observed items cite a tagging envelope (auditor: 3 observed origins × ln 3 > T).
  → Decided 2026-10-26: gate items, EVIDENCE-RULES 8.0 and I11 (ADR-0007); M1-05 AC7, M1-07.
- M1-06: `verdict` must refuse on any violation, because recomputed tags use the current bytes
  without comparing `file_sha256`; map gate warnings to `PREDICATE_ERROR`. → M1-06 "Carried
  over".
- M2-00/M3-06: consider limiting tag-bearing pointers to `/result/...` (a pointer may aim at
  `/params` or `""`, the whole envelope); real predicates must validate `target_object`.
  → Backlog B-016. Related: `ORIGIN_AI` needs a second item → backlog B-015.
- `clear_gates_for_tests` removes only `irr.test/*` registrations; a test that registers for a
  production schema must remove it itself. → Documented in `docs/TESTING.md`.
