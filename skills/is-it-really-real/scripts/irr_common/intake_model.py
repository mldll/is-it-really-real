"""Result models shared by intake (`intake.py`, `keyframes.py`) and its gate predicates.

Imports pydantic, the standard library and the pydantic-only modules `irr_common.envelope` and
`irr_common.untrusted`, so `board.py` can load these models through the gate predicates without
Pillow or numpy (`tests/test_irr_common_imports.py`). The models describe what a file contains;
they say nothing about whether the content is genuine.
"""

from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from irr_common.envelope import UntrustedText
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


class C2paManifestSummary(BaseModel):
    """One manifest of a C2PA manifest store: the active one or an ingredient's.

    `relationship` and `parent_label` place an ingredient manifest in the store: it is an
    ingredient of the manifest `parent_label` with that relationship (`parentOf`: an earlier
    version of the picture; `componentOf`: a part placed into it; `inputTo`: an input to a
    process). `failure_codes` are this manifest's own validation failures as the reader sees
    them now: for an ingredient, the results its parent recorded at signing time, corrected by
    the reader's own deltas. `ingredients_without_manifest` lists the relationships of this
    manifest's ingredients that carry no manifest (plain files). The signer fields are text
    from the certificate, not a verified identity unless the store is `Trusted`.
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


class C2paResult(BaseModel):
    """The C2PA manifest store of one subject file, read and validated offline (M2-03).

    `validation_state` is the SDK's verdict on the store: `Trusted` (valid, and the signer
    chains to the bundled C2PA Trust List), `Valid` (intact, signer not trusted: anyone can make
    such a manifest), `Invalid` (broken signature or binding, or a store the SDK could not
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
