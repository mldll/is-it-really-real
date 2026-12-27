"""Evidence intake: the add-time rules of EVIDENCE-RULES sections 3-5.

`add_evidence` turns an agent's `EvidenceSpec` into a stored `Evidence` item, or refuses it
with BadInputError (exit 2) so that nothing is written. An accepted item cites an existing
regular file inside the run (its sha256 recorded), a pointer that resolves, a quote that occurs
in the file, a canonical origin, and a strength within its kind's cap (clamped above it). A
`computed` item cites a recorded output of this run that traces to the subject, with a family
its schema declares; an item of any kind citing an envelope whose schema declares an origin
carries that origin (ADR-0011).
Acceptance says the citation is real, not that the evidence is right: weight and verdict come
from the rules (M1-04, M1-05). Gate tags are computed from the same bytes by the predicates of
`board_gates` (M1-03). `add_merge` applies the same file rules to origin merges (section 5).
"""

import hashlib
import itertools
import math
import os
import re
import stat
import unicodedata
from collections.abc import Mapping
from pathlib import Path, PurePath
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from irr_common.board_citations import (
    CitationRuleError,
    check_bound_family,
    check_detector_source,
    check_not_a_report,
    check_observed_picture,
    picture_head,
)
from irr_common.board_gates import (
    TEST_SCHEMA_PREFIX,
    declared_detector_families,
    declared_families,
    declared_origin,
    detector_family_declared,
    detector_only,
    detector_targets,
    evaluate_gate_bytes,
    has_item_rule,
    has_origin_resolver,
    item_rule_refusal,
    merge_links,
    origin_group,
    origin_hint,
    read_citable,
    resolve_origin,
    signs_claim_value,
    subject_side_group,
    untraced_reason,
)
from irr_common.board_model import (
    BOARD_FILE,
    CLAIMS_CLAIM_KINDS,
    CLAMP_STRENGTH,
    DETECTOR_FAMILIES,
    FAMILY_MAX,
    FAMILY_RE,
    HYPOTHESIS_IDS,
    INTAKE_GROUP_SCHEMAS,
    KIND_CAPS,
    MEDIA_CLAIM_KINDS,
    QUOTE_MAX,
    QUOTE_MIN_CHARS,
    SPAN_MAX,
    WHY_MAX,
    Board,
    ClampReason,
    Direction,
    Evidence,
    EvidenceKind,
    GateTag,
    NotCheckedReason,
    OriginMerge,
    clamp_text,
    format_validation_error,
    is_blank,
    is_detector_family,
    next_id,
    strength_clamp,
)
from irr_common.board_rules import canonical_origins
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import check_run_relative_path, parse_any_envelope, parse_json_bytes
from irr_common.gates.fetch import claimed_text_pointer, is_review_pointer
from irr_common.jsonpointer import (
    PointerError,
    msys_rewrite_candidates,
    parse_pointer,
    resolve_pointer,
)
from irr_common.origin import (
    NetworkMatch,
    archived_url,
    domain_origin,
    hidden_copy_url,
    hidden_service,
    host_domain,
    named_site,
    network_origin,
    normalize_origin,
    url_names_domain,
)
from irr_common.outputs import (
    BOARD_SCHEMA_PREFIXES,
    FETCH_SCHEMA,
    UNRECORDED_URL,
    FetchedFileRef,
    fetched_file,
    recorded_fetch_results,
    recorded_output,
)
from irr_common.rundir import PathOutsideRunError, RunDir
from irr_common.textnorm import (
    MAX_TEXT_BYTES,
    check_quote_suffix,
    quote_echoes_url,
    quote_in_bytes,
    quote_letters,
    spans_overlap,
)
from irr_common.urlforms import plain_host

__all__ = [
    "KIND_CAPS",
    "QUOTE_MIN_CHARS",
    "AddResult",
    "CitationRuleError",
    "CitedFileError",
    "ComputedSourceError",
    "DetectorRuleError",
    "EvidenceSpec",
    "ItemRuleError",
    "MergeSourceError",
    "OriginRuleError",
    "add_evidence",
    "add_merge",
    "check_board_output",
    "check_citation",
    "check_computed_source",
    "check_declared_origin",
    "check_detector_rules",
    "check_item_origin",
    "check_item_rule",
    "check_merge_source",
    "check_one_family",
    "check_pointer",
    "check_private_overlap",
    "check_quote",
    "check_span",
    "claim_mode_problem",
    "envelope_schema",
    "evidence_mode_problem",
    "family_splits",
    "needs_content",
    "normalize_family",
    "normalize_origin",
    "quote_scope",
    "read_cited_file",
    "read_input_text",
    "recover_rewritten_pointer",
    "required_origin",
    "resolve_cited_file",
    "span_in_input",
]


_BOM = b"\xef\xbb\xbf"
MAX_HINT_PATH_CHARS = 4096  # a longer path gets no hint (`_without_run_folder`)
# ADR-0025 section 1 (B-156): no detector item, of any family on any file, targets it.
AUTHENTIC_TARGET = "H:authentic"


class CitedFileError(BadInputError):
    """A cited file fails the file rules of section 3 (exit 2, like any invalid evidence).

    `outside` is True when the path leaves the run or reaches the file through a link (a
    symlink or junction in the path, or a second hard link): the file is not, or not only,
    inside the run. Otherwise there is no regular file at the path (missing, a directory,
    unreadable). `board.py check` reports the two cases as `FILE_OUTSIDE_RUN` and
    `FILE_MISSING`.
    """

    def __init__(self, message: str, hint: str | None = None, *, outside: bool = False):
        super().__init__(message, hint)
        self.outside = outside


class EvidenceSpec(BaseModel):
    """What the agent asks to add; every field is checked by `add_evidence`.

    `strength` is the likelihood ratio in `direction` before the kind's cap; `file` is relative
    to the run directory; `origin` may be given in any spelling `normalize_origin` accepts, or
    left out (None) when the board derives it from the cited file (`required_origin`).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    target: str
    direction: Direction
    kind: EvidenceKind
    strength: Annotated[float, Field(strict=True)]
    file: str
    pointer: str | None = None
    quote: str | None = None
    origin: str | None = None
    family: str | None = None
    why: str


class AddResult(BaseModel):
    """The stored item, whether its strength was clamped, and notes for the summary."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence: Evidence
    clamped: bool
    notes: Annotated[list[str], Field(default_factory=list)]


def normalize_family(raw: str) -> str:
    """Return the canonical spelling of a method family (`ela`, `ai-detector:<name>`).

    NFKC, lower-cased, surrounding whitespace dropped; then it must match `FAMILY_RE`
    (letters, digits, `.`, `_`, `-`, one optional `:`). Raises BadInputError otherwise. The
    family groups items (section 5); it says nothing about the method's reliability.
    """
    family = unicodedata.normalize("NFKC", raw).lower().strip()
    if len(family) > FAMILY_MAX or not re.fullmatch(FAMILY_RE, family):
        raise BadInputError(
            f"invalid family {raw!r}",
            hint="e.g. c2pa, exif, match, wayback, ela, ai-detector:<name> (lowercase, no spaces)",
        )
    return family


def _is_link(path: Path) -> bool:
    isjunction = getattr(os.path, "isjunction", None)  # Python 3.12+
    return path.is_symlink() or bool(isjunction is not None and isjunction(path))


def resolve_cited_file(run: RunDir, rel: str, *, flag: str = "--file") -> tuple[Path, str]:
    """`_resolve_cited_file`, whose refusal of a path that starts with the run folder names the
    path to give instead (`flag`, the argument it came from). The long form stays refused: a
    cited path has one spelling on the board."""
    try:
        return _resolve_cited_file(run, rel)
    except BadInputError as err:
        if err.hint is None and (short := _without_run_folder(run, rel)) is not None:
            err.hint = f"paths are relative to the run: {flag} {short}"
        raise


def _on_another_share(path: PurePath, run: PurePath) -> bool:
    """Whether `path` names a Windows network share (`\\\\host\\share`) the run is not on: looking
    at it would open a connection to that host."""
    drive = path.drive.casefold()
    return drive.startswith("\\\\") and drive != run.drive.casefold()


def _without_run_folder(run: RunDir, given: str) -> str | None:
    """The run-relative path of the file `given` names when it starts with the run folder
    (absolute, relative to the working directory, or the last parts of the run's own path), or
    None: another folder, or a rest that names no file that may be cited."""
    if len(given) > MAX_HINT_PATH_CHARS or "\0" in given:
        return None
    path = Path(given)
    if _on_another_share(path, run.path):
        return None
    parts, own = path.parts, run.path.parts
    for count in range(1, len(parts)):
        folder = Path(*parts[:count])
        named = not path.is_absolute() and own[-count:] == parts[:count]
        if not named:
            try:
                named = folder.samefile(run.path)
            except OSError, ValueError:
                named = False
        if named:
            try:
                return _resolve_cited_file(run, "/".join(parts[count:]))[1]
            except BadInputError:
                return None
    return None


