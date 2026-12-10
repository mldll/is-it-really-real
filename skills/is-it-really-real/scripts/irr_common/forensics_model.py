"""Result models of `forensics.py` (`irr.forensics/1`, tasks M4-01 to M4-03; ADR-0021 sections
1-5).

Pydantic and the pydantic-only `irr_common.envelope` only. A forensic record measures the
subject (or each keyframe of a video subject) and nothing outside it. Each method reports a
status, whole-picture statistics, at most `MAX_REGIONS` ranked regions and a map PNG. A region is
a place where the picture differs from the rest of itself by that method's measure: a place to
look at, not evidence of manipulation on its own. No field says "manipulated", "fake" or "AI".
"""

import itertools
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import InputRef, RunRelativePath, Sha256Hex

MAX_REGIONS = 10  # ADR-0021 section 4: at most 10 ranked regions per method
MAX_PAIRS = 5  # copy_move: at most 5 transforms, two region rows each
# copy_move boxes bound the inliers' keypoint centres, so they lie inside the copied area by
# about a descriptor radius (B-168). The record keeps no keypoint sizes, so the evidence image
# grows each box by this margin (analysed pixels; divided by the summary's `scale` for full-size
# pixels) on every side. Measured on the M4-03 fixture: a 120 px block at (400, 300) gives the
# box (411, 309, 101, 102), inset by 11, 9, 8 and 9 px; 12 px covers the block on every side.
# A grown box shows where the matching area may extend, not where a copy was made.
COPY_MOVE_BOX_MARGIN_PX = 12
# Method names as `methods` keys (`_`); board families use `-` (`jpeg-dq`, `copy-move`).
MethodName = Literal["ela", "noise", "jpeg_dq", "copy_move"]
METHOD_ORDER: tuple[MethodName, ...] = ("ela", "noise", "jpeg_dq", "copy_move")
FAMILY_OF_METHOD: dict[str, str] = {
    "ela": "ela", "noise": "noise", "jpeg_dq": "jpeg-dq", "copy_move": "copy-move"
}  # fmt: skip
MethodStatus = Literal["ok", "not_applicable", "failed"]
NotApplicableReason = Literal[
    "not a JPEG", "no luminance table", "over 40 Mpx", "smaller than one block"
]
# z-score methods: above or below the rest of the picture; copy_move: an end of a pair
Direction = Literal["high", "low", "source", "target"]
ParamValue = int | float | str | list[int]


class Region(BaseModel):
    """One ranked region.

    `ela` and `noise`: a 4-connected component of blocks whose robust z-score is at least
    `z_min` (`direction: "high"`) or at most `-z_min` (`"low"`), with at least `min_blocks`
    blocks; `score` is the mean |z| of its blocks, `area_fraction` its blocks' share of the
    picture's whole blocks. Rank 1 has the highest score (then the larger area, then the
    smaller `y`, `x`). Such a region says the block statistics differ from the rest of the
    same picture there, not why: edges, text, exposure, focus and denoising give regions on
    genuine photos too.

    `copy_move`: one end of a pair (`direction: "source"` or `"target"`; two rows per pair with
    the pair's rank, source first); `score` is the pair's inliers, `area_fraction` the box's
    share of the picture's pixels. It says the two areas match each other, not which one is
    the original or that either was copied: repeated objects and textures match too.

    `x`, `y`, `width`, `height` are in stored pixels (before EXIF orientation; full-size pixels
    also when the method ran on a reduced copy)."""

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
    the defined positions (None without any), `periodic` whether it reaches the threshold
    (measured in M4-06), `blocks` the 8x8 blocks read.

    `periodic` True means "compressed at least twice with different tables", which nearly every
    shared photo is; it points at no area. False does not mean the file was saved once: a
    second save at a lower quality, or a resize, often leaves little periodicity. The method has
    no local reading and gives no regions: JPEG ghosts, the local reading of the M4-02 spec, were
    switched off (ADR-0021 as amended on 2026-11-09; a redesign is parked as ideas).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    frequencies: Annotated[list[DctFrequency], Field(max_length=63)]
    periodicity: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None
    periodic: bool
    blocks: Annotated[int, Field(strict=True, ge=0)]


