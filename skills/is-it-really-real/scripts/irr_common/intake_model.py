"""Result models shared by intake (`intake.py`, `keyframes.py`) and its gate predicates.

Imports pydantic, the standard library and the pydantic-only modules `irr_common.envelope` and
`irr_common.untrusted`, so `board.py` can load these models through the gate predicates without
Pillow or numpy (`tests/test_irr_common_imports.py`). The models describe what a file contains;
they say nothing about whether the content is genuine.
"""

import math
import re
from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import RunRelativePath, Sha256Hex, UntrustedText
from irr_common.untrusted import (
    ACTION_RE,
    CODE_RE,
    EXIF_DATETIME_RE,
    ISO_TIME_RE,
    LABEL_RE,
    OFFSET_RE,
    SOURCE_TYPE_RE,
    TAG_KEY_RE,
)

HexHash64 = Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]

# Frames are counted up to this number (`irr_common.media`): Pillow's TIFF frame count walks
# the page chain in quadratic time, so an uncapped count of a small file could take minutes.
MAX_FRAMES_COUNTED = 1000


class ImageInfo(BaseModel):
    """Decoded properties and perceptual hashes of an image's first frame (M2-01).

    `width` and `height` are after the EXIF orientation is applied, so they describe the image
    as displayed. `orientation` is the EXIF value that was applied (1 when absent or invalid).
    `n_frames` above 1 marks an animation or a multi-page file; only frame 0 is measured.
    Counting stops at `MAX_FRAMES_COUNTED` (1000), so 1000 means "at least 1000".
    The hashes identify how the picture looks at thumbnail scale (`irr_common.perceptual`), not
    who made it.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    width: Annotated[int, Field(strict=True, ge=1)]
    height: Annotated[int, Field(strict=True, ge=1)]
    mode: Annotated[str, Field(min_length=1, max_length=16)]  # as decoded (LAB is hashed as RGB)
    format: Annotated[str, Field(min_length=1, max_length=16)]
    orientation: Annotated[int, Field(strict=True, ge=1, le=8)]
    n_frames: Annotated[int, Field(strict=True, ge=1, le=MAX_FRAMES_COUNTED)]
    phash: HexHash64
    dhash: HexHash64


# Limits of the metadata result (M2-02): what a file can put into `intake.json`.
MAX_TAGS = 2000
MAX_VALUE_CHARS = 1000
MAX_SOURCE_TYPES = 16


def _max_value_chars(value: UntrustedText) -> UntrustedText:
    if len(value.text) > MAX_VALUE_CHARS:
        raise ValueError(f"text longer than {MAX_VALUE_CHARS} characters")
    return value


MetaText = Annotated[UntrustedText, AfterValidator(_max_value_chars)]
TagKey = Annotated[str, Field(pattern=TAG_KEY_RE)]
TagValue = (
    Annotated[int, Field(strict=True)]
    | Annotated[float, Field(allow_inf_nan=False)]
    | bool
    | None
    | MetaText
)
AiRule = Literal["xmp-digital-source-type", "png-parameters", "png-prompt-workflow"]
# The note `irr_common.metadata` adds when exiftool reported an error: its tags may be incomplete
# (a reading that signs no value for the clamps of EVIDENCE-RULES section 3, wording R-11c).
NOTE_EXIFTOOL_ERROR = "exiftool reported an error reading the file; tags may be incomplete"
# Fixed messages `irr_common.metadata` may add to a result; never text from the file.
MetadataNote = Literal[
    "XMP packet larger than 1 MiB not parsed",
    "XMP packet is not UTF-8 or UTF-16 text; not parsed",
    "XMP packet with a DTD or entity declaration not parsed",
    "XMP packet is not well-formed XML; not parsed",
    "exiftool reported an error reading the file; tags may be incomplete",
    "exiftool reported a warning reading the file",
]


class AiDeclaration(BaseModel):
    """A field of the file's own metadata that declares AI generation by a rule of
    `data/ai-metadata.json` (ADR-0013 section 3).

    It means the file says it was AI-generated; anyone can write or remove such a field, so
    it does not prove how the picture was made, and its absence proves nothing.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: AiRule
    field: TagKey  # e.g. "XMP-iptcExt:DigitalSourceType"
    value: MetaText  # cut to MAX_VALUE_CHARS


