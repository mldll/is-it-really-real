"""Gate predicate registry: gate tags computed from cited files (EVIDENCE-RULES section 7, I9).

A gate tag says that a cited file shows a specific kind of evidence (a valid C2PA capture, an
earlier near-duplicate, ...). Tags are never taken from the agent: predicates registered per
output schema compute them from the cited envelope, the object at the evidence's pointer, the
evidence's target and the target claim's value. A predicate never sees `why`, `family`,
`origin`, `strength`, `direction` or `kind`, nor the target claim's wording or kind, nor the
board's other claims and items, so the agent's choices cannot influence a tag (I9); the rules
of section 8 check direction and kind where they matter.

Only a `.json` file that is a valid `irr` envelope of this run can yield tags; anything else
yields none. When any predicate for the document fails (raises, or returns something other than
a `frozenset[GateTag]`), the evidence gets no tags from that document and a warning names the
schema: a partial result could keep one tag while losing the tag that conflicts with it.
This holds per evidence item: another item citing the same document under a different pointer
is evaluated on its own and may keep its tags (rules that combine tags across items are M1-05's).
With strict mode on (`strict_gates_for_tests`), a wrong return type raises GatePredicateError
instead, so tests of a predicate fail fast.

Production predicates live in `irr_common.gates` (one module per output schema, registered when
imported), added by the milestones that create their schemas. Test-only predicates use schema
`irr.test/1` and are registered inside tests only (and by the developer walkthrough
`scripts/dev/board_demo.py`, in its own process). A tag says that the file shows the evidence,
not that the claim or hypothesis holds: statuses also need the scores (section 8).
"""

import importlib
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from irr_common.board_model import Board, ClaimValue, Evidence, GateTag
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import SCHEMA_RE, parse_any_envelope
from irr_common.jsonpointer import PointerError, resolve_pointer
from irr_common.rundir import RunDir

__all__ = [
    "TEST_SCHEMA_PREFIX",
    "GateContext",
    "GateEvaluation",
    "GatePredicate",
    "GatePredicateError",
    "GateTag",
    "clear_gates_for_tests",
    "compute_gate_tags",
    "evaluate_gate_bytes",
    "evaluate_gates",
    "register_gate",
    "registered_schemas",
    "strict_gates_for_tests",
]

TEST_SCHEMA_PREFIX = "irr.test/"


@dataclass(frozen=True)
class GateContext:
    """What a predicate may look at; every container in it is read-only.

    `document` is the cited envelope (dicts as read-only mappings, lists as tuples) and
    `target_object` the object at the evidence's pointer, or the envelope's `result` when the
    evidence has no pointer. `target` names the claim (or hypothesis) the evidence is about,
    and `claim_value` is that claim's (frozen) value: a `TimeValue` for a time claim, a
    `PlaceValue` for a place claim, None for other claims, claims without a value and
    hypotheses. Deliberately absent (invariant I9: tags depend on the file, the pointer and the
    target claim's value only): `why`, `family`, `origin`, `strength`, `direction` and `kind`,
    which the agent chooses freely; the target claim's text and kind, which the agent writes
    (the value's type gives the kind where a value exists); and the board's other claims.
    """

    schema: str
    document: Mapping[str, Any]
    target_object: Any
    target: str
    claim_value: ClaimValue | None


GatePredicate = Callable[[GateContext], frozenset[GateTag]]


@dataclass(frozen=True)
class GateEvaluation:
    """Tags computed for one evidence item and warnings for the board (`PREDICATE_ERROR`).

    An empty tag set says only that no gate is shown by the cited file, not that the evidence
    is weak or wrong.
    """

    tags: frozenset[GateTag]
    warnings: tuple[str, ...] = ()


class GatePredicateError(TypeError):
    """A predicate returned something other than a `frozenset[GateTag]` (strict mode only)."""


_REGISTRY: dict[str, list[GatePredicate]] = {}
_STRICT = False
_NO_TAGS = GateEvaluation(frozenset())


def register_gate(schema: str, predicate: GatePredicate) -> None:
    """Register `predicate` for output schema `schema` (`irr.<name>/<n>`).

    Several predicates per schema are allowed; an item's tags are the union of their results.
    Registering the same predicate twice for a schema has no further effect. Raises ValueError
    for a schema that is not an `irr` schema name.
    """
    if not re.fullmatch(SCHEMA_RE, schema):
        raise ValueError(f"invalid schema name {schema!r}: expected irr.<name>/<n>")
    predicates = _REGISTRY.setdefault(schema, [])
    if predicate not in predicates:
        predicates.append(predicate)


def clear_gates_for_tests() -> None:
    """Remove every predicate registered for a test schema (`irr.test/<n>`). Tests only.

    Production predicates stay registered, so tests that clean up do not disturb others.
    """
    for schema in [s for s in _REGISTRY if s.startswith(TEST_SCHEMA_PREFIX)]:
        del _REGISTRY[schema]


def strict_gates_for_tests(enabled: bool) -> None:
    """Make a predicate's wrong return type raise GatePredicateError (tests only).

    Off by default: at runtime a wrong return type yields no tags and a warning.
    """
    global _STRICT
    _STRICT = enabled


