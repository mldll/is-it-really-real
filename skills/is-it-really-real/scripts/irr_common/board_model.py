"""Data model of the evidence board (docs/EVIDENCE-RULES.md sections 1-3).

The board holds the subject, the claimed context, neutral atomic claims, evidence items and
declared origin merges. These models check the shape of each field and the evidence rules
that need no file (caps, required quote and family, canonical origins). They do not check
cited files, compute gate tags or derive statuses: those rules live in the board modules that
use the model (`board_evidence`, `board_gates`, `board_rules`, M1-02 to M1-05). A board that
validates is well-formed, not trustworthy.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    field_serializer,
    field_validator,
    model_serializer,
    model_validator,
)

from irr_common import settings as user_settings
from irr_common.cli import BadInputError
from irr_common.envelope import (
    RUN_ID_RE,
    SCHEMA_RE,
    InputRef,
    RunRelativePath,
    Sha256Hex,
    UntrustedText,
)
from irr_common.origin import check_origin
from irr_common.textnorm import quote_letters


def is_blank(text: str) -> bool:
    """True if `text` has no visible character (only whitespace, control or format characters)."""
    return all(ch.isspace() or unicodedata.category(ch)[0] == "C" for ch in text)


Mode = Literal["media", "claims"]
ClaimKind = Literal["time", "place", "event", "source", "other"]
HypothesisId = Literal["H:authentic", "H:manipulated", "H:ai_generated"]
Direction = Literal["supports", "contradicts"]
EvidenceKind = Literal["computed", "read", "observed", "inferred", "detector"]

HYPOTHESIS_IDS: tuple[HypothesisId, ...] = ("H:authentic", "H:manipulated", "H:ai_generated")
CLAIM_TEXT_MAX = 300
CONTEXT_MAX = 2000
WHY_MAX = 500
PLACE_NAME_MAX = 200
ORIGIN_MAX = 200
QUOTE_MAX = 1000
QUOTE_MIN_CHARS = 8  # letters and digits after normalisation (`textnorm.quote_letters`)
FAMILY_MAX = 100
# One spelling per method family, as for origins: grouping (section 5) keys on it. Words of
# [a-z0-9] joined by single hyphens; only AI detectors carry a `:<name>` (which may hold dots).
AI_DETECTOR_PREFIX = "ai-detector:"
# Forensic method families (ADR-0021 section 2, B-039): like `ai-detector:<name>`, detector
# output whatever the cited file, so only kind `detector` may name them (EVIDENCE-RULES 3-4).
DETECTOR_FAMILIES = frozenset({"ela", "noise", "jpeg-dq", "copy-move"})
FAMILY_RE = r"^(?:[a-z0-9]+(?:-[a-z0-9]+)*|ai-detector:[a-z0-9]+(?:[.-][a-z0-9]+)*)$"
BOARD_FILE = "board.json"
# Maximum strength per evidence kind (EVIDENCE-RULES section 4).
KIND_CAPS: dict[str, float] = {
    "computed": 20.0,
    "read": 10.0,
    "observed": 3.0,
    "inferred": 2.0,
    "detector": 3.0,
}
# ADR-0030 section 7 (B-019, B-228): a gate item, an independent origin and a corroboration
# need at least this strength (EVIDENCE-RULES 8.0); a weaker item still adds its ln to a score.
GATE_FLOOR = 1.5
# ADR-0030 sections 7 and 12: the strength the two clamps of EVIDENCE-RULES section 3 store.
CLAMP_STRENGTH = 2.0
# Why a strength was clamped to `CLAMP_STRENGTH` (EVIDENCE-RULES section 3, ADR-0030 sections 7
# and 12, `strength_clamp`): `no_earlier_copy`, a `match` or `firstseen` item on a time claim that
# does not contradict it with `EARLIER_COPY` or `FACTCHECK_MATCH`; `unsigned_value`, an item citing
# an intake record on a time or place claim whose record does not show the claim's value in the
# item's direction.
ClampReason = Literal["no_earlier_copy", "unsigned_value"]
MATCH_FAMILIES = frozenset({"match", "firstseen"})
INTAKE_SCHEMA = "irr.intake/1"
# The schemas of the intake origin group (`board_gates.origin_group`), whose records the clamp
# `unsigned_value` reads (ADR-0030 section 12, wording R-11b).
INTAKE_GROUP_SCHEMAS = frozenset({INTAKE_SCHEMA, "irr.keyframes/1"})


class GateTag(StrEnum):
    """The gate tags of EVIDENCE-RULES section 7, exactly that table.

    A tag says that a cited file shows a specific kind of evidence; only the predicates of
    `board_gates` produce tags, never the agent. A tag alone is not a verdict: the rules of
    section 8 also need the scores.
    """

    C2PA_CAPTURE = "C2PA_CAPTURE"
    C2PA_AI = "C2PA_AI"
    C2PA_AI_EDIT = "C2PA_AI_EDIT"
    META_AI = "META_AI"
    NEAR_DUP = "NEAR_DUP"
    LOCAL_EDIT = "LOCAL_EDIT"
    EARLIER_COPY = "EARLIER_COPY"
    ORIGIN_TRACED = "ORIGIN_TRACED"
    ORIGIN_AI = "ORIGIN_AI"
    # A flagged row withheld ORIGIN_AI or LOCAL_EDIT (M4-14): read by the conflict check.
    NEAR_LIMIT_HOLD = "NEAR_LIMIT_HOLD"
    # A failed archive lookup withheld ORIGIN_TRACED (ADR-0030 section 13): the capture side.
    TRACED_HOLD = "TRACED_HOLD"
    WATERMARK_AI = "WATERMARK_AI"  # an open generator watermark (ADR-0021 section 6, M4-04)
    CONTEXT_CONTRA = "CONTEXT_CONTRA"
    FACTCHECK_MATCH = "FACTCHECK_MATCH"
    # A listed fact-checker's review rates its own picture AI-made or altered (ADR-0030 s3).
    FACTCHECK_AI = "FACTCHECK_AI"
    FACTCHECK_EDIT = "FACTCHECK_EDIT"


ClaimId = Annotated[str, Field(pattern=r"^C[1-9][0-9]*$")]
EvidenceId = Annotated[str, Field(pattern=r"^E[1-9][0-9]*$")]
Target = Annotated[str, Field(pattern=r"^(C[1-9][0-9]*|H:authentic|H:manipulated|H:ai_generated)$")]
# Finite numbers only; strict so that JSON strings and booleans are not coerced to numbers.
Strength = Annotated[float, Field(strict=True, ge=1.0, allow_inf_nan=False)]
Latitude = Annotated[float, Field(strict=True, ge=-90.0, le=90.0, allow_inf_nan=False)]
Longitude = Annotated[float, Field(strict=True, ge=-180.0, le=180.0, allow_inf_nan=False)]
Radius = Annotated[float, Field(strict=True, gt=0.0, allow_inf_nan=False)]


def is_detector_family(family: str | None) -> bool:
    """Whether `family` names detector output: a forensic family (`DETECTOR_FAMILIES`) or an
    AI detector (`ai-detector:<name>`)."""
    return family is not None and (
        family in DETECTOR_FAMILIES or family.startswith(AI_DETECTOR_PREFIX)
    )


def _visible(text: str) -> str:
    if is_blank(text):
        raise ValueError("must contain visible text")
    return text


def _cited_path(path: str) -> str:
    # Canonical form written by evidence intake: no `.` segments, never the board itself.
    if "." in path.split("/"):
        raise ValueError("cited path must not contain '.' segments")
    if path.casefold() == BOARD_FILE:
        raise ValueError(f"{BOARD_FILE} cannot be cited")
    return path


Why = Annotated[str, Field(min_length=1, max_length=WHY_MAX), AfterValidator(_visible)]
CitedPath = Annotated[RunRelativePath, AfterValidator(_cited_path)]
# Canonical keys only (`origin.normalize_origin`): a second spelling would be a second origin.
Origin = Annotated[str, Field(min_length=1, max_length=ORIGIN_MAX), AfterValidator(check_origin)]
Family = Annotated[str, Field(max_length=FAMILY_MAX, pattern=FAMILY_RE)]


# A UTC offset other than zero, as `isoformat` writes it (seconds dropped), e.g. `+02:00`.
OFFSET_RE = r"^[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]$"


def offset_of(value: object) -> str | None:
    """The non-zero whole-minute UTC offset `value` (an ISO-8601 string or a datetime) is
    written in, or None (UTC, no offset, seconds in the offset, or not a time)."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    offset = value.utcoffset()
    if offset is None or not offset or offset.total_seconds() % 60:
        return None
    minutes = round(offset.total_seconds() // 60)
    sign, minutes = ("-", -minutes) if minutes < 0 else ("+", minutes)
    return f"{sign}{minutes // 60:02d}:{minutes % 60:02d}"


class TimeValue(BaseModel):
    """A claimed time interval `[start, end]`, both timezone-aware, stored in UTC.

    An instant is `start == end`. The offset the times were written in is not part of the value
    (records compare values as stored); the claim keeps it for display (`Claim.offset`). The
    value states what the claim says; it is not evidence that the media was made at that time.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    start: datetime
    end: datetime

    @field_validator("start", "end", mode="before")
    @classmethod
    def _iso_string(cls, value: object) -> object:
        # Pydantic would also read numbers and numeric strings as Unix timestamps; claims use
        # ISO-8601 only, so strings are parsed here.
        if isinstance(value, datetime):
            return value
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                pass
        raise ValueError("must be an ISO-8601 string with a timezone, e.g. 2026-03-01T12:00Z")

    @field_validator("start", "end")
    @classmethod
    def _aware_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("must include a timezone (e.g. Z or +01:00)")
        try:
            return value.astimezone(UTC)
        except OverflowError as err:  # e.g. 0001-01-01T00:00+01:00 is before datetime.min in UTC
            raise ValueError("out of range after conversion to UTC") from err

    @model_validator(mode="after")
    def _ordered(self) -> "TimeValue":
        if self.start > self.end:
            raise ValueError("start must not be after end")
        return self

    @field_serializer("start", "end")
    def _serialise(self, value: datetime) -> str:
        return value.isoformat().replace("+00:00", "Z")


class PlaceValue(BaseModel):
    """A claimed place: a circle (`lat`, `lon`, `radius_m` > 0), a `name`, or both.

    Coordinates are WGS84 degrees. The value states what the claim says; a name is not
    geocoded and is not checked against the coordinates.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    lat: Latitude | None = None
    lon: Longitude | None = None
    radius_m: Radius | None = None
    name: Annotated[str, Field(max_length=PLACE_NAME_MAX)] | None = None

    @field_validator("name")
    @classmethod
    def _not_blank(cls, value: str | None) -> str | None:
        if value is not None and is_blank(value):
            raise ValueError("name must not be blank")
        return value

    @model_validator(mode="after")
    def _circle_or_name(self) -> "PlaceValue":
        coords = (self.lat, self.lon, self.radius_m)
        given = [c is not None for c in coords]
        if any(given) and not all(given):
            raise ValueError("lat, lon and radius_m must be given together")
        if not any(given) and self.name is None:
            raise ValueError("a place needs lat, lon and radius_m, or a name")
        return self


ClaimValue = TimeValue | PlaceValue


class Claim(BaseModel):
    """One neutral, atomic statement about the subject's context (EVIDENCE-RULES section 2).

    A claim is a statement to test, not a finding: it says nothing about whether it is true.
    Only `time` claims take a `TimeValue` and only `place` claims a `PlaceValue`. `offset` is
    the UTC offset a time claim's `start` was written in (M6-16, `+HH:MM`), so the claim can be
    shown as stated (the evidence image labels its window in it); None when it was written in
    UTC, or for a claim added before M6-16, and then left out of the JSON. No rule reads it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: ClaimId
    kind: ClaimKind
    text: Annotated[str, Field(min_length=1, max_length=CLAIM_TEXT_MAX)]
    value: ClaimValue | None = None
    offset: Annotated[str, Field(pattern=OFFSET_RE)] | None = None

    @model_serializer(mode="wrap")
    def _without_unknown_offset(self, handler: SerializerFunctionWrapHandler) -> Any:
        # A claim without an offset is written as before M6-16: no `offset` key.
        data = handler(self)
        if isinstance(data, dict) and data.get("offset") is None:
            data.pop("offset", None)
        return data

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if is_blank(value):
            raise ValueError("text must not be blank")
        return value

    @model_validator(mode="after")
    def _value_matches_kind(self) -> "Claim":
        expected = {"time": TimeValue, "place": PlaceValue}.get(self.kind)
        if self.value is not None and (expected is None or not isinstance(self.value, expected)):
            raise ValueError(f"kind {self.kind} does not take a {type(self.value).__name__}")
        if self.offset is not None and not isinstance(self.value, TimeValue):
            raise ValueError("only a time claim with a value takes an offset")
        return self


class Subject(BaseModel):
    """The media being checked (copies in `input/`) and the context it was shared with.

    `claimed_context` is external text (a caption or post), kept as untrusted data.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    files: Annotated[list[InputRef], Field(min_length=1)]
    claimed_context: UntrustedText

    @field_validator("files")
    @classmethod
    def _input_copies(cls, files: list[InputRef]) -> list[InputRef]:
        for ref in files:
            if not ref.path.startswith("input/"):
                raise ValueError(f"subject file must be a copy in input/: {ref.path}")
        duplicates = sorted(p for p, n in Counter(r.path for r in files).items() if n > 1)
        if duplicates:
            raise ValueError(f"duplicate subject file: {', '.join(duplicates)}")
        return files

    @field_validator("claimed_context")
    @classmethod
    def _context_length(cls, value: UntrustedText) -> UntrustedText:
        if len(value.text) > CONTEXT_MAX:
            raise ValueError(
                f"claimed context is {len(value.text)} characters; the limit is {CONTEXT_MAX}"
            )
        return value


UtcTime = Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]


