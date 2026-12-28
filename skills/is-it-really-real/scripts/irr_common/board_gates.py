"""Gate predicate registry: gate tags computed from cited files (EVIDENCE-RULES section 7, I9).

A gate tag says that a cited file shows a specific kind of evidence (a valid C2PA capture, an
earlier near-duplicate, ...). Tags are never taken from the agent: predicates registered per
output schema compute them from the cited envelope, the object at the evidence's pointer, the
evidence's target and the target claim's value. A predicate never sees `why`, `family`,
`origin`, `strength`, `direction` or `kind`, nor the target claim's wording or kind, nor the
board's other claims and items, so the agent's choices cannot influence a tag (I9); the rules
of section 8 check direction and kind where they matter.

Only a `.json` file that is a valid `irr` envelope of this run, recorded in the output ledger
and tracing to the subject (`irr_common.outputs`, ADR-0011), can yield tags; anything else
yields none (an untraced envelope with predicates gets a note saying so). Only the envelope's
result can: a pointer outside `/result` (`/params`, `""`, `/inputs/0`) yields no tags and no
warning, whatever the schema (ADR-0013 section 5). When any predicate for the document fails
(raises, or returns something other than a `frozenset[GateTag]`), the evidence gets no tags from
that document and a predicate error names the schema: a partial result could keep one tag while
losing the tag that conflicts with it. While any item has a predicate error, the verdict is
`UNVERIFIED` (ADR-0012, EVIDENCE-RULES 8.3 step 0).
This holds per evidence item: another item citing the same document under a different pointer
is evaluated on its own and may keep its tags (rules that combine tags across items are M1-05's).
With strict mode on (`strict_gates_for_tests`), a wrong return type raises GatePredicateError
instead, so tests of a predicate fail fast.

Each output schema also declares, next to its predicates, the method families it measures
(`register_families`: a `computed` item citing it must name one) and, for schemas that measure
only the subject, the origin every item citing it must carry and the group it counts in
(`register_origin`, EVIDENCE-RULES section 5). Test schemas without a declaration accept any
family and origin; a production schema without declared families cannot be cited as `computed`.
A schema whose objects record a source URL registers an origin resolver instead of a declared
origin (`register_origin_resolver`: the object at an item's pointer gives the origin the item
must carry, ADR-0015 section 3), and may register merge links (`register_merge_links`: the
origin pairs one object shows to be one source, section 5). `read` items never cite the board's
own schemas nor `READ_REFUSED_SCHEMAS` (section 2).

A schema may also register one item rule (`register_item_rule`, ADR-0026 section 3): a function
that refuses an item citing its envelope for how the item is filed (its kind, family, target,
direction or pointer). Unlike a predicate it sees those fields, because it never gives a tag: it
can only refuse (`CONTEXT_RULE`), at add time and in `check`.

A schema may register a note per tag (`register_gate_note`, M5-04): a function that says, from
the same `GateContext`, what an item's tag rests on (the sun's computed range and the crop; the
review and its publisher). `check` builds the notes of every item's computed tags
(`gate_notes`) and the verdict shows them; a note never gives or removes a tag.

A schema may register whether a cited record signs a value of the target claim's kind
(`register_signed_value`, ADR-0030 section 12; `irr.intake/1` only): `signs_claim_value` reads
it from the same `GateContext`, and the clamps of EVIDENCE-RULES section 3 spare a contradicting
item whose record signs a value outside the claim. It gives no tag and never raises a strength.

Claims mode has three tags of its own (EVIDENCE-RULES section 11, M9-07, M11-01), none given on a
media board. `FACTCHECK_RATED` comes from a claims-mode predicate (`register_claims_gate`,
`irr.fetch/1` only), run like any other except for tracing: a fetch output lists no inputs, so it
is enough that it is a recorded output of this run with these bytes and this run's ID
(`_recorded_here`). `SOURCE_QUOTED` has no predicate: the board derives it for a `read` item
quoting a fetched page's `.txt` (`_quotes_a_page`), because quoting is what it states; and so for
`OFFICE_RECORD`, on such an item only (`_office_record`), which also reads the target claim's kind
and span, the item's quote and the checked text, since it states whose figure is quoted. No other
tag depends on them.

Production predicates live in `irr_common.gates` (one module per output schema, registered when
imported), added by the milestones that create their schemas. Test-only predicates use schema
`irr.test/1` and are registered inside tests only (and by the developer walkthrough
`scripts/dev/board_demo.py`, in its own process). A tag says that the file shows the evidence,
not that the claim or hypothesis holds: statuses also need the scores (section 8).
"""

import hashlib
import importlib
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any

from irr_common import outputs
from irr_common.board_model import (
    AI_DETECTOR_PREFIX,
    DETECTOR_FAMILIES,
    FAMILY_MAX,
    FAMILY_RE,
    Board,
    ClaimValue,
    Evidence,
    GateTag,
)
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import SCHEMA_RE, parse_any_envelope
from irr_common.jsonpointer import PointerError, resolve_pointer
from irr_common.offices import holds_figures, office_for
from irr_common.origin import archived_url, check_origin, hides_archived_url, normalize_origin
from irr_common.rundir import RunDir

__all__ = [
    "READ_REFUSED_SCHEMAS",
    "SUBJECT_SIDE_PATHS",
    "TEST_SCHEMA_PREFIX",
    "GateContext",
    "GateEvaluation",
    "GatePredicate",
    "GatePredicateError",
    "GateTag",
    "ItemRule",
    "ItemView",
    "all_registered_schemas",
    "clear_gates_for_tests",
    "compute_gate_tags",
    "declared_detector_families",
    "declared_families",
    "declared_origin",
    "detector_family_declared",
    "detector_only",
    "detector_targets",
    "evaluate_gate_bytes",
    "evaluate_gates",
    "evaluate_uncited",
    "family_known",
    "forget_schema_for_tests",
    "gate_notes",
    "has_item_rule",
    "has_origin_resolver",
    "item_rule_refusal",
    "known_families",
    "merge_links",
    "origin_group",
    "origin_hint",
    "read_citable",
    "register_claims_gate",
    "register_detector_families",
    "register_families",
    "register_gate",
    "register_gate_note",
    "register_item_rule",
    "register_merge_links",
    "register_origin",
    "register_origin_hint",
    "register_origin_resolver",
    "register_signed_value",
    "registered_schemas",
    "resolve_origin",
    "restore_schema_for_tests",
    "signs_claim_value",
    "strict_gates_for_tests",
    "subject_side_group",
    "thaw",
    "untraced_reason",
]