class CaptureFields(BaseModel):
    """Capture fields as the file's unsigned metadata states them (None when absent or refused).

    `datetime_original` is the EXIF `DateTimeOriginal` in EXIF form (local time of the camera
    clock, no zone); `offset_time_original` its zone offset when written. GPS is decimal
    degrees (WGS84, negative south and west) and metres above sea level. Anyone can edit these
    fields: they say what the file claims, not when or where it was taken.

    A `DateTimeOriginal` that is not a calendar date (e.g. `0000:00:00 00:00:00`) and a
    coordinate without its N/S or E/W reference are refused and counted in `dropped`.
    Coordinates are rounded to 7 decimals (about 1 cm) and altitude to 3, so exiftool and
    Pillow give equal values.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    datetime_original: Annotated[str, Field(pattern=EXIF_DATETIME_RE)] | None = None
    offset_time_original: Annotated[str, Field(pattern=OFFSET_RE)] | None = None
    make: MetaText | None = None
    model: MetaText | None = None
    software: MetaText | None = None
    creator_tool: MetaText | None = None
    gps_lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)] | None = None
    gps_lon: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)] | None = None
    gps_alt_m: Annotated[float, Field(allow_inf_nan=False)] | None = None
    # A video's QuickTime CreateDate as RFC 3339 UTC (the format stores UTC); unsigned like every
    # field here, and no gate reads it (B-053).
    quicktime_create_date: (
        Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")]
        | None
    ) = None


class MetadataResult(BaseModel):
    """Bounded, normalised metadata of one subject file (`irr_common.metadata`, M2-02).

    `extractor` names what read the file: exiftool, Pillow (fewer fields), or nothing (a file
    Pillow cannot open while exiftool is missing). `tags` holds every tag that passed the key
    pattern, strings as untrusted text, at most MAX_TAGS (the first in key order). `truncated`
    is true when tags, values or source types were cut; `dropped` counts keys and values
    refused by a pattern or range check. `notes` are fixed messages from the code (never file
    text), for example an XMP packet that was not parsed or an error exiftool reported.

    An empty result does not mean the file was never edited: metadata is easy to remove.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    extractor: Literal["exiftool", "pillow", "none"]
    exiftool_version: Annotated[str, Field(pattern=r"^[0-9]{1,4}\.[0-9]{1,4}$")] | None
    capture: CaptureFields
    xmp_digital_source_types: Annotated[list[MetaText], Field(max_length=MAX_SOURCE_TYPES)]
    ai_declarations: list[AiDeclaration]
    tags: Annotated[dict[TagKey, TagValue], Field(max_length=MAX_TAGS)]
    truncated: bool
    dropped: Annotated[int, Field(strict=True, ge=0)]
    notes: list[MetadataNote]


# Limits of the C2PA result (M2-03): what a manifest store can put into `intake.json`.
MAX_MANIFESTS = 32  # summaries in one result: the active manifest and ingredient manifests
MAX_ACTIONS = 200  # actions per manifest; also failure codes per list
MAX_INGREDIENTS = 64  # ingredients read per manifest
MAX_C2PA_TEXT = 300


def _max_c2pa_text(value: UntrustedText) -> UntrustedText:
    if len(value.text) > MAX_C2PA_TEXT:
        raise ValueError(f"text longer than {MAX_C2PA_TEXT} characters")
    return value


C2paText = Annotated[UntrustedText, AfterValidator(_max_c2pa_text)]
C2paCode = Annotated[str, Field(pattern=CODE_RE)]
C2paLabel = Annotated[str, Field(pattern=LABEL_RE)]
SourceType = Annotated[str, Field(pattern=SOURCE_TYPE_RE)]
IsoTime = Annotated[str, Field(pattern=ISO_TIME_RE)]
Relationship = Literal["parentOf", "componentOf", "inputTo", "other"]
ValidationState = Literal["Trusted", "Valid", "Invalid"]