class Withdrawal(BaseModel):
    """Why and when `board.py evidence withdraw` withdrew an item (ADR-0030 section 8): the
    agent's reason (`why`) and the UTC time (`at`). A withdrawal says the agent took the item
    back, not that the cited file is wrong."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    at: UtcTime
    why: Why


class Evidence(BaseModel):
    """One evidence item for or against one target, citing one file (EVIDENCE-RULES section 3).

    This model checks field shapes and the add-time rules that need no file: kind caps,
    `strength_requested`, `quote` for `read`, `family` for `detector`/`computed`, canonical
    `origin` and `family` spellings, a `cited_schema` on `computed` items. Whether the file
    exists and matches `file_sha256`, whether `pointer` resolves and `quote` occurs, and whether
    `cited_schema` is the schema of the cited envelope (None for a file that is not one) are
    checked when an item is added (`board_evidence.add_evidence`) and re-checked by
    `board.py check`. The cited schema decides the item's group (`board_rules.group_label`) and
    origin (declared per schema, ADR-0011); a board written before the field existed does not
    load (`board_store`). `gate_tags` are always
    computed by the board (`board_gates`), never taken from the agent; stored tags are a record
    of the add; `check` and `verdict` recompute them from the current files and report stored
    tags that differ (`board_check`, `GATES_CHANGED`).

    `withdrawn` is set by `board.py evidence withdraw` (ADR-0030 section 8): the item stays on
    the board and is checked only for its file (ADR-0031 section 1), but adds no score,
    satisfies no gate and is no origin or corroboration (`active_evidence`); its tags still count
    in the conflict check, its `NEAR_LIMIT_HOLD` withholds its derived origin, and a timeline it
    cites still withholds `AUTHENTIC` (`board_rules`).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: EvidenceId
    target: Target
    direction: Direction
    kind: EvidenceKind
    strength: Strength
    strength_requested: Strength | None = None
    # Set when a clamp of ADR-0030 sections 7 and 12 lowered the strength to `CLAMP_STRENGTH`; None
    # for a kind-cap clamp (and on boards from before the field).
    clamp: ClampReason | None = None
    file: CitedPath
    file_sha256: Sha256Hex
    # Required, also when None: a board from before the field cannot pass as one without it.
    cited_schema: Annotated[str, Field(pattern=SCHEMA_RE)] | None
    # RFC 6901 syntax: "" or "/"-separated tokens whose only escapes are ~0 and ~1.
    pointer: Annotated[str, Field(pattern=r"^(/([^~]|~[01])*)?$")] | None = None
    quote: Annotated[str, Field(min_length=1, max_length=QUOTE_MAX)] | None = None
    origin: Origin
    family: Family | None = None
    why: Why
    gate_tags: list[GateTag] = Field(default_factory=list)
    # Whether a predicate failed on the item when it was added (ADR-0015 section 7): if its
    # cited output later stops tracing, the error still counts (8.3 step 0). False on boards
    # written before the field existed; their items are re-checked as usual.
    predicate_error_at_add: bool = False
    withdrawn: Withdrawal | None = None

    @field_validator("gate_tags")
    @classmethod
    def _sorted_unique(cls, tags: list[GateTag]) -> list[GateTag]:
        return sorted(set(tags))

    @model_validator(mode="after")
    def _add_time_rules(self) -> "Evidence":
        # The rules of section 3 that need no file: a hand-edited board.json cannot skip them.
        cap = KIND_CAPS[self.kind]
        if self.strength > cap:
            raise ValueError(f"strength {self.strength:g} is above the cap {cap:g} of {self.kind}")
        if self.clamp is not None:
            if not (
                self.strength == CLAMP_STRENGTH
                and self.strength_requested is not None
                and self.strength_requested > CLAMP_STRENGTH
            ):
                raise ValueError(
                    f"a clamp keeps strength {CLAMP_STRENGTH:g} and the higher strength_requested"
                )
            applies = (
                self.family in MATCH_FAMILIES
                if self.clamp == "no_earlier_copy"
                else self.cited_schema in INTAKE_GROUP_SCHEMAS
            )
            if not applies or not self.target.startswith("C"):
                raise ValueError(f"clamp {self.clamp} does not apply to this item")
        elif self.strength_requested is not None and not (
            self.strength == cap and self.strength_requested > cap
        ):
            raise ValueError("strength_requested is kept only when the strength was clamped")
        if self.kind == "read" and self.quote is None:
            raise ValueError("read evidence needs a quote")
        if self.kind in ("detector", "computed") and self.family is None:
            raise ValueError(f"{self.kind} evidence needs a family")
        if self.kind == "computed" and self.cited_schema is None:
            raise ValueError("computed evidence cites an output envelope: cited_schema is needed")
        if self.quote is not None and quote_letters(self.quote) < QUOTE_MIN_CHARS:
            raise ValueError(f"quote needs at least {QUOTE_MIN_CHARS} letters or digits")
        if (
            self.family is not None
            and self.family.startswith(AI_DETECTOR_PREFIX)
            and self.kind != "detector"
        ):
            # Section 4: detector output is capped as detector, whatever the agent calls it.
            raise ValueError(f"family {self.family} is detector output; kind must be detector")
        return self