TEST_SCHEMA_PREFIX = "irr.test/"
# ADR-0015 section 2: their strings are URLs the agent chose, engine reports or page excerpts,
# so a quote of them would give an agent-chosen string an outside origin.
# ADR-0021 section 2: the forensic, watermark and plugin records hold statuses, rule names and
# plugin text, not facts stated by a source (the names are fixed before the schemas exist).
# ADR-0026 section 1: the sun record holds the agent's own observation words and computed
# numbers, not facts stated by a source.
# ADR-0026 section 7: a factcheck record holds the agent's query, search links and what an index
# reports about pages; the agent quotes the fetched review page instead.
# M9-07: a search record holds the agent's query, search links and result addresses.
# `irr.fetch/1` has one exception, in claims mode only: a ClaimReview's `claimReviewed`
# (`board_evidence.required_origin`, M9-07).
READ_REFUSED_SCHEMAS = frozenset(
    {
        "irr.context/1",
        "irr.factcheck/1",
        "irr.revsearch/1",
        "irr.fetch/1",
        "irr.match/1",
        "irr.firstseen/1",
        "irr.forensics/1",
        "irr.aigen/1",
        "irr.detectors/1",
        "irr.search/1",
    }
)
FORENSICS_SCHEMA = "irr.forensics/1"
DETECTORS_SCHEMA = "irr.detectors/1"
# ADR-0021 section 2: files the run holds about the subject itself, by run-relative directory
# (compared case-insensitively), and the group their `detector` items count in. Their derived
# origin is `subject` (EVIDENCE-RULES section 5, derived-origin step 4).
SUBJECT_SIDE_PATHS: tuple[tuple[str, str], ...] = (
    ("input/", "irr.intake/1"),
    ("intake/thumbs/", "irr.intake/1"),
    ("intake/keyframes/", "irr.intake/1"),
    ("match/frames/", "irr.intake/1"),  # ADR-0032 Q10: frames sampled near a keyframe
    ("search/upload/", "irr.intake/1"),
    ("forensics/maps/", "irr.forensics/1"),
    ("aigen/plugin-input/", "irr.aigen/1"),
)
# ADR-0021 sections 3 and 7: where detector output may point (target, direction).
FORENSIC_TARGET = "H:manipulated"
AI_DETECTOR_TARGET = "H:ai_generated"
# The open watermark family of `irr.aigen/1`: a check shows a payload or nothing, and nothing is
# not evidence of a real photo (ADR-0021 section 6; B-157), so it only supports H:ai_generated.
WATERMARK_FAMILY = "watermark"
AIGEN_SCHEMA = "irr.aigen/1"  # its watermark checks, cited by any kind, take the same target
# A detector family entry: a family in canonical spelling (`FAMILY_RE`), or the prefix entry
# `ai-detector:*` (every AI detector name; the only family form with a `:`).
_DETECTOR_PREFIX_ENTRIES = frozenset({AI_DETECTOR_PREFIX + "*"})


@dataclass(frozen=True)
class GateContext:
    """What a predicate may look at; every container in it is read-only.

    `document` is the cited envelope (dicts as read-only mappings, lists as tuples) and
    `target_object` the object at the evidence's `pointer`, or the envelope's `result` when the
    evidence has no pointer (`pointer` None), so a predicate can tag only the objects its schema
    defines (ADR-0013 section 5). `target` names the claim (or hypothesis) the evidence is about,
    and `claim_value` is that claim's (frozen) value: a `TimeValue` for a time claim, a
    `PlaceValue` for a place claim, None for other claims, claims without a value and
    hypotheses. Deliberately absent (invariant I9: tags depend on the file, the pointer and the
    target claim's value only): `why`, `family`, `origin`, `strength`, `direction` and `kind`,
    which the agent chooses freely; the target claim's text and kind, which the agent writes
    (the value's type gives the kind where a value exists); and the board's other claims.

    `subject_files` holds the `(path, sha256)` of the board's subject files, fixed at `init`
    (not the agent's choice after it), so a predicate can refuse a record of another file
    (ADR-0030 section 14.1, B-247); None where no board is read (`evaluate_uncited`, whose tags
    only lower a verdict).
    """

    schema: str
    document: Mapping[str, Any]
    target_object: Any
    pointer: str | None
    target: str
    claim_value: ClaimValue | None
    subject_files: frozenset[tuple[str, str]] | None = None


GatePredicate = Callable[[GateContext], frozenset[GateTag]]


@dataclass(frozen=True)
class ItemView:
    """How an item is filed, as an item rule sees it (`register_item_rule`): the fields the
    agent chooses and a predicate must never see (I9). A rule reads them only to refuse."""

    kind: str
    family: str | None
    target: str
    direction: str
    pointer: str | None
    # Every claim of the board by ID with its value (None without one), read-only: a rule may
    # compare a record's other claim with the board's (ADR-0028 Q11). Predicates never see it.
    claims: Mapping[str, Any] = field(default_factory=lambda: MappingProxyType({}))


# (item, context, the item's evaluated gate tags) -> None, or why the item is refused.
ItemRule = Callable[[ItemView, GateContext, frozenset[GateTag]], str | None]
# (context) -> one line saying what a tag of the item rests on (`register_gate_note`).
GateNote = Callable[[GateContext], str]
# Whether the cited record signs a value of the target claim's kind (ADR-0030 section 12).
# The cited record's context and every latest output of its schema in the run (parsed, read-only),
# so a reading of the same file elsewhere can withhold the signed value (ADR-0030 section 14.2).
SignedValue = Callable[[GateContext, Sequence[Mapping[str, Any]]], bool]
# (document, target_object, pointer) -> origin key or None; both read-only views (`_freeze`).
OriginResolver = Callable[[Mapping[str, Any], Any, str | None], str | None]
# (document, target_object, pointer) -> the origin pairs the object links.
MergeLinker = Callable[[Mapping[str, Any], Any, str | None], frozenset[frozenset[str]]]


@dataclass(frozen=True)
class GateEvaluation:
    """Tags computed for one evidence item, with what kept tags from it.

    `warnings` are predicate errors (`check` reports them as `PREDICATE_ERROR`): a predicate
    failed or its object could not be reached, so the item's tags are unknown and the verdict is
    `UNVERIFIED` (ADR-0012). `notes` say why a file of a schema with predicates yields no tags
    although nothing failed (an envelope of another run, or one that is not a traced output;
    `check` reports them as `UNTRACED_ENVELOPE`): its tags are known to be none. An empty tag
    set without warnings says only that no gate is shown by the cited file, not that the
    evidence is weak or wrong.
    """

    tags: frozenset[GateTag]
    warnings: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()


