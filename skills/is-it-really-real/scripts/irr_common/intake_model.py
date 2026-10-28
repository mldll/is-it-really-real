"""Result models shared by intake (`intake.py`, `keyframes.py`) and its gate predicates.

Imports pydantic and the standard library only, so `board.py` can load these models through
the gate predicates without Pillow or numpy (`tests/test_irr_common_imports.py`). The models
describe what a file contains; they say nothing about whether the content is genuine.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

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