class OriginMerge(BaseModel):
    """A declaration that origin `from` copies origin `into`, citing the object that shows it.

    `file` and `pointer` name one object of a recorded output whose registered merge links
    include the pair (ADR-0015 section 5; `board_evidence.add_merge`). Merges are transitive
    (EVIDENCE-RULES section 5) and apply to supporting items only, so a merge never adds a
    group and never weakens a contradiction. A board written before `pointer` existed loads
    with None, and `check` reports the merge as `MERGE_UNSUPPORTED`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)

    into: Origin
    from_: Origin = Field(alias="from")
    file: CitedPath
    file_sha256: Sha256Hex
    pointer: Annotated[str, Field(pattern=r"^(/([^~]|~[01])*)?$")] | None = None
    why: Why


SETTING_SOURCE_MAX = 1000
# run, run (judgement open), env:<NAME>, project:<path>, user:<path>, default, or the mark of a
# board from before settings or before one setting (`default (board written before judgement)`).
_BEFORE_NAMES = "|".join(re.escape(s.name) for s in user_settings.SETTINGS)
SETTING_SOURCE_RE = (
    r"^(?:run|run \(judgement open\)|default"
    rf"|default \(board written before (?:settings|{_BEFORE_NAMES})\)|env:[A-Z][A-Z0-9_]*"
    r"|project:irr\.toml|user:[^\x00-\x1f\x7f]+)$"
)


class RecordedSetting(BaseModel):
    """A user setting as `board.py init` recorded it: the value and where it came from
    (`irr_common.settings`). It chooses presentation or procedure, never a rule."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    value: Annotated[str, Field(strict=True, min_length=1)]
    source: Annotated[str, Field(max_length=SETTING_SOURCE_MAX, pattern=SETTING_SOURCE_RE)]


