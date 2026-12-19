# /// script
# requires-python = "==3.14.*"
# dependencies = [
#     "numpy>=1.26",
#     "pillow>=10.3",
#     "pydantic>=2.7",
# ]
# ///
"""Crops and zooms of a picture in the run (task M6-07; ADR-0027 section 5).

`--from` names a picture inside the run: a subject copy (`input/`), a video keyframe
(`intake/keyframes/`), a fetched picture (`pages/images/`) or an earlier crop (`crops/`). It is
decoded with the skill's guards (`irr_common.media`: sniffed type, pixel limit) and oriented as
a person sees it (EXIF orientation applied). `--box X,Y,W,H` is cut in those pixels and, with
`--zoom N` (2-8), enlarged nearest-neighbour, so each source pixel becomes an N x N block. The
crop is written as a metadata-free RGB PNG (transparent pixels on white, fixed compression) to
`crops/<sha8 of the source>-<x>-<y>-<w>-<h>[-z<N>].png`, and the record
`crops/crop-<sha8 of that file name>.json` (`irr.crop/1`) names the source and the crop with
their sha256 and sizes, the box and the zoom.

Meaning: a crop shows where the agent looked, not what is there. `observed` items and
`context.py sun --crop` cite the PNG, and the evidence image draws the box on the source; no
script checks what the crop shows. Saved result pages and screenshots (`search/browser/`) are
refused: they hold page text and the person's approximate location (B-115).

Example:
    uv run scripts/crop.py --run irr-runs/20260101T000000Z-1a2b3c4d \
        --from input/photo.jpg --box 640,120,200,150 --zoom 2
"""

import argparse
import hashlib
import os
import re
from pathlib import Path