class GatePredicateError(TypeError):
    """A predicate returned something other than a `frozenset[GateTag]` (strict mode only)."""


_REGISTRY: dict[str, list[GatePredicate]] = {}
# Predicates run on a claims board only (`register_claims_gate`, M9-07).
_CLAIMS_REGISTRY: dict[str, list[GatePredicate]] = {}
_FAMILIES: dict[str, frozenset[str]] = {}
_DETECTOR_FAMILIES: dict[str, frozenset[str]] = {}
# schema -> (origin its evidence must carry, schema whose group it counts in)
_ORIGINS: dict[str, tuple[str, str]] = {}
# schema -> (resolver, schema whose group its items count in)
_RESOLVERS: dict[str, tuple[OriginResolver, str]] = {}
_MERGE_LINKS: dict[str, MergeLinker] = {}
_ITEM_RULES: dict[str, ItemRule] = {}
_SIGNED_VALUES: dict[str, SignedValue] = {}
# A schema's hint for a citation its origin resolver refuses (ADR-0030 section 13, B-252).
OriginHint = Callable[[Mapping[str, Any], str | None], str | None]
_ORIGIN_HINTS: dict[str, OriginHint] = {}
_GATE_NOTES: dict[str, dict[GateTag, GateNote]] = {}
_STRICT = False
_BOM = b"\xef\xbb\xbf"
_NO_TAGS = GateEvaluation(frozenset())


def register_gate(schema: str, predicate: GatePredicate) -> None:
    """Register `predicate` for output schema `schema` (`irr.<name>/<n>`).

    Several predicates per schema are allowed; an item's tags are the union of their results.
    Registering the same predicate twice for a schema has no further effect. Raises ValueError
    for a schema that is not an `irr` schema name.
    """
    _check_schema(schema)
    predicates = _REGISTRY.setdefault(schema, [])
    if predicate not in predicates:
        predicates.append(predicate)


def register_claims_gate(schema: str, predicate: GatePredicate) -> None:
    """Register `predicate` for output schema `schema` on claims boards only (M9-07).

    It is run as `register_gate`'s are, except that the cited output need not trace to the
    input: it must be a recorded output of this run with the cited bytes and this run's ID, the
    condition a `read` item quoting a fetched `.txt` meets. On a media board it is never run.
    Raises ValueError for a schema that is not an `irr` schema name.
    """
    _check_schema(schema)
    predicates = _CLAIMS_REGISTRY.setdefault(schema, [])
    if predicate not in predicates:
        predicates.append(predicate)


def _check_schema(schema: str) -> None:
    if not re.fullmatch(SCHEMA_RE, schema):
        raise ValueError(f"invalid schema name {schema!r}: expected irr.<name>/<n>")


def register_families(schema: str, families: Iterable[str]) -> None:
    """Declare the method families output schema `schema` measures (ADR-0011 decision 6).

    A `computed` item citing an output of `schema` must name one of them (EVIDENCE-RULES
    section 3); `check` reports an item whose family is no longer declared. A new declaration
    replaces the previous one. Raises ValueError for a schema that is not an `irr` schema name
    or a family not in canonical spelling (`FAMILY_RE`). Declaring a family says what the
    schema measures, not that a measurement of it is reliable.
    """
    _check_schema(schema)
    declared = frozenset(families)
    for family in sorted(declared):
        if len(family) > FAMILY_MAX or not re.fullmatch(FAMILY_RE, family):
            raise ValueError(f"invalid family {family!r} for {schema}: canonical spelling only")
    _FAMILIES[schema] = declared


def declared_families(schema: str) -> frozenset[str] | None:
    """The families declared for `schema`; None means any family (test schemas only).

    A production schema without a declaration has none (an empty set), so it cannot be cited as
    `computed`; a test schema (`irr.test/<n>`) without one accepts any family, because tests of
    the board need arbitrary ones.
    """
    importlib.import_module("irr_common.gates")
    if schema in _FAMILIES:
        return _FAMILIES[schema]
    return None if schema.startswith(TEST_SCHEMA_PREFIX) else frozenset()


def register_detector_families(schema: str, families: Iterable[str]) -> None:
    """Declare the detector families output schema `schema` measures (ADR-0021 section 2).

    A `detector` item citing an envelope of a production schema must name one of them
    (EVIDENCE-RULES section 3). An entry is a family in canonical spelling (also one
    `ai-detector:<name>`) or `ai-detector:*`, which admits every AI detector name. A schema
    with detector families and no `computed` families is detector-only (`detector_only`). A
    new declaration replaces the previous one. Raises ValueError for a schema that is not an
    `irr` schema name or a malformed family.
    """
    _check_schema(schema)
    declared = frozenset(families)
    for family in sorted(declared):
        canonical = len(family) <= FAMILY_MAX and re.fullmatch(FAMILY_RE, family)
        if not canonical and family not in _DETECTOR_PREFIX_ENTRIES:
            raise ValueError(f"invalid detector family {family!r} for {schema}")
    _DETECTOR_FAMILIES[schema] = declared


def declared_detector_families(schema: str) -> frozenset[str] | None:
    """The detector families declared for `schema`; None means any (test schemas only).

    A production schema without a declaration has none, so it cannot be cited as `detector`.
    """
    importlib.import_module("irr_common.gates")
    if schema in _DETECTOR_FAMILIES:
        return _DETECTOR_FAMILIES[schema]
    return None if schema.startswith(TEST_SCHEMA_PREFIX) else frozenset()


def known_families() -> list[str]:
    """Every family a production schema declares, for `computed` or for `detector`
    (`ai-detector:*` admits every `ai-detector:<name>`), sorted: the families `board.py
    evidence add --family` accepts (M6-15, G19). Test schemas are not included."""
    importlib.import_module("irr_common.gates")
    declared = [*_FAMILIES.items(), *_DETECTOR_FAMILIES.items()]
    return sorted({f for schema, v in declared if not schema.startswith(TEST_SCHEMA_PREFIX)
                   for f in v})  # fmt: skip


def family_known(family: str) -> bool:
    """Whether `family` (canonical spelling) is one of `known_families`, or an
    `ai-detector:<name>` that `ai-detector:*` admits."""
    return detector_family_declared(frozenset(known_families()), family)


def detector_family_declared(declared: frozenset[str] | None, family: str | None) -> bool:
    """Whether `family` is one of `declared` (None: any): listed, or matching a `<prefix>:*`
    entry with a non-empty name after the prefix."""
    if declared is None:
        return True
    if family is None:
        return False
    if family in declared:
        return True
    return any(
        p.endswith(":*") and family.startswith(p[:-1]) and len(family) > len(p) - 1
        for p in declared
    )