def pre_settings_defaults() -> dict[str, RecordedSetting]:
    """Every setting's "before" value (else its default), marked as recorded for a board
    written before settings: a board of that age keeps the behaviour it was written with."""
    return {
        s.name: RecordedSetting(value=s.before_value, source=user_settings.PRE_SETTINGS_SOURCE)
        for s in user_settings.SETTINGS
    }


def _check_recorded(name: str, item: RecordedSetting) -> None:
    """ValueError when a recorded setting is unknown or its value does not fit its source."""
    setting = user_settings.SETTINGS_BY_NAME.get(name)
    if setting is None:
        raise ValueError(f"unknown setting {user_settings.shown_key(name)}")
    if item.value not in setting.allowed:
        raise ValueError(
            f"setting {name} = {item.value!r} is not one of {', '.join(setting.allowed)}"
        )
    if item.source.startswith("env:") and item.source != f"env:{setting.env}":
        raise ValueError(f"setting {name}: source {item.source} is not {setting.env}")
    if item.source == user_settings.DEFAULT_SOURCE and item.value != setting.default:
        raise ValueError(f"setting {name}: a default source with a value other than the default")
    if item.source.startswith("default (") and item.source not in (
        user_settings.PRE_SETTINGS_SOURCE,
        user_settings.before_source(name),
    ):
        raise ValueError(f"setting {name}: source {item.source} names another setting")
    if item.source.startswith("default (") and item.value != setting.before_value:
        raise ValueError(
            f"setting {name}: a board written before it holds {setting.before_value}, "
            f"not {item.value}"
        )
    if item.source == user_settings.JUDGEMENT_OVERRIDE_SOURCE and (name, item.value) != (
        "report",
        "agent",
    ):
        raise ValueError(f"setting {name}: source {item.source} records only report agent")