def _predicates(schema: str) -> tuple[GatePredicate, ...]:
    # Imported here, not at the top: production predicate modules import register_gate.
    importlib.import_module("irr_common.gates")
    return tuple(_REGISTRY.get(schema, ()))


def registered_schemas() -> list[str]:
    """Return the schemas that have at least one predicate, production modules loaded, sorted."""
    importlib.import_module("irr_common.gates")
    return sorted(schema for schema, predicates in _REGISTRY.items() if predicates)


def _freeze(value: Any) -> Any:
    """Return a read-only deep view of parsed JSON: dicts as mappings, lists as tuples."""
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _name(predicate: GatePredicate) -> str:
    module = getattr(predicate, "__module__", None) or "?"
    return f"{module}.{getattr(predicate, '__qualname__', type(predicate).__name__)}"


def _is_tag_set(value: object) -> bool:
    return isinstance(value, frozenset) and all(isinstance(tag, GateTag) for tag in value)


def evaluate_gate_bytes(data: bytes, evidence: Evidence, board: Board) -> GateEvaluation:
    """Compute the gate tags of `evidence` from `data`, the content of its cited file.

    Callers pass the bytes they hashed, so the tags belong to the recorded content. Yields no
    tags (and no warning) for a file that is not a `.json` `irr` envelope or whose schema has no
    predicate; no tags and a warning for an envelope of another run, a pointer that no longer
    resolves, or any failing predicate (see the module docstring).
    """
    file = evidence.file
    if Path(file).suffix.lower() != ".json":
        return _NO_TAGS
    try:
        document = parse_any_envelope(data, file)
    except BadInputError:
        return _NO_TAGS
    schema = str(document["schema"])
    predicates = _predicates(schema)
    if not predicates:
        return _NO_TAGS
    if document["run_id"] != board.run_id:
        return GateEvaluation(
            frozenset(), (f"{evidence.id}: {file} is the output of another run; no gate tags",)
        )
    try:
        target_object = (
            document["result"]
            if evidence.pointer is None
            else resolve_pointer(document, evidence.pointer)
        )
        context = GateContext(
            schema=schema,
            document=_freeze(document),
            target_object=_freeze(target_object),
            target=evidence.target,
            # Only the target claim's value: neither its wording nor another claim may change
            # this item's tags (I9).
            claim_value=next((c.value for c in board.claims if c.id == evidence.target), None),
        )
    except (PointerError, RecursionError) as err:
        reason = "nested too deeply" if isinstance(err, RecursionError) else str(err)
        return GateEvaluation(frozenset(), (f"{evidence.id}: {file}: {reason}; no gate tags",))
    tags: set[GateTag] = set()
    warnings: list[str] = []
    for predicate in predicates:
        try:
            result = predicate(context)
        except (Exception, SystemExit) as err:  # a predicate bug never crashes or yields a tag
            warnings.append(
                f"{evidence.id}: gate predicate {_name(predicate)} for {schema} raised "
                f"{type(err).__name__}; no gate tags from {file}"
            )
            continue
        if not _is_tag_set(result):
            message = (
                f"{evidence.id}: gate predicate {_name(predicate)} for {schema} returned "
                f"{type(result).__name__}, not frozenset[GateTag]; no gate tags from {file}"
            )
            if _STRICT:
                raise GatePredicateError(message)
            warnings.append(message)
            continue
        tags |= result
    if warnings:
        return GateEvaluation(frozenset(), tuple(warnings))
    return GateEvaluation(frozenset(tags))


def evaluate_gates(evidence: Evidence, run: RunDir, board: Board) -> GateEvaluation:
    """Recompute the gate tags of `evidence` from the current content of its cited file.

    `board_check.check_board` does not use it: it evaluates the bytes it has just hashed
    (`evaluate_gate_bytes`), so tags and hash belong to the same content. A
    cited file that can no longer be read under the intake rules yields no tags and a warning;
    `check` reports the file itself as a violation.
    """
    # Imported here: board_evidence imports this module to tag new evidence.
    from irr_common.board_evidence import read_cited_file, resolve_cited_file

    if Path(evidence.file).suffix.lower() != ".json":  # never an envelope: do not read it
        return _NO_TAGS
    try:
        path, canonical = resolve_cited_file(run, evidence.file)
        _, data = read_cited_file(path, canonical, keep=True)
    except (BadInputError, RefusedError) as err:
        return GateEvaluation(frozenset(), (f"{evidence.id}: {err.message}; no gate tags",))
    if data is None:  # pragma: no cover - keep=True always returns the bytes
        return _NO_TAGS
    return evaluate_gate_bytes(data, evidence, board)


def compute_gate_tags(evidence: Evidence, run: RunDir, board: Board) -> frozenset[GateTag]:
    """Return the gate tags of `evidence` recomputed from its cited file (warnings dropped).

    See `evaluate_gates`; use it when the warnings are needed.
    """
    return evaluate_gates(evidence, run, board).tags
