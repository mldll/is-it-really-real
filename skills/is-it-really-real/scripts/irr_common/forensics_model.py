"""Result models of `forensics.py` (`irr.forensics/1`, task M4-01; ADR-0021 sections 1-5).

Pydantic and the pydantic-only `irr_common.envelope` only. A forensic record measures the
subject (or each keyframe of a video subject) and nothing outside it. Each method reports a
status, whole-picture statistics, at most `MAX_REGIONS` ranked regions and a map PNG. A region is
a place where the picture differs from the rest of itself by that method's measure: a place to
look at, not evidence of manipulation on its own. No field says "manipulated", "fake" or "AI".
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import InputRef, RunRelativePath, Sha256Hex

MAX_REGIONS = 10  # ADR-0021 section 4: at most 10 ranked regions per method
# Method names as `methods` keys (`_`); board families use `-` (`jpeg-dq`, `copy-move`, later).
MethodName = Literal["ela", "noise"]
METHOD_ORDER: tuple[MethodName, ...] = ("ela", "noise")
FAMILY_OF_METHOD: dict[str, str] = {"ela": "ela", "noise": "noise"}
MethodStatus = Literal["ok", "not_applicable", "failed"]
NotApplicableReason = Literal["not a JPEG", "over 40 Mpx", "smaller than one block"]
Direction = Literal["high", "low"]
ParamValue = int | float | str


class Region(BaseModel):
    """One ranked region: a 4-connected component of blocks whose robust z-score is at least
    `z_min` (`direction: "high"`) or at most `-z_min` (`"low"`), with at least `min_blocks`
    blocks. `x`, `y`, `width`, `height` bound its blocks in stored pixels (before EXIF
    orientation; full-size pixels also when the method ran on a reduced copy), `score` is the
    mean |z| of its blocks, `area_fraction` its blocks' share of the picture's whole blocks.
    Rank 1 has the highest score (then the larger area, then the smaller `y`, `x`). A region
    says the block statistics differ from the rest of the same picture there, not why: edges,
    text, exposure, focus and denoising give regions on genuine photos too."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rank: Annotated[int, Field(strict=True, ge=1, le=MAX_REGIONS)]
    x: Annotated[int, Field(strict=True, ge=0)]
    y: Annotated[int, Field(strict=True, ge=0)]
    width: Annotated[int, Field(strict=True, ge=1)]
    height: Annotated[int, Field(strict=True, ge=1)]
    score: Annotated[float, Field(ge=0, allow_inf_nan=False)]
    area_fraction: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]
    direction: Direction


class MethodResult(BaseModel):
    """One method on one picture.

    `status` is `ok` (measured: `summary`, `regions` and `map` are set, `regions` possibly
    empty), `not_applicable` (`reason` says why; nothing was measured) or `failed` (`reason`
    holds the error; nothing usable was measured). `params` are the fixed parameters the method
    ran with (provisional, measured in M4-06). `summary` holds whole-picture statistics, rounded
    to 4 significant digits; its keys are listed per method in `irr_common.forensics`. `map` is
    the PNG next to the envelope (one pixel per block). No region means no block stood out by
    this measure, not that the picture is unedited.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: MethodStatus
    reason: Annotated[str, Field(min_length=1, max_length=300)] | None
    params: dict[str, ParamValue]
    summary: dict[str, Annotated[float, Field(allow_inf_nan=False)]] | None
    regions: Annotated[list[Region], Field(max_length=MAX_REGIONS)]
    map: InputRef | None

    @model_validator(mode="after")
    def _fields_by_status(self) -> "MethodResult":
        measured = self.status == "ok"
        if measured != (self.summary is not None and self.map is not None):
            raise ValueError("summary and map are set exactly when the status is ok")
        if (self.reason is None) != measured:
            raise ValueError("reason is set exactly when the status is not ok")
        if not measured and self.regions:
            raise ValueError("only an ok method has regions")
        if [r.rank for r in self.regions] != list(range(1, len(self.regions) + 1)):
            raise ValueError("regions are ranked 1, 2, ... in order")
        return self


class ForensicPicture(BaseModel):
    """One analysed picture: the subject image (`keyframe` None) or keyframe `keyframe` of a
    video subject (`path` its PNG). `width` and `height` are the stored pixel size
    (`coordinates: "stored"`, before EXIF orientation), the frame every region is given in."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    keyframe: Annotated[int, Field(strict=True, ge=0)] | None
    width: Annotated[int, Field(strict=True, ge=1)]
    height: Annotated[int, Field(strict=True, ge=1)]
    coordinates: Literal["stored"]
    methods: dict[MethodName, MethodResult]


class ForensicsResult(BaseModel):
    """Every picture of one subject with the methods that were asked for, and the versions of
    the decoders and encoders used (pixel results depend on their builds). The record measures
    the subject only; it says where to look, never whether the subject was manipulated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: InputRef
    pictures: Annotated[list[ForensicPicture], Field(min_length=1)]
    tools: dict[str, str]