def checked_settings(recorded: dict[str, RecordedSetting]) -> dict[str, RecordedSetting]:
    """Every setting of `recorded` checked, and every setting missing from it filled with its
    "before" value (else its default), source `default (board written before <name>)`, in the
    order of `SETTINGS`. `board.json` and `board/init.json` are both read through this, so the
    two still compare equal for a run written before a setting existed (B-226). Raises
    ValueError for an unknown setting, a value that does not fit its source, or a pair of
    judgement and report that `board.py init` never records (`_check_pair`)."""
    for name, item in recorded.items():
        _check_recorded(name, item)
    filled = {
        s.name: (
            RecordedSetting(value=s.before_value, source=user_settings.before_source(s.name))
            if recorded.get(s.name) is None
            else recorded[s.name]
        )
        for s in user_settings.SETTINGS
    }
    _check_pair(filled)
    return filled


def _check_pair(settings: dict[str, RecordedSetting]) -> None:
    """ValueError when the judgement and the report form a pair `board.py init` refuses or never
    writes (ADR-0035 section 1): judgement `open` with report `noted` or `strict` (a conflict is
    never recorded), or the report's source `run (judgement open)` beside a judgement other
    than the run's own `open`."""
    judgement, report = settings["judgement"], settings["report"]
    if judgement.value == "open" and report.value != "agent":
        raise ValueError(
            f"settings: judgement open with report {report.value} is a conflict init never records"
        )
    if report.source == user_settings.JUDGEMENT_OVERRIDE_SOURCE and (
        judgement.value,
        judgement.source,
    ) != ("open", user_settings.RUN_SOURCE):
        raise ValueError(
            f"settings: report source {report.source} needs the run's own judgement open, "
            f"not {judgement.value} ({judgement.source})"
        )