def detector_only(schema: str) -> bool:
    """Whether `schema` declares detector families and no `computed` families: it can be cited
    only by `detector` items (ADR-0021 section 2, `DETECTOR_ONLY`)."""
    importlib.import_module("irr_common.gates")
    return bool(_DETECTOR_FAMILIES.get(schema)) and not _FAMILIES.get(schema)


def subject_side_group(path: str) -> str | None:
    """The group (a schema name) of a run file about the subject itself (`SUBJECT_SIDE_PATHS`),
    or None. `path` is run-relative; directories compare case-insensitively."""
    folded = path.casefold()
    for prefix, group in SUBJECT_SIDE_PATHS:
        if folded.startswith(prefix):
            return group
    return None


def detector_targets(
    kind: str, family: str | None, schema: str | None, path: str
) -> frozenset[str]:
    """The targets (always supported) an item carrying detector output must have, by each rule
    that applies (ADR-0021 sections 3 and 7): `H:manipulated` for a forensic family, or for a
    `detector` item citing `irr.forensics/1` or a file under `forensics/maps/`; `H:ai_generated`
    for an `ai-detector:*` family or the `watermark` family, or any item citing `irr.aigen/1`
    (any kind, B-157), or for a `detector` item citing `irr.detectors/1` or a file under
    `aigen/plugin-input/`. Family and file are
    judged separately: an item they place on two different hypotheses gets both, and no target
    can satisfy it. Empty for any other item.
    """
    required: set[str] = set()
    if family in DETECTOR_FAMILIES:
        required.add(FORENSIC_TARGET)
    elif family == WATERMARK_FAMILY or (
        family is not None and family.startswith(AI_DETECTOR_PREFIX)
    ):
        required.add(AI_DETECTOR_TARGET)
    if schema == AIGEN_SCHEMA:
        required.add(AI_DETECTOR_TARGET)
    if kind == "detector":
        folded = path.casefold()
        if schema == FORENSICS_SCHEMA or folded.startswith("forensics/maps/"):
            required.add(FORENSIC_TARGET)
        if schema == DETECTORS_SCHEMA or folded.startswith("aigen/plugin-input/"):
            required.add(AI_DETECTOR_TARGET)
    return frozenset(required)


def register_origin(schema: str, origin: str, *, group: str | None = None) -> None:
    """Declare that output schema `schema` measures only `origin` (in practice `subject`).

    Every item of any kind citing an envelope of `schema` must carry `origin` (EVIDENCE-RULES
    section 5), and all such items for one target and direction count as one group, keyed by
    `group` (a schema name, default `schema` itself): schemas measuring the same thing share a
    group, so citing one in several ways or files never counts twice (ADR-0011 decision 5). A
    new declaration replaces the previous one. Raises ValueError for a schema or group that is
    not an `irr` schema name, or an origin that is not a canonical origin key.
    """
    _check_schema(schema)
    _check_schema(group or schema)
    if schema in _RESOLVERS:
        raise ValueError(f"{schema} has an origin resolver: a declared origin cannot join it")
    try:
        check_origin(origin)
    except (ValueError, BadInputError) as err:
        raise ValueError(f"{origin!r} is not a canonical origin key: {err}") from err
    _ORIGINS[schema] = (origin, group or schema)


def declared_origin(schema: str) -> str | None:
    """The origin evidence citing `schema` must carry, or None when the schema declares none."""
    importlib.import_module("irr_common.gates")
    declared = _ORIGINS.get(schema)
    return declared[0] if declared else None


def origin_group(schema: str) -> str | None:
    """The group that items citing `schema` count in (a schema name), or None without a
    declared origin or origin resolver (then `computed` and `detector` items group by family,
    other items by kind; `board_rules.group_label`)."""
    importlib.import_module("irr_common.gates")
    declared = _ORIGINS.get(schema)
    if declared:
        return declared[1]
    resolver = _RESOLVERS.get(schema)
    return resolver[1] if resolver else None


def register_origin_resolver(
    schema: str, resolver: OriginResolver, *, group: str | None = None
) -> None:
    """Declare that the objects of output schema `schema` record a source: `resolver(document,
    target_object, pointer)` gives the origin an item citing the object must carry, or None
    where the object names no source (ADR-0015 section 3).

    Items citing `schema` at a pointer the resolver resolves carry the resolved origin and count
    in the group `schema:<group>` (a schema name, default `schema`), whatever their kind
    (B-065); at any other pointer they are refused (`ORIGIN_UNRESOLVED`). A schema has a
    declared origin or a resolver, not both (ValueError), and a new registration replaces the
    previous one. The resolver sees read-only views; one that raises or returns anything but a
    valid origin key resolves to None.
    """
    _check_schema(schema)
    _check_schema(group or schema)
    if schema in _ORIGINS:
        raise ValueError(f"{schema} declares an origin: it cannot also have a resolver")
    _RESOLVERS[schema] = (resolver, group or schema)


def register_merge_links(schema: str, linker: MergeLinker) -> None:
    """Declare which origin pairs an object of output schema `schema` links (ADR-0015
    section 5): `linker(document, target_object, pointer)` returns pairs `{A, B}` that the object
    shows to be one source (a redirect from A to B). A merge of A and B must cite such an object.
    A new registration replaces the previous one."""
    _check_schema(schema)
    _MERGE_LINKS[schema] = linker


def register_item_rule(schema: str, rule: ItemRule) -> None:
    """Register the item rule of output schema `schema` (ADR-0026 section 3; one per schema, a
    new registration replaces the previous one).

    `rule(item, context, tags)` gets how the item is filed (`ItemView`), what a predicate of
    the schema would see (`GateContext`: the cited envelope, the object at the pointer, the
    target and the target claim's value) and the gate tags the board computed for the item. It
    returns None to accept the item or a one-line reason to refuse it. `add_evidence` then
    raises (exit 2, nothing written) and `check` reports `CONTEXT_RULE`. A rule narrows what
    may cite a record; it never gives a tag, a strength or a verdict. Raises ValueError for a
    schema that is not an `irr` schema name.
    """
    _check_schema(schema)
    _ITEM_RULES[schema] = rule


def has_item_rule(schema: str) -> bool:
    """Whether output schema `schema` declares an item rule (`register_item_rule`): the only
    way a `detector` item may target a claim (ADR-0025 amendment A1, B-190)."""
    importlib.import_module("irr_common.gates")
    return schema in _ITEM_RULES


