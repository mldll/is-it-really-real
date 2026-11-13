"""Result models of `aigen.py` (`irr.aigen/1`, task M4-04; ADR-0021 sections 1, 2 and 6), the
watermark rule table (`data/ai-watermarks.json`, `irr.ai-watermarks/1`), and the detector plugin
manifest (`irr.detector-plugin/1`) and results (`irr.detectors/1`, task M4-05; ADR-0021 section 7).

Pydantic and `irr_common.envelope` only, so `board.py` loads them through the predicate without
numpy, OpenCV or Pillow. A watermark check records the bits the U channel carries by the open
`dwtDct` rule and their distance to one known payload: a match says the picture carries that
payload (anyone can embed it in any picture with the open encoder); no match says nothing about
whether the picture is real, since recompression, resizing and most generators leave none.

A detector plugin's score is what a program the person installed printed for a metadata-free
copy of the picture: its own reading, uncalibrated by the skill, of how likely the picture is
generated. It is capped `detector` evidence for `H:ai_generated` only; a low score says nothing
about whether the picture is real.
"""

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from irr_common.envelope import InputRef, RunRelativePath, Sha256Hex, UntrustedText

SCHEMA = "irr.aigen/1"
DETECTORS_SCHEMA = "irr.detectors/1"
PLUGIN_SCHEMA = "irr.detector-plugin/1"
RULES_SCHEMA = "irr.ai-watermarks/1"
RULES_PATH = Path(__file__).resolve().parents[2] / "data" / "ai-watermarks.json"
MAX_PICTURES = 64  # a video's keyframes at most (keyframes.py caps them lower)
MAX_RULES = 32
RULE_ID = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
BITS = r"^[01]{8,256}$"
NOTE = (
    "no watermark found says nothing about whether the picture is real: recompression, "
    "resizing and most generators leave none"
)
DETECTOR_NOTE = (
    "a plugin score is capped detector evidence (family ai-detector:<name>) for H:ai_generated "
    "only, never a gate; a low score says nothing about whether the picture is real"
)


class WatermarkSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: Annotated[str, Field(pattern=r"^https://\S+$")]
    read: Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
    note: str


