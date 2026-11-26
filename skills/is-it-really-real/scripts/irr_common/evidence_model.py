"""Result model of `evidence.py` (`irr.evidence/1`, task M6-03; ADR-0027 section 4).

Pydantic and `irr_common.envelope` only, so the report (M6-02) can read the record without
Pillow. A record says which panels the evidence image `report/evidence.jpg` holds, which files
each panel drew and where on the canvas, and every label drawn. It is a board output like
`irr.verdict/1`: never evidence (`BOARD_OUTPUT_CITED`). The image shows what the board cites;
it is not evidence itself, and a panel says nothing the cited files do not.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from irr_common.envelope import InputRef, RunRelativePath, Sha256Hex, UntrustedText

SCHEMA = "irr.evidence/1"
EVIDENCE_FILE = "report/evidence.json"
CANVAS_WIDTH = 1600
HINT = "The image shows what the board cites; it is not evidence itself."
NOTHING = "nothing the board cites can be drawn"

# `copy` is the subject panel: the subject, next to its earliest cited copy when there is one.
PanelKind = Literal["copy", "compared", "signature", "edit", "timeline", "forensics", "crops"]
# The panels in the order they are drawn (ADR-0027 section 4; `compared` and `signature` M6-16).
PANEL_ORDER: tuple[PanelKind, ...] = (
    "copy", "compared", "signature", "edit", "timeline", "forensics", "crops",
)  # fmt: skip
PictureRole = Literal["subject", "copy", "compared", "map", "analysed", "source", "crop"]
MarkKind = Literal["mask", "region", "pair", "crop", "dot", "interval"]

Coord = Annotated[int, Field(ge=0)]
Side = Annotated[int, Field(ge=1)]


class Rect(BaseModel):
    """A box: left, top, width, height in pixels (of the canvas or of a source picture)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    x: Coord
    y: Coord
    w: Side
    h: Side


class DrawnPicture(BaseModel):
    """A picture file of the run drawn on the canvas: its path and sha256 (checked against the
    record that names it before drawing), its role, its size as drawn from (`width`, `height`,
    oriented for a person except `analysed` and `map`, which are in stored pixels as the
    forensic record gives them), and where it lies on the canvas (`canvas`, scaled to fit)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    role: PictureRole
    width: Side
    height: Side
    canvas: Rect


class Mark(BaseModel):
    """Something drawn over a picture or on the timeline: `picture` the index of the panel's
    picture it lies on (None on the timeline axis), `source` the box in that picture's pixels
    (None for timeline marks), `canvas` the box on the canvas, `label` the text drawn with it
    (from file fields and fixed words only)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: MarkKind
    picture: Annotated[int, Field(ge=0)] | None
    source: Rect | None
    canvas: Rect
    label: str


class Panel(BaseModel):
    """One panel: `kind`, the evidence IDs whose cited files it draws (for `copy` without a
    cited match or timeline: none, the subject is shown for orientation), its box on the canvas,
    the pictures and records it read (`records`: the JSON files its labels come from), the
    marks drawn over them, every text line drawn (`labels`, in drawing order; the first is the
    title, numbered by the panel's place in the image; a line holding text from outside the
    run's own records names it `[untrusted n]` instead), the external texts drawn (`untrusted`:
    a signature panel's certificate names, M6-16) and the number of items left out by a limit
    (`omitted`: timeline dots past the earliest 20)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: PanelKind
    evidence: list[str]
    canvas: Rect
    pictures: list[DrawnPicture]
    records: list[InputRef]
    marks: list[Mark]
    labels: list[str]
    untrusted: list[UntrustedText] = Field(default_factory=list)
    omitted: Annotated[int, Field(ge=0)] = 0


class EvidenceResult(BaseModel):
    """The evidence image: its file and size, and its panels in drawing order. A record says
    what was drawn from which file, not that the drawing proves anything: the board decided the
    verdict before the image was made."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    image: InputRef
    width: Side
    height: Side
    panels: Annotated[list[Panel], Field(min_length=1, max_length=len(PANEL_ORDER))]
