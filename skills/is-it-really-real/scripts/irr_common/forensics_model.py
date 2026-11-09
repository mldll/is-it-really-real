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
# Method names as `methods` keys (`_`); board families use `-` (`jpeg-dq`; `copy-move` later).
MethodName = Literal["ela", "noise", "jpeg_dq"]
METHOD_ORDER: tuple[MethodName, ...] = ("ela", "noise", "jpeg_dq")
FAMILY_OF_METHOD: dict[str, str] = {"ela": "ela", "noise": "noise", "jpeg_dq": "jpeg-dq"}
MethodStatus = Literal["ok", "not_applicable", "failed"]
NotApplicableReason = Literal[
    "not a JPEG", "no luminance table", "over 40 Mpx", "smaller than one block"
]
Direction = Literal["high", "low"]  # z-score methods: above or below the rest of the picture
ParamValue = int | float | str | list[int]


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


class DctFrequency(BaseModel):
    """The histogram periodicity of one AC position of the luminance DCT (`jpeg_dq`, global
    reading). `zigzag` is the position's zigzag index (1-15), `step` the luminance table's step
    there, `period` the histogram period in units of that step (rounded to 0.1) and `score` the
    strength of that period (4 significant digits); both None when fewer than 1000 blocks have
    a non-zero value there (undefined). A period near the ratio of two steps is what a second
    compression with another table leaves; it says the file was compressed at least twice, not
    that it was edited."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    zigzag: Annotated[int, Field(strict=True, ge=1, le=63)]
    step: Annotated[int, Field(strict=True, ge=1, le=255)]
    period: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None
    score: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None

    @model_validator(mode="after")
    def _defined_together(self) -> "DctFrequency":
        if (self.period is None) != (self.score is None):
            raise ValueError("period and score are both set or both None")
        return self


class JpegDqSummary(BaseModel):
    """The `jpeg_dq` reading: `frequencies` per AC position, `periodicity` the median score of
    the defined positions (None without any), `periodic` whether it reaches the provisional
    threshold, `blocks` the 8x8 blocks read.

    `periodic` True means "compressed at least twice with different tables", which nearly every
    shared photo is; it points at no area. False does not mean the file was saved once: a
    second save at a lower quality, or a resize, often leaves little periodicity. The method has
    no local reading and gives no regions: JPEG ghosts, the local reading of the M4-02 spec, were
    switched off (ADR-0021 as amended on 2026-11-09; docs/dev/IDEAS.md I-016).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    frequencies: Annotated[list[DctFrequency], Field(max_length=63)]
    periodicity: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None
    periodic: bool
    blocks: Annotated[int, Field(strict=True, ge=0)]


class MethodResult(BaseModel):
    """One method on one picture.

    `status` is `ok` (measured: `summary` is set, `regions` possibly empty, and `map` for every
    method with regions, that is all but `jpeg_dq`), `not_applicable` (`reason` says why;
    nothing was measured) or `failed` (`reason` holds the error; nothing usable was measured).
    `params` are the fixed parameters the method ran with (provisional, measured in M4-06).
    `summary` holds whole-picture statistics, rounded to 4 significant digits: numbers by key
    for `ela` and `noise` (keys listed in `irr_common.forensics`), a `JpegDqSummary` for
    `jpeg_dq`. `map` is the PNG next to the envelope (one pixel per block). No region means no
    block stood out by this measure, not that the picture is unedited.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: MethodStatus
    reason: Annotated[str, Field(min_length=1, max_length=300)] | None
    params: dict[str, ParamValue]
    summary: dict[str, Annotated[float, Field(allow_inf_nan=False)]] | JpegDqSummary | None
    regions: Annotated[list[Region], Field(max_length=MAX_REGIONS)]
    map: InputRef | None

    @model_validator(mode="after")
    def _fields_by_status(self) -> "MethodResult":
        measured = self.status == "ok"
        if measured != (self.summary is not None):
            raise ValueError("summary is set exactly when the status is ok")
        if not measured and self.map is not None:
            raise ValueError("only an ok method has a map")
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

    @model_validator(mode="after")
    def _summary_types(self) -> "ForensicPicture":
        for name, result in self.methods.items():
            if result.summary is None:
                continue
            if (name == "jpeg_dq") != isinstance(result.summary, JpegDqSummary):
                raise ValueError(f"{name}: wrong summary type")
            if name == "jpeg_dq" and (result.regions or result.map is not None):
                raise ValueError("jpeg_dq gives no regions and no map (ADR-0021 as amended)")
            if name != "jpeg_dq" and result.map is None:
                raise ValueError(f"{name}: an ok method of this kind has a map")
        return self


class ForensicsResult(BaseModel):
    """Every picture of one subject with the methods that were asked for, and the versions of
    the decoders and encoders used (pixel results depend on their builds). The record measures
    the subject only; it says where to look, never whether the subject was manipulated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: InputRef
    pictures: Annotated[list[ForensicPicture], Field(min_length=1)]
    tools: dict[str, str]