class WatermarkRule(BaseModel):
    """One known payload: which generator's reference code embeds it, how, and how many bit
    errors still count as a match (ADR-0021 section 6; the SDXL and FLUX limits measured on real
    outputs in M4-06, the SD v1 limit on real files only)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=RULE_ID)]
    generator: Annotated[str, Field(min_length=1, max_length=100)]
    method: Literal["dwtDct"]
    payload: Annotated[str, Field(pattern=BITS)]  # MSB first
    max_bit_errors: Annotated[int, Field(ge=0)]
    source: WatermarkSource
    licence: Annotated[str, Field(min_length=1, max_length=200)]


class WatermarkRules(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Literal["irr.ai-watermarks/1"] = Field(alias="schema")
    version: int
    checked: str
    rules: Annotated[list[WatermarkRule], Field(min_length=1, max_length=MAX_RULES)]


def load_rules(path: Path | None = None) -> WatermarkRules:
    """The installed rule table (`RULES_PATH` when `path` is None), rules in id order. A missing
    or invalid table is a broken install (RuntimeError)."""
    path = RULES_PATH if path is None else path
    try:
        table = WatermarkRules.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as err:
        raise RuntimeError(f"broken skill install: {path}: {err}") from err
    ids = [r.id for r in table.rules]
    if ids != sorted(ids) or len(set(ids)) != len(ids):
        raise RuntimeError(f"broken skill install: {path}: rule ids must be unique and sorted")
    return table


def rules_sha256(path: Path | None = None) -> str:
    """sha256 of the rule table's bytes (`RULES_PATH` when `path` is None), the value a record
    carries in `tools.watermark_rules_sha256` (another table gives no tags, ADR-0013 section 8)."""
    path = RULES_PATH if path is None else path
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as err:
        raise RuntimeError(f"broken skill install: {path}: {err}") from err


class WatermarkCheck(BaseModel):
    """One rule checked on one picture.

    `status` `ok`: the bits were decoded (`decoded`, hex MSB first, left-padded to whole
    nibbles), `bit_errors` is their Hamming distance to the payload and `matched` says it is at
    most `max_bit_errors`. `order` says which channel order gave the fewer bit errors: `bgr`
    (the stored picture as the reference encoder reads it) or `rgb` (red and blue swapped, as
    Diffusers 0.19-0.27 embedded SDXL's payload). `not_applicable`: the picture holds fewer
    than 8 blocks per bit (`reason` says so); nothing was decoded.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: Annotated[str, Field(pattern=RULE_ID)]
    generator: Annotated[str, Field(min_length=1, max_length=100)]
    status: Literal["ok", "not_applicable"]
    reason: Literal["too small"] | None
    bits: Annotated[int, Field(ge=8, le=256)]
    decoded: Annotated[str, Field(pattern=r"^[0-9a-f]{2,64}$")] | None
    bit_errors: Annotated[int, Field(ge=0)] | None
    max_bit_errors: Annotated[int, Field(ge=0)]
    order: Literal["bgr", "rgb"] | None
    matched: bool

    @model_validator(mode="after")
    def _consistent(self) -> "WatermarkCheck":
        """`ok` carries the decoded bits (one hex digit per started nibble), their bit errors
        (at most `bits`) and the order, and `matched` says exactly `bit_errors <=
        max_bit_errors`; `not_applicable` carries none of them and never matches."""
        if self.status == "ok":
            if self.reason is not None or self.decoded is None or self.bit_errors is None:
                raise ValueError("an ok check carries decoded bits and bit errors, no reason")
            if self.order is None or len(self.decoded) != -(-self.bits // 4):
                raise ValueError("an ok check carries its order and one hex digit per nibble")
            if self.bit_errors > self.bits:
                raise ValueError("bit_errors exceeds bits")
            if self.matched != (self.bit_errors <= self.max_bit_errors):
                raise ValueError("matched must say bit_errors <= max_bit_errors")
        elif (self.reason, self.decoded, self.bit_errors, self.order, self.matched) != (
            "too small",
            None,
            None,
            None,
            False,
        ):
            raise ValueError("a not_applicable check is too small and carries no decoded bits")
        return self


class AigenPicture(BaseModel):
    """One picture of the subject (the image, or keyframe `keyframe` of a video) and its
    watermark checks in rule-id order."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    keyframe: Annotated[int, Field(ge=0)] | None
    width: Annotated[int, Field(ge=1)]
    height: Annotated[int, Field(ge=1)]
    watermarks: Annotated[list[WatermarkCheck], Field(max_length=MAX_RULES)]


class AigenTools(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    numpy: str
    opencv: str
    pillow: str
    watermark_rules_sha256: Sha256Hex


class AigenResult(BaseModel):
    """Every picture of one subject file checked for the open generator watermarks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: InputRef
    pictures: Annotated[list[AigenPicture], Field(min_length=1, max_length=MAX_PICTURES)]
    tools: AigenTools


# --- detector plugins (M4-05) ----------------------------------------------------------------

IMAGE_PLACEHOLDER = "{image}"
DETECTOR_NAME = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
DETECTOR_NAME_MAX = 40
PLUGIN_VERSION = r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,39}$"
MAX_DETECTORS = 8
MAX_ARGV = 64
MAX_ARG_CHARS = 4096
MAX_TIMEOUT_S = 600
LABEL_MAX = 40  # characters of a plugin's `label` and `version`
REASON_MAX = 200
AI_DETECTOR_PREFIX = "ai-detector:"


class DetectorPlugin(BaseModel):
    """A detector plugin manifest (`irr.detector-plugin/1`), written by the person who installed
    the detector (`references/detector-plugins.md`), never by the agent.

    `argv` is the command, run without a shell, with exactly one element `{image}` (replaced by
    the path of the picture's metadata-free PNG copy); its first element is the program. `network`
    must be `false`: online detectors are not supported (ADR-0021 section 7). A valid manifest
    says what the person declares the command does; the skill cannot check that it stays local.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_: Literal["irr.detector-plugin/1"] = Field(alias="schema")
    name: Annotated[str, Field(max_length=DETECTOR_NAME_MAX, pattern=DETECTOR_NAME)]
    version: Annotated[str, Field(pattern=PLUGIN_VERSION)]
    argv: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=MAX_ARG_CHARS)]],
        Field(min_length=2, max_length=MAX_ARGV),
    ]
    timeout_s: Annotated[int, Field(strict=True, ge=1, le=MAX_TIMEOUT_S)]
    network: Literal[False]
    model_sha256: Sha256Hex | None = None

    @field_validator("network", mode="before")
    @classmethod
    def _a_boolean(cls, value: object) -> object:
        """`network` is the JSON boolean false: `0` or `"false"` is not a declaration."""
        if not isinstance(value, bool):
            raise ValueError("network must be the boolean false")
        return value

    @model_validator(mode="after")
    def _one_image(self) -> "DetectorPlugin":
        """Exactly one whole `{image}` element, not the program; no other element mentions it
        and none holds a NUL character."""
        if self.argv.count(IMAGE_PLACEHOLDER) != 1 or self.argv[0] == IMAGE_PLACEHOLDER:
            raise ValueError("argv needs exactly one whole element {image}, after the program")
        if any(IMAGE_PLACEHOLDER in a and a != IMAGE_PLACEHOLDER for a in self.argv):
            raise ValueError("{image} must be a whole element of argv")
        if any("\x00" in a for a in self.argv):
            raise ValueError("argv elements may not contain NUL characters")
        return self

    @property
    def family(self) -> str:
        """The board family of this plugin's evidence, `ai-detector:<name>`."""
        return AI_DETECTOR_PREFIX + self.name


class DetectorResult(BaseModel):
    """One plugin run on one picture.

    `status` `ok`: the plugin exited 0 and printed one JSON object with `score` in [0, 1], its
    own uncalibrated reading of how likely the picture is generated; `label` and
    `reported_version` are what it printed (untrusted, hidden characters removed). `failed`:
    it did not (`reason` says why: an exit code, a timeout, output of another shape); no score.
    `manifest_sha256`, `plugin_version` (from the manifest), `model_sha256` (as the manifest
    gives it) and `network` (always false) say which plugin ran; `input` is the PNG copy it read.
    A score is not a probability the skill has checked, and a low one says nothing about
    whether the picture is real.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(max_length=DETECTOR_NAME_MAX, pattern=DETECTOR_NAME)]
    family: str
    manifest_sha256: Sha256Hex
    plugin_version: Annotated[str, Field(pattern=PLUGIN_VERSION)]
    reported_version: UntrustedText | None
    model_sha256: Sha256Hex | None
    network: Literal[False]
    status: Literal["ok", "failed"]
    reason: Annotated[str, Field(min_length=1, max_length=REASON_MAX)] | None
    score: Annotated[float, Field(ge=0.0, le=1.0, allow_inf_nan=False)] | None
    label: UntrustedText | None
    input: InputRef

    @model_validator(mode="after")
    def _consistent(self) -> "DetectorResult":
        """The family is `ai-detector:<name>`; `ok` has a score and no reason, `failed` a
        reason and no score, label or reported version; plugin text is bounded."""
        if self.family != AI_DETECTOR_PREFIX + self.name:
            raise ValueError("family must be ai-detector:<name>")
        if self.status == "ok":
            if self.score is None or self.reason is not None:
                raise ValueError("an ok result carries a score and no reason")
        elif (self.score, self.label, self.reported_version) != (None, None, None) or (
            self.reason is None
        ):
            raise ValueError("a failed result carries a reason and nothing the plugin printed")
        for text in (self.label, self.reported_version):
            if text is not None and len(text.text) > LABEL_MAX:
                raise ValueError(f"plugin text is limited to {LABEL_MAX} characters")
        return self


class DetectorsPicture(BaseModel):
    """One picture of the subject (the image, or keyframe `keyframe` of a video) and each
    plugin's result on it, in the order the plugins were named."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    keyframe: Annotated[int, Field(ge=0)] | None
    detectors: Annotated[list[DetectorResult], Field(min_length=1, max_length=MAX_DETECTORS)]


class DetectorsResult(BaseModel):
    """Every picture of one subject file run through the named detector plugins
    (`irr.detectors/1`). Cited at `/result/pictures/<i>/detectors/<j>` as `detector` evidence
    of family `ai-detector:<name>` for `H:ai_generated` only (cap 3, aggregate ln 5)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: InputRef
    pictures: Annotated[list[DetectorsPicture], Field(min_length=1, max_length=MAX_PICTURES)]