def register_gate_note(schema: str, tag: GateTag, note: GateNote) -> None:
    """Register the note of `tag` for output schema `schema` (M5-04; one per schema and tag, a
    new registration replaces the previous one).

    `note(context)` gets what the schema's predicates see (`GateContext`) and returns one line
    saying what the tag rests on, for the verdict. It is called only for an item whose computed
    tags hold `tag`. A note is display: it never gives, removes or weighs a tag. Raises
    ValueError for a schema that is not an `irr` schema name.
    """
    _check_schema(schema)
    _GATE_NOTES.setdefault(schema, {})[tag] = note


def gate_notes(
    data: bytes, evidence: Evidence, board: Board, tags: frozenset[GateTag]
) -> tuple[tuple[GateTag, str], ...]:
    """The notes (`register_gate_note`) of the tags in `tags`, the tags computed for `evidence`
    from `data`, the content of its cited file, in tag order. Empty for a file that is not an
    `irr` envelope or a schema without notes. A note that cannot be built (its pointer, the
    function raises, or it gives no text) reads "the note could not be built": the tag stands,
    the note says nothing about it."""
    if not tags:
        return ()
    if data.startswith(_BOM):
        data = data[len(_BOM) :]
    try:
        document = parse_any_envelope(data, evidence.file)
    except BadInputError:
        return ()
    schema = str(document["schema"])
    importlib.import_module("irr_common.gates")
    registered = _GATE_NOTES.get(schema, {})
    wanted = sorted(tag for tag in tags if tag in registered)
    if not wanted:
        return ()
    try:
        context = _gate_context(document, schema, evidence, board)
    except PointerError, RecursionError:
        return tuple((tag, "the note could not be built") for tag in wanted)
    notes: list[tuple[GateTag, str]] = []
    for tag in wanted:
        try:
            text = registered[tag](context)
        except KeyboardInterrupt:
            raise
        except BaseException:
            text = ""
        notes.append((tag, text if type(text) is str and text else "the note could not be built"))
    return tuple(notes)


def register_signed_value(schema: str, signed: SignedValue) -> None:
    """Register for output schema `schema` the function that says whether a cited record signs
    a value of the target claim's kind (ADR-0030 section 12, wording R-11: a contradicting item
    citing such a record without `C2PA_CAPTURE` is not clamped). One per schema; a new
    registration replaces the previous one. Raises ValueError for a schema that is not an `irr`
    schema name."""
    _check_schema(schema)
    _SIGNED_VALUES[schema] = signed


def signs_claim_value(data: bytes, evidence: Evidence, board: Board, run: RunDir) -> bool:
    """Whether the record `evidence` cites (`data`, the bytes it hashed) signs values of its
    target claim's kind that all lie outside the claim (ADR-0030 section 12, wordings R-11 and
    R-11b), by the function its schema registered (`register_signed_value`).

    False, as for its tags (`evaluate_gate_bytes`), for an envelope of another run or one that
    is not a traced output of `run` (`untraced_reason`): such a record carries no
    `C2PA_CAPTURE`, so it signs nothing for the board (M6-22 audit). False also for a file that
    is not an `irr` envelope, a schema without such a function, a pointer
    that cannot be followed, or a function that raises or returns anything but a bool: then a
    clamp applies, which only lowers a strength. Like a tag it reads the file, the pointer, the
    target and its value and the board's subject files (I9), and besides every latest output of
    the schema in the run (ADR-0030 section 14.2; while one cannot be read as recorded, it is
    False), never the agent's fields.
    """
    if data.startswith(_BOM):
        data = data[len(_BOM) :]
    try:
        document = parse_any_envelope(data, evidence.file)
    except BadInputError:
        return False
    schema = str(document["schema"])
    importlib.import_module("irr_common.gates")
    signed = _SIGNED_VALUES.get(schema)
    if signed is None or document["run_id"] != board.run_id:
        return False
    digest = hashlib.sha256(data).hexdigest()
    if untraced_reason(run, board, evidence.file, digest, schema) is not None:
        return False
    readings = _latest_documents(run, schema)
    if readings is None:
        return False  # a latest reading cannot be read: what it shows is unknown
    try:
        context = _gate_context(document, schema, evidence, board)
        answer = signed(context, readings)
    except KeyboardInterrupt:
        raise
    except BaseException:
        return False
    return answer is True


def _latest_documents(run: RunDir, schema: str) -> list[Mapping[str, Any]] | None:
    """Every latest output of `schema` in `run` (the last ledger line of each path), parsed and
    read-only, in path order; None when the ledger, or one of them, cannot be read as recorded
    (ADR-0030 section 14.2: a reading whose content is unknown may show the AI side)."""
    try:
        latest = outputs.latest_records(run)
    except BadInputError, RefusedError:
        return None
    found: list[Mapping[str, Any]] = []
    for path in sorted(latest):
        record = latest[path]
        if record.schema_ != schema:
            continue
        data = outputs.recorded_bytes(run, record)
        if data is None:
            return None
        try:
            document = parse_any_envelope(data, path)
        except BadInputError:
            return None
        if document.get("schema") != schema:
            return None
        found.append(_freeze(document))
    return found


def item_rule_refusal(
    data: bytes, evidence: Evidence, board: Board, tags: frozenset[GateTag]
) -> str | None:
    """Why the item rule of the cited envelope's schema refuses `evidence`, or None.

    `data` is the content of the item's cited file and `tags` the tags computed from it. The
    envelope is recognised as `board_evidence.envelope_schema` does: under any file name, with
    or without a UTF-8 BOM, of this run or another, recorded or not, so a copy never escapes
    the rule its schema, origin and detector rules already apply to. None for a file that is
    not an `irr` envelope or whose schema has no item rule. A pointer that cannot be followed,
    a rule that raises, or one that returns anything but None or a non-empty string refuses
    the item: a defect never lets an item through. Passing says the item is filed as the
    schema allows, not that the record shows what the item states.
    """
    if data.startswith(_BOM):
        data = data[len(_BOM) :]
    if data.lstrip()[:1] != b"{":
        return None
    try:
        document = parse_any_envelope(data, evidence.file)
    except BadInputError:
        return None
    schema = str(document["schema"])
    importlib.import_module("irr_common.gates")
    rule = _ITEM_RULES.get(schema)
    if rule is None:
        return None
    try:
        context = _gate_context(document, schema, evidence, board)
    except PointerError, RecursionError:
        return f"its pointer cannot be followed in this {schema} record: the item is refused"
    view = ItemView(
        kind=evidence.kind,
        family=evidence.family,
        target=evidence.target,
        direction=evidence.direction,
        pointer=evidence.pointer,
        claims=MappingProxyType({c.id: c.value for c in board.claims}),
    )
    try:
        refusal = rule(view, context, tags)
    except KeyboardInterrupt:
        raise
    except BaseException as err:
        return f"the item rule of {schema} failed ({type(err).__name__}): the item is refused"
    if refusal is None:
        return None
    if type(refusal) is not str or not refusal:
        return f"the item rule of {schema} gave no valid answer: the item is refused"
    return refusal


