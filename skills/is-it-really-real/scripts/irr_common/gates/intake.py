"""Gate predicate for `irr.intake/1`: `C2PA_CAPTURE`, `C2PA_AI`, `C2PA_AI_EDIT`, `META_AI`
(ADR-0013, ADR-0017; M2-07, M3-11).

`intake_tags` reads one subject file's whole intake record, cited at `/result/files/<i>`, and
computes the four tags from it together, so a citation cannot keep the signed capture of a
file and leave out the AI declaration that conflicts with it (ADR-0013 section 5). Any other
pointer, or none, yields no tags and no warning. A record that does not validate as
`IntakeFile` raises, which the board reports as a predicate error (ADR-0012).

Before any tag, the record must name a subject file of the envelope (its path and sha256 among
the envelope's `inputs`, under `input/`) that is a subject file of the board
(`GateContext.subject_files`, ADR-0030 section 14.1, B-247; not checked in the uncited reading,
whose tags only lower a verdict), and the trust anchors and AI-metadata rules it was
measured with (`tools.trust_list_sha256`, `tools.ai_rules_sha256`) and the source-type table
it was made with (`tools.source_types_sha256`, ADR-0022; missing in records made before M4-08)
must be the installed ones: a skill update under a run, or an intake run against other anchors,
changes the recomputed tags (`GATES_CHANGED`, ADR-0013 section 8). The source-type sets are
read from the installed `data/c2pa/source-types.json` at evaluation time.
`read_files` applies the same conditions to a whole envelope: the board counts a subject file as
measured by intake only when this predicate reads its record (EVIDENCE-RULES 8.1, M6-09).

The conditions (EVIDENCE-RULES section 7):

- `C2PA_AI`: a `Trusted` store whose `parentOf` provenance chain is complete (every manifest
  on it without failure codes, ending in a manifest without a `parentOf` ingredient) and whose
  root has a `c2pa.created` action with an AI-generated source type.
- `C2PA_CAPTURE`: a `Trusted` store whose active manifest has a `c2pa.created` action with a
  capture source type, in which every source type (any action or template of any manifest) is
  capture-compatible (`capture_compatible`: `digitalCapture`, `computationalCapture`; the
  retired `minorHumanEdits` and the composites outside `ai_involved` block it, ADR-0022), the
  active manifest has no `parentOf` ingredient, and no manifest has
  failure codes or recorded failures of manifest-less ingredients (ADR-0017 sections 1-2); for a
  claim target the signed time or place must also match the claim's value. A manifest that
  signs no capture time, has no ingredient and records no action but `c2pa.created` matches a
  time claim through its signature time, an upper bound of the capture (ADR-0030 section 6).
- `C2PA_AI_EDIT`: a `Trusted` store whose `parentOf` chain is complete or open, with a manifest
  on the chain that records a generative edit (an action with an AI-involved type that is not
  AI-generated, such as `compositeWithTrainedAlgorithmicMedia` or `compositeSynthetic`, or an
  action other than `c2pa.created` with an AI-generated type), and no
  failures on the manifests from the active one down to it (ADR-0017 section 4).
- `META_AI`: an AI declaration in the file's own metadata, or an AI-generated `c2pa.created`
  action in a store that is not `Trusted`, in a manifest of a `Trusted` store that has its own
  failure codes, or anywhere in a `Trusted` store whose summary is cut or partly refused
  (ADR-0017 section 5). Generative edits never count.

No C2PA tag comes from a summary that intake cut or partly refused (`truncated`, `dropped`), or
whose chain cannot be walked (more than `MAX_CHAIN` manifests, a fork or a cycle): a missing
value could hide an AI source type or a failure. `META_AI` still comes from such a summary: a
cut can only hide a declaration, never add one. Imports the intake models and data tables
only, never the C2PA SDK, Pillow or numpy, so `board.py` loads it without them.

`signs_value` (registered with `register_signed_value`) says whether a record signs a value of a
time or place claim's kind at all, inside or outside the claim: the clamps of EVIDENCE-RULES
section 3 spare a contradicting item only then (ADR-0030 section 12).

A tag says what the record shows, not that the picture is genuine or synthetic: a trusted
signer can sign a false declaration, and metadata can be written by anyone.
"""