class C2paAction(BaseModel):
    """One action of a `c2pa.actions` or `c2pa.actions.v2` assertion, as the manifest states it.

    `digital_source_type` is the full URI as written (IPTC vocabulary). `when` is the signed
    time as written; it is not compared with anything here (M2-07 does). A signed action says
    what the signer declared, which is worth something only when the signer is trusted.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    action: Annotated[str, Field(pattern=ACTION_RE)]
    digital_source_type: SourceType | None
    when: IsoTime | None
    software_agent: C2paText | None


class C2paSignedCapture(BaseModel):
    """Capture fields of the active manifest's EXIF assertion (`stds.exif` or `c2pa.metadata`).

    `datetime_original` is ISO 8601 with offset when the assertion gives one (in the value or in
    `OffsetTimeOriginal`), otherwise the EXIF form without zone (local camera clock). GPS is
    decimal degrees parsed from the XMP form ("46,12.0N"); an unparsable value is None and
    counted in `C2paResult.dropped`. The values are signed by the manifest's signer: they say
    what the signing device recorded, which is not proof unless the signer is trusted.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    datetime_original: IsoTime | Annotated[str, Field(pattern=EXIF_DATETIME_RE)] | None
    offset_time_original: Annotated[str, Field(pattern=OFFSET_RE)] | None
    gps_lat: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)] | None
    gps_lon: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)] | None


# Mean radius of the Earth (IUGG), in metres, for `haversine_m` (ADR-0013 section 4).
EARTH_RADIUS_M = 6_371_008.8


# RFC 3339 times as signed manifests write them: date, time, 1-9 fraction digits, and a zone
# whose hours run 00-23 and minutes 00-59 (`ISO_TIME_RE` lets `+12:75` through).
_RFC3339 = re.compile(
    r"([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2})(?:\.([0-9]{1,9}))?"
    r"(Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
)


def _span(text: str) -> tuple[datetime, datetime] | None:
    """`text` as the microsecond interval `[floor, ceil]` that holds it exactly, or None when it
    has no valid zone or does not parse.

    Python datetimes stop at microseconds while a signed time may carry nanoseconds, so a time
    is compared through both ends: it lies in a claimed `[start, end]` (whole microseconds) when
    `start <= floor` and `ceil <= end`. For at most 6 fraction digits both ends are the time.
    """
    match = _RFC3339.fullmatch(text)
    if match is None:
        return None
    whole, fraction, zone = match.groups()
    digits = (fraction or "").ljust(9, "0")
    try:
        floor = datetime.fromisoformat(f"{whole}.{digits[:6]}{'+00:00' if zone == 'Z' else zone}")
        ceil = floor + timedelta(microseconds=1) if int(digits[6:]) else floor
    except (ValueError, OverflowError):  # a day or hour out of range, or past year 9999
        return None
    return floor, ceil


def _capture_texts(summary: "C2paManifestSummary") -> list[str]:
    texts = [a.when for a in summary.actions if a.action == "c2pa.created" and a.when is not None]
    capture = summary.signed_capture
    if capture is not None and capture.datetime_original is not None:
        original = capture.datetime_original
        offset = capture.offset_time_original
        if ":" in original[:10] and offset is not None:  # EXIF form
            day, clock = original.split(" ")
            original = f"{day.replace(':', '-')}T{clock}{offset}"
        elif offset is not None and _own_zone(original) not in (None, offset):
            # A time with its own zone and an OffsetTimeOriginal that disagrees: neither is
            # trusted (ADR-0017 section 3, B-061).
            return texts
        texts.append(original)
    return texts


def _own_zone(text: str) -> str | None:
    """The `+HH:MM` zone written in an ISO time (`Z` as `+00:00`), or None if it has none."""
    match = re.search(r"(Z|[+-][0-9]{2}:[0-9]{2})$", text)
    if match is None or "T" not in text:
        return None
    return "+00:00" if match.group(1) == "Z" else match.group(1)


