"""Drawing of the evidence image (task M6-03; ADR-0027 section 4), Pillow only.

A `Sheet` is one panel of the canvas: a white strip `CANVAS_WIDTH` wide at a vertical offset,
on which pictures, boxes, mask overlays, timeline marks and text are drawn. Every method takes
panel-local pixels and returns the box it covered on the whole canvas (`Rect`), so the record
names exactly where each thing was drawn. Text uses Pillow's built-in bitmap font (no font
file) and is ASCII only: any other character is drawn as `?`. What is drawn is decided by
`evidence.py` from the cited files; nothing here reads a file or judges anything.
"""

import io
from functools import cache

from PIL import Image, ImageDraw, ImageFont

from irr_common.evidence_model import CANVAS_WIDTH, Rect

BACKGROUND = (255, 255, 255)
INK = (0, 0, 0)
MUTED = (90, 90, 90)
MARK = (220, 0, 0)
SHADE = (205, 222, 250)
FRAME = (200, 200, 200)
MASK_ALPHA = 128  # red at 50 %
GAP = 16  # px between panels and around the canvas
LINE = 14  # px per text line
JPEG_QUALITY = 90

__all__ = [
    "GAP",
    "JPEG_QUALITY",
    "LINE",
    "MARK",
    "Sheet",
    "ascii_text",
    "fit_size",
    "font",
    "jpeg_bytes",
    "stack",
]


@cache
def font() -> ImageFont.ImageFont:
    """Pillow's built-in bitmap font (ASCII; the same glyphs on every platform)."""
    return ImageFont.load_default_imagefont()


def ascii_text(text: str) -> str:
    """`text` with every character outside printable ASCII (32-126) replaced by `?`."""
    return "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in text)


def fit_size(width: int, height: int, box_w: int, box_h: int) -> tuple[int, int]:
    """The size of a `width` x `height` picture scaled to fit inside `box_w` x `box_h`, aspect
    kept (scaled up or down), each side at least 1 px."""
    scale = min(box_w / width, box_h / height)
    return max(1, min(box_w, round(width * scale))), max(1, min(box_h, round(height * scale)))


def _resized(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    if image.size == size:
        return image
    upscale = size[0] > image.width or size[1] > image.height
    method = Image.Resampling.NEAREST if upscale else Image.Resampling.LANCZOS
    return image.resize(size, method)


class Sheet:
    """One panel of the canvas, `height` px high, whose top lies at canvas row `top`."""

    def __init__(self, top: int, height: int) -> None:
        self.top = top
        self.image = Image.new("RGB", (CANVAS_WIDTH, height), BACKGROUND)
        self._draw = ImageDraw.Draw(self.image)

    def rect(self, x: int, y: int, w: int, h: int) -> Rect:
        """The canvas box of a panel-local box."""
        return Rect(x=x, y=self.top + y, w=max(1, w), h=max(1, h))

    def text(
        self, x: int, y: int, line: str, *, width: int | None = None, muted: bool = False
    ) -> str:
        """Draw one line of ASCII text at (x, y), cut to `width` px (default: to the panel's
        right edge); return the text drawn."""
        shown = ascii_text(line)
        limit = (CANVAS_WIDTH - GAP - x) if width is None else width
        while shown and font().getlength(shown) > limit:
            shown = shown[:-1]
        self._draw.text((x, y), shown, fill=MUTED if muted else INK, font=font())
        return shown

    def picture(self, image: Image.Image, x: int, y: int, box_w: int, box_h: int) -> Rect:
        """Paste `image` scaled to fit `box_w` x `box_h` at (x, y), framed; return its box."""
        size = fit_size(image.width, image.height, box_w, box_h)
        self.image.paste(_resized(image.convert("RGB"), size), (x, y))
        self._draw.rectangle((x - 1, y - 1, x + size[0], y + size[1]), outline=FRAME)
        return self.rect(x, y, *size)

    def outline(self, x: int, y: int, w: int, h: int, *, width: int = 2) -> Rect:
        """Draw a red box with its outer edge on (x, y, w, h); return it."""
        self._draw.rectangle((x, y, x + w - 1, y + h - 1), outline=MARK, width=width)
        return self.rect(x, y, w, h)

    def join(self, a: tuple[int, int], b: tuple[int, int]) -> None:
        """A red line from `a` to `b` (panel-local)."""
        self._draw.line((a, b), fill=MARK, width=2)

    def mask(self, mask: Image.Image, x: int, y: int, w: int, h: int) -> None:
        """Lay `mask` (non-zero = flagged), scaled nearest-neighbour to w x h, over the panel
        at (x, y) in red at 50 %."""
        flags = mask.convert("L").resize((w, h), Image.Resampling.NEAREST)
        alpha = flags.point(lambda v: MASK_ALPHA if v else 0)
        red = Image.new("RGB", (w, h), MARK)
        self.image.paste(red, (x, y), alpha)

    def shade(self, x: int, y: int, w: int, h: int) -> Rect:
        """A light blue band (a claimed time interval on the timeline)."""
        self._draw.rectangle((x, y, x + w - 1, y + h - 1), fill=SHADE)
        return self.rect(x, y, w, h)

    def axis(self, x0: int, x1: int, y: int) -> None:
        self._draw.line(((x0, y), (x1, y)), fill=INK, width=1)

    def dot(self, cx: int, cy: int, radius: int) -> Rect:
        """A red dot centred on (cx, cy); return its box."""
        box = (cx - radius, cy - radius, cx + radius, cy + radius)
        self._draw.ellipse(box, fill=MARK, outline=INK)
        return self.rect(cx - radius, cy - radius, 2 * radius + 1, 2 * radius + 1)


def stack(sheets: list[Sheet], height: int) -> Image.Image:
    """The canvas: every sheet pasted at its `top`, white elsewhere."""
    canvas = Image.new("RGB", (CANVAS_WIDTH, height), BACKGROUND)
    for sheet in sheets:
        canvas.paste(sheet.image, (0, sheet.top))
    return canvas


def jpeg_bytes(image: Image.Image) -> bytes:
    """`image` as a baseline JPEG, quality 90, without EXIF, ICC or any other metadata."""
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=JPEG_QUALITY, optimize=False)
    return buffer.getvalue()