def _resolve_cited_file(run: RunDir, rel: str) -> tuple[Path, str]:
    """Return the absolute path and the canonical run-relative path of a cited file.

    The file must be a regular file inside the run, reached without any symlink or junction
    (also one that stays inside: the cited path must keep naming the same file for `check`),
    and must not be `board.json`. `.` segments are dropped. Every refusal, including an
    escape from the run, is BadInputError (exit 2): EVIDENCE-RULES section 3 rejects such
    evidence as invalid input. Hard links are refused when the file is read (`read_cited_file`).
    File refusals are CitedFileError (see there).
    """
    try:
        check_run_relative_path(rel)
    except ValueError as err:
        raise BadInputError(f"invalid --file {rel!r}: {err}") from err
    parts = [part for part in rel.split("/") if part != "."]
    if not parts:
        raise BadInputError(f"invalid --file {rel!r}: names the run directory itself")
    canonical = "/".join(parts)
    try:
        resolved = run.resolve_inside(canonical)
    except PathOutsideRunError as err:
        raise CitedFileError(
            err.message, hint="cite a file inside the run directory", outside=True
        ) from err
    except BadInputError as err:  # a symlink loop
        raise CitedFileError(err.message, outside=True) from err
    try:
        current = run.path
        for part in parts:
            current = current / part
            if _is_link(current):
                raise CitedFileError(
                    f"cited path contains a symlink: {current.relative_to(run.path).as_posix()}",
                    hint="cite the file itself, inside the run directory",
                    outside=True,
                )
        if not resolved.is_file():
            what = (
                "a directory" if resolved.is_dir() else "missing" if not resolved.exists() else ""
            )
            raise CitedFileError(f"cited file is {what or 'not a regular file'}: {canonical}")
    except OSError as err:  # e.g. a name over the file system's length limit
        raise CitedFileError(f"cannot use cited path {canonical}: {err.strerror or err}") from err
    if canonical.casefold() == BOARD_FILE:  # BOARD.json names it on case-insensitive systems
        raise BadInputError(f"{BOARD_FILE} cannot be cited: it changes with every save")
    return resolved, canonical


