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
# `high`/`low`: z-score methods; `differs`: a JPEG ghost other than the picture's dominant one.
Direction = Literal["high", "low", "differs"]
ParamValue = int | float | str | list[int]


class Region(BaseModel):
    """One ranked region: a 4-connected component of blocks whose robust z-score is at least
    `z_min` (`direction: "high"`) or at most `-z_min` (`"low"`), or (`jpeg_dq`, `"differs"`)
    of blocks whose JPEG ghost quality differs from the picture's dominant one, with at least
    `min_blocks` blocks. `x`, `y`, `width`, `height` bound its blocks in stored pixels (before
    EXIF orientation; full-size pixels also when the method ran on a reduced copy), `score` is
    the mean |z| of its blocks (for `jpeg_dq` the mean ghost depth, `irr_common.forensics`),
    `area_fraction` its blocks' share of the picture's whole blocks.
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
    """Whole-picture readings of `jpeg_dq`.

    Global (informational): `frequencies` per AC position, `periodicity` the median score of
    the defined positions (None without any), `periodic` whether it reaches the provisional
    threshold, `blocks` the 8x8 blocks read. `periodic` means "compressed at least twice with
    different tables", which nearly every shared photo is; it does not point at any area.
    Local (JPEG ghosts): `dominant_ghost` the most frequent ghost quality of the defined 16 px
    blocks (None: most blocks show no ghost), `ghost_defined_fraction` the share of blocks that
    are not flat, `ghost_flagged_fraction` the share of defined blocks whose ghost differs from
    the dominant one. Regions come from the local reading only.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    frequencies: Annotated[list[DctFrequency], Field(max_length=63)]
    periodicity: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None
    periodic: bool
    blocks: Annotated[int, Field(strict=True, ge=0)]
    dominant_ghost: Annotated[int, Field(strict=True, ge=1, le=100)] | None
    ghost_defined_fraction: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
    ghost_flagged_fraction: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


class MethodResult(BaseModel):
    """One method on one picture.

    `status` is `ok` (measured: `summary`, `regions` and `map` are set, `regions` possibly
    empty), `not_applicable` (`reason` says why; nothing was measured) or `failed` (`reason`
    holds the error; nothing usable was measured). `params` are the fixed parameters the method
    ran with (provisional, measured in M4-06). `summary` holds whole-picture statistics, rounded
    to 4 significant digits: numbers by key for `ela` and `noise` (keys listed in
    `irr_common.forensics`), a `JpegDqSummary` for `jpeg_dq`. `map` is
    the PNG next to the envelope (one pixel per block). No region means no block stood out by
    this measure, not that the picture is unedited.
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

    @model_validator(mode="after")
    def _summary_types(self) -> "ForensicPicture":
        for name, result in self.methods.items():
            if result.summary is None:
                continue
            if (name == "jpeg_dq") != isinstance(result.summary, JpegDqSummary):
                raise ValueError(f"{name}: wrong summary type")
        return self


class ForensicsResult(BaseModel):
    """Every picture of one subject with the methods that were asked for, and the versions of
    the decoders and encoders used (pixel results depend on their builds). The record measures
    the subject only; it says where to look, never whether the subject was manipulated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    subject: InputRef
    pictures: Annotated[list[ForensicPicture], Field(min_length=1)]
    tools: dict[str, str]