class PairBox(BaseModel):
    """A bounding box in full-size stored pixels."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    x: Annotated[int, Field(strict=True, ge=0)]
    y: Annotated[int, Field(strict=True, ge=0)]
    width: Annotated[int, Field(strict=True, ge=1)]
    height: Annotated[int, Field(strict=True, ge=1)]


class CopyMovePair(BaseModel):
    """Two areas of one picture that match under one similarity transform (`copy_move`).

    `source` and `target` bound the inliers' keypoints of each end, in full-size stored pixels;
    `target ~ scale * R(rotation_deg) * source + t`. By the canonical orientation `scale` is at
    least 0.99, and at a scale in [0.99, 1.01] the larger component of `translation` is
    positive (the target lies right of or below the source along the main direction of the
    move). `rotation_deg` is counter-clockwise positive as displayed (y down); `translation` is
    the shift of the inliers' centroid from source to target (full-size pixels). `correlation`
    is the zero-mean normalised correlation of the warped source with the target inside the
    target inliers' convex hull, `verified` whether it reached 0.8 (before rounding). Numbers
    are rounded to 4 significant digits.

    The method cannot tell which area is the original: "source" and "target" only name the two
    ends of the transform. A pair says two areas match, not that one was copied: repeated
    objects and textures (windows, tiles, crowds, text) and symmetric scenes give verified pairs
    on genuine photos."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rank: Annotated[int, Field(strict=True, ge=1, le=MAX_PAIRS)]
    source: PairBox
    target: PairBox
    inliers: Annotated[int, Field(strict=True, ge=8)]  # the method's minimum (M4-03)
    scale: Annotated[float, Field(ge=0.99, le=2, allow_inf_nan=False)]
    rotation_deg: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    translation: tuple[
        Annotated[float, Field(allow_inf_nan=False)], Annotated[float, Field(allow_inf_nan=False)]
    ]
    correlation: Annotated[float, Field(ge=-1, le=1, allow_inf_nan=False)]
    verified: bool


class CopyMoveSummary(BaseModel):
    """The `copy_move` reading: `pairs` ranked by `verified`, then inliers, then correlation;
    `keypoints` SIFT found, `matches` the g2NN keypoint pairs kept (at least 32 px apart),
    `scale` the analysed scale (below 1 when the longer side exceeded 2048 px and the picture
    was area-reduced). No pair does not say the picture is unedited: areas without texture
    (sky, walls) are copied without being seen, and a picture with few keypoints (a flat one)
    has none."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    pairs: Annotated[list[CopyMovePair], Field(max_length=MAX_PAIRS)]
    keypoints: Annotated[int, Field(strict=True, ge=0)]
    matches: Annotated[int, Field(strict=True, ge=0)]
    scale: Annotated[float, Field(gt=0, le=1, allow_inf_nan=False)]

    @model_validator(mode="after")
    def _ranked(self) -> "CopyMoveSummary":
        if [p.rank for p in self.pairs] != list(range(1, len(self.pairs) + 1)):
            raise ValueError("pairs are ranked 1, 2, ... in order")
        return self


class MethodResult(BaseModel):
    """One method on one picture.

    `status` is `ok` (measured: `summary` is set, `regions` possibly empty, and `map` for every
    method with regions, that is all but `jpeg_dq`), `not_applicable` (`reason` says why;
    nothing was measured) or `failed` (`reason` holds the error; nothing usable was measured).
    `params` are the fixed parameters the method ran with (thresholds measured in M4-06; `noise`
    changed in M4-15).
    `summary` holds whole-picture statistics, rounded to 4 significant digits: numbers by key
    for `ela` and `noise` (keys listed in `irr_common.forensics`), a `JpegDqSummary` for
    `jpeg_dq`, a `CopyMoveSummary` for `copy_move`. `map` is the PNG next to the envelope (one
    pixel per block; for `copy_move` the mask at analysed scale, 255 inside the inliers' convex
    hulls). No region means nothing stood out by this measure, not that the picture is
    unedited.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    status: MethodStatus
    reason: Annotated[str, Field(min_length=1, max_length=300)] | None
    params: dict[str, ParamValue]
    summary: (
        dict[str, Annotated[float, Field(allow_inf_nan=False)]]
        | JpegDqSummary
        | CopyMoveSummary
        | None
    )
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
        ranks = [r.rank for r in self.regions]
        if any(a not in (b, b + 1) for b, a in itertools.pairwise(ranks)) or (
            ranks and ranks[0] != 1
        ):
            raise ValueError("regions are ranked 1, 2, ... in order")
        return self


def _check_pair_regions(summary: CopyMoveSummary, regions: list[Region]) -> None:
    """`copy_move` regions are the pairs' boxes: source then target, with the pair's rank and
    its inliers as score."""
    expected = [
        (pair.rank, direction, box.x, box.y, box.width, box.height, float(pair.inliers))
        for pair in summary.pairs
        for direction, box in (("source", pair.source), ("target", pair.target))
    ]
    found = [(r.rank, r.direction, r.x, r.y, r.width, r.height, r.score) for r in regions]
    if found != expected:
        raise ValueError(
            "copy_move: regions are each pair's source and target boxes, in rank order"
        )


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
            if (name == "copy_move") != isinstance(result.summary, CopyMoveSummary):
                raise ValueError(f"{name}: wrong summary type")
            if isinstance(result.summary, CopyMoveSummary):
                _check_pair_regions(result.summary, result.regions)
            elif any(r.direction in ("source", "target") for r in result.regions) or [
                r.rank for r in result.regions
            ] != list(range(1, len(result.regions) + 1)):
                raise ValueError(f"{name}: regions are ranked 1, 2, ... high or low")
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