import hashlib
import re
from collections.abc import Mapping, Sequence
from functools import cache
from pathlib import Path
from typing import Any, Literal

from irr_common import c2pa_trust
from irr_common.board_gates import (
    GateContext,
    register_families,
    register_gate,
    register_origin,
    register_signed_value,
)
from irr_common.board_model import GateTag, PlaceValue, TimeValue
from irr_common.intake_model import (
    NOTE_EXIFTOOL_ERROR,
    C2paManifestSummary,
    C2paResult,
    IntakeFile,
    ToolVersions,
    all_capture_spans,
    haversine_m,
    signature_span,
    signed_capture_spans,
    signs_capture_time,
)

__all__ = [
    "AI_RULES_PATH",
    "FAMILIES",
    "MAX_CHAIN",
    "SCHEMA",
    "installed_ai_rules_sha256",
    "installed_source_types_sha256",
    "installed_trust_sha256",
    "intake_tags",
    "read_files",
    "signs_value",
]

SCHEMA = "irr.intake/1"
FAMILIES = frozenset({"c2pa", "metadata", "jpeg"})
# The rules `irr_common.metadata` applies (its `RULES_PATH`; that module imports Pillow).
AI_RULES_PATH = Path(__file__).resolve().parents[3] / "data" / "ai-metadata.json"
# The provenance chain holds at most this many manifests, the active one included.
MAX_CHAIN = 16
_FILE_POINTER = re.compile(r"/result/files/(0|[1-9][0-9]*)")
_CREATED = "c2pa.created"
# Tags on the AI side of a signed capture's conflict pairs: a record carrying one signs no value
# for the clamps (ADR-0030 section 12, wording R-11b).
_AI_SIDE = frozenset({GateTag.C2PA_AI, GateTag.C2PA_AI_EDIT, GateTag.META_AI})

ChainState = Literal["complete", "open", "broken"]


