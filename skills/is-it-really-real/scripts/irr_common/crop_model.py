"""Result model of `crop.py` (`irr.crop/1`, task M6-07; ADR-0027 section 5).

Pydantic and `irr_common.envelope` only, so `board.py` and the evidence image can read a crop
record without Pillow. A record says which picture of the run a box was cut from, where (in the
pixels a person sees, EXIF orientation applied), at what zoom, and which PNG holds the result.
It says where the agent looked, not what is there: no script checks what the crop shows.
"""

from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import RunRelativePath, Sha256Hex

SCHEMA = "irr.crop/1"
CROPS_DIR = "crops"
MIN_SIDE = 8  # px: a smaller box shows too little to cite
MIN_ZOOM = 2
MAX_ZOOM = 8
MAX_ZOOMED_SIDE = 4096  # px: the zoomed crop's width and height at most
NOTE = (
    "A crop shows where you looked, not what is there; cite it in an observed item or with "
    "context.py sun --crop."
)

Side = Annotated[int, Field(ge=1)]


class CropPicture(BaseModel):
    """A picture file of the run: its path, sha256 and size as a person sees it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    width: Side
    height: Side


class CropBox(BaseModel):
    """A box in the oriented source picture's pixels: left, top, width, height."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    x: Annotated[int, Field(ge=0)]
    y: Annotated[int, Field(ge=0)]
    w: Annotated[int, Field(ge=MIN_SIDE)]
    h: Annotated[int, Field(ge=MIN_SIDE)]


class CropResult(BaseModel):
    """`source` the picture cut from (size oriented), `box` in its pixels, `zoom` the
    nearest-neighbour factor (None: none), `crop` the PNG written (its size is the box's times
    the zoom). Valid records keep the box inside the source and the crop's size consistent;
    nothing here says the PNG's pixels are the box's (the tests of `crop.py` check that)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: CropPicture
    box: CropBox
    zoom: Annotated[int, Field(ge=MIN_ZOOM, le=MAX_ZOOM)] | None
    crop: CropPicture

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        box, source = self.box, self.source
        if box.x + box.w > source.width or box.y + box.h > source.height:
            raise ValueError("the box does not lie inside the source picture")
        factor = self.zoom or 1
        if (self.crop.width, self.crop.height) != (box.w * factor, box.h * factor):
            raise ValueError("the crop's size is not the box's times the zoom")
        if max(self.crop.width, self.crop.height) > MAX_ZOOMED_SIDE and self.zoom is not None:
            raise ValueError(f"a zoomed crop's side may not exceed {MAX_ZOOMED_SIDE} px")
        return self
