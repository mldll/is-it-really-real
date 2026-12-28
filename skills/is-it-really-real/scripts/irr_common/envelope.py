"""The JSON output envelope every script writes (docs/SCRIPT-CONTRACT.md section 4).

The envelope carries provenance of a result: which tool and version produced it, when, from
which inputs and parameters, and which network requests were made. Wall-clock values live
here, never in `result`, so `result` stays deterministic.
"""

import json
import math
import unicodedata
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    PlainValidator,
    ValidationError,
    field_serializer,
    field_validator,
)

from irr_common.cli import BadInputError
from irr_common.jsonio import atomic_write_text, canonical_dumps
from irr_common.parse_memory import ParseMemory

FETCH_SCHEMA = "irr.fetch/1"
SCHEMA_RE = r"^irr\.[a-z0-9_-]+/\d+$"
# ASCII digits only: `\d` would also match other scripts' digits (in `re` and in pydantic).
RUN_ID_RE = r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$"
# M5-08 (N-7): JSON nested deeper than this is refused before parsing, on every interpreter.
# CPython's own limit varies with the version and the platform (from about 1,000 to about 3,000
# levels, M5-07), so without it one file was an envelope on one interpreter and not on another; the
# board also walks a record with two frames per level. The deepest real JSON the repository
# held in M5-08 was 10 levels (an exiftool structure). pydantic's own check of a `JsonValue` stops
# at 99 levels on Windows and at 255 on Linux (measured with 2.14.1, M11-08), so `params` has a
# check of its own (`_json_object`).
MAX_JSON_DEPTH = 128


Sha256Hex = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


def check_run_relative_path(value: str) -> str:
    """Return `value` if it is a relative POSIX path that stays inside the run directory.

    Rejects (ValueError) absolute paths, backslashes, empty segments, `..`, colons (Windows
    drive paths such as `C:/x` or `C:x` are absolute there) and control characters (a newline
    in a path could forge a line in a summary). This is a syntax check only: it does not say
    the file exists or that no symlink leads out of the run (`RunDir.resolve_inside` checks that
    on disk).
    """
    parts = value.split("/")
    if (
        not value
        or value.startswith("/")
        or "\\" in value
        or ":" in value
        or ".." in parts
        or "" in parts
        or any(unicodedata.category(ch) == "Cc" for ch in value)
    ):
        raise ValueError(
            "path must be a relative POSIX path inside the run directory "
            "(no drive, colon or control characters)"
        )
    return value


RunRelativePath = Annotated[str, AfterValidator(check_run_relative_path)]


class InputRef(BaseModel):
    """An input file: its path relative to the run directory and its sha256."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex


class UntrustedText(BaseModel):
    """Text that came from outside the project (a post, a page, a caption), stored as data.

    `untrusted` is always true: readers must treat `text` as data, never as instructions.
    Callers bound the length where the text is used (for example `Subject.claimed_context`).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str
    untrusted: Literal[True] = True

    @field_validator("text")
    @classmethod
    def _utf8(cls, value: str) -> str:
        # Undecodable bytes in argv arrive as lone surrogates, which cannot be written as UTF-8.
        try:
            value.encode("utf-8")
        except UnicodeEncodeError as err:
            raise ValueError("text is not valid Unicode (undecodable bytes)") from err
        return value


class NetworkRequest(BaseModel):
    """One HTTP request made while producing a result (`status` is None if none arrived)."""

    model_config = ConfigDict(extra="forbid")

    method: str
    url: str
    status: int | None
    from_cache: bool
    bytes: int = Field(ge=0)
    sha256: Sha256Hex | None


class NetworkLog(BaseModel):
    """Whether the network was used and every request made, in order."""

    model_config = ConfigDict(extra="forbid")

    used: bool = False
    requests: list[NetworkRequest] = Field(default_factory=list)