def _gate_context(
    document: Mapping[str, Any], schema: str, evidence: Evidence, board: Board
) -> GateContext:
    """What a predicate or item rule of `schema` sees of `evidence`; raises PointerError or
    RecursionError when its pointer cannot be followed."""
    # Only the target claim's value: neither its wording nor another claim may change this
    # item's tags (I9).
    value = next((c.value for c in board.claims if c.id == evidence.target), None)
    files = frozenset((f.path, f.sha256) for f in board.subject_files)
    return _context_at(document, schema, evidence.pointer, evidence.target, value, files)


def _context_at(
    document: Mapping[str, Any],
    schema: str,
    pointer: str | None,
    target: str,
    claim_value: ClaimValue | None,
    subject_files: frozenset[tuple[str, str]] | None = None,
) -> GateContext:
    target_object = document["result"] if pointer is None else resolve_pointer(document, pointer)
    return GateContext(
        schema=schema,
        document=_freeze(document),
        target_object=_freeze(target_object),
        pointer=pointer,
        target=target,
        claim_value=claim_value,
        subject_files=subject_files,
    )


def register_origin_hint(schema: str, hint: OriginHint) -> None:
    """Register for `schema` the function that names what to cite instead when its origin
    resolver finds no source at a pointer (ADR-0030 section 13, B-252: a timeline with no
    earliest copy names its failed credited rows). One per schema; raises ValueError for a
    schema that is not an `irr` schema name."""
    _check_schema(schema)
    _ORIGIN_HINTS[schema] = hint


def origin_hint(schema: str, document: Mapping[str, Any], pointer: str | None) -> str | None:
    """The registered hint of `schema` for a refused citation of `document` at `pointer`, or
    None (no hint registered, none applies, or the hint function failed). A hint says where to
    look, never what the record shows."""
    importlib.import_module("irr_common.gates")
    hint = _ORIGIN_HINTS.get(schema)
    if hint is None:
        return None
    try:
        found = hint(_freeze(document), pointer)
    except KeyboardInterrupt:
        raise
    except Exception:
        return None
    return found if isinstance(found, str) and found else None


def has_origin_resolver(schema: str) -> bool:
    """Whether items citing `schema` take their origin from its resolver."""
    importlib.import_module("irr_common.gates")
    return schema in _RESOLVERS


def all_registered_schemas() -> list[str]:
    """Every schema with any registration (predicates, families, detector families, origin,
    resolver, merge links, item rule, gate note), production modules loaded, sorted (for the
    B-094 repository test: each production schema has a declared origin or a resolver)."""
    importlib.import_module("irr_common.gates")
    return sorted({schema for registry in _ALL_REGISTRIES for schema in registry})


_ALL_REGISTRIES: tuple[dict[str, Any], ...] = (
    _REGISTRY, _CLAIMS_REGISTRY, _FAMILIES, _DETECTOR_FAMILIES, _ORIGINS, _RESOLVERS,
    _MERGE_LINKS, _ITEM_RULES, _GATE_NOTES, _SIGNED_VALUES,
)  # fmt: skip


def forget_schema_for_tests(schema: str) -> list[Any]:
    """Remove every registration of `schema` (tests only), for a test that registers a
    production-like schema (`clear_gates_for_tests` removes only `irr.test/*`). Returns what was
    registered, for `restore_schema_for_tests`, so a production registration survives the test."""
    importlib.import_module("irr_common.gates")
    return [registry.pop(schema, None) for registry in _ALL_REGISTRIES]


def restore_schema_for_tests(schema: str, saved: list[Any]) -> None:
    """Put back the registrations `forget_schema_for_tests` returned (tests only)."""
    for registry, value in zip(_ALL_REGISTRIES, saved, strict=True):
        registry.pop(schema, None)
        if value is not None:
            registry[schema] = value


def read_citable(schema: str) -> bool:
    """Whether a `read` item may quote a recorded output of `schema` (ADR-0015 section 2): not
    the board's own schemas, nor `READ_REFUSED_SCHEMAS`."""
    return not schema.startswith(outputs.BOARD_SCHEMA_PREFIXES) and schema not in (
        READ_REFUSED_SCHEMAS
    )


def _object_at(document: Mapping[str, Any], pointer: str | None) -> Any:
    """The object a resolver or linker sees: the result for no pointer; raises PointerError."""
    return document["result"] if pointer is None else resolve_pointer(document, pointer)


def resolve_origin(schema: str, document: Mapping[str, Any], pointer: str | None) -> str | None:
    """The origin the registered resolver of `schema` gives the object at `pointer` of
    `document` (canonical), or None: no resolver, a pointer outside `/result` or not
    resolving, a resolver that raises, or a value that is not an origin key. None for a schema
    with a resolver means the item is refused (`ORIGIN_UNRESOLVED`)."""
    importlib.import_module("irr_common.gates")
    entry = _RESOLVERS.get(schema)
    if entry is None or not _in_result(pointer):
        return None
    try:
        value = entry[0](_freeze(document), _freeze(_object_at(document, pointer)), pointer)
    except KeyboardInterrupt:
        raise
    except BaseException:  # a resolver bug never yields an origin
        return None
    if type(value) is not str:
        return None
    try:
        return normalize_origin(value)
    except BadInputError:
        return None


def merge_links(
    schema: str, document: Mapping[str, Any], pointer: str | None
) -> frozenset[frozenset[str]]:
    """The canonical origin pairs the object at `pointer` of `document` links (ADR-0015
    section 5), or an empty set: no linker, a pointer outside `/result` or not resolving, a
    linker that raises, or pairs that are not two valid origin keys."""
    importlib.import_module("irr_common.gates")
    linker = _MERGE_LINKS.get(schema)
    if linker is None or not _in_result(pointer):
        return frozenset()
    try:
        value = linker(_freeze(document), _freeze(_object_at(document, pointer)), pointer)
    except KeyboardInterrupt:
        raise
    except BaseException:
        return frozenset()
    if type(value) is not frozenset:
        return frozenset()
    pairs: set[frozenset[str]] = set()
    for pair in value:
        if type(pair) is not frozenset or len(pair) != 2:
            continue
        try:
            keys = frozenset(normalize_origin(o) for o in pair if type(o) is str)
        except BadInputError:
            continue
        if len(keys) == 2:
            pairs.add(keys)
    return frozenset(pairs)