def signed_capture_spans(summary: "C2paManifestSummary") -> list[tuple[datetime, datetime]]:
    """The signed capture times of a manifest that carry a valid zone, each as the microsecond
    interval `[floor, ceil]` holding it exactly (ADR-0013 section 4; see `_span`).

    These are the `when` of every `c2pa.created` action and the EXIF assertion's
    `DateTimeOriginal`, the latter combined with `OffsetTimeOriginal` when it is in EXIF form
    (`YYYY:MM:DD HH:MM:SS`); a `DateTimeOriginal` with its own zone that disagrees with
    `OffsetTimeOriginal` is left out (B-061). A time without a zone, with an offset outside
    RFC 3339 (minutes above 59, hours above 23), or that does not parse is left out (never
    raised), in manifest order. A time is what the signing device's clock said, not proof of
    when the picture was taken unless the signer is trusted, and an empty list says nothing
    about the capture time.
    """
    return [span for span in map(_span, _capture_texts(summary)) if span is not None]


def signs_capture_time(summary: "C2paManifestSummary") -> bool:
    """Whether the manifest signs a capture time at all: a `c2pa.created` action with a `when`,
    or an EXIF assertion with a `DateTimeOriginal`, in any form (without a zone, or with zones
    that disagree, B-061, included).

    False means the manifest is silent on the capture time; only then may its signature time
    stand in for it (ADR-0030 section 6, `gates.intake`). True says nothing about whether the
    time is usable for a claim (`signed_capture_spans` decides that).
    """
    if any(a.action == "c2pa.created" and a.when is not None for a in summary.actions):
        return True
    capture = summary.signed_capture
    return capture is not None and capture.datetime_original is not None


def all_capture_spans(summary: "C2paManifestSummary") -> list[tuple[datetime, datetime]] | None:
    """`signed_capture_spans` when every capture time the manifest signs is usable (a valid
    RFC 3339 zone, parsed; a `DateTimeOriginal` that agrees with `OffsetTimeOriginal`), else None:
    a signed time left out could lie anywhere, so a rule that needs *every* signed time
    (ADR-0030 section 12, wording R-11b: a record contradicts a claim only when all its signed
    times lie outside it) cannot use the others alone. Empty when the manifest signs none."""
    signed = sum(1 for a in summary.actions if a.action == "c2pa.created" and a.when is not None)
    capture = summary.signed_capture
    signed += int(capture is not None and capture.datetime_original is not None)
    spans = signed_capture_spans(summary)
    return spans if len(spans) == signed else None


def signature_span(summary: "C2paManifestSummary") -> tuple[datetime, datetime] | None:
    """The manifest's signature time (`signature_time`, the time the signer put on the claim
    signature) as the microsecond interval `[floor, ceil]` that holds it exactly (`_span`), or
    None when there is none or it has no valid RFC 3339 zone. It is an upper bound of a
    capture's time only for a capture manifest that signs no capture time (ADR-0030 section 6);
    it is the signing device's clock, not proof of when the picture was taken unless the
    signer is trusted."""
    return None if summary.signature_time is None else _span(summary.signature_time)


def signed_capture_times(summary: "C2paManifestSummary") -> list[datetime]:
    """The signed capture times of `signed_capture_spans`, each truncated to the microsecond
    (its floor); compare with a claim through the spans, which are exact."""
    return [floor for floor, _ in signed_capture_spans(summary)]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two WGS84 points, on a sphere of radius
    `EARTH_RADIUS_M` (ADR-0013 section 4). The sphere is off from the ellipsoid by up to about
    0.5 %, which the claim's radius must absorb; a distance says nothing about whether either
    point is where the picture was taken."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi, dlambda = phi2 - phi1, math.radians(lon2 - lon1)
    h = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(h)))