class Board(BaseModel):
    """The evidence board of one run, stored as the `result` of `board.json` (`irr.board/1`).

    `run_id` repeats the envelope's run ID so a board copied into another run is refused; it
    is the one clock-derived value in a result (SCRIPT-CONTRACT section 7), fixed for the
    life of the run. `revision` counts saves (`board_store.save_board`); 0 means never saved.
    IDs are unique within the board. A valid board says nothing about the verdict: statuses
    and the verdict are derived from it by the rules (M1-05), never stored in it.
    `settings` holds every user setting as `board.py init` resolved it (M6-08), so a run keeps
    one behaviour; a board written before settings, or before one setting, loads with each
    missing setting's "before" value (else its default), marked so (`judgement` loads as
    `strict`, the behaviour of v0.1.0). No board rule reads them.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Mode
    run_id: str = Field(pattern=RUN_ID_RE)
    revision: int = Field(strict=True, ge=0)
    subject: Subject
    claims: list[Claim] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    merges: list[OriginMerge] = Field(default_factory=list)
    settings: dict[str, RecordedSetting] = Field(default_factory=pre_settings_defaults)

    @field_validator("settings")
    @classmethod
    def _known_settings(cls, recorded: dict[str, RecordedSetting]) -> dict[str, RecordedSetting]:
        # A setting added after the board was written: its "before" value, marked so.
        return checked_settings(recorded)

    @model_validator(mode="after")
    def _unique_ids(self) -> "Board":
        for label, ids in (
            ("claim", [c.id for c in self.claims]),
            ("evidence", [e.id for e in self.evidence]),
        ):
            duplicates = sorted(i for i, n in Counter(ids).items() if n > 1)
            if duplicates:
                raise ValueError(f"duplicate {label} ID: {', '.join(duplicates)}")
        return self


def strength_clamp(
    *,
    family: str | None,
    cited_schema: str | None,
    direction: str,
    claim_kind: str | None,
    tags: Iterable[GateTag],
    signs_value: bool,
    one_subject_file: bool = True,
) -> ClampReason | None:
    """The clamp of EVIDENCE-RULES section 3 (ADR-0030 sections 7 and 12, wording R-11) for an
    item of `family` citing a record of `cited_schema` in `direction`, whose target is a claim of
    `claim_kind` (None for a hypothesis), that carries `tags`; `signs_value` says whether the
    cited record signs values of the claim's kind that all lie outside it
    (`board_gates.signs_claim_value`); `one_subject_file` whether the board's subject is one file
    (R-11c: on a board with several, no contradiction is spared). None when no clamp applies.

    A clamp spares an item only when its record shows the claim's value in the item's own
    direction. `no_earlier_copy`: family `match` or `firstseen` on a time claim, unless it
    contradicts and carries `EARLIER_COPY` or `FACTCHECK_MATCH`. `unsigned_value`: an item of any
    kind or family citing a record of the intake group (`INTAKE_GROUP_SCHEMAS`) on a time or
    place claim, unless it supports and carries `C2PA_CAPTURE`, or it contradicts while the
    record signs values of the claim's kind, every one outside the claim (R-11b). A clamp says
    the file shows no more than strength 2 for the claim in that direction, not that the item is
    wrong.
    """
    shown = frozenset(tags)
    against = direction == "contradicts"
    spared = against and bool(shown & {GateTag.EARLIER_COPY, GateTag.FACTCHECK_MATCH})
    if family in MATCH_FAMILIES and claim_kind == "time" and not spared:
        return "no_earlier_copy"
    if cited_schema in INTAKE_GROUP_SCHEMAS and claim_kind in ("time", "place"):
        matches = GateTag.C2PA_CAPTURE in shown
        spared_against = against and not matches and signs_value and one_subject_file
        if not ((not against and matches) or spared_against):
            return "unsigned_value"
    return None


def clamp_text(reason: ClampReason, item: "Evidence", claim_kind: str | None) -> str:
    """Why `item` was clamped, for notes and `STRENGTH_CLAMPED` (ADR-0030 sections 7 and 12),
    in the item's direction."""
    kind = claim_kind or "a"
    if reason == "no_earlier_copy":
        if item.direction == "supports":
            return (
                f"a {item.family} item for time claim {item.target} (an earlier copy or a review "
                "of the claim only contradicts it)"
            )
        return (
            f"a {item.family} item against time claim {item.target} that carries neither "
            "EARLIER_COPY nor FACTCHECK_MATCH (its row shows no earlier existence and no review "
            "of the claim)"
        )
    if item.direction == "supports":
        return (
            f"an item citing an intake record for {kind} claim {item.target} that carries no "
            "C2PA_CAPTURE for it (the record signs no value that matches the claim)"
        )
    if GateTag.C2PA_CAPTURE in item.gate_tags:
        return (
            f"an item citing an intake record against {kind} claim {item.target} whose signed "
            "value matches the claim (C2PA_CAPTURE)"
        )
    return (
        f"an item citing an intake record against {kind} claim {item.target} whose record does "
        f"not sign a {kind} outside the claim (every signed value must lie outside it; a value "
        "the manifest does not sign, as EXIF or XMP, or a record that also declares AI, signs "
        "nothing)"
    )


