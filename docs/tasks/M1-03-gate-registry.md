# M1-03: Gate predicate registry

- Status: ready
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

## Outcome

## Follow-ups