def clear_gates_for_tests() -> None:
    """Remove every predicate, family, detector family, origin, resolver, merge linker, item
    rule and gate note declared for a test schema (`irr.test/<n>`).

    Tests only. Production declarations stay registered, so tests that clean up do not disturb
    others.
    """
    registries: tuple[dict[str, Any], ...] = (
        _REGISTRY,
        _CLAIMS_REGISTRY,
        _FAMILIES,
        _DETECTOR_FAMILIES,
        _ORIGINS,
        _RESOLVERS,
        _MERGE_LINKS,
        _ITEM_RULES,
        _GATE_NOTES,
        _SIGNED_VALUES,
        _ORIGIN_HINTS,
    )
    for registry in registries:
        for schema in [s for s in registry if s.startswith(TEST_SCHEMA_PREFIX)]:
            del registry[schema]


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


def _claims_predicates(schema: str) -> tuple[GatePredicate, ...]:
    importlib.import_module("irr_common.gates")
    return tuple(_CLAIMS_REGISTRY.get(schema, ()))


def registered_schemas() -> list[str]:
    """Return the schemas that have at least one predicate of both modes (`register_gate`),
    production modules loaded, sorted."""
    importlib.import_module("irr_common.gates")
    return sorted(schema for schema, predicates in _REGISTRY.items() if predicates)