def active_evidence(board: Board) -> list[Evidence]:
    """The items of `board` that are not withdrawn (ADR-0030 section 8), in board order: the
    items that may add score, satisfy a gate or count as an origin or a corroboration. The
    conflict check and the timeline rule read every item (EVIDENCE-RULES section 3)."""
    return [e for e in board.evidence if e.withdrawn is None]


def next_id(prefix: Literal["C", "E"], existing: Iterable[str]) -> str:
    """Return the next ID `<prefix><n>`: one more than the highest existing number, from 1.

    IDs that do not have the form `<prefix><n>` are ignored. Because the board never deletes
    claims or evidence, an ID is never reused, also after a reload.
    """
    pattern = re.compile(rf"^{prefix}([1-9][0-9]*)$")
    numbers = [int(m.group(1)) for i in existing if (m := pattern.fullmatch(i))]
    return f"{prefix}{max(numbers, default=0) + 1}"


def format_validation_error(err: ValidationError) -> str:
    """Render a pydantic error as `field: message; ...` for a one-line CLI error message."""
    parts: list[str] = []
    for item in err.errors():
        loc = ".".join(str(p) for p in item["loc"])
        msg = str(item["msg"]).removeprefix("Value error, ")
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def parse_claim_value(kind: ClaimKind, raw: object) -> ClaimValue | None:
    """Validate a claim value (parsed JSON) for `kind`; None means "no structured value".

    `time` takes `{"start", "end"}` (ISO-8601 with timezone), `place` takes
    `{"lat", "lon", "radius_m"}` and/or `{"name"}`; other kinds take no value. Raises
    BadInputError (exit 2) with the offending field named.
    """
    if raw is None:
        return None
    model: type[TimeValue] | type[PlaceValue]
    if kind == "time":
        model = TimeValue
    elif kind == "place":
        model = PlaceValue
    else:
        raise BadInputError(f"invalid claim value: kind {kind} takes no value")
    if not isinstance(raw, dict):
        raise BadInputError(f"invalid {kind} value: must be a JSON object")
    try:
        return model.model_validate(raw)
    except ValidationError as err:
        raise BadInputError(f"invalid {kind} value: {format_validation_error(err)}") from err