def read_cited_file(
    path: Path, canonical: str, *, keep: bool, keep_small: bool = False
) -> tuple[str, bytes | None]:
    """Read a cited file once; return its sha256 and, with `keep`, its bytes.

    With `keep_small` (and not `keep`), the bytes are returned when the file is at most
    `MAX_TEXT_BYTES` and None for a larger file: a small file of any name may be an envelope
    whose schema matters (`envelope_schema`), a large video is not. A larger file that starts
    like a JSON document (`{` after an optional BOM and whitespace) is refused (RefusedError,
    exit 4): its schema could not be read, so a padded copy of an output would escape the
    rules that depend on it.

    Checks run on the kept bytes, so the recorded hash is of exactly the content that was
    verified, even if the file changes meanwhile. The file is opened without following a final
    symlink (where the platform allows) and must be a regular file with a single link: a hard
    link shares its data with a path that may lie outside the run. With `keep`, files over
    `MAX_TEXT_BYTES` are refused (RefusedError, exit 4); other refusals are CitedFileError.
    """
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as err:
        raise CitedFileError(f"cannot open cited file {canonical}: {err.strerror or err}") from err
    with os.fdopen(fd, "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise CitedFileError(f"cited file is not a regular file: {canonical}")
        if info.st_nlink != 1:
            raise CitedFileError(
                f"cited file has {info.st_nlink} hard links: {canonical}",
                hint="cite a plain copy; a hard link shares its data with another path",
                outside=True,
            )
        digest = hashlib.sha256()
        chunks: list[bytes] = []
        size = 0
        first: bytes = b""  # the first byte that is not a BOM or whitespace
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
            if not first:
                head = chunk[3:] if size == 0 and chunk.startswith(_BOM) else chunk
                first = head.lstrip()[:1]
            size += len(chunk)
            if keep:
                if size > MAX_TEXT_BYTES:
                    raise RefusedError(
                        f"{canonical} is over the {MAX_TEXT_BYTES}-byte limit for checked files",
                        hint="cite a smaller extract of the document",
                    )
                chunks.append(chunk)
            elif keep_small and size <= MAX_TEXT_BYTES:
                chunks.append(chunk)
    if keep_small and not keep and size > MAX_TEXT_BYTES and first == b"{":
        raise RefusedError(
            f"{canonical} looks like a JSON document over the {MAX_TEXT_BYTES}-byte limit",
            hint="cite the output itself; large cited files must be media, not JSON",
        )
    if keep or (keep_small and size <= MAX_TEXT_BYTES):
        return digest.hexdigest(), b"".join(chunks)
    return digest.hexdigest(), None


class ComputedSourceError(BadInputError):
    """A `computed` item's cited file is not a source the rules accept (exit 2 at add time).

    `violation` is the `board.py check` violation for the same condition: `COMPUTED_NOT_OUTPUT`
    (not an `irr` envelope at all), `OUTPUT_UNTRACED` (an envelope of another run, one that is
    not a recorded output tracing to the subject, or one of the board's own outputs) or
    `FAMILY_UNDECLARED` (the item's family is not one the cited schema declares).
    """

    def __init__(
        self,
        message: str,
        hint: str | None = None,
        *,
        violation: Literal["COMPUTED_NOT_OUTPUT", "OUTPUT_UNTRACED", "FAMILY_UNDECLARED"],
    ):
        super().__init__(message, hint)
        self.violation = violation


def envelope_schema(data: bytes, canonical: str) -> str | None:
    """The schema of the cited file if it is an `irr` envelope (of any run, under any file
    name), else None.

    Stored on the item as `cited_schema`: it decides the item's group and declared origin, so a
    copy of `intake.json` saved as `.txt` is still the subject's measurement. Only `.json`
    envelopes yield gate tags or can be cited as `computed`.
    """
    if data.startswith(_BOM):  # a copy saved with a UTF-8 BOM is the same envelope
        data = data[len(_BOM) :]
    if data.lstrip()[:1] != b"{":
        return None
    try:
        return str(parse_any_envelope(data, canonical)["schema"])
    except BadInputError:
        return None


def check_computed_source(
    data: bytes, canonical: str, run: RunDir, board: Board, family: str | None
) -> None:
    """Section 4: `computed` is a value measured by a project script from files of the run.

    The cited file must be an `irr` output envelope of this run, not one of the board's own
    outputs, recorded in the output ledger with these bytes, tracing to a subject file of
    `board` (`board_gates.untraced_reason`, ADR-0011), and `family` must be one its schema
    declares (`board_gates.declared_families`). This shows that a skill script wrote the file
    from the subject, not that its result is right, and the ledger stops accidental or injected
    files, not a determined forger. Raises ComputedSourceError (exit 2) naming the failed rule.
    """
    if Path(canonical).suffix.lower() != ".json":
        raise ComputedSourceError(
            f"computed evidence must cite a script output (.json envelope), not {canonical}",
            hint="cite the irr.<script>/<n> output that measured the value",
            violation="COMPUTED_NOT_OUTPUT",
        )
    try:
        doc = parse_any_envelope(data, canonical)
    except BadInputError as err:
        raise ComputedSourceError(
            f"computed evidence must cite an irr output envelope; {err.message}",
            violation="COMPUTED_NOT_OUTPUT",
        ) from err
    schema = str(doc["schema"])
    if doc["run_id"] != run.run_id and not schema.startswith(BOARD_SCHEMA_PREFIXES):
        raise ComputedSourceError(
            f"{canonical} is the output of another run, not {run.run_id}",
            violation="OUTPUT_UNTRACED",  # an envelope, but not a recorded output of this run
        )
    reason = untraced_reason(run, board, canonical, hashlib.sha256(data).hexdigest(), schema)
    if reason is not None:
        raise ComputedSourceError(
            f"computed evidence must cite a recorded output that traces to the subject: {reason}",
            hint="cite the output a skill script wrote for this run (e.g. intake/intake.json); "
            "files written or edited by hand are not measurements",
            violation="OUTPUT_UNTRACED",
        )
    families = declared_families(schema)
    if families is not None and family not in families:
        declared = ", ".join(sorted(families))
        raise ComputedSourceError(
            f"family {family} is not one {schema} declares"
            + (f" ({declared})" if declared else "; it declares no families"),
            hint="name the family of the measured value"
            if declared
            else "outputs of this schema cannot be cited as computed evidence",
            violation="FAMILY_UNDECLARED",
        )


def family_splits(board: Board) -> dict[str, str]:
    """Section 5: `computed` items citing the same output (same sha256) name one family, unless
    its schema declares an origin (then they form one group whatever their families).

    Returns, for every `computed` item whose family differs from that of the lowest-numbered
    `computed` item citing the same bytes, a message naming both. Without this rule one output
    cited under several families would count once per family (backlog B-024). Grouping stays
    by family, so adding an item never joins or splits existing groups. Withdrawn items are
    left out (ADR-0032 Q12): a withdrawn item counts for nothing (ADR-0031 section 1), so its
    output can be cited again under the family the rules accept.
    """
    first: dict[str, Evidence] = {}
    splits: dict[str, str] = {}
    computed = [
        e
        for e in board.evidence
        if e.kind == "computed"
        and e.withdrawn is None
        and (e.cited_schema is None or origin_group(e.cited_schema) is None)
    ]
    for item in sorted(computed, key=lambda e: int(e.id[1:])):
        earliest = first.setdefault(item.file_sha256, item)
        if item.family != earliest.family:
            splits[item.id] = (
                f"{item.id} cites {item.file} as family {item.family}, but {earliest.id} cites "
                f"the same output ({earliest.file}) as family {earliest.family}: one output, "
                "one family"
            )
    return splits


def check_one_family(board: Board, evidence: Evidence) -> None:
    """Raise BadInputError (exit 2) if adding `evidence` to `board` splits one output into two
    families (`family_splits`)."""
    if evidence.kind != "computed":
        return
    others = [e for e in board.evidence if e.kind == "computed"]
    probe = board.model_copy(update={"evidence": [*others, evidence]})
    message = family_splits(probe).get(evidence.id)
    if message is not None:
        raise BadInputError(
            message,
            hint="cite the output once per target with the family of the measured value; "
            "a second family does not make it a second measurement",
        )


def check_board_output(schema: str | None, canonical: str) -> None:
    """ADR-0011 decision 2 (B-036): the board's own outputs (`irr.board/*`, `irr.verdict/*`,
    `irr.check/*`, `irr.rank/*`, `irr.evidence/*`, `irr.report/*`, and since M6-15 the records
    `irr.board-init/*` and `irr.board-withdraw/*`) are never evidence, of any
    kind: a verdict cited back would weigh the board's conclusion as a new fact. Raises
    BadInputError (exit 2) for one."""
    if schema is not None and schema.startswith(BOARD_SCHEMA_PREFIXES):
        raise BadInputError(
            f"{canonical} is the board's own output ({schema}): it is never evidence",
            hint="cite the files the board's conclusion rests on, not the conclusion",
        )


def check_declared_origin(schema: str | None, origin: str, canonical: str) -> None:
    """Section 5: an item of any kind citing an envelope whose schema declares an origin must
    carry that origin (`board_gates.declared_origin`): a reading of an output that measures the
    subject is the subject, however it is cited. Raises BadInputError (exit 2) otherwise."""
    expected = declared_origin(schema) if schema is not None else None
    if expected is not None and origin != expected:
        raise BadInputError(
            f"evidence citing {canonical} ({schema}) must carry origin {expected}, not {origin}",
            hint=f"{schema} measures the subject itself; use --origin {expected}",
        )


DetectorViolation = Literal["FAMILY_UNDECLARED", "DETECTOR_ONLY", "DETECTOR_TARGET"]


class DetectorRuleError(BadInputError):
    """An item breaks a detector rule of ADR-0021 section 2 (exit 2 at add time).

    `violation` is the `board.py check` code for the same condition: `FAMILY_UNDECLARED` (a
    detector family on another kind, or a `detector` item naming a family the cited schema does
    not declare), `DETECTOR_ONLY` (another kind citing a detector-only schema) or
    `DETECTOR_TARGET` (detector output for another target or direction than the one allowed).
    """

    def __init__(self, message: str, hint: str | None = None, *, violation: DetectorViolation):
        super().__init__(message, hint)
        self.violation = violation


def check_detector_rules(
    *,
    kind: str,
    family: str | None,
    target: str,
    direction: str,
    schema: str | None,
    canonical: str,
) -> None:
    """ADR-0021 sections 2, 3 and 7 (EVIDENCE-RULES sections 3-5), in this order:

    1. a detector family (`ela`, `noise`, `jpeg-dq`, `copy-move`, `ai-detector:<name>`) only on
       kind `detector`, whatever the cited file;
    2. a detector-only schema (detector families, no `computed` families) only by `detector`
       items;
    3. a `detector` item citing an envelope names a detector family its schema declares (a
       production schema without any cannot be cited as `detector`; an undeclared test schema
       accepts any);
    4. no `detector` item has target `H:authentic`, in either direction, whatever its family
       and file (ADR-0025 section 1, B-156): no renamed family or copied map escapes it;
    5. detector output, and the `watermark` family, supports only its own hypothesis
       (`board_gates.detector_targets`; an item whose family and file name two hypotheses
       supports neither);
    6. a `detector` item targets a claim only when the cited schema declares an item rule,
       which then judges it (today `irr.weather/1`; ADR-0025 amendment A1, B-190).

    Raises DetectorRuleError. Passing says the item is filed as the rules require, not that the
    detector is right.
    """
    if is_detector_family(family) and kind != "detector":
        raise DetectorRuleError(
            f"family {family} is detector output: use --kind detector",
            hint="forensic and AI-detector families are capped as detector evidence",
            violation="FAMILY_UNDECLARED",
        )
    if schema is not None and kind != "detector" and detector_only(schema):
        raise DetectorRuleError(
            f"{canonical} ({schema}) holds detector output only: cite it as --kind detector",
            hint="its strings are statuses and detector text, not facts stated by a source",
            violation="DETECTOR_ONLY",
        )
    if kind == "detector" and schema is not None:
        declared = declared_detector_families(schema)
        if not detector_family_declared(declared, family):
            listed = ", ".join(sorted(declared or ()))
            raise DetectorRuleError(
                f"family {family} is not a detector family {schema} declares"
                + (f" ({listed})" if listed else "; it declares none"),
                hint="name the detector family of the measurement"
                if listed
                else f"outputs of {schema} cannot be cited as detector evidence",
                violation="FAMILY_UNDECLARED",
            )
    if kind == "detector" and target == AUTHENTIC_TARGET:
        raise DetectorRuleError(
            "a detector item cannot have target H:authentic (ADR-0025 section 1)",
            hint="detector output supports only H:manipulated or H:ai_generated; an absent or "
            "a contrary signal is never evidence about a real capture",
            violation="DETECTOR_TARGET",
        )
    required = detector_targets(kind, family, schema, canonical)
    if len(required) > 1:
        raise DetectorRuleError(
            f"family {family} and {canonical} place this detector output on two hypotheses "
            f"({', '.join(sorted(required))}); it can support neither",
            hint="cite a forensic map with a forensic family, a plugin copy with "
            "ai-detector:<name>",
            violation="DETECTOR_TARGET",
        )
    if required and (target not in required or direction != "supports"):
        (only,) = required
        raise DetectorRuleError(
            f"{'watermark checks' if family == 'watermark' else 'detector output'} "
            f"({family or canonical}) can only support {only}, not "
            f"{direction} {target}",
            hint=f"use --target {only} --direction supports; an absent signal is never "
            "evidence for another target",
            violation="DETECTOR_TARGET",
        )
    if (
        kind == "detector"
        and not target.startswith("H:")
        and not (schema is not None and has_item_rule(schema))
    ):
        raise DetectorRuleError(
            f"a detector item cannot have target {target}: only a record whose item rule judges "
            "it (a weather record) may bring detector evidence to a claim (ADR-0025 amendment A1)",
            hint="detector output targets H:manipulated or H:ai_generated; cite what states or "
            "measures the claim as read or computed evidence",
            violation="DETECTOR_TARGET",
        )


class ItemRuleError(BadInputError):
    """The item rule of the cited record's schema refuses the item (ADR-0026 section 3; exit 2
    at add time). `violation` is the `board.py check` code for the same condition."""

    violation: Literal["CONTEXT_RULE"] = "CONTEXT_RULE"


def check_item_rule(
    data: bytes, evidence: Evidence, board: Board, tags: frozenset[GateTag]
) -> None:
    """Raise ItemRuleError when the cited envelope's schema has an item rule that refuses
    `evidence` (`board_gates.item_rule_refusal`): a weather record may only be cited to
    contradict the time or place claim it was made for, a sun record only by a `computed` item
    of family `sun` doing the same at a rule with a mismatch. Passing says the item is filed as the
    record's schema allows, not that the record shows what the item states."""
    refusal = item_rule_refusal(data, evidence, board, tags)
    if refusal is not None:
        raise ItemRuleError(
            f"{evidence.file} cannot be cited this way: {refusal}",
            hint="a context record informs; it is cited only as its schema allows "
            "(references/evidence-for-agents.md)",
        )


OriginViolation = Literal[
    "READ_NOT_FETCHED", "ORIGIN_UNRESOLVED", "ORIGIN_MISMATCH", "READ_URL_UNRECORDED"
]


class OriginRuleError(BadInputError):
    """An item breaks a source or origin rule of ADR-0015 (exit 2 at add time).

    `violation` is the `board.py check` code for the same condition: `READ_NOT_FETCHED` (a
    `read` item cites neither a fetched `.txt` nor an allowed recorded output),
    `ORIGIN_UNRESOLVED` (the cited object of a schema with an origin resolver, or a fetched
    file's final URL, gives no origin), `ORIGIN_MISMATCH` (the item's origin is not the one
    the rules require) or `READ_URL_UNRECORDED` (a `read` item quotes a fetch whose requested
    URL, a redirect hop or final URL was too long to record, ADR-0028 Q7).
    """

    def __init__(self, message: str, hint: str | None = None, *, violation: OriginViolation):
        super().__init__(message, hint)
        self.violation = violation


def _recorded_document(
    run: RunDir, canonical: str, sha256: str, data: bytes | None, schema: str | None
) -> dict[str, object] | None:
    """The parsed envelope when `data` is a recorded output of this run (latest ledger line,
    these bytes, this schema, this run's ID), else None. Not tracing: a fetch output does not
    trace to the subject."""
    if data is None or schema is None or Path(canonical).suffix.lower() != ".json":
        return None
    try:
        document = parse_any_envelope(data, canonical)
        key = run.relative(run.path / canonical)  # the ledger records resolved paths
        if document["run_id"] != run.run_id:
            return None
        if recorded_output(run, key, sha256, schema) is None:
            return None
    except BadInputError, RefusedError:
        return None
    return document


def _check_urls_recorded(fetched: FetchedFileRef) -> None:
    """ADR-0028 Q7 (B-199): a `read` quote of a fetched file is refused when a URL the fetch
    passed through was recorded as `outputs.UNRECORDED_URL` (longer than `fetch.py` records):
    its parts cannot be compared, so the quote's echo of the request cannot be checked.
    Raises OriginRuleError (`READ_URL_UNRECORDED`)."""
    named = [
        *(("requested URL", u) for u in fetched.requested_urls),
        *((f"hop {n}", u) for n, u in enumerate(fetched.redirects, start=1)),
        ("final URL", fetched.final_url),
    ]
    for what, url in named:
        if url == UNRECORDED_URL:
            raise OriginRuleError(
                f"read evidence cannot quote {fetched.fetch_path}'s page: the fetch item's "
                f"{what} was too long to record, so its echo cannot be checked",
                hint="fetch the page at a shorter address and quote the new .txt",
                violation="READ_URL_UNRECORDED",
            )


def _check_not_an_echo(fetched: FetchedFileRef, quote: str, canonical: str) -> None:
    """Refuse a `read` quote of a fetched page that repeats the requester's own words from a URL
    the fetch passed through (B-089, B-159, B-160; ADR-0025 section 3), or whose URLs were too
    long to record (`_check_urls_recorded`). Raises OriginRuleError."""
    _check_urls_recorded(fetched)
    urls = (*fetched.requested_urls, *fetched.redirects, fetched.final_url)
    if quote_echoes_url(quote, urls):
        raise OriginRuleError(
            f"read evidence cannot quote {canonical}: the quote is part of the URL that was "
            "requested",
            hint="a page that repeats its query or fragment (a search or error page) gives "
            "the requester's words, not the site's; quote what the page itself states",
            violation="READ_NOT_FETCHED",
        )


def _review_page(
    run: RunDir, canonical: str, sha256: str, pointer: str | None
) -> FetchedFileRef | None:
    """The page of the ClaimReview at `pointer` of the recorded `irr.fetch/1` output at
    `canonical` with bytes `sha256` (its latest ledger line, a result that validates), with the
    URLs its fetch passed through; None when there is no such output, item, final URL or
    review."""
    if pointer is None:
        return None
    _, _, _, index, _, number = pointer.split("/")  # is_review_pointer checked the form
    for record, result in recorded_fetch_results(run):
        if record.path != canonical or record.sha256 != sha256:
            continue
        item = result.items[int(index)] if int(index) < len(result.items) else None
        if item is None or item.final_url is None or int(number) >= item.review_count:
            return None
        return FetchedFileRef(
            fetch_path=canonical,
            fetch_sha256=sha256,
            pointer=f"/result/items/{index}",
            final_url=item.final_url,
            requested_urls=(item.requested_url,),
            redirects=item.redirects,
        )
    return None


def quote_scope(kind: str, schema: str | None, pointer: str | None) -> str | None:
    """The pointer a quote must be found below: the item's own, or for a `read` item citing a
    ClaimReview of an `irr.fetch/1` output the review's `claimReviewed` text (M9-07), so its
    rating, author or addresses are never the quoted words."""
    if kind == "read" and schema == FETCH_SCHEMA and pointer and is_review_pointer(pointer):
        return claimed_text_pointer(pointer)
    return pointer


def required_origin(
    run: RunDir,
    *,
    kind: str,
    canonical: str,
    sha256: str,
    data: bytes | None,
    schema: str | None,
    pointer: str | None,
    quote: str | None = None,
    claims: bool = False,
) -> str | None:
    """The origin an item citing this file must carry, or None when the agent chooses it
    (ADR-0015 sections 2-4; EVIDENCE-RULES sections 3, 5 and 11.5).

    In claims mode (`claims`, ADR-0036 section 4 rule 1, M9-05) a derived `domain:` origin of a
    site on a bundled influence-network list is that network's origin `network:<id>`
    (`derived_network`), so every page of the network is one origin. Otherwise as
    `_required_origin` below; the network says who listed the site, not that the page is false.
    """
    origin = _required_origin(
        run,
        kind=kind,
        canonical=canonical,
        sha256=sha256,
        data=data,
        schema=schema,
        pointer=pointer,
        quote=quote,
        claims=claims,
    )
    if not claims or origin is None or kind in ("observed", "inferred"):
        return origin
    match = network_origin(origin)
    return origin if match is None else match.origin


def derived_network(
    run: RunDir,
    *,
    kind: str,
    canonical: str,
    sha256: str,
    data: bytes | None,
    schema: str | None,
    pointer: str | None,
) -> NetworkMatch | None:
    """The listed network and domain behind a claims-mode item's derived `network:` origin
    (`required_origin` with `claims`), or None when its derived origin is no listed site's.
    Raises as `required_origin` does."""
    if kind in ("observed", "inferred"):
        return None
    origin = _required_origin(
        run,
        kind=kind,
        canonical=canonical,
        sha256=sha256,
        data=data,
        schema=schema,
        pointer=pointer,
        claims=True,
    )
    return network_origin(origin)


def _required_origin(
    run: RunDir,
    *,
    kind: str,
    canonical: str,
    sha256: str,
    data: bytes | None,
    schema: str | None,
    pointer: str | None,
    quote: str | None = None,
    claims: bool = False,
) -> str | None:
    """The origin an item citing this file must carry before the network rule of claims mode, or
    None when the agent chooses it (ADR-0015 sections 2-4; EVIDENCE-RULES sections 3 and 5).

    First the `read` rule: a `read` item cites a fetched `.txt` (`outputs.fetched_file`) or a
    recorded `.json` output of this run whose schema `board_gates.read_citable` allows, else
    `READ_NOT_FETCHED`; a `quote` that echoes the fetch item's requested URL, a redirect hop or
    its final URL (`textnorm.quote_echoes_url`, B-089, ADR-0025 section 3) is `READ_NOT_FETCHED`
    too. In claims mode (`claims`) a `read` item may also cite a ClaimReview object of a
    recorded `irr.fetch/1` output (`/result/items/<i>/claim_reviews/<j>`, M9-07), under the same
    echo rules; its quote must be in the review's `claimReviewed` (`quote_scope`). Then, in this
    order: `agent`
    for `observed` and `inferred` items, whatever they cite (B-088, ADR-0023 section 1.1); a
    schema's declared origin; a schema's origin resolver, applied to the object at `pointer` of a
    recorded output of this run (an unrecorded envelope, or a pointer it does not resolve, is
    `ORIGIN_UNRESOLVED`; a fetch image item whose bytes are a candidate's picture with a page
    origin anywhere in the run takes that origin, B-138 d); for a fetched file, the page origin
    of a candidate's picture with its bytes (`picture_page_origin`, B-133, B-138 d), else
    `domain:` of its fetch item's final URL (`ORIGIN_UNRESOLVED` without a registrable domain; a
    Wayback capture gives the archived URL's domain, B-090); for a `detector` item citing a file
    that is not an envelope under one of the subject paths (`board_gates.SUBJECT_SIDE_PATHS`),
    `subject`.
    A `read` item quoting a production schema with neither a declared origin nor a resolver is
    `READ_NOT_FETCHED` (B-094). Raises OriginRuleError, or BadInputError for
    malformed fetch outputs. The origin says where the information comes from, not that it is
    true.
    """
    fetched = fetched_file(run, canonical, sha256)
    suffix = Path(canonical).suffix.lower()
    if kind == "read":
        if suffix == ".txt" and fetched is None:
            raise OriginRuleError(
                f"read evidence must quote a fetched page: {canonical} is not listed by a "
                "recorded irr.fetch/1 output of this run",
                hint="fetch the page with fetch.py and quote its .txt; a text that was not "
                "fetched can be cited as inferred",
                violation="READ_NOT_FETCHED",
            )
        if fetched is not None and quote is not None:
            _check_not_an_echo(fetched, quote, canonical)
        if claims and suffix == ".json" and schema == FETCH_SCHEMA and is_review_pointer(pointer):
            page = _review_page(run, canonical, sha256, pointer)
            if page is None:
                raise OriginRuleError(
                    f"read evidence cannot quote {canonical} at {pointer}: it is not a recorded "
                    "output of this run with that ClaimReview",
                    hint="fetch the review page with fetch.py and cite the output it wrote",
                    violation="READ_NOT_FETCHED",
                )
            if quote is not None:
                _check_not_an_echo(page, quote, canonical)
        elif suffix == ".json":
            document = _recorded_document(run, canonical, sha256, data, schema)
            if document is None or schema is None or not read_citable(schema):
                what = (
                    f"{schema} is a schema read evidence may not quote (its strings are URLs, "
                    "engine reports or page excerpts)"
                    if document is not None
                    else "it is not a recorded output of this run"
                )
                raise OriginRuleError(
                    f"read evidence cannot quote {canonical}: {what}",
                    hint="quote a fetched page's .txt, or cite a measurement as computed",
                    violation="READ_NOT_FETCHED",
                )
            if (
                not schema.startswith(TEST_SCHEMA_PREFIX)
                and declared_origin(schema) is None
                and not has_origin_resolver(schema)
            ):  # B-094: a quote may not borrow a typed origin from an output without one
                raise OriginRuleError(
                    f"read evidence cannot quote {canonical}: {schema} declares no origin and "
                    "no origin resolver",
                    hint="quote a fetched page's .txt, or cite a measurement as computed",
                    violation="READ_NOT_FETCHED",
                )
        elif suffix != ".txt":  # pragma: no cover - check_quote_suffix refuses other files first
            raise OriginRuleError(
                f"read evidence cannot quote {canonical}", violation="READ_NOT_FETCHED"
            )
    if kind in ("observed", "inferred"):
        return "agent"  # B-088: the agent's own items, whatever file they cite (ADR-0023 1.1)
    declared = declared_origin(schema) if schema is not None else None
    if declared is not None:
        return declared
    if schema is not None and has_origin_resolver(schema):
        document = _recorded_document(run, canonical, sha256, data, schema)
        resolved = None if document is None else resolve_origin(schema, document, pointer)
        if resolved is None:
            where = (
                "it is not a recorded output of this run"
                if document is None
                else (f"no source at {pointer or 'its result'}")
            )
            hint = (None if document is None else origin_hint(schema, document, pointer)) or (
                "cite one object that names its source (e.g. /result/items/<i>, "
                "/result/candidates/<i>)"
            )
            raise OriginRuleError(
                f"evidence citing {canonical} ({schema}) has no derivable origin: {where}",
                hint=hint,
                violation="ORIGIN_UNRESOLVED",
            )
        if schema == FETCH_SCHEMA and pointer is not None:
            resolved = _same_picture_origin(run, document, pointer) or resolved
        return resolved
    if fetched is not None:
        picture = picture_page_origin(run, sha256)  # B-133, B-138 d: one picture counts once
        origin = picture if picture is not None else domain_origin(fetched.final_url)
        if origin is None:
            raise OriginRuleError(
                f"{canonical} was fetched from a final URL without a registrable domain",
                violation="ORIGIN_UNRESOLVED",
            )
        return origin
    if kind == "detector" and schema is None and subject_side_group(canonical) is not None:
        return "subject"  # step 4: a file the run holds about the subject (ADR-0021 section 2)
    return None


def redirect_finals(run: RunDir, requested_domain: str) -> frozenset[str]:
    """The `domain:` origins (`origin.named_site`) that fetch items requested on
    `requested_domain` were redirected to (final URL on another registrable domain), across the
    run's recorded `irr.fetch/1` outputs. More than one makes the requested domain a redirect hub
    (a link shortener, an aggregator, an open redirect; B-091, ADR-0023 section 1.7), whose
    redirects link nothing."""
    finals: set[str] = set()
    for _, result in recorded_fetch_results(run):
        for item in result.items:
            if named_site(item.requested_url) != requested_domain:
                continue
            final = named_site(item.final_url)
            # A copy that hides its site is one more, whatever site its address spells.
            for site in (final, hidden_service(item.final_url)):
                if site is not None and site != requested_domain:
                    finals.add(site)
    return frozenset(finals)


def picture_page_origin(run: RunDir, sha256: str) -> str | None:
    """The page origin of a fetched picture with body `sha256` (ADR-0023 sections 1.3-1.4,
    B-133, B-138 d): `domain:` of the page of a candidate whose image item has these bytes, whose
    page (`requested_as: page`, fetched) is in the same recorded `irr.fetch/1` output and whose
    `page_origin_basis` is not null, in any recorded fetch output of the run; the smallest such
    origin when several sites show it; None when none does. One picture then counts once,
    however it was fetched or cited."""
    found: set[str] = set()
    for _, result in recorded_fetch_results(run):
        pages = {
            item.candidate: item.final_url
            for item in result.items
            if item.candidate is not None
            and item.kind == "page"
            and item.requested_as == "page"
            and item.outcome == "fetched"
            and item.final_url is not None
        }
        for item in result.items:
            if (
                item.kind == "image"
                and item.body is not None
                and item.body.sha256 == sha256
                and item.candidate is not None
                and item.page_origin_basis is not None
                and (page := pages.get(item.candidate)) is not None
                and (origin := domain_origin(page)) is not None
            ):
                found.add(origin)
    return min(found) if found else None


def _same_picture_origin(
    run: RunDir, document: Mapping[str, object] | None, pointer: str
) -> str | None:
    """For a fetch image item at `pointer`, the page origin its bytes have as a candidate's
    picture anywhere in the run (`picture_page_origin`, B-138 d), else None."""
    try:
        item = resolve_pointer(document, pointer) if document is not None else None
    except PointerError:
        return None
    body = item.get("body") if isinstance(item, Mapping) and item.get("kind") == "image" else None
    sha = body.get("sha256") if isinstance(body, Mapping) else None
    return picture_page_origin(run, sha) if isinstance(sha, str) else None


def check_item_origin(expected: str | None, origin: str, canonical: str, kind: str) -> None:
    """Raise OriginRuleError (`ORIGIN_MISMATCH`) when `origin` is not `expected`
    (`required_origin`); None accepts any origin."""
    if expected is not None and origin != expected:
        why = (
            "the agent's own observations and inferences carry agent"
            if expected == "agent"
            else "the origin of a fetched file or a recorded source is derived, never typed"
        )
        raise OriginRuleError(
            f"evidence ({kind}) citing {canonical} must carry origin {expected}, not {origin}: "
            f"{why}",
            hint=f"leave --origin out or use --origin {expected}",
            violation="ORIGIN_MISMATCH",
        )


class MergeSourceError(BadInputError):
    """A merge does not cite one object linking its two origins (`MERGE_UNSUPPORTED`, exit 2)."""


def check_merge_source(
    run: RunDir,
    *,
    canonical: str,
    sha256: str,
    data: bytes | None,
    pointer: str | None,
    into: str,
    from_: str,
) -> None:
    """ADR-0015 section 5: a merge of `into` and `from_` cites, by file and pointer, one object of
    a recorded output of this run whose registered merge links (`board_gates.merge_links`)
    include the pair; `subject` and `agent` are never merged; a fetch redirect links nothing when
    its request named its target (`open_redirect`, B-162) or its requested domain is a redirect
    hub (B-091). Raises MergeSourceError otherwise.
    A link shows that two origins serve one copy, not that they agree on anything else."""
    for key in (into, from_):
        if key in ("subject", "agent"):
            raise MergeSourceError(
                f"origin {key} cannot be merged with another origin",
                hint="merges join two outside sources that one recorded object links",
            )
    schema = envelope_schema(data, canonical) if data is not None else None
    document = _recorded_document(run, canonical, sha256, data, schema)
    if document is None or schema is None:
        raise MergeSourceError(
            f"a merge must cite an object of a recorded output of this run, not {canonical}",
            hint="cite the fetch item that redirected (irr.fetch/1, --pointer /result/items/<i>)",
        )
    if pointer is None:
        raise MergeSourceError("a merge needs --pointer: the object that links both origins")
    if frozenset({into, from_}) not in merge_links(schema, document, pointer):
        raise MergeSourceError(
            f"{canonical} at {pointer} ({schema}) does not link {from_} and {into}",
            hint="cite a fetch item whose requested URL is on one origin and whose final URL "
            "is on the other",
        )
    if schema == FETCH_SCHEMA:
        _check_not_an_open_redirect(document, pointer)
        _check_not_a_hub(run, document, pointer)


def open_redirect(item: Mapping[str, object]) -> str | None:
    """The requested domain (without `domain:`) when the fetch `item` passed through an open
    redirect (ADR-0025 section 5, B-162), else None.

    The chain is the requested URL, each redirect hop and the final URL. Each step onto another
    site (another `domain_origin`, or another host domain: an archive or shortener in between)
    is read: the step is an open redirect when the URL before it names, in its path, query or
    fragment (`origin.url_names_domain`), the site it steps onto (that URL's `domain_origin` or
    its own host's domain, but not the stepping URL's own). So a request that names the target
    (`a-site.com/out?url=https://b-site.com/ai`) is one, also through a shortener or an archive
    short link it names; a hop that is already on the target and names it (a consent page) is
    not read, and a domain move (`old.com/story` to `new.com/story`) names no site and is no
    open redirect. A step onto a copy that names no site (`origin.hidden_service`) is read as one
    onto its service also when the step starts there: the copy may be of any site. Items without a
    final URL give None."""
    final = item.get("final_url")
    requested = domain_origin(item.get("requested_url"))
    if not isinstance(final, str) or requested is None:
        return None
    hops = item.get("redirects")
    chain = [item.get("requested_url"), *(hops if isinstance(hops, list) else [])]
    if chain[-1] != final:
        chain.append(final)
    for current, following in itertools.pairwise(chain):
        if not isinstance(current, str) or not isinstance(following, str):
            continue
        own = {named_site(current), _host_origin(current)}
        names = {named_site(following), _host_origin(following)} - own
        names.add(hidden_service(following))
        if any(
            name is not None and url_names_domain(current, name.removeprefix("domain:"))
            for name in names
        ) or _names_copy_host(current, following):
            return requested.removeprefix("domain:")
    return None


def _names_copy_host(current: str, following: str) -> bool:
    """True when `following` is a copy on a listed archive or proxy (`origin.archived_url`, or a
    translated one without an origin, `origin.hidden_copy_url`, M10-03) and `current` names that
    copy's own host, which is not its own host (M9-05 audit): a proxy such as translate.goog writes
    the site in its host label (`b-org.translate.goog`), where `url_names_domain` does not find
    `b.org`, and the proxy's registrable domain is the requesting URL's own, so only the literal
    host names the target. A copy on a service of M11-03 that names no site counts on the same host
    too, as in `open_redirect`."""
    hidden = hidden_service(following) is not None
    if archived_url(following) is None and hidden_copy_url(following) is None and not hidden:
        return False
    host, own = _literal_host(following), _literal_host(current)
    return host is not None and (host != own or hidden) and url_names_domain(current, host)


def _literal_host(url: str) -> str | None:
    try:
        host = urlsplit(plain_host(url)).hostname
    except ValueError:
        return None
    return None if not host else host.rstrip(".").lower()


def _host_origin(url: str) -> str | None:
    domain = host_domain(url)
    return None if domain is None else f"domain:{domain}"


def _check_not_an_open_redirect(document: Mapping[str, object], pointer: str) -> None:
    """B-162: a fetch redirect whose request named its target links nothing. Raises
    MergeSourceError."""
    item = resolve_pointer(document, pointer)
    requested = open_redirect(item) if isinstance(item, Mapping) else None
    if requested is not None:
        raise MergeSourceError(
            f"{requested} forwarded to an address its request named (an open redirect); "
            "redirects of that kind merge nothing (ADR-0025 section 5)",
            hint="the requested site did not serve the target's page, it passed on an address "
            "the request gave it; keep the two origins apart",
        )


def _check_not_a_hub(run: RunDir, document: Mapping[str, object], pointer: str) -> None:
    """B-091 (ADR-0023 section 1.7): a fetch redirect links nothing when its requested domain
    redirects to more than one other registrable domain across the run's recorded `irr.fetch/1`
    outputs (a link shortener, an aggregator, an open redirect). Raises MergeSourceError."""
    item = resolve_pointer(document, pointer)
    requested = domain_origin(item.get("requested_url")) if isinstance(item, Mapping) else None
    if requested is None:
        return
    finals = redirect_finals(run, requested)
    if len(finals) > 1:
        names = ", ".join(sorted(finals)[:5])
        raise MergeSourceError(
            f"{requested} is a redirect hub: it redirects to {len(finals)} sites ({names}); its "
            "redirects merge nothing",
            hint="a link shortener or aggregator serves many sites; keep their origins apart "
            "(an earlier merge through it needs a new run)",
        )


def check_citation(
    path: Path,
    canonical: str,
    data: bytes | None,
    *,
    kind: str,
    family: str | None,
    schema: str | None,
    pointer: str | None,
) -> None:
    """The file rules of ADR-0028 (`board_citations`) that need the cited bytes: `weather` is a
    bound family (Q12), an `observed` item cites a picture (Q1), a `detector` item names the
    plugin or method of the ok result it cites (Q4). Raises CitationRuleError."""
    check_bound_family(family, schema)
    check_observed_picture(kind, canonical, picture_head(path, data))
    check_detector_source(
        kind=kind, family=family, schema=schema, canonical=canonical, data=data, pointer=pointer
    )


def needs_content(kind: str, canonical: str, *, pointer: str | None, quote: str | None) -> bool:
    """Whether the rules read a cited file's content, not just its hash: for a pointer, a quote,
    a `computed` item, or any `.json` file (an envelope may yield gate tags, computed from the
    same bytes that were hashed)."""
    return (
        pointer is not None
        or quote is not None
        or kind == "computed"
        or Path(canonical).suffix.lower() == ".json"
    )


def _check_target(board: Board, target: str) -> None:
    hypotheses = HYPOTHESIS_IDS if board.mode == "media" else ()
    known = [*(c.id for c in board.claims), *hypotheses]
    if target not in known:
        if board.mode == "claims" and target in HYPOTHESIS_IDS:
            raise BadInputError(evidence_mode_problem(board, target, "read") or "")
        raise BadInputError(
            f"unknown target {target!r}", hint=f"targets: {', '.join(known) or 'none yet'}"
        )


def evidence_mode_problem(board: Board, target: str, kind: str) -> str | None:
    """Why an item of `kind` for `target` does not fit a claims-mode board (EVIDENCE-RULES
    11.4, ADR-0036 section 2), or None: a claims board's targets are claims only, and it holds
    no picture to observe or measure (`observed`, `detector`). Media boards take every target
    and kind (section 3). Reported at add time (exit 2) and by `check` (`TARGET_MODE`)."""
    if board.mode == "media":
        return None
    if not target.startswith("C"):
        return (
            f"target {target}: a claims-mode board has no integrity hypotheses; its targets "
            "are claims (C<n>)"
        )
    if kind in ("observed", "detector"):
        return (
            f"kind {kind}: a claims-mode board holds no picture to observe or measure; cite "
            "fetched pages (read) or recorded outputs (computed)"
        )
    return None


def claim_mode_problem(board: Board, kind: str, span: str | None) -> str | None:
    """Why a claim of `kind` with `span` does not fit the board's mode (ADR-0036 section 2), or
    None: `source` is a media-mode kind, `quote` and `number` claims-mode kinds; a claims-mode
    claim needs a span, a media-mode claim takes none. Reported at add time (exit 2) and, for
    the kind, by `check` (`TARGET_MODE`)."""
    if board.mode == "media":
        if kind not in MEDIA_CLAIM_KINDS:
            allowed = _kinds(MEDIA_CLAIM_KINDS)
            return f"kind {kind} is a claims-mode kind; a media board takes {allowed}"
        if span is not None:
            return "--span is for claims-mode boards: a media claim tests the claimed context"
        return None
    if kind not in CLAIMS_CLAIM_KINDS:
        return (
            f"kind {kind} is a media-mode kind; a claims board takes {_kinds(CLAIMS_CLAIM_KINDS)}"
        )
    if span is None:
        return "a claims-mode claim needs --span: the words of the input it rests on"
    return None


def _kinds(kinds: frozenset[str]) -> str:
    order = ("time", "place", "event", "source", "quote", "number", "other")
    return ", ".join(k for k in order if k in kinds)


def read_input_text(board: Board, run: RunDir) -> bytes:
    """The bytes of a claims board's `input/text.txt`, read as a cited file is (inside the run,
    no links, one hard link) and checked against the sha256 recorded at `init` or `input
    set`. BadInputError (exit 2) for a media board, a pending input ("set the input first"), a
    missing, outside or changed file; RefusedError (exit 4) for one over the size limit."""
    if board.input is None:
        raise BadInputError("this board has no input text: it is a media-mode board")
    ref = board.input.text
    if ref is None:
        raise BadInputError(
            "the input is pending: set the input first: board.py input set",
            hint="fetch the URL with fetch.py --url, then board.py input set --fetch FILE "
            "--pointer /result/items/<i>",
        )
    path, canonical = resolve_cited_file(run, ref.path)
    sha256, data = read_cited_file(path, canonical, keep=True)
    if sha256 != ref.sha256 or data is None:
        raise BadInputError(
            f"{ref.path} changed since it was recorded (sha256 {sha256[:12]}, recorded "
            f"{ref.sha256[:12]})",
            hint="the input is read-only; start a new run",
        )
    return data


def span_in_input(data: bytes, span: str) -> bool:
    """Whether `span` occurs in the input text `data` as a quote does (`textnorm`: normalised,
    whole words) with at least 8 letters or digits. True says the input holds those words, not
    that a claim reads them right."""
    return quote_letters(span) >= QUOTE_MIN_CHARS and quote_in_bytes(data, "text.txt", span)


def check_span(board: Board, run: RunDir, span: str) -> None:
    """Refuse (BadInputError, exit 2) a span over `SPAN_MAX` characters, with fewer than 8
    letters or digits, or not found in the board's input text (`read_input_text`)."""
    if len(span) > SPAN_MAX:
        raise BadInputError(f"--span has {len(span)} characters; the limit is {SPAN_MAX}")
    if quote_letters(span) < QUOTE_MIN_CHARS:
        raise BadInputError(f"--span needs at least {QUOTE_MIN_CHARS} letters or digits")
    if not span_in_input(read_input_text(board, run), span):
        raise BadInputError(
            f"the span is not in the input: {_shown_text(span, 120)}",
            hint="copy the words verbatim from input/text.txt (board.py show)",
        )


def check_private_overlap(
    board: Board, run: RunDir, span: str, *, reason: NotCheckedReason | None = None
) -> None:
    """Refuse (BadInputError, exit 2) a statement about a private person that would be a claim at
    the same time (ADR-0039 section 5, M11-05): the `span` of a new claim (`reason` None) that
    overlaps a not-checked entry with the reason `private`, or the span of a new `private` entry
    that overlaps a claim's (`textnorm.spans_overlap`, in the input text). Any other reason passes.
    The messages name the entries and claims by ID and repeat no word of the statement. It compares
    the words' places only: a claim that says the same in the words of another sentence passes."""
    if reason is None:
        placed = [(n.id, n.span) for n in board.not_checked if n.reason == "private"]
    elif reason == "private":
        placed = [(c.id, c.span) for c in board.claims if c.span is not None]
    else:
        return
    if not placed:
        return
    text = read_input_text(board, run).decode("utf-8-sig")
    shared = ", ".join(i for i, other in placed if spans_overlap(text, span, other))
    if not shared:
        return
    if reason is None:
        raise BadInputError(
            f"--span overlaps {shared}, not checked as private: such words are never a claim",
            hint="leave this claim out; a claim about something else cites words outside the entry",
        )
    raise BadInputError(
        f"--span overlaps the span of {shared}: words that are private are never a claim",
        hint="start a new run without that claim, since a claim cannot be removed",
    )


def _check_strength(strength: float, kind: str) -> tuple[float, float | None, list[str]]:
    """Return (stored strength, strength_requested or None, notes); refuse invalid values."""
    if not math.isfinite(strength) or strength < 1.0:
        raise BadInputError(
            f"invalid strength {strength:g}: must be a finite likelihood ratio >= 1",
            hint="state evidence against a target with --direction contradicts",
        )
    cap = KIND_CAPS[kind]
    if strength <= cap:
        return strength, None, []
    return cap, strength, [f"strength {strength:g} clamped to {cap:g} for kind {kind}"]


def check_pointer(data: bytes, canonical: str, pointer: str) -> None:
    """Raise BadInputError unless `pointer` resolves in the `.json` content `data`."""
    if Path(canonical).suffix.lower() != ".json":
        raise BadInputError(f"a pointer applies only to .json files, not {canonical}")
    try:
        resolve_pointer(parse_json_bytes(data, canonical), pointer)
    except PointerError as err:
        raise BadInputError(f"{canonical}: {err}") from err


def recover_rewritten_pointer(
    run: RunDir, file: str, pointer: str | None
) -> tuple[str | None, str | None]:
    """Undo Git Bash's rewrite of a `--pointer` argument; return the pointer and a note.

    On Windows, Git Bash turns `/result/candidates/0` into
    `C:/Program Files/Git/result/candidates/0` before the script sees it (M6-05: the first
    pointer of 15 of 16 runs). A value that is not a pointer but splits into such an install
    prefix and a rest (`msys_rewrite_candidates`) is read as `/<rest>` when that resolves in the
    cited `.json` file `file`; the first split that resolves wins, and the note names the
    prefix and the pointer read. Anything else, including a cited file that cannot be read or
    parsed here, returns `pointer` unchanged and no note, so the usual checks refuse it as
    before. A recovered pointer says only that it resolves, not that the agent meant that
    object; the stored item keeps the recovered pointer and is checked like any other.
    """
    if pointer is None:
        return None, None
    candidates = msys_rewrite_candidates(pointer)
    if not candidates:
        return pointer, None
    try:
        path, canonical = resolve_cited_file(run, file)
        if Path(canonical).suffix.lower() != ".json":
            return pointer, None
        _, data = read_cited_file(path, canonical, keep=True)
        document = parse_json_bytes(data or b"", canonical)
    except BadInputError, RefusedError:
        return pointer, None
    for prefix, candidate in candidates:
        try:
            resolve_pointer(document, candidate)
        except PointerError:
            continue
        note = (
            f"--pointer read as {_shown_text(candidate, 200)}: Git Bash had rewritten it into a "
            f"path under {_shown_text(prefix, 120)}; prefix board.py calls with "
            "MSYS_NO_PATHCONV=1"
        )
        return candidate, note
    return pointer, None


def _shown_text(text: str, limit: int) -> str:
    """`text` for one terminal line: control and format characters dropped (escapes, newlines,
    bidi overrides, zero-width), whitespace collapsed, at most `limit` characters (as `board.py`
    prints board text)."""
    visible = "".join(ch for ch in text if ch.isspace() or unicodedata.category(ch)[0] != "C")
    flat = " ".join(visible.split())
    return flat if len(flat) <= limit else flat[: limit - 3] + "..."


def check_quote(data: bytes, canonical: str, quote: str, pointer: str | None) -> None:
    """Raise BadInputError unless `quote` (at most 1000 characters, at least 8 letters or
    digits after normalisation, `textnorm.quote_letters`) occurs in `data` as whole words,
    below `pointer` when one is given (`textnorm.quote_in_bytes`). Occurring means the words
    are in the file, nothing more."""
    if len(quote) > QUOTE_MAX:
        raise BadInputError(f"quote is {len(quote)} characters; the limit is {QUOTE_MAX}")
    letters = quote_letters(quote)
    if letters < QUOTE_MIN_CHARS:
        raise BadInputError(
            f"quote has {letters} letters or digits after normalisation; at least "
            f"{QUOTE_MIN_CHARS} are needed",
            hint="punctuation, symbols, spaces and invisible characters do not count",
        )
    if not quote_in_bytes(data, canonical, quote, pointer=pointer):
        raise BadInputError(
            f"quote not found in {canonical}" + (f" below {pointer}" if pointer else ""),
            hint="quote the file verbatim, whole words; only case, whitespace, quote marks and "
            "dashes may differ",
        )


def add_evidence(board: Board, run: RunDir, spec: EvidenceSpec) -> tuple[Board, AddResult]:
    """Return a copy of `board` with a new evidence item `E<n>` appended, and the add result.

    Checks, in order: target (an existing claim or an integrity hypothesis), `why` (1-500
    characters, not blank), strength (finite, >= 1; above the kind's cap it is clamped and the
    requested value kept), family (required for `detector` and `computed`; canonical spelling),
    a detector family (`ela`, `noise`, `jpeg-dq`, `copy-move`, `ai-detector:*`) only with kind
    `detector`, origin (`normalize_origin`, or derived
    when not given), file (`resolve_cited_file`, read once by `read_cited_file`), the detector
    rules (`check_detector_rules`: detector-only schemas, declared detector families, detector
    targets), the `read`
    rule and the required origin (`required_origin`: a declared, resolved or fetched-file origin,
    or `agent` for the agent's own items; a typed origin must equal it), a `computed` item cites
    a traced output of this run with a declared family (`check_computed_source`), pointer
    (only for `.json`, must resolve), quote (required for `read`;
    any quote given must occur in the file as whole words, at least 8 letters or digits,
    below the pointer when one is given). Raises BadInputError (exit 2) or RefusedError
    (exit 4, oversized checked file, which includes every cited `.json` file) on the first
    failure. Gate tags are then computed from the bytes that were hashed
    (`board_gates.evaluate_gate_bytes`); its notes (an untraced envelope) and predicate errors are
    added to the result's notes, and a predicate error is recorded on the item
    (`predicate_error_at_add`, ADR-0015 section 7). Last, the item rule of the cited record's
    schema may refuse the item (`check_item_rule`, `CONTEXT_RULE`), and the clamps of ADR-0030
    sections 7 and 12 lower its strength to 2 from the tags just computed and the cited record
    (`_apply_clamp`).
    The input board is not changed and its revision is not touched (`save_board` does that).
    """
    _check_target(board, spec.target)
    mode_problem = evidence_mode_problem(board, spec.target, spec.kind)
    if mode_problem is not None:
        raise BadInputError(mode_problem)
    if len(spec.why) > WHY_MAX or is_blank(spec.why):
        raise BadInputError(f"--why must be 1-{WHY_MAX} characters with visible text")
    strength, requested, notes = _check_strength(spec.strength, spec.kind)
    family = normalize_family(spec.family) if spec.family is not None else None
    if family is None and spec.kind in ("detector", "computed"):
        raise BadInputError(
            f"{spec.kind} evidence needs --family", hint="e.g. match, exif, ela, c2pa, wayback"
        )
    if is_detector_family(family) and spec.kind != "detector":
        raise BadInputError(
            f"family {family} is detector output: use --kind detector",
            hint=f"{', '.join(sorted(DETECTOR_FAMILIES))} and ai-detector:<name> are detector "
            "families",
        )
    typed_origin = normalize_origin(spec.origin) if spec.origin is not None else None
    if spec.pointer is not None:
        try:
            parse_pointer(spec.pointer)
        except PointerError as err:
            raise BadInputError(f"invalid --pointer: {err}") from err
    if spec.quote is None and spec.kind == "read":
        raise BadInputError("read evidence needs --quote: verbatim text from the cited file")
    if spec.quote is not None:
        check_quote_suffix(spec.file)
    path, canonical = resolve_cited_file(run, spec.file)
    check_not_a_report(canonical)
    keep = needs_content(spec.kind, canonical, pointer=spec.pointer, quote=spec.quote)
    sha256, data = read_cited_file(path, canonical, keep=keep, keep_small=True)
    cited_schema = envelope_schema(data, canonical) if data is not None else None
    check_board_output(cited_schema, canonical)
    check_detector_rules(
        kind=spec.kind,
        family=family,
        target=spec.target,
        direction=spec.direction,
        schema=cited_schema,
        canonical=canonical,
    )
    expected = required_origin(
        run,
        kind=spec.kind,
        canonical=canonical,
        sha256=sha256,
        data=data,
        schema=cited_schema,
        pointer=spec.pointer,
        quote=spec.quote,
        claims=board.mode == "claims",
    )
    origin = typed_origin if typed_origin is not None else expected
    if origin is None:
        raise BadInputError(
            f"evidence citing {canonical} needs --origin: the board cannot derive it",
            hint="name the source, e.g. domain:example.org, account:x/<handle>, service:<name>",
        )
    check_item_origin(expected, origin, canonical, spec.kind)
    check_citation(  # ADR-0028 Q1, Q4, Q12
        path,
        canonical,
        data,
        kind=spec.kind,
        family=family,
        schema=cited_schema,
        pointer=spec.pointer,
    )
    if data is not None:
        if spec.kind == "computed":
            check_computed_source(data, canonical, run, board, family)
        if spec.pointer is not None:
            check_pointer(data, canonical, spec.pointer)
        if spec.quote is not None:
            scope = quote_scope(spec.kind, cited_schema, spec.pointer)
            check_quote(data, canonical, spec.quote, scope)
    try:
        evidence = Evidence(
            id=next_id("E", (e.id for e in board.evidence)),
            target=spec.target,
            direction=spec.direction,
            kind=spec.kind,
            strength=strength,
            strength_requested=requested,
            file=canonical,
            file_sha256=sha256,
            cited_schema=cited_schema,
            pointer=spec.pointer,
            quote=spec.quote,
            origin=origin,
            family=family,
            why=spec.why,
        )
    except ValidationError as err:
        raise BadInputError(f"invalid evidence: {format_validation_error(err)}") from err
    check_one_family(board, evidence)
    if data is not None:
        gates = evaluate_gate_bytes(data, evidence, board, run)
        evidence = evidence.model_copy(
            update={
                "gate_tags": sorted(gates.tags),
                "predicate_error_at_add": bool(gates.warnings),
            }
        )
        notes = [*notes, *gates.notes, *gates.warnings]
        check_item_rule(data, evidence, board, gates.tags)
    evidence, clamp_note = _apply_clamp(board, run, evidence, spec.strength, data)
    if clamp_note is not None:
        notes = [n for n in notes if not n.startswith(f"strength {spec.strength:g} clamped to")]
        notes.append(clamp_note)
    updated = board.model_copy(update={"evidence": [*board.evidence, evidence]})
    clamped = evidence.strength_requested is not None
    return updated, AddResult(evidence=evidence, clamped=clamped, notes=notes)


def clamp_reason(
    board: Board, run: RunDir, item: Evidence, data: bytes | None
) -> ClampReason | None:
    """The clamp of EVIDENCE-RULES section 3 (ADR-0030 sections 7 and 12) for `item`, whose
    `gate_tags` hold the tags computed from `data`, the bytes of its cited file (None when they
    were not read: no tags, no signed value): `strength_clamp` with the item's fields, its
    claim's kind and whether the cited record signs a value of that kind
    (`board_gates.signs_claim_value`). Shared by `evidence add` and `check`."""
    kind = next((c.kind for c in board.claims if c.id == item.target), None)
    signed = (
        data is not None and kind in ("time", "place") and signs_claim_value(data, item, board, run)
    )
    return strength_clamp(
        family=item.family,
        cited_schema=item.cited_schema,
        direction=item.direction,
        claim_kind=kind,
        tags=item.gate_tags,
        signs_value=signed,
        one_subject_file=len(board.subject_files) == 1,
    )


def spared_contradiction(board: Board, run: RunDir, item: Evidence, data: bytes | None) -> bool:
    """Whether `item` is a contradiction that clamp (2) of EVIDENCE-RULES section 3 spares: it
    contradicts a time or place claim citing a record of the intake group that signs values of
    the claim's kind outside it (`clamp_reason` gives none). Such an item rests on a signed
    capture, so the conflict check reads it as showing `C2PA_CAPTURE` (8.1 step 1, ADR-0030
    section 12, wording R-11c): an AI signal anywhere in the run then is a conflict."""
    kind = next((c.kind for c in board.claims if c.id == item.target), None)
    return (
        item.direction == "contradicts"
        and item.cited_schema in INTAKE_GROUP_SCHEMAS
        and kind in ("time", "place")
        and clamp_reason(board, run, item, data) is None
    )


def _apply_clamp(
    board: Board, run: RunDir, item: Evidence, requested: float, data: bytes | None
) -> tuple[Evidence, str | None]:
    """The two clamps of ADR-0030 sections 7 and 12 (EVIDENCE-RULES section 3) on an item whose
    gate tags were just computed from `data` (`clamp_reason`): above `CLAMP_STRENGTH`, a
    clamped item stores that strength, the requested one and the reason. Returns the item and a
    note, or the item unchanged and None."""
    kind = next((c.kind for c in board.claims if c.id == item.target), None)
    reason = clamp_reason(board, run, item, data)
    if reason is None or item.strength <= CLAMP_STRENGTH:
        return item, None
    clamped = item.model_copy(
        update={"strength": CLAMP_STRENGTH, "strength_requested": requested, "clamp": reason}
    )
    try:  # re-validate: model_copy does not
        clamped = Evidence.model_validate(clamped.model_dump())
    except ValidationError as err:  # pragma: no cover - strength_clamp gives only valid reasons
        raise BadInputError(f"invalid evidence: {format_validation_error(err)}") from err
    return clamped, (
        f"strength {requested:g} clamped to {CLAMP_STRENGTH:g}: "
        f"{clamp_text(reason, item, kind)} (EVIDENCE-RULES section 3, ADR-0030 sections 7 "
        "and 12)"
    )


def add_merge(
    board: Board,
    run: RunDir,
    *,
    into: str,
    from_: str,
    file: str,
    pointer: str | None,
    why: str,
) -> tuple[Board, OriginMerge]:
    """Return a copy of `board` with an origin merge appended ("`from_` copies `into`").

    Both origins are normalised (`normalize_origin`). Refused with BadInputError (exit 2),
    nothing written, when `why` is blank or over 500 characters, when the two origins are one
    (also after normalisation), when the merge already holds (the same merge in either
    direction, or implied by earlier merges, section 5), when the cited file fails the evidence
    file rules (`resolve_cited_file`, `read_cited_file`; its sha256 is recorded for `check`), or
    when the object at `pointer` of that recorded output does not link the two origins, or one of
    them is `subject` or `agent` (`check_merge_source`, ADR-0015 section 5). An origin need not
    have evidence yet. Merged origins count once per target among supporting items only, in
    claims mode among contradicting items too (`board_rules.group_keys`, 11.5): a merge never
    adds a group, and in media mode never weakens a contradiction.
    """
    if len(why) > WHY_MAX or is_blank(why):
        raise BadInputError(f"--why must be 1-{WHY_MAX} characters with visible text")
    into_key = normalize_origin(into)
    from_key = normalize_origin(from_)
    if into_key == from_key:
        raise BadInputError(
            f"cannot merge origin {into_key} into itself",
            hint="a merge joins two different origins (--from copies --into)",
        )
    canon = canonical_origins(board)
    if canon.get(into_key, into_key) == canon.get(from_key, from_key):
        raise BadInputError(
            f"{from_key} and {into_key} are already one origin "
            f"(canonical {canon.get(into_key, into_key)})",
            hint="the existing merges already join them; nothing to add",
        )
    if pointer is not None:
        try:
            parse_pointer(pointer)
        except PointerError as err:
            raise BadInputError(f"invalid --pointer: {err}") from err
    path, canonical = resolve_cited_file(run, file)
    sha256, data = read_cited_file(path, canonical, keep=False, keep_small=True)
    check_merge_source(
        run,
        canonical=canonical,
        sha256=sha256,
        data=data,
        pointer=pointer,
        into=into_key,
        from_=from_key,
    )
    try:
        merge = OriginMerge(
            into=into_key,
            from_=from_key,
            file=canonical,
            file_sha256=sha256,
            pointer=pointer,
            why=why,
        )
    except ValidationError as err:
        raise BadInputError(f"invalid merge: {format_validation_error(err)}") from err
    return board.model_copy(update={"merges": [*board.merges, merge]}), merge