import irr_common
from irr_common import envelope, media, outputs
from irr_common.cli import (
    BadInputError,
    ExitCode,
    RefusedError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.crop_model import (
    CROPS_DIR,
    MAX_ZOOM,
    MAX_ZOOMED_SIDE,
    MIN_SIDE,
    MIN_ZOOM,
    NOTE,
    SCHEMA,
    CropBox,
    CropPicture,
    CropResult,
)
from irr_common.envelope import Envelope, InputRef
from irr_common.hashing import sha256_bytes, sha256_file
from irr_common.jsonio import atomic_write_bytes
from irr_common.rundir import PathOutsideRunError, RunDir
from irr_common.untrusted import strip_invisible
from PIL import Image

TOOL = "crop"
# Folders whose pictures may be cut (compared case-insensitively, with a trailing `/`).
SOURCE_DIRS = ("input/", "intake/keyframes/", "pages/images/", f"{CROPS_DIR}/")
REFUSED_DIRS = ("search/browser/",)  # page text and the person's location (B-115)
SHOWN_MAX = 120  # characters of an agent-given path echoed in an error
_BOX_RE = re.compile(r"[0-9]{1,9}(?:,[0-9]{1,9}){3}")


def _shown(text: str) -> str:
    return strip_invisible(text)[:SHOWN_MAX]


def parse_box(text: str) -> tuple[int, int, int, int]:
    """`X,Y,W,H` as four non-negative decimal integers; BadInputError (exit 2) otherwise or
    when a side is under MIN_SIDE. Whether the box fits the picture is checked later."""
    if not _BOX_RE.fullmatch(text):
        raise BadInputError(
            f"--box must be X,Y,W,H, four non-negative integers: {_shown(text)!r}",
            hint="pixels of the picture as a person sees it, e.g. --box 640,120,200,150",
        )
    x, y, w, h = (int(part) for part in text.split(","))
    if w < MIN_SIDE or h < MIN_SIDE:
        raise BadInputError(f"--box sides must be at least {MIN_SIDE} px, got {w}x{h}")
    return x, y, w, h


def parse_zoom(text: str) -> int:
    """`--zoom` as a plain decimal integer (argparse type; exit 2 otherwise), like `--box`."""
    if not re.fullmatch(r"[0-9]{1,2}", text):
        raise argparse.ArgumentTypeError(f"must be an integer {MIN_ZOOM}-{MAX_ZOOM}")
    return int(text)


def check_zoom(zoom: int | None, w: int, h: int) -> None:
    """BadInputError (exit 2) for a zoom outside MIN_ZOOM-MAX_ZOOM or a zoomed side over
    MAX_ZOOMED_SIDE."""
    if zoom is None:
        return
    if not MIN_ZOOM <= zoom <= MAX_ZOOM:
        raise BadInputError(f"--zoom must be {MIN_ZOOM}-{MAX_ZOOM}, got {zoom}")
    if max(w, h) * zoom > MAX_ZOOMED_SIDE:
        raise BadInputError(
            f"--zoom {zoom} makes the crop {w * zoom}x{h * zoom}: a side may not exceed "
            f"{MAX_ZOOMED_SIDE} px",
            hint="use a smaller box or a smaller zoom",
        )


def _is_link(path: Path) -> bool:
    is_junction = getattr(path, "is_junction", None)  # Python 3.12+; Windows junctions
    return path.is_symlink() or bool(is_junction is not None and is_junction())


def _through_link(run: RunDir, given: str) -> bool:
    """Whether the path as given passes a symlink or junction inside the run. The caller has
    refused `..` segments, so `normpath` only drops `.` and repeated separators here."""
    candidate = Path(given)
    if not candidate.is_absolute():
        candidate = run.path / candidate
    lexical = Path(os.path.normpath(candidate))
    if _is_link(lexical):
        return True
    if not lexical.is_relative_to(run.path):
        return False  # the run spelled another way (an absolute path through a linked parent)
    current = run.path
    for part in lexical.relative_to(run.path).parts:
        current = current / part
        if _is_link(current):
            return True
    return False


def resolve_source(run: RunDir, given: str) -> Path:
    """The picture `--from` names: inside the run (else RefusedError, exit 4), not through a
    link, a file in one of SOURCE_DIRS and not under REFUSED_DIRS (else BadInputError, exit 2).
    Says where the file is, not that it decodes."""
    try:
        path = run.resolve_inside(given)
    except PathOutsideRunError:
        raise RefusedError(
            f"--from is outside the run directory: {_shown(given)}",
            hint="cut pictures that are in the run: input/, intake/keyframes/, pages/images/, "
            "crops/",
        ) from None
    except BadInputError:
        raise BadInputError(f"--from cannot be resolved: {_shown(given)}") from None
    if ".." in Path(given).parts:
        raise BadInputError(
            f"--from may not contain '..' (a link before it would be followed): {_shown(given)}",
            hint="name the picture by its path inside the run, e.g. input/photo.jpg",
        )
    if _through_link(run, given):
        raise BadInputError(
            f"--from passes a link: {_shown(given)}",
            hint="name the picture itself, not a symlink or junction to it",
        )
    rel = path.relative_to(run.path).as_posix()
    try:
        envelope.check_run_relative_path(rel)
    except ValueError as err:
        raise BadInputError(f"invalid --from path: {err}") from err
    folded = rel.casefold()
    refused = next((d for d in REFUSED_DIRS if folded.startswith(d)), None)
    if refused is not None:
        raise BadInputError(
            f"--from may not name a file under {refused}: a saved result page or screenshot "
            "holds page text and the person's approximate location",
            hint="cut the subject, a keyframe or a fetched picture (pages/images/) instead",
        )
    if not any(folded.startswith(d) for d in SOURCE_DIRS):
        raise BadInputError(
            f"--from must be a picture of the run, under {', '.join(SOURCE_DIRS)}: {_shown(rel)}",
            hint="the subject (input/), a keyframe, a fetched picture or an earlier crop",
        )
    if not path.is_file():
        raise BadInputError(f"--from: no such file in the run: {_shown(rel)}")
    return path


def crop_bytes(image: Image.Image, box: CropBox, zoom: int | None) -> tuple[bytes, int, int]:
    """PNG bytes of `box` cut from `image` (already oriented), zoomed nearest-neighbour, with
    no metadata (`media.png_without_metadata`), and the crop's width and height."""
    cut = image.crop((box.x, box.y, box.x + box.w, box.y + box.h))
    if zoom is not None:
        cut = cut.resize((box.w * zoom, box.h * zoom), Image.Resampling.NEAREST)
    return media.png_without_metadata(cut), cut.width, cut.height


def crop_name(source_sha256: str, box: CropBox, zoom: int | None) -> str:
    suffix = f"-z{zoom}" if zoom is not None else ""
    return f"{source_sha256[:8]}-{box.x}-{box.y}-{box.w}-{box.h}{suffix}.png"


def record_name(png_name: str) -> str:
    return f"{CROPS_DIR}/crop-{hashlib.sha256(png_name.encode('utf-8')).hexdigest()[:8]}.json"


def out_path(run: RunDir, out: str | None, default: str, source: Path) -> Path:
    """The record's path: RunDir rules, then refused (exit 4) under `crops/` with a `.png`
    name (the crops themselves) and on the source picture."""
    path = run.output_path(out or default)
    rel = run.relative(path).casefold()
    if rel.startswith(f"{CROPS_DIR}/") and rel.endswith(".png"):
        raise RefusedError(
            f"--out may not name a crop picture: {_shown(out or default)}",
            hint=f"{CROPS_DIR}/*.png are the crops; write the record as .json",
        )
    same = run.relative(path).casefold() == run.relative(source).casefold()
    if same or (path.exists() and path.samefile(source)):
        raise RefusedError("refusing to write the record over the source picture it reads")
    return path


def run_crop(
    run: RunDir, *, source: str, box_text: str, zoom: int | None, out: str | None
) -> tuple[Envelope[CropResult], Path]:
    """Cut the crop, write it and its record. Every check (box, zoom, source, `--out`, the
    output guard) runs before anything is written, so a refused call leaves the run as it was.
    """
    x, y, w, h = parse_box(box_text)
    check_zoom(zoom, w, h)
    path = resolve_source(run, source)
    rel = run.relative(path)
    source_sha = sha256_file(path)
    image = media.open_image(path)  # exit 2 undecodable, exit 4 over the pixel limit
    width, height = image.size
    if x + w > width or y + h > height:
        raise BadInputError(
            f"--box {x},{y},{w},{h} does not lie inside the picture, which is {width}x{height} "
            "as a person sees it",
            hint="x + w must be at most the width and y + h at most the height",
        )
    box = CropBox(x=x, y=y, w=w, h=h)
    data, crop_w, crop_h = crop_bytes(image, box, zoom)
    png_name = crop_name(source_sha, box, zoom)
    png_rel = f"{CROPS_DIR}/{png_name}"
    record_path = out_path(run, out, record_name(png_name), path)
    result = CropResult(
        source=CropPicture(path=rel, sha256=source_sha, width=width, height=height),
        box=box,
        zoom=zoom,
        crop=CropPicture(path=png_rel, sha256=sha256_bytes(data), width=crop_w, height=crop_h),
    )
    doc = Envelope[CropResult](
        schema_=SCHEMA,
        tool=TOOL,
        tool_version=irr_common.__version__,
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=[InputRef(path=rel, sha256=source_sha)],
        params={"from": rel, "box": [x, y, w, h], "zoom": zoom},
        result=result,
    )
    # The checks `write_output` makes, before the crop is written (nothing left on a refusal).
    outputs.ledger_file(run)
    run.check_replace(record_path, SCHEMA)
    run.check_rerun(record_path, doc)
    if _is_link(run.path / CROPS_DIR):
        raise RefusedError(
            f"{CROPS_DIR}/ must not be a symlink or junction",
            hint=f"{CROPS_DIR}/ is a plain folder of the run; remove the link",
        )
    png_path = run.output_path(png_rel)  # never under input/ or .irr/
    try:
        png_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_bytes(png_path, data)
    except OSError as err:
        raise BadInputError(f"cannot write {png_rel}: {err.strerror or err}") from err
    run.write_output(record_path, doc)
    return doc, record_path


# --- CLI -------------------------------------------------------------------------------------


def summary_lines(doc: Envelope[CropResult]) -> list[str]:
    result = doc.result
    box, source, cut = result.box, result.source, result.crop
    zoom = f", zoom {result.zoom}" if result.zoom is not None else ""
    return [
        f"source: {source.path} ({source.width}x{source.height})",
        f"box: x={box.x} y={box.y} w={box.w} h={box.h}{zoom}",
        f"crop: {cut.path} ({cut.width}x{cut.height})",
        NOTE,
    ]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="crop.py",
        description=(
            "Cut a box out of a picture in the run (the subject under input/, a keyframe under "
            "intake/keyframes/, a fetched picture under pages/images/, an earlier crop under "
            "crops/), in the pixels a person sees (EXIF orientation applied), optionally "
            "enlarged nearest-neighbour. Writes a metadata-free RGB PNG "
            "crops/<sha8 of the source>-<x>-<y>-<w>-<h>[-z<N>].png and its record "
            "crops/crop-<sha8>.json (irr.crop/1: source and crop with sha256 and size, box, "
            "zoom)."
        ),
        epilog=(
            "Meaning: a crop shows where you looked, not what is there. Cite the PNG in an "
            "observed item or with context.py sun --crop; the evidence image draws the box on "
            "the source. No script checks what the crop shows. Exit codes: 2 a malformed box, "
            f"a side under {MIN_SIDE} px, a box outside the picture, a zoom outside "
            f"{MIN_ZOOM}-{MAX_ZOOM} or a zoomed side over {MAX_ZOOMED_SIDE} px, a source that "
            "is missing, not decodable, reached through a link or not under the folders "
            "above (search/browser/ is refused: saved pages hold page text and the person's "
            "location); 4 a source outside the run or over the pixel limit, an --out outside "
            "the rules, under crops/ as .png, on the source, on board.json or on another "
            "script's output."
        ),
    )
    add_run_arguments(parser, out_default=None)
    parser.add_argument(
        "--from",
        dest="source",
        required=True,
        metavar="FILE",
        help="the picture to cut, a path inside the run",
    )
    parser.add_argument(
        "--box",
        required=True,
        metavar="X,Y,W,H",
        help=f"left, top, width, height in the oriented picture's pixels (sides >= {MIN_SIDE})",
    )
    parser.add_argument(
        "--zoom",
        type=parse_zoom,
        metavar="N",
        help=f"enlarge {MIN_ZOOM}-{MAX_ZOOM} times, nearest-neighbour (sides <= "
        f"{MAX_ZOOMED_SIDE} px)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    run = RunDir.open(args.run)
    doc, path = run_crop(run, source=args.source, box_text=args.box, zoom=args.zoom, out=args.out)
    print_summary(summary_lines(doc), path)
    return int(ExitCode.OK)


if __name__ == "__main__":
    run_main(main)