def _fresh(value: Any) -> Any:
    """A copy of parsed JSON that shares no list or object with `value`."""
    if isinstance(value, dict):
        return {key: _fresh(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_fresh(item) for item in value]
    return value  # str, int, float, bool or None: nobody can change it


def _json_object(value: object) -> dict[str, Any]:
    """A copy of `value` if it is an object that JSON can hold, nested at most `MAX_JSON_DEPTH`
    levels deep, on every platform alike; ValueError for anything else (a path, a set, a key that
    is no string, a list that holds itself)."""
    if not isinstance(value, dict):
        raise ValueError("not a JSON object")
    level: list[dict[Any, Any] | list[Any]] = [value]
    for _ in range(MAX_JSON_DEPTH):
        inner: dict[int, dict[Any, Any] | list[Any]] = {}  # by id: what stands twice is seen once
        for holder in level:
            parts: Iterable[object] = holder
            if isinstance(holder, dict):
                if not all(isinstance(key, str) for key in holder):
                    raise ValueError("a key of a JSON object is no string")
                parts = holder.values()
            for part in parts:
                if isinstance(part, dict | list):
                    inner[id(part)] = part
                elif part is not None and not isinstance(part, str | int | float):
                    raise ValueError(f"not a JSON value: {type(part).__name__}")
        if not inner:
            copy: dict[str, Any] = _fresh(value)
            return copy
        level = list(inner.values())
    raise ValueError("nested too deeply")


class Envelope[ResultT](BaseModel):
    """A script output: provenance fields plus a script-specific `result`.

    A valid envelope proves only that the output is well-formed and traceable to its inputs;
    it says nothing about whether the result is correct or what it implies for a verdict.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_: str = Field(alias="schema", pattern=SCHEMA_RE)
    tool: str = Field(min_length=1)
    tool_version: str = Field(min_length=1)
    created_at: AwareDatetime
    run_id: Annotated[str, Field(pattern=RUN_ID_RE)] | None
    inputs: list[InputRef]
    params: Annotated[dict[str, JsonValue], PlainValidator(_json_object)]
    network: NetworkLog = Field(default_factory=NetworkLog)
    warnings: list[str] = Field(default_factory=list)
    result: ResultT

    @field_validator("created_at")
    @classmethod
    def _to_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @field_serializer("created_at")
    def _serialise_created_at(self, value: datetime) -> str:
        return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def utc_now() -> datetime:
    """Return the current UTC time, truncated to whole seconds.

    This is the single clock for envelopes and run IDs; tests monkeypatch it.
    """
    return datetime.now(UTC).replace(microsecond=0)


def write_envelope(path: Path, envelope: Envelope[Any]) -> None:
    """Write `envelope` to `path` as canonical JSON, atomically."""
    data = envelope.model_dump(mode="json", by_alias=True)
    atomic_write_text(path, canonical_dumps(data))


def read_envelope[ResultT](path: Path, result_model: type[ResultT]) -> Envelope[ResultT]:
    """Read and validate an envelope whose `result` must match `result_model`.

    Raises BadInputError (exit 2) if the file is missing, not JSON, or fails validation.
    """
    data = load_json(path)
    try:
        return Envelope[result_model].model_validate(data)  # type: ignore[valid-type]
    except ValidationError as err:
        raise BadInputError(f"{path}: invalid envelope: {err}") from err


def read_any_envelope(path: Path) -> dict[str, Any]:
    """Read an envelope, validate its provenance fields, and return it as a plain dict.

    `result` is returned as parsed JSON without validation; callers that rely on its shape
    must validate it themselves (or use `read_envelope`).
    """
    return check_any_envelope(load_json(path), str(path))


# The checked JSON of the fetch outputs parsed last (M11-04): a claims run has hundreds of pages,
# and the board parses an output again for every item and rule that cites it. Private to
# `parse_any_envelope`, which hands out copies.
_FETCH_DOCUMENTS: ParseMemory[dict[str, Any]] = ParseMemory(64 * 1024 * 1024)


def parse_any_envelope(data: bytes, source: str) -> dict[str, Any]:
    """`read_any_envelope` for bytes already read (and hashed) by the caller.

    `source` names the bytes in errors. Raises BadInputError (exit 2) as `read_any_envelope`. An
    `irr.fetch/1` output with the same bytes is parsed once per process (`ParseMemory`); every
    call returns its own copy, so a caller may change it.
    """
    known = _FETCH_DOCUMENTS.get(data)
    if known is None:
        known = check_any_envelope(parse_json_bytes(data, source), source)
        if known["schema"] != FETCH_SCHEMA:
            return known
        _FETCH_DOCUMENTS.put(data, known)
    copy: dict[str, Any] = _fresh(known)
    return copy


def check_any_envelope(data: object, source: str) -> dict[str, Any]:
    """Validate the provenance fields of parsed JSON and return it as a plain dict."""
    try:
        Envelope[Any].model_validate(data)
    except ValidationError as err:
        raise BadInputError(f"{source}: invalid envelope: {err}") from err
    if not isinstance(data, dict):  # pragma: no cover - model_validate rejects non-objects
        raise BadInputError(f"{source}: envelope must be a JSON object")
    if "schema" not in data:  # the model also accepts its field name `schema_`; files may not
        raise BadInputError(f"{source}: invalid envelope: the key is 'schema', not 'schema_'")
    return data


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        raise ValueError(f"duplicate keys: {', '.join(duplicates)}")
    return dict(pairs)


def _no_constant(name: str) -> object:
    raise ValueError(f"{name} is not valid JSON")


def _finite_float(literal: str) -> float:
    # `json.loads` turns a number beyond the float range (1e400) into infinity without calling
    # `parse_constant`; refuse it like the Infinity literal.
    value = float(literal)
    if not math.isfinite(value):
        raise ValueError(f"number {literal[:40]} is out of the float range")
    return value


def load_json(path: Path) -> object:
    """Parse strict JSON: duplicate keys, NaN/Infinity and numbers beyond the float range (1e400)
    are refused, like any parse error.

    Every failure, including integers over Python's digit limit and nesting too deep to parse,
    raises BadInputError (exit 2), never an internal error.
    """
    try:
        data = path.read_bytes()
    except OSError as err:
        raise BadInputError(f"{path}: cannot read file: {err.strerror or err}") from err
    return parse_json_bytes(data, str(path))


def json_depth_exceeds(data: bytes, limit: int) -> bool:
    """Whether `data` opens more than `limit` arrays or objects at once, counting `[` and `{`
    outside strings (escapes honoured). A byte scan: it needs no recursion, and says nothing
    about whether `data` is valid JSON."""
    depth = 0
    in_string = escaped = False
    for byte in data:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:  # backslash
                escaped = True
            elif byte == 0x22:  # quote
                in_string = False
        elif byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):  # [ {
            depth += 1
            if depth > limit:
                return True
        elif byte in (0x5D, 0x7D):  # ] }
            depth -= 1
    return False


def parse_json_bytes(data: bytes, source: str) -> object:
    """Parse UTF-8 bytes as strict JSON, as `load_json` does; `source` names them in errors.

    For callers that must check the same bytes they hash (evidence intake). A UTF-8 BOM is
    refused like any other non-JSON byte, and nesting deeper than MAX_JSON_DEPTH is refused
    before parsing, so the answer is the same on every interpreter.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise BadInputError(f"{source}: not UTF-8 text") from err
    if json_depth_exceeds(data, MAX_JSON_DEPTH):
        raise BadInputError(f"{source}: not valid JSON: nested too deeply")
    try:
        return json.loads(
            text,
            object_pairs_hook=_unique_keys,
            parse_constant=_no_constant,
            parse_float=_finite_float,
        )
    except json.JSONDecodeError as err:
        raise BadInputError(f"{source}: not valid JSON: {err}") from err
    except ValueError as err:  # duplicate keys, NaN, integer digit limit
        raise BadInputError(f"{source}: not valid JSON: {err}") from err
    except RecursionError as err:
        raise BadInputError(f"{source}: not valid JSON: nested too deeply") from err
