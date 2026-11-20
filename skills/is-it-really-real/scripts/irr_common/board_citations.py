"""File rules of ADR-0028 for what an evidence item may cite (EVIDENCE-RULES sections 3-5).

`board_evidence.add_evidence` (exit 2) and `board_check.check_board` (a violation) apply the
same functions to the same bytes:

- **Board outputs by path** (Q1): no item of any kind cites a file under `report/`, where the
  board's outputs live (`report/verdict.json`, `report/evidence.jpg`, `report.md`): the board's
  conclusion cited back would count as a new fact (`BOARD_OUTPUT_CITED`, as for the board's
  own schemas).
- **An observation cites a picture** (Q1, B-026): an `observed` item cites a file whose first
  bytes announce an image type (`sniff.IMAGE_TYPES`): a subject picture, a keyframe, a crop, a
  fetched picture, a thumbnail. A video, a JSON, text or HTML file is `OBSERVED_NOT_PICTURE`:
  an observation of a video cites a keyframe or a crop of one.
- **A detector item names what it cites** (Q4, B-174): a `detector` item citing an
  `irr.detectors/1` record must point at one plugin result (`/result/pictures/<i>/detectors/
  <j>`, or inside it) whose `family` is the item's and whose `status` is `ok`; one citing an
  `irr.forensics/1` record must point at one method of a picture (`/result/pictures/<i>/
  methods/<method>`, or inside it) whose family (`forensics_model.FAMILY_OF_METHOD`:
  `copy_move` → `copy-move`, `jpeg_dq` → `jpeg-dq`) is the item's and whose status is `ok`;
  one citing a map PNG under `forensics/maps/` must name the method in the map's name
  (`<picture sha8>-<method>.png`). Otherwise `DETECTOR_MISMATCH`.
- **`weather` is a bound family** (Q12, B-203): only an item citing an `irr.weather/1` record
  may name it (`FAMILY_UNDECLARED`), so the report never shows another file as a weather check.

These are file rules like those of ADR-0009, not predicates: they refuse items, never give
tags. Passing says the item is filed as the rules require, not that the cited file shows what
the item states. Only the standard library and pydantic models are imported, so `board.py`
loads without Pillow.
"""

import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from irr_common.cli import BadInputError
from irr_common.envelope import parse_any_envelope
from irr_common.forensics_model import FAMILY_OF_METHOD
from irr_common.jsonpointer import PointerError, escape_token, parse_pointer, resolve_pointer
from irr_common.sniff import IMAGE_TYPES, SNIFF_BYTES, sniff_media_type

__all__ = [
    "REPORT_DIR",
    "WEATHER_FAMILY",
    "CitationRuleError",
    "check_bound_family",
    "check_detector_source",
    "check_not_a_report",
    "check_observed_picture",
    "picture_head",
]

REPORT_DIR = "report"  # the board's outputs (`report/verdict.json`, `report/evidence.jpg`)
WEATHER_FAMILY = "weather"
WEATHER_SCHEMA = "irr.weather/1"
DETECTORS_SCHEMA = "irr.detectors/1"
FORENSICS_SCHEMA = "irr.forensics/1"
MAPS_DIR = "forensics/maps/"
_BOM = b"\xef\xbb\xbf"
_DETECTOR_RESULT = re.compile(r"/result/pictures/(0|[1-9][0-9]*)/detectors/(0|[1-9][0-9]*)")
_METHOD_RESULT = re.compile(r"/result/pictures/(0|[1-9][0-9]*)/methods/([a-z_]+)")
_MAP_NAME = re.compile(r"(?:[0-9a-f]{8}-)?([a-z_]+)\.png")  # forensics.py: <sha8>-<method>.png

CitationViolation = Literal[
    "BOARD_OUTPUT_CITED", "OBSERVED_NOT_PICTURE", "DETECTOR_MISMATCH", "FAMILY_UNDECLARED"
]


class CitationRuleError(BadInputError):
    """An item cites a file the rules of ADR-0028 refuse for it (exit 2 at add time).

    `violation` is the `board.py check` code for the same condition (see the module
    docstring)."""

    def __init__(self, message: str, hint: str | None = None, *, violation: CitationViolation):
        super().__init__(message, hint)
        self.violation = violation


def check_not_a_report(canonical: str) -> None:
    """Q1: refuse a cited file under `report/` (compared case-insensitively), whatever the
    item's kind: the board's own outputs are never evidence (`BOARD_OUTPUT_CITED`)."""
    if canonical.split("/", 1)[0].casefold() == REPORT_DIR:
        raise CitationRuleError(
            f"{canonical} is under {REPORT_DIR}/, which holds the board's own outputs: it is "
            "never evidence",
            hint="cite the files the board's conclusion rests on, not the conclusion",
            violation="BOARD_OUTPUT_CITED",
        )