class C2paManifestSummary(BaseModel):
    """One manifest of a C2PA manifest store: the active one or an ingredient's.

    `relationship` and `parent_label` place an ingredient manifest in the store: it is an
    ingredient of the manifest `parent_label` with that relationship (`parentOf`: an earlier
    version of the picture; `componentOf`: a part placed into it; `inputTo`: an input to a
    process). `failure_codes` are this manifest's own validation failures as the reader sees
    them now: for an ingredient, the results its parent recorded at signing time, corrected by
    the reader's own deltas. `ingredients_without_manifest` lists the relationships of this
    manifest's ingredients that carry no manifest (plain files), and `ingredient_failure_codes`
    the failures this manifest recorded for them when it was signed (B-066, ADR-0017 section 2).
    The signer fields are text from the certificate, not a verified identity unless the store is
    `Trusted`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: C2paLabel
    relationship: Literal["active"] | Relationship
    parent_label: C2paLabel | None
    failure_codes: Annotated[list[C2paCode], Field(max_length=MAX_ACTIONS)]
    claim_generator: C2paText | None
    signer_issuer: C2paText | None
    signer_common_name: C2paText | None
    signature_time: IsoTime | None
    actions: Annotated[list[C2paAction], Field(max_length=MAX_ACTIONS)]
    signed_capture: C2paSignedCapture | None
    ingredients_without_manifest: Annotated[list[Relationship], Field(max_length=MAX_INGREDIENTS)]
    ingredient_failure_codes: Annotated[list[C2paCode], Field(max_length=MAX_ACTIONS)] = []


class C2paResult(BaseModel):
    """The C2PA manifest store of one subject file, read and validated offline (M2-03).

    `validation_state` is the SDK's verdict on the store: `Trusted` (valid, and the signer
    chains to the bundled C2PA Trust List), `Valid` (intact, signer not trusted: anyone can make
    such a manifest), `Invalid` (broken signature or binding, a signing certificate that
    expired without a trusted time stamp (validity is checked at reading time, so this state
    can change for an unchanged file; seen in M2-08), or a store the SDK could not
    parse, then `read_error` is set), None (no store, or a remote manifest that was not
    fetched). The SDK derives it from the active manifest and its own ingredient deltas only: a
    `Trusted` store can hold an ingredient whose signer is untrusted (the parent recorded the
    failure when signing), so the health of a provenance chain comes from each summary's own
    `failure_codes`. `failure_codes` here is the union of every summarised manifest's failures
    and the reader's deltas. The result depends on the file, the trust lists
    (`trust_list_sha256`) **and the date**: a certificate that expires later, without a trusted
    timestamp, turns `Trusted` into something less. `dropped` counts manifest strings refused
    by a pattern; `truncated` marks a result cut at a limit. Either means the summary may be
    incomplete.

    A missing manifest proves nothing: most files have none, and stripping one is easy.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    present: bool
    embedded: bool | None
    remote_url: C2paText | None
    validation_state: ValidationState | None
    failure_codes: Annotated[list[C2paCode], Field(max_length=MAX_ACTIONS)]
    read_error: C2paText | None
    active: C2paManifestSummary | None
    ingredients: Annotated[list[C2paManifestSummary], Field(max_length=MAX_MANIFESTS - 1)]
    source_types: Annotated[list[SourceType], Field(max_length=MAX_ACTIONS)]
    dropped: Annotated[int, Field(strict=True, ge=0)]
    sdk_version: Annotated[str, Field(pattern=r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$")]
    trust_list_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    truncated: bool


# JPEG fingerprint (M2-04): bounds of what a JPEG's segment layout can put into `intake.json`.
MAX_SEGMENTS = 1000  # segments up to and including the first SOS

JpegHint = Literal[
    "IJG_STANDARD_TABLES",
    "NON_STANDARD_TABLES",
    "NO_EXIF",
    "PHOTOSHOP_IRB",
    "ADOBE_APP14",
    "C2PA_JUMBF",
    "TRAILING_DATA",
    "MPF_MULTI_IMAGE",
]
JpegIdent = Literal[
    "JFIF",
    "Exif",
    "XMP",
    "ExtendedXMP",
    "ICC_PROFILE",
    "MPF",
    "Photoshop 3.0",
    "Adobe",
    "JUMBF",
]
# Fixed messages `irr_common.jpegfp` may report; never text from the file (a closed set, not a
# free string, so no file bytes can reach `intake.md`; M2-04, approved by the maintainer).
JpegParseError = Literal[
    "file ends inside the marker segments",
    "expected a marker",
    "SOI marker inside the file",
    "segment length below 2",
    "segment length runs past the end of the file",
    "more than 1000 segments before the first SOS",  # MAX_SEGMENTS
    "EOI before the first SOS",
    "malformed DQT segment",
    "malformed SOF segment",
    "malformed DRI segment",
    "no EOI marker after the first SOS",
    "more than 10000 standalone markers before the first SOS",  # jpegfp.MAX_MARKERS
    "more than 10000 markers after the first SOS",  # jpegfp.MAX_MARKERS
]
JpegSubsampling = Literal["4:4:4", "4:2:2", "4:2:0", "4:1:1", "other"]
MARKER_RE = (
    r"^(SOF([0-9]|1[0-5])|APP([0-9]|1[0-5])|JPG([0-9]|1[0-3])?"
    r"|DHT|DAC|DQT|DNL|DRI|DHP|EXP|COM|SOS|RES[0-9A-F]{2})$"
)
U16 = Annotated[int, Field(strict=True, ge=0, le=0xFFFF)]


class JpegSegment(BaseModel):
    """One marker segment after SOI up to and including the first SOS, in file order
    (`irr_common.jpegfp`). Standalone markers (TEM, RST0-7) and fill bytes are not listed;
    parsing stops at `MAX_SEGMENTS`.

    `length` is the segment's 2-byte length field (it counts itself, not the marker).
    `ident` names a known APPn payload by its leading signature (`JUMBF`: an APP11 JPEG XT box
    of type `jumb`). A signature says what the segment calls itself, not that its contents are
    well-formed or genuine.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    marker: Annotated[str, Field(pattern=MARKER_RE)]
    length: U16
    ident: JpegIdent | None


class QuantTable(BaseModel):
    """One quantisation table in effect at the first SOS (the last definition of its `id`).

    `values` are the 64 entries in zigzag order as stored. `ijg_quality` is the IJG quality
    (1-100) whose scaled Annex K table (luminance for the luma component's table, chrominance
    for the others) is nearest by sum of absolute differences; `ijg_exact` when it matches
    exactly. The nearest quality of a non-standard table is a rough comparison, not the
    setting the encoder used.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[int, Field(strict=True, ge=0, le=3)]
    precision: Annotated[int, Field(strict=True, ge=0, le=1)]  # 0: 8-bit, 1: 16-bit entries
    values: Annotated[list[U16], Field(min_length=64, max_length=64)]
    ijg_quality: Annotated[int, Field(strict=True, ge=1, le=100)] | None
    ijg_exact: bool


class JpegFingerprint(BaseModel):
    """How a JPEG was encoded, read from its bytes (`irr_common.jpegfp`, M2-04).

    `segments` and `quant_tables` describe the file up to its first SOS; `sof` names the frame
    type ("SOF0" baseline, "SOF2" progressive, ...); `subsampling` is None for a one-component
    (greyscale) image; `estimated_quality` is the luminance table's `ijg_quality`;
    `trailing_bytes` counts the bytes after the first image's EOI (an MPF file stores its
    further images there). `hints` are descriptive (see `irr_common.jpegfp.HINT_MEANINGS`): no
    hint is evidence of editing or of authenticity on its own. With `parse_error` set the
    fields hold what was read before the error. `is_jpeg` False (no SOI marker) leaves every
    other field empty.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    is_jpeg: bool
    segments: Annotated[list[JpegSegment], Field(max_length=MAX_SEGMENTS)]
    sof: Annotated[str, Field(pattern=r"^SOF([0-9]|1[0-5])$")] | None
    width: U16 | None
    height: U16 | None
    subsampling: JpegSubsampling | None
    quant_tables: Annotated[list[QuantTable], Field(max_length=4)]
    estimated_quality: Annotated[int, Field(strict=True, ge=1, le=100)] | None
    restart_interval: U16 | None
    trailing_bytes: Annotated[int, Field(strict=True, ge=0)]
    hints: list[JpegHint]
    parse_error: JpegParseError | None


# Keyframes of a video subject (M2-05, `keyframes.py`).
MAX_KEYFRAMES = 400  # also the most scene-change candidates read from pass 1
MAX_CREATION_TIME_CHARS = 100
CODEC_RE = r"^[a-z0-9_]{1,32}$"  # an ffmpeg codec name, e.g. "h264"
FFMPEG_VERSION_RE = r"^[A-Za-z0-9._+~-]{1,64}$"  # e.g. "6.1.1-3ubuntu5"


def _max_creation_time_chars(value: UntrustedText) -> UntrustedText:
    if len(value.text) > MAX_CREATION_TIME_CHARS:
        raise ValueError(f"text longer than {MAX_CREATION_TIME_CHARS} characters")
    return value


class VideoInfo(BaseModel):
    """The first video stream of a subject file as ffprobe reports it (M2-05).

    `width` and `height` are as displayed, after `rotation` (degrees clockwise, from the display
    matrix or the older `rotate` tag) is applied, like `ImageInfo`; keyframes are extracted
    turned the same way. `fps` is the average frame rate, None when the container gives none.
    `creation_time` is the container tag as written: anyone can set it, so it is not evidence
    of when the video was made. `ffmpeg_version` names the build that decoded the frames; frame
    bytes and hashes are reproducible with the same build only.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    duration_s: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    width: Annotated[int, Field(strict=True, ge=1)]
    height: Annotated[int, Field(strict=True, ge=1)]
    codec: Annotated[str, Field(pattern=CODEC_RE)]
    fps: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None
    rotation: Annotated[int, Field(strict=True, ge=0, lt=360)]
    creation_time: Annotated[UntrustedText, AfterValidator(_max_creation_time_chars)] | None
    ffmpeg_version: Annotated[str, Field(pattern=FFMPEG_VERSION_RE)]


class Keyframe(BaseModel):
    """One still frame kept from a video (PNG inside the run, M2-05).

    `pts_s` is the frame's presentation time in seconds from the start of the stream, rounded to
    3 decimals: exact for `first` and `scene` frames; for `change` and `fill` frames the
    time of the sharpest motion-pass sample within 0.5 s of the planned time (within one
    frame). `reason` says why the frame was taken: `first` is frame 0, `scene` a scene score
    above the threshold, `change` a view that has drifted by most of the frame along a pan
    (M4-15), `fill` an evenly placed sample of a video with few scene changes. A keyframe is
    a sample: it says what the video shows at that time, nothing about the frames between
    keyframes.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    index: Annotated[int, Field(strict=True, ge=0)]
    path: RunRelativePath  # e.g. intake/keyframes/<sha8>/kf-0003.png
    pts_s: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    sha256: Sha256Hex
    phash: HexHash64
    dhash: HexHash64
    reason: Literal["first", "scene", "fill", "change"]


class KeyframesResult(BaseModel):
    """The keyframes of one video subject file, in time order (`keyframes.py`, M2-05).

    `dropped_duplicates` counts extracted frames that were within the pHash distance of an
    earlier kept frame. `capped` is true when frames were left out for a limit: more scene
    changes than were read, candidates thinned before extraction, or more distinct frames than
    `max_frames`. A scene missing from `frames` was not checked; it was not found to be absent.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    video: VideoInfo
    frames: Annotated[list[Keyframe], Field(max_length=MAX_KEYFRAMES)]
    dropped_duplicates: Annotated[int, Field(strict=True, ge=0)]
    capped: bool


# Intake of a run's subject files (M2-06, `intake.py`).
MediaType = Literal[
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/tiff",
    "image/heif",
    "image/avif",
    "video/mp4",
    "video/quicktime",
    "video/webm",
]
# Fixed messages `intake.py` may add to a record; never text from the file.
IntakeNote = Literal[
    "pixels not decoded: HEIF needs a plugin",
    "pixels not decoded: this Pillow build does not decode AVIF",
    "keyframes skipped (--no-keyframes)",
    "keyframes capped: some candidate frames were not kept",
    "thumbnail made from the first keyframe",
]
EXIFTOOL_VERSION_RE = r"^[0-9]{1,4}\.[0-9]{1,4}$"
C2PA_SDK_VERSION_RE = r"^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$"


class ToolVersions(BaseModel):
    """What measured the files: tool versions and the hashes of the rule data used (ADR-0013
    section 8).

    `exiftool` is None when exiftool was not on PATH (metadata then came from Pillow);
    `ffmpeg` is None when no keyframes were extracted. `trust_list_sha256` is the hash of the
    C2PA trust anchors `read_c2pa` used, `ai_rules_sha256` that of `data/ai-metadata.json`, and
    `source_types_sha256` that of `data/c2pa/source-types.json` (ADR-0022; None only in records
    made before M4-08, which give no tags). The gate predicates (M2-07) yield no tags from a
    record made with other lists, rules or source-type sets than the installed ones. Versions
    say which build produced the record, nothing about the file.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    exiftool: Annotated[str, Field(pattern=EXIFTOOL_VERSION_RE)] | None
    ffmpeg: Annotated[str, Field(pattern=FFMPEG_VERSION_RE)] | None
    c2pa_sdk: Annotated[str, Field(pattern=C2PA_SDK_VERSION_RE)]
    trust_list_sha256: Sha256Hex
    ai_rules_sha256: Sha256Hex
    source_types_sha256: Sha256Hex | None = None


class IntakeFile(BaseModel):
    """Everything intake measured in one subject file (cite it as `/result/files/<i>`).

    `path` and `sha256` name the copy in `input/` that `board.py init` recorded. `media_type`
    is sniffed from the first bytes, never taken from the file name. `image` is None for video
    and for images whose pixels were not decoded (HEIF, AVIF without decoder support; `notes`
    says which). `thumbnail` is a JPEG for people to look at (for a video: of its first
    keyframe), not for measurements. `jpeg` is set for JPEG files only. `keyframes` is the
    run-relative path of the video's `irr.keyframes/1` envelope, None for images and when
    keyframes were skipped. `notes` are fixed messages from the code.

    A record says what the file contains and declares. Metadata can be written by anyone, a
    missing manifest says nothing about authenticity, and an untrusted manifest is not
    evidence of its claims.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    bytes: Annotated[int, Field(strict=True, ge=0)]
    media_type: MediaType
    image: ImageInfo | None
    thumbnail: RunRelativePath | None
    metadata: MetadataResult
    c2pa: C2paResult
    jpeg: JpegFingerprint | None
    keyframes: RunRelativePath | None
    keyframe_count: Annotated[int, Field(strict=True, ge=0, le=MAX_KEYFRAMES)] | None
    notes: list[IntakeNote]

    @model_validator(mode="after")
    def _consistent(self) -> "IntakeFile":
        # A record the predicates read (ADR-0013 section 5) must not mix the parts of
        # different media types.
        if (self.jpeg is not None) != (self.media_type == "image/jpeg"):
            raise ValueError("jpeg is set for JPEG files and only for them")
        if (self.keyframes is None) != (self.keyframe_count is None):
            raise ValueError("keyframes and keyframe_count are set together")
        is_video = self.media_type.startswith("video/")
        if is_video and self.image is not None:
            raise ValueError("a video has no image info")
        if not is_video and self.keyframes is not None:
            raise ValueError("only a video has keyframes")
        return self


class IntakeResult(BaseModel):
    """The intake of a run (`irr.intake/1`): one record per measured subject file, in the
    board's subject order, and what measured them.

    Intake measures; it ranks and decides nothing. A file missing from `files` was not
    measured (`--file` restricts the files), not found to be clean.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    files: Annotated[list[IntakeFile], Field(min_length=1)]
    tools: ToolVersions

    @model_validator(mode="after")
    def _one_trust_list(self) -> "IntakeResult":
        if any(f.c2pa.trust_list_sha256 != self.tools.trust_list_sha256 for f in self.files):
            raise ValueError("every file must be read against tools.trust_list_sha256")
        return self
