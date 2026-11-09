"""Result models of `aigen.py` (`irr.aigen/1`, task M4-04; ADR-0021 sections 1, 2 and 6) and the
watermark rule table (`data/ai-watermarks.json`, `irr.ai-watermarks/1`).

Pydantic and `irr_common.envelope` only, so `board.py` loads them through the predicate without
numpy, OpenCV or Pillow. A watermark check records the bits the U channel carries by the open
`dwtDct` rule and their distance to one known payload: a match says the picture carries that
payload (anyone can embed it in any picture with the open encoder); no match says nothing about
whether the picture is real, since recompression, resizing and most generators leave none.
"""

import hashlib
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import InputRef, RunRelativePath, Sha256Hex

SCHEMA = "irr.aigen/1"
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


class WatermarkSource(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    url: Annotated[str, Field(pattern=r"^https://\S+$")]
    read: Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]
    note: str


class WatermarkRule(BaseModel):
    """One known payload: which generator's reference code embeds it, how, and how many bit
    errors still count as a match (provisional, ADR-0021 section 6)."""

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