def picture_head(path: Path, data: bytes | None) -> bytes:
    """The first `SNIFF_BYTES` of the cited file: from `data` when it was kept, else read from
    `path` (a large picture is not kept in memory). An unreadable file gives b"" (no
    picture)."""
    if data is not None:
        return data[:SNIFF_BYTES]
    try:
        with path.open("rb") as handle:
            return handle.read(SNIFF_BYTES)
    except OSError:
        return b""


def check_observed_picture(kind: str, canonical: str, head: bytes) -> None:
    """Q1 (B-026): an `observed` item cites a picture (`head`: the file's first bytes).
    Raises CitationRuleError (`OBSERVED_NOT_PICTURE`) for any other file. Other kinds pass."""
    if kind != "observed":
        return
    found = sniff_media_type(head)
    if found in IMAGE_TYPES:
        return
    what = found if found is not None else "not a picture"
    raise CitationRuleError(
        f"an observed item cites a picture: {canonical} is {what}",
        hint="cite the subject picture, a keyframe or a crop (crop.py) that shows what you saw; "
        "cite a record as inferred evidence",
        violation="OBSERVED_NOT_PICTURE",
    )


def check_bound_family(family: str | None, schema: str | None) -> None:
    """Q12 (B-203): the family `weather` only on an item citing an `irr.weather/1` record.
    Raises CitationRuleError (`FAMILY_UNDECLARED`)."""
    if family == WEATHER_FAMILY and schema != WEATHER_SCHEMA:
        raise CitationRuleError(
            f"family {WEATHER_FAMILY} names a weather check: only an item citing an "
            f"{WEATHER_SCHEMA} record (context.py weather) may name it",
            hint="name the method that measured the cited file",
            violation="FAMILY_UNDECLARED",
        )


def _mismatch(message: str) -> CitationRuleError:
    return CitationRuleError(
        message,
        hint="cite one ok result of the plugin or method the family names",
        violation="DETECTOR_MISMATCH",
    )


def _object_at(document: Mapping[str, Any], pointer: str, pattern: re.Pattern[str]) -> Any:
    """The object at the longest prefix of `pointer` that matches `pattern` (one result, at
    or above the item's pointer), or None."""
    try:
        tokens = parse_pointer(pointer)
    except PointerError:
        return None
    for size in range(len(tokens), 0, -1):
        prefix = "".join("/" + escape_token(t) for t in tokens[:size])
        if pattern.fullmatch(prefix):
            try:
                return resolve_pointer(document, prefix)
            except PointerError:
                return None
    return None


def check_detector_source(
    *,
    kind: str,
    family: str | None,
    schema: str | None,
    canonical: str,
    data: bytes | None,
    pointer: str | None,
) -> None:
    """Q4 (B-174): a `detector` item names the plugin or method of what it cites, and cites an
    `ok` result (see the module docstring). Raises CitationRuleError (`DETECTOR_MISMATCH`).
    Other kinds, and files of other schemas outside `forensics/maps/`, pass."""
    if kind != "detector":
        return
    if schema is None:
        if canonical.casefold().startswith(MAPS_DIR):
            found = _MAP_NAME.fullmatch(canonical.rsplit("/", 1)[-1])
            method = found.group(1) if found else None
            named = FAMILY_OF_METHOD.get(method or "")
            if named != family:
                raise _mismatch(
                    f"the map {canonical} is "
                    + (f"{named}'s, not {family}'s" if named else "not named by a method")
                )
        return
    if schema not in (DETECTORS_SCHEMA, FORENSICS_SCHEMA) or data is None:
        return
    if data.startswith(_BOM):  # read as `board_evidence.envelope_schema` reads it
        data = data[len(_BOM) :]
    try:
        document = parse_any_envelope(data, canonical)
    except BadInputError:
        raise _mismatch(f"{canonical} is not a valid {schema} envelope") from None
    detectors = schema == DETECTORS_SCHEMA
    pattern = _DETECTOR_RESULT if detectors else _METHOD_RESULT
    where = (
        "/result/pictures/<i>/detectors/<j>" if detectors else "/result/pictures/<i>/methods/<m>"
    )
    found_object = _object_at(document, pointer or "", pattern)
    if not isinstance(found_object, Mapping):
        raise _mismatch(
            f"a detector item citing {canonical} ({schema}) points at one result ({where}); "
            f"{pointer or 'no pointer'} names none"
        )
    at = pattern.match(pointer or "")
    if at is None:  # pragma: no cover - _object_at found a prefix that matches
        raise _mismatch(f"{pointer} names no result of {canonical}")
    own = found_object.get("family") if detectors else FAMILY_OF_METHOD.get(at.group(2))
    status = found_object.get("status")
    if own != family or status != "ok":
        raise _mismatch(f"the result at {at.group(0)} is {own}/{status}, not {family}/ok")
