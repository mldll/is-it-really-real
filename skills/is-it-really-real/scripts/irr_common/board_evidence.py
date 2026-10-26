"""Evidence intake: the add-time rules of EVIDENCE-RULES sections 3-5.

`add_evidence` turns an agent's `EvidenceSpec` into a stored `Evidence` item, or refuses it
with BadInputError (exit 2) so that nothing is written. An accepted item cites an existing
regular file inside the run (its sha256 recorded), a pointer that resolves, a quote that occurs
in the file, a canonical origin, and a strength within its kind's cap (clamped above it).
Acceptance says the citation is real, not that the evidence is right: weight and verdict come
from the rules (M1-04, M1-05). Gate tags are computed by M1-03 and are empty here.
"""

import math
import os
import re
import unicodedata
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from irr_common.board_model import (
    FAMILY_MAX,
    FAMILY_RE,
    HYPOTHESIS_IDS,
    KIND_CAPS,
    QUOTE_MAX,
    WHY_MAX,
    Board,
    Direction,
    Evidence,
    EvidenceKind,
    format_validation_error,
    is_blank,
    next_id,
)
from irr_common.board_store import BOARD_FILE
from irr_common.cli import BadInputError
from irr_common.envelope import check_run_relative_path, load_json
from irr_common.hashing import sha256_file
from irr_common.jsonpointer import PointerError, parse_pointer, resolve_pointer
from irr_common.origin import normalize_origin
from irr_common.rundir import PathOutsideRunError, RunDir
from irr_common.textnorm import normalize_text, quote_in_file

__all__ = [
    "KIND_CAPS",
    "QUOTE_MIN_CHARS",
    "AddResult",
    "EvidenceSpec",
    "add_evidence",
    "normalize_family",
    "normalize_origin",
    "resolve_cited_file",
]

QUOTE_MIN_CHARS = 8  # after normalize_text (EVIDENCE-RULES section 3)


class EvidenceSpec(BaseModel):
    """What the agent asks to add; every field is checked by `add_evidence`.

    `strength` is the likelihood ratio in `direction` before the kind's cap; `file` is relative
    to the run directory; `origin` may be given in any spelling `normalize_origin` accepts.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    target: str
    direction: Direction
    kind: EvidenceKind
    strength: Annotated[float, Field(strict=True)]
    file: str
    pointer: str | None = None
    quote: str | None = None
    origin: str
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


def resolve_cited_file(run: RunDir, rel: str) -> tuple[Path, str]:
    """Return the absolute path and the canonical run-relative path of a cited file.

    The file must be a regular file inside the run, reached without any symlink or junction
    (also one that stays inside: the cited path must keep naming the same file for `check`),
    and must not be `board.json`. `.` segments are dropped. Every refusal, including an
    escape from the run, is BadInputError (exit 2): EVIDENCE-RULES section 3 rejects such
    evidence as invalid input.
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
        raise BadInputError(err.message, hint="cite a file inside the run directory") from err
    current = run.path
    for part in parts:
        current = current / part
        if _is_link(current):
            raise BadInputError(
                f"cited path contains a symlink: {current.relative_to(run.path).as_posix()}",
                hint="cite the file itself, inside the run directory",
            )
    if not resolved.is_file():
        what = "a directory" if resolved.is_dir() else "missing" if not resolved.exists() else ""
        raise BadInputError(f"cited file is {what or 'not a regular file'}: {canonical}")
    if canonical.casefold() == BOARD_FILE:  # BOARD.json names it on case-insensitive systems
        raise BadInputError(f"{BOARD_FILE} cannot be cited: it changes with every save")
    return resolved, canonical


def _check_target(board: Board, target: str) -> None:
    known = [*(c.id for c in board.claims), *HYPOTHESIS_IDS]
    if target not in known:
        raise BadInputError(f"unknown target {target!r}", hint=f"targets: {', '.join(known)}")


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


def _check_pointer(path: Path, canonical: str, pointer: str) -> None:
    try:
        parse_pointer(pointer)
    except PointerError as err:
        raise BadInputError(f"invalid --pointer: {err}") from err
    if path.suffix.lower() != ".json":
        raise BadInputError(f"a pointer applies only to .json files, not {canonical}")
    try:
        resolve_pointer(load_json(path), pointer)
    except PointerError as err:
        raise BadInputError(f"{canonical}: {err}") from err


def _check_quote(path: Path, canonical: str, quote: str, pointer: str | None) -> None:
    if len(quote) > QUOTE_MAX:
        raise BadInputError(f"quote is {len(quote)} characters; the limit is {QUOTE_MAX}")
    normalised = normalize_text(quote)
    if len(normalised) < QUOTE_MIN_CHARS:
        raise BadInputError(
            f"quote is {len(normalised)} characters after normalisation; at least "
            f"{QUOTE_MIN_CHARS} are needed",
        )
    if not quote_in_file(path, quote, pointer=pointer):
        raise BadInputError(
            f"quote not found in {canonical}" + (f" below {pointer}" if pointer else ""),
            hint="quote the file verbatim; only case, whitespace, quote marks and dashes may "
            "differ",
        )


def add_evidence(board: Board, run: RunDir, spec: EvidenceSpec) -> tuple[Board, AddResult]:
    """Return a copy of `board` with a new evidence item `E<n>` appended, and the add result.

    Checks, in order: target (an existing claim or an integrity hypothesis), `why` (1-500
    characters, not blank), strength (finite, >= 1; above the kind's cap it is clamped and the
    requested value kept), family (required for `detector` and `computed`; canonical spelling),
    origin (`normalize_origin`), file (`resolve_cited_file`), pointer (only for `.json`, must
    resolve), quote (required for `read`; any quote given must occur in the file, at least 8
    normalised characters, below the pointer when one is given). Raises BadInputError (exit 2)
    or RefusedError (exit 4, oversized quoted file) on the first failure. The input board is
    not changed and its revision is not touched (`save_board` does that).
    """
    _check_target(board, spec.target)
    if len(spec.why) > WHY_MAX or is_blank(spec.why):
        raise BadInputError(f"--why must be 1-{WHY_MAX} characters with visible text")
    strength, requested, notes = _check_strength(spec.strength, spec.kind)
    family = normalize_family(spec.family) if spec.family is not None else None
    if family is None and spec.kind in ("detector", "computed"):
        raise BadInputError(
            f"{spec.kind} evidence needs --family", hint="e.g. match, exif, ela, c2pa, wayback"
        )
    origin = normalize_origin(spec.origin)
    path, canonical = resolve_cited_file(run, spec.file)
    if spec.pointer is not None:
        _check_pointer(path, canonical, spec.pointer)
    if spec.quote is None and spec.kind == "read":
        raise BadInputError("read evidence needs --quote: verbatim text from the cited file")
    if spec.quote is not None:
        _check_quote(path, canonical, spec.quote, spec.pointer)
    try:
        evidence = Evidence(
            id=next_id("E", (e.id for e in board.evidence)),
            target=spec.target,
            direction=spec.direction,
            kind=spec.kind,
            strength=strength,
            strength_requested=requested,
            file=canonical,
            file_sha256=sha256_file(path),
            pointer=spec.pointer,
            quote=spec.quote,
            origin=origin,
            family=family,
            why=spec.why,
            gate_tags=[],  # computed from the cited file by the gate registry (M1-03)
        )
    except ValidationError as err:
        raise BadInputError(f"invalid evidence: {format_validation_error(err)}") from err
    updated = board.model_copy(update={"evidence": [*board.evidence, evidence]})
    return updated, AddResult(evidence=evidence, clamped=requested is not None, notes=notes)