def thaw(value: Any) -> Any:
    """A read-only view (`_freeze`) back as plain dicts and lists, for predicates that
    validate the cited object with a pydantic model."""
    if isinstance(value, Mapping):
        return {key: thaw(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [thaw(item) for item in value]
    return value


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
    # Exact types: a frozenset subclass could hide elements from iteration, and a str subclass
    # equal to a tag name is not a tag.
    return type(value) is frozenset and all(type(tag) is GateTag for tag in value)


def untraced_reason(run: RunDir, board: Board, path: str, sha256: str, schema: str) -> str | None:
    """Why the envelope at run-relative `path` (bytes `sha256`, schema `schema`) is not a traced
    output (ADR-0011 decisions 2-3), or None when it is one.

    A traced output is recorded in the ledger with these bytes and this schema, is not one of
    the board's own outputs, and lists a subject file of `board` among its inputs, directly or
    through other traced outputs. A ledger that cannot be read traces nothing. Tracing says
    where an output's inputs came from, not that its result is correct; the ledger is a plain
    file, so it stops accidental and injected files, not an agent forging lines on purpose.
    """
    if schema.startswith(outputs.BOARD_SCHEMA_PREFIXES):
        return f"{path} is the board's own output ({schema}), never evidence of a measurement"
    try:
        key = run.relative(run.path / path)  # the ledger records resolved paths
        if outputs.recorded_output(run, key, sha256, schema) is None:
            return (
                f"{path} is not a recorded output of this run (no line in {outputs.LEDGER_PATH} "
                "for these bytes): only files written by a skill script count"
            )
        if not outputs.traces_to_subject(run, key, sha256, board.subject_files):
            if board.mode == "claims":
                return f"{path} does not trace to the input (no input text among its inputs)"
            return f"{path} does not trace to the subject (no subject file among its inputs)"
    except (BadInputError, RefusedError) as err:
        return f"{path} cannot be traced: {err.message}"
    return None


def _recorded_here(run: RunDir, path: str, sha256: str, schema: str) -> bool:
    """Whether run-relative `path` is recorded in this run's ledger with these bytes and this
    schema (the latest line of its path). False for a ledger that cannot be read."""
    try:
        return (
            outputs.recorded_output(run, run.relative(run.path / path), sha256, schema) is not None
        )
    except BadInputError, RefusedError:
        return False


def _quotes_a_page(evidence: Evidence, board: Board) -> bool:
    """Whether `evidence` is a claims-mode `read` item citing a `.txt` file: the only items
    `SOURCE_QUOTED` is derived for (M9-07)."""
    return (
        board.mode == "claims"
        and evidence.kind == "read"
        and Path(evidence.file).suffix.lower() == ".txt"
    )


def _office_record(
    data: bytes, fetched: outputs.FetchedFileRef, evidence: Evidence, board: Board, run: RunDir
) -> bool:
    """Whether an item that quotes `data`, the text of the page `fetched`, is a statistics
    office's own record of the figures of its claim (`OFFICE_RECORD`, ADR-0039 section 1): the page
    is a listed office's own and no archived or proxied copy, the claim is a `number` claim, and
    the quote holds every figure of the claim's words (`offices.holds_figures`). Equal numbers do
    not say that the figures mean the same (another period, unit, place or definition): the
    comparison can only withhold the tag."""
    claim = next((c for c in board.claims if c.id == evidence.target), None)
    if claim is None or claim.kind != "number" or claim.span is None or evidence.quote is None:
        return False
    final_url = fetched.final_url
    if archived_url(final_url) is not None or hides_archived_url(final_url):
        return False
    if office_for(final_url) is None or board.input is None or board.input.text is None:
        return False
    checked = outputs.input_text(run, board.input.text)
    if checked is None:
        return False
    try:
        page = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    urls = (*fetched.requested_urls, *fetched.redirects, final_url)
    return holds_figures(page, evidence.quote, checked, claim.span, urls)


def _source_quoted(data: bytes, evidence: Evidence, board: Board, run: RunDir) -> GateEvaluation:
    """`SOURCE_QUOTED` when a recorded `irr.fetch/1` output of this run lists the cited `.txt`
    with these bytes (`outputs.fetched_file`), else no tag. Intake and `check` refuse a `read`
    item whose quote is not in the file or is the requester's own words. The tag says a fetched
    page holds the quoted words, not that they are true or that they support the claim. Beside it
    `OFFICE_RECORD` for a listed statistics office's record of the claim's figures
    (`_office_record`)."""
    try:
        listed = outputs.fetched_file(run, evidence.file, hashlib.sha256(data).hexdigest())
    except BadInputError, RefusedError:  # malformed fetch outputs: `check` reports the item
        return _NO_TAGS
    if listed is None:
        return _NO_TAGS
    tags = {GateTag.SOURCE_QUOTED}
    if _office_record(data, listed, evidence, board, run):
        tags.add(GateTag.OFFICE_RECORD)
    return GateEvaluation(frozenset(tags))


def _in_result(pointer: str | None) -> bool:
    """Whether `pointer` selects the envelope's result or an object inside it (ADR-0013
    section 5): None (the result), `/result` or `/result/...`. Anything else (`""`, the whole
    envelope; `/params`; `/inputs/0`) is not a measurement and never yields tags."""
    return pointer is None or pointer == "/result" or pointer.startswith("/result/")


def evaluate_gate_bytes(
    data: bytes, evidence: Evidence, board: Board, run: RunDir
) -> GateEvaluation:
    """Compute the gate tags of `evidence` from `data`, the content of its cited file.

    Callers pass the bytes they hashed, so the tags belong to the recorded content. Yields no
    tags (and no warning) for a file that is not a `.json` `irr` envelope, whose schema has no
    predicate, or whose pointer is outside `/result` (`_in_result`); no tags and a note for an
    envelope of another run or one that is not a traced output of `run` (`untraced_reason`);
    no tags and a warning (a predicate error) for a pointer that no longer resolves or any
    failing predicate (see the module docstring). On a claims board also `SOURCE_QUOTED`,
    and beside it `OFFICE_RECORD`, for a `read` item quoting a fetched `.txt` (`_source_quoted`),
    and the claims-mode predicates (`register_claims_gate`), whose tags need a recorded output of
    this run, not a traced one.
    """
    file = evidence.file
    if _quotes_a_page(evidence, board):
        return _source_quoted(data, evidence, board, run)
    if Path(file).suffix.lower() != ".json":
        return _NO_TAGS
    try:
        document = parse_any_envelope(data, file)
    except BadInputError:
        return _NO_TAGS
    schema = str(document["schema"])
    if not _in_result(evidence.pointer):
        return _NO_TAGS
    traced = _traced_tags(data, document, schema, evidence, board, run)
    claims_predicates = _claims_predicates(schema) if board.mode == "claims" else ()
    if not claims_predicates:
        return traced
    found = _run_predicates(document, schema, claims_predicates, evidence, board)
    warnings = (*traced.warnings, *found.warnings)
    if warnings:
        return GateEvaluation(frozenset(), warnings, traced.notes)
    digest = hashlib.sha256(data).hexdigest()
    if document["run_id"] != board.run_id or not _recorded_here(run, file, digest, schema):
        note = f"{evidence.id}: {file} is not a recorded output of this run; no gate tags"
        return GateEvaluation(traced.tags, notes=(*traced.notes, note))
    return GateEvaluation(traced.tags | found.tags, notes=traced.notes)


def _traced_tags(
    data: bytes,
    document: Mapping[str, Any],
    schema: str,
    evidence: Evidence,
    board: Board,
    run: RunDir,
) -> GateEvaluation:
    """The tags of the predicates both modes run (`register_gate`), for a traced output."""
    file = evidence.file
    predicates = _predicates(schema)
    if not predicates:
        return _NO_TAGS
    untraced: str | None = None
    if document["run_id"] != board.run_id:
        untraced = f"{evidence.id}: {file} is the output of another run; no gate tags"
    elif untraced_reason(run, board, file, hashlib.sha256(data).hexdigest(), schema) is not None:
        untraced = (
            f"{evidence.id}: {file} is not a recorded output of this run that traces to the "
            "subject; no gate tags"
        )
    evaluation = _run_predicates(document, schema, predicates, evidence, board)
    if untraced is None:
        return evaluation
    # B-093 (ADR-0023): the predicates still run on an untraced envelope, only to detect a
    # failure; its tags stay empty, so a re-run upstream cannot hide a predicate error.
    return GateEvaluation(frozenset(), evaluation.warnings, notes=(untraced,))


def _run_predicates(
    document: Mapping[str, Any],
    schema: str,
    predicates: Sequence[GatePredicate],
    evidence: Evidence,
    board: Board,
) -> GateEvaluation:
    """The tags of `predicates` on `document` at the item's pointer, or a warning per failure."""
    try:
        context = _gate_context(document, schema, evidence, board)
    except (PointerError, RecursionError) as err:
        reason = "nested too deeply" if isinstance(err, RecursionError) else str(err)
        return GateEvaluation(
            frozenset(), (f"{evidence.id}: {evidence.file}: {reason}; no gate tags",)
        )
    return _apply_predicates(context, predicates, evidence.id, evidence.file)


def evaluate_uncited(
    document: Mapping[str, Any], file: str, pointer: str, target: str
) -> GateEvaluation:
    """The tags the registered predicates of `document`'s schema give at `pointer` for `target`
    with no claim value, as if an item cited `file` there; for a board rule over the run that
    reads records no item cites (ADR-0025 section 7, B-183: the conflict-side tags of every
    latest timeline). Unlike `evaluate_gate_bytes` the record need not be a traced output of
    this run: the caller reads tags that can only lower a verdict, never satisfy a gate. A
    pointer that cannot be followed or a failing predicate is a warning (a predicate error).
    """
    schema = str(document["schema"])
    predicates = _predicates(schema)
    if not predicates or not _in_result(pointer):
        return _NO_TAGS
    try:
        context = _context_at(document, schema, pointer, target, None)
    except (PointerError, RecursionError) as err:
        reason = "nested too deeply" if isinstance(err, RecursionError) else str(err)
        return GateEvaluation(frozenset(), (f"{file}: {reason}; no gate tags",))
    return _apply_predicates(context, predicates, file, file)


def _apply_predicates(
    context: GateContext, predicates: Sequence[GatePredicate], label: str, file: str
) -> GateEvaluation:
    """Run every predicate on `context`; any failure is a warning and gives no tags."""
    schema = context.schema
    tags: set[GateTag] = set()
    warnings: list[str] = []
    for predicate in predicates:
        try:
            result = predicate(context)
        except KeyboardInterrupt:
            raise
        except BaseException as err:  # a predicate bug never crashes or yields a tag
            warnings.append(
                f"{label}: gate predicate {_name(predicate)} for {schema} raised "
                f"{type(err).__name__}; no gate tags from {file}"
            )
            continue
        if not _is_tag_set(result):
            message = (
                f"{label}: gate predicate {_name(predicate)} for {schema} returned "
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

    if Path(evidence.file).suffix.lower() != ".json" and not _quotes_a_page(evidence, board):
        return _NO_TAGS  # never an envelope: do not read it
    try:
        path, canonical = resolve_cited_file(run, evidence.file)
        _, data = read_cited_file(path, canonical, keep=True)
    except (BadInputError, RefusedError) as err:
        return GateEvaluation(frozenset(), (f"{evidence.id}: {err.message}; no gate tags",))
    if data is None:  # pragma: no cover - keep=True always returns the bytes
        return _NO_TAGS
    return evaluate_gate_bytes(data, evidence, board, run)


def compute_gate_tags(evidence: Evidence, run: RunDir, board: Board) -> frozenset[GateTag]:
    """Return the gate tags of `evidence` recomputed from its cited file (warnings dropped).

    See `evaluate_gates`; use it when the warnings are needed.
    """
    return evaluate_gates(evidence, run, board).tags