def add_claim(
    board: Board, kind: ClaimKind, text: str, value: ClaimValue | None, offset: str | None = None
) -> tuple[Board, Claim]:
    """Return a copy of `board` with a new claim `C<n>` appended, and that claim.

    The input board is not changed and the revision is not touched (`save_board` does that).
    Raises BadInputError (exit 2) for blank text, text over 300 characters (never truncated),
    or a value that does not fit the kind.
    """
    # Evidence targets count too: a claim removed by hand must not hand its ID to a new claim.
    claim_id = next_id("C", [*(c.id for c in board.claims), *(e.target for e in board.evidence)])
    try:
        claim = Claim(id=claim_id, kind=kind, text=text, value=value, offset=offset)
    except ValidationError as err:
        raise BadInputError(f"invalid claim: {format_validation_error(err)}") from err
    return board.model_copy(update={"claims": [*board.claims, claim]}), claim


def withdraw_evidence(board: Board, evidence_id: str, why: str, at: str) -> tuple[Board, Evidence]:
    """Return a copy of `board` with item `evidence_id` marked withdrawn (reason `why`, UTC time
    `at`), and that item (ADR-0030 section 8).

    The item stays on the board with every other field unchanged; the revision is not touched
    (`save_board` does that). Raises BadInputError (exit 2) for an ID that is not on the board,
    an item already withdrawn (a withdrawal is never repeated or replaced), or a reason that is
    blank or longer than `WHY_MAX`. Withdrawing takes weight away, never a conflict or an
    earlier copy (`Evidence`).
    """
    item = next((e for e in board.evidence if e.id == evidence_id), None)
    if item is None:
        known = ", ".join(e.id for e in board.evidence) or "none"
        raise BadInputError(
            f"no evidence item {evidence_id} on the board",
            hint=f"the board's items: {known} (board.py show)",
        )
    if item.withdrawn is not None:
        raise BadInputError(
            f"{evidence_id} was already withdrawn at {item.withdrawn.at}",
            hint="a withdrawal is final; add a new item with board.py evidence add",
        )
    try:
        withdrawal = Withdrawal(at=at, why=why)
    except ValidationError as err:
        raise BadInputError(f"invalid --why: {format_validation_error(err)}") from err
    updated = item.model_copy(update={"withdrawn": withdrawal})
    evidence = [updated if e.id == evidence_id else e for e in board.evidence]
    return board.model_copy(update={"evidence": evidence}), updated