@cache
def _file_sha256(path: str, mtime_ns: int, size: int) -> str:
    """sha256 of a file, cached per path, modification time and size (one read per change)."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def installed_ai_rules_sha256() -> str:
    """sha256 of the installed `data/ai-metadata.json`, the hash intake records.

    A missing or unreadable file is a broken install (RuntimeError, as `metadata` and
    `c2pa_trust` report theirs); inside a predicate it is a predicate error like any other.
    """
    try:
        stat = AI_RULES_PATH.stat()
        return _file_sha256(str(AI_RULES_PATH), stat.st_mtime_ns, stat.st_size)
    except OSError as err:
        raise RuntimeError(f"broken skill install: {AI_RULES_PATH}: {err}") from err


@cache
def _anchors_sha256(trust_pem: str, tsa_pem: str) -> str:
    return c2pa_trust.anchors_sha256(trust_pem, tsa_pem)


def installed_trust_sha256() -> str:
    """`c2pa_trust.trust_anchors_sha256()` of the anchors in use, hashed once per content.

    Calls the loaders through the module, so a test that replaces `load_trust_anchors` (the
    only way to change the anchors, M2-03) changes this value as it changes `read_c2pa`'s.
    """
    return _anchors_sha256(c2pa_trust.load_trust_anchors(), c2pa_trust.load_tsa_anchors())


def installed_source_types_sha256() -> str:
    """`c2pa_trust.source_types_sha256()`: the hash of the installed source-type table, which
    intake records as `tools.source_types_sha256` (ADR-0022). A broken install raises."""
    return c2pa_trust.source_types_sha256()


def _thaw(value: Any) -> Any:
    """The plain JSON value of a frozen context value (mappings to dicts, tuples to lists)."""
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def _manifests(c2pa: C2paResult) -> list[C2paManifestSummary]:
    return [*([c2pa.active] if c2pa.active is not None else []), *c2pa.ingredients]


def provenance_chain(c2pa: C2paResult) -> tuple[ChainState, list[C2paManifestSummary]]:
    """The `parentOf` chain of `c2pa` and its state (`_chain`), for display in `intake.md`."""
    return _chain(c2pa)


def _created_with(summary: C2paManifestSummary, types: frozenset[str]) -> bool:
    return any(a.action == _CREATED and a.digital_source_type in types for a in summary.actions)


def _chain(c2pa: C2paResult) -> tuple[ChainState, list[C2paManifestSummary]]:
    """The `parentOf` provenance chain from the active manifest (ADR-0013 section 2).

    `complete`: it ends in a manifest without a `parentOf` ingredient. `open`: it ends in a
    manifest whose `parentOf` ingredient carries no manifest (a plain-file parent: the origin
    is unknown). `broken`: no active manifest, a manifest with two `parentOf` manifests, a
    cycle, or more than `MAX_CHAIN` manifests. Validation failures are not judged here.
    """
    if c2pa.active is None:
        return "broken", []
    parents: dict[str, list[C2paManifestSummary]] = {}
    for item in c2pa.ingredients:
        if item.relationship == "parentOf" and item.parent_label is not None:
            parents.setdefault(item.parent_label, []).append(item)
    chain = [c2pa.active]
    while True:
        current = chain[-1]
        found = parents.get(current.label, [])
        plain = "parentOf" in current.ingredients_without_manifest
        if len(found) + plain > 1:
            return "broken", chain
        if plain:
            return "open", chain
        if not found:
            return "complete", chain
        # A repeated label ends a cycle early; the length cap would end it too.
        if found[0].label in {m.label for m in chain} or len(chain) == MAX_CHAIN:
            return "broken", chain
        chain.append(found[0])


def _bare_capture(c2pa: C2paResult, active: C2paManifestSummary) -> bool:
    """ADR-0030 section 6: the active manifest records the capture and nothing else, so its
    signature time is the capture's upper bound: no ingredient of any relationship (with or
    without a manifest) and no action other than `c2pa.created` (an edit is signed after the
    capture, so its signature time is the edit's)."""
    return (
        not active.ingredients_without_manifest
        and not any(item.parent_label == active.label for item in c2pa.ingredients)
        and all(a.action == _CREATED for a in active.actions)
    )


def _capture_matches(record: IntakeFile, ctx: GateContext) -> bool:
    """For a claim target, whether the signed capture of the active manifest matches the
    claim's value (ADR-0013 section 4); always true for a hypothesis target.

    For a time claim, when the active manifest signs no capture time (`signs_capture_time`),
    its signature time stands in as an upper bound of the capture, only for a manifest that
    records the capture alone (`_bare_capture`; the other `C2PA_CAPTURE` conditions are
    checked by the caller): the claim's `[start, end]` must contain it (ADR-0030 section 6).
    """
    if not ctx.target.startswith("C"):
        return True
    active = record.c2pa.active
    value = ctx.claim_value
    if active is None:
        return False
    if isinstance(value, TimeValue):
        spans = signed_capture_spans(active)
        if not signs_capture_time(active) and _bare_capture(record.c2pa, active):
            signature = signature_span(active)
            spans = [] if signature is None else [signature]
        return bool(spans) and all(value.start <= lo and hi <= value.end for lo, hi in spans)
    if isinstance(value, PlaceValue):
        signed = active.signed_capture
        if value.lat is None or value.lon is None or value.radius_m is None or signed is None:
            return False
        if signed.gps_lat is None or signed.gps_lon is None:
            return False
        distance = haversine_m(value.lat, value.lon, signed.gps_lat, signed.gps_lon)
        return distance <= value.radius_m
    return False


def _healthy(summary: C2paManifestSummary) -> bool:
    """No failure of the manifest itself, nor recorded for its manifest-less ingredients."""
    return not summary.failure_codes and not summary.ingredient_failure_codes


def _generative_edit(
    summary: C2paManifestSummary, generated: frozenset[str], involved: frozenset[str]
) -> bool:
    """ADR-0017 section 4: an AI-involved type that is not AI-generated (a composite), or an
    AI-generated type on an action other than `c2pa.created` (an edit)."""
    return any(
        a.digital_source_type in involved - generated
        or (a.digital_source_type in generated and a.action != _CREATED)
        for a in summary.actions
    )


def _has_parent(c2pa: C2paResult, summary: C2paManifestSummary) -> bool:
    return "parentOf" in summary.ingredients_without_manifest or any(
        item.relationship == "parentOf" and item.parent_label == summary.label
        for item in c2pa.ingredients
    )


def _signed_capture(record: IntakeFile, types: Mapping[str, frozenset[str]]) -> bool:
    """Every condition of `C2PA_CAPTURE` but the claim-value match (ADR-0017 sections 1-2): a
    `Trusted`, whole store with a walkable chain whose active manifest records a capture, every
    source type capture-compatible, no `parentOf` ingredient of the active manifest and no
    failure anywhere. What `H:authentic` gets the tag for."""
    c2pa = record.c2pa
    manifests = _manifests(c2pa)
    all_types = set(c2pa.source_types) | {
        a.digital_source_type for m in manifests for a in m.actions if a.digital_source_type
    }
    return (
        c2pa.validation_state == "Trusted"
        and not c2pa.truncated
        and c2pa.dropped == 0
        and _chain(c2pa)[0] != "broken"
        and c2pa.active is not None
        and _created_with(c2pa.active, types["capture"])
        and all_types <= types["capture_compatible"]
        and not _has_parent(c2pa, c2pa.active)
        and all(_healthy(m) for m in manifests)
    )


def _tags(
    record: IntakeFile, ctx: GateContext, types: Mapping[str, frozenset[str]]
) -> frozenset[GateTag]:
    ai_generated, ai_involved = types["ai_generated"], types["ai_involved"]
    c2pa = record.c2pa
    manifests = _manifests(c2pa)
    trusted = c2pa.validation_state == "Trusted"
    whole = not c2pa.truncated and c2pa.dropped == 0
    state, chain = _chain(c2pa)
    tags: set[GateTag] = set()

    if (
        trusted
        and whole
        and state == "complete"
        and all(not m.failure_codes for m in chain)
        and _created_with(chain[-1], ai_generated)
    ):
        tags.add(GateTag.C2PA_AI)

    if trusted and whole and state != "broken":
        for summary in chain:
            if not _healthy(summary):
                break  # a failure between the active manifest and the edit
            if _generative_edit(summary, ai_generated, ai_involved):
                tags.add(GateTag.C2PA_AI_EDIT)
                break

    if _signed_capture(record, types) and _capture_matches(record, ctx):
        tags.add(GateTag.C2PA_CAPTURE)

    declared_ai = (
        bool(record.metadata.ai_declarations)
        or (c2pa.present and not trusted and any(_created_with(m, ai_generated) for m in manifests))
        or (trusted and any(m.failure_codes and _created_with(m, ai_generated) for m in manifests))
        or (
            trusted
            and (not whole or state == "broken")
            and any(_created_with(m, ai_generated) for m in manifests)
        )
    )
    if declared_ai:
        tags.add(GateTag.META_AI)
    return frozenset(tags)


def intake_tags(ctx: GateContext) -> frozenset[GateTag]:
    """The gate tags of one subject file's intake record (see the module docstring).

    Empty for a pointer other than `/result/files/<i>`, a record of a file that is not a
    subject input of the envelope, or a record measured with other trust anchors, AI rules or
    source-type table than the installed ones (a record without `tools.source_types_sha256`
    included). Raises (a predicate error, ADR-0012) when the record or the
    envelope's `tools` do not validate. An empty set says the record shows none of the four,
    not that the file is a genuine capture or free of AI.
    """
    if ctx.pointer is None or not _FILE_POINTER.fullmatch(ctx.pointer):
        return frozenset()
    record = IntakeFile.model_validate(_thaw(ctx.target_object))
    tools = ToolVersions.model_validate(_thaw(ctx.document["result"]["tools"]))
    # The hash and the sets come from one read of the table (M4-08 audit).
    types_sha256, types = c2pa_trust.source_type_snapshot()
    if not _reads(ctx.document["inputs"], record, tools, types_sha256) or not _of_subject(
        ctx, record
    ):
        return frozenset()
    return _tags(record, ctx, types)


def _of_subject(ctx: GateContext, record: IntakeFile) -> bool:
    """Whether `record` measures a subject file of the board (ADR-0030 section 14.1, B-247): an
    envelope written by hand may list another `input/` file among its inputs, whose record says
    nothing of the subject. True where no board is read (`subject_files` None: the uncited
    reading, whose tags only lower a verdict)."""
    files = ctx.subject_files
    return files is None or (record.path, record.sha256) in files


def signs_value(ctx: GateContext, readings: Sequence[Mapping[str, Any]] = ()) -> bool:
    """Whether the intake record at `/result/files/<i>` signs values of the target claim's kind,
    every one outside the claim (EVIDENCE-RULES section 3, ADR-0030 section 12, wordings R-11
    and R-11b): what lets a contradicting item keep its strength.

    The record must carry `C2PA_CAPTURE` for `H:authentic` (`_signed_capture`, read as
    `intake_tags` reads it), none of `C2PA_AI`, `C2PA_AI_EDIT` and `META_AI`, and be read with
    exiftool without an error (R-11c). For a time claim with a value: every capture time the
    manifest signs is usable
    (`all_capture_spans`) and lies outside `[start, end]`; or, for a capture alone that signs no
    time, its signature time (an upper bound of the capture, ADR-0030 section 6) lies before
    `start`. For a place claim with coordinates: the signed GPS position lies beyond `radius_m`.
    Every other latest reading of the same file (`readings`: the run's latest intake outputs, the
    same path and sha256) must also show none of the AI side and be read with exiftool without
    an error (ADR-0030 section 14.2, B-248): one file is one subject, whichever reading is cited.
    False for any other target, pointer or record, and for a record the predicate does not read;
    raises (as `intake_tags` does) when the record does not validate. EXIF and XMP values the
    manifest does not sign are never signed values. True says the signed record places the
    capture outside the claim, not that the signer's clock or GPS was right.
    """
    if ctx.pointer is None or not _FILE_POINTER.fullmatch(ctx.pointer):
        return False
    value = ctx.claim_value
    if not isinstance(value, TimeValue | PlaceValue):
        return False
    record = IntakeFile.model_validate(_thaw(ctx.target_object))
    tools = ToolVersions.model_validate(_thaw(ctx.document["result"]["tools"]))
    types_sha256, types = c2pa_trust.source_type_snapshot()
    if not _reads(ctx.document["inputs"], record, tools, types_sha256) or not _of_subject(
        ctx, record
    ):
        return False
    active = record.c2pa.active
    if active is None or not _signed_capture(record, types):
        return False
    if (
        record.metadata.extractor != "exiftool"
        or NOTE_EXIFTOOL_ERROR in record.metadata.notes
        or _tags(record, ctx, types) & _AI_SIDE
    ):
        return False  # R-11b, R-11c: a conflicting or partial reading signs nothing
    if not _other_readings_clean(ctx, record, readings, types, types_sha256):
        return False  # ADR-0030 section 14.2 (B-248): another reading of the file shows the AI side
    if isinstance(value, TimeValue):
        if signs_capture_time(active):
            spans = all_capture_spans(active)
            return (
                spans is not None
                and bool(spans)
                # `[lo, hi]` holds the signed time exactly and the claim's ends are whole
                # microseconds: before `start` iff `lo < start`, after `end` iff `hi > end`.
                and all(lo < value.start or hi > value.end for lo, hi in spans)
            )
        signature = signature_span(active) if _bare_capture(record.c2pa, active) else None
        # An upper bound of the capture: only one before the claim's start rules the claim out.
        return signature is not None and signature[0] < value.start
    signed = active.signed_capture
    if (
        value.lat is None
        or value.lon is None
        or value.radius_m is None
        or signed is None
        or signed.gps_lat is None
        or signed.gps_lon is None
    ):
        return False
    return haversine_m(value.lat, value.lon, signed.gps_lat, signed.gps_lon) > value.radius_m


def _other_readings_clean(
    ctx: GateContext,
    record: IntakeFile,
    readings: Sequence[Mapping[str, Any]],
    types: Mapping[str, frozenset[str]],
    types_sha256: str,
) -> bool:
    """Whether no latest reading of `record`'s file (the same path and sha256) was read without
    exiftool or with its error note, whatever tables it was made with, or shows the AI side
    (`C2PA_AI`, `C2PA_AI_EDIT`, `META_AI`, read as `intake_tags` reads it). A reading the
    predicate does not read (other tables, or a file it does not list among its inputs) shows no
    AI side, so only the first condition can withhold through it. `types` and `types_sha256`
    come from one read of the source-type table (M4-08 audit). Raises when a reading does not
    validate (the caller then clamps)."""
    for document in readings:
        tools = ToolVersions.model_validate(_thaw(document["result"]["tools"]))
        for raw in document["result"]["files"]:
            other = IntakeFile.model_validate(_thaw(raw))
            if (other.path, other.sha256) != (record.path, record.sha256):
                continue
            if (
                other.metadata.extractor != "exiftool"
                or NOTE_EXIFTOOL_ERROR in other.metadata.notes
            ):
                return False
            if _reads(document["inputs"], other, tools, types_sha256) and (
                _tags(other, ctx, types) & _AI_SIDE
            ):
                return False
    return True


def read_files(
    inputs: Sequence[Mapping[str, Any]], files: Sequence[IntakeFile], tools: ToolVersions
) -> frozenset[tuple[str, str]]:
    """The (path, sha256) of every file of an intake envelope (its `inputs`, its result's
    `files` and `tools`) whose record `intake_tags` reads: a subject input of the envelope,
    measured with the installed trust anchors, AI rules and source-type table.

    The board's rule "every subject file is measured" (EVIDENCE-RULES 8.1 step 1, M6-09) counts
    only these, so a record the predicate ignores (it does not trace to the file, or a skill
    update under the run changed a table) never stands in for intake. A file in the set is
    read, not found free of AI or signed: what its record shows is the predicate's answer.
    """
    types_sha256 = c2pa_trust.source_types_sha256()
    return frozenset((f.path, f.sha256) for f in files if _reads(inputs, f, tools, types_sha256))


def _reads(
    inputs: Sequence[Mapping[str, Any]],
    record: IntakeFile,
    tools: ToolVersions,
    types_sha256: str,
) -> bool:
    """Whether the predicate reads `record` (see the module docstring): its file is a subject
    input of the envelope, and it was measured with the installed tables."""
    if not record.path.startswith("input/") or not any(
        ref["path"] == record.path and ref["sha256"] == record.sha256 for ref in inputs
    ):
        return False
    trust = installed_trust_sha256()
    return (
        tools.trust_list_sha256 == trust
        and record.c2pa.trust_list_sha256 == trust
        and tools.ai_rules_sha256 == installed_ai_rules_sha256()
        and tools.source_types_sha256 == types_sha256
    )


register_gate(SCHEMA, intake_tags)
register_signed_value(SCHEMA, signs_value)
register_families(SCHEMA, FAMILIES)
register_origin(SCHEMA, "subject")
