"""The text a reader of a PDF sees (M11-02, M11-10, ADR-0039 section 2), read in a child process.

`read_pdf` is the caller: it starts Python with the same interpreter in isolated mode (`-I`)
through `tools.run_tool`, gives it the file's path and takes UTF-8 JSON back. The child
(`child_main`) alone loads PDFium (`pypdfium2`), so a file that crashes or hangs the parser costs
one item, never the fetch. Nothing of the PDF is executed, no form is filled, no link followed.

Characters are read per page in PDFium's order, which is mostly the order the file draws them in.
Dropped is what a reader cannot see (design rule 6): characters in an invisible text render mode
(3, and 7, which only clips), with a fully transparent fill (or stroke, for stroked text; also
when the group they are drawn in is transparent), smaller than MIN_SIZE_PT on the page, or whose
box has its centre outside the page's crop box. A scan's recognised text is stored in mode 3, so
a scan gives no text. PDFium marks a hyphen at a line end with U+0002 and joins the two halves:
the mark is removed, so "exam-/ple" reads "example" and "Covid-/19" reads "Covid19".

A font can draw a glyph without saying which letter it is (older TeX files, mostly). PDFium then
gives the glyph's code as if it were a character, so a sign can read as a digit; its own flag tells
such a glyph (`_unnamed`), with no guess at words or languages. It is stored as U+FFFD, and a page
with more than MAX_UNNAMED of its characters unnamed adds no text and is counted (`unread_pages`).

Known limits (the text is untrusted data either way): text in the colour of its background or
under a picture is kept, since the background is not known; so is text cut away by a clipping path
or a mask, and the text of a layer (optional content) that viewers do not show. The text is what
the file says its glyphs mean (the font's Unicode map, `ActualText`), which can differ from the
shapes drawn. An unnamed glyph with the code of a hyphen (45, 173) at a line end after a letter
is taken for that hyphen, since PDFium then says nothing of the missing name; nor does it in a line
that runs from right to left (Hebrew, Arabic), for a sign or white space among its words, so there
such a glyph is stored as its code or as what PDFium makes of it (`(` as `)`). Notes and form fields
laid over the page are not read, tables lose their columns, and a page's `UserUnit` is not counted
in the size. One page that cannot be loaded makes the whole file unreadable, so a text is never
missing a page without saying so.

The result is what the page shows, not what is true, and an empty one says only that there was no
visible text to read.
"""

import contextlib
import ctypes
import functools
import json
import math
import subprocess
import sys
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from irr_common.tools import ToolOutputError, run_tool
from irr_common.untrusted import strip_invisible
from irr_common.visible_text import clean_lines

PDF_MARKER = b"%PDF-"
MARKER_WINDOW = 1024  # the marker lies within the first bytes, as PDF readers accept it
MAX_PAGES = 300
MIN_SIZE_PT = 1.0
MIN_GLYPH_PT = MIN_SIZE_PT / 2  # a letter is about half as high as its font size, or higher
EMPTY_GLYPH = 0.002  # of the size: PDFium gives a glyph that draws nothing a box 0.001 high
MAX_UNNAMED = Fraction(2, 3)  # of a page's characters; measured: readable 44 %, unreadable 92.5 %
MAX_MEMORY = 2 * 1024**3  # bytes of address space the child may take (POSIX)
TIMEOUT_S = 30.0
MAX_TITLE_CHARS = 1000  # read by the child; fetch.py cuts further
# `-I` keeps the script directory and the environment out of `sys.path`, so the scripts directory
# is added last: none of its modules can stand in for one of the standard library.
_CHILD = (
    "import sys; sys.path.append(sys.argv[1]); "
    "from irr_common.pdf_text import child_main; child_main(sys.argv[2:])"
)
_FILLED = frozenset({0, 2, 4, 6})  # text render modes that fill the glyphs
_STROKED = frozenset({1, 2, 5, 6})  # and those that stroke them; 3 and 7 paint nothing
_HYPHEN = "\x02"  # PDFium's mark for a hyphen at a line end, joined with the next line
_UNKNOWN = "\ufffd"  # stands for a glyph that the file does not name


class PdfText(BaseModel):
    """What the child read: the visible text (raw from the child, cleaned by `read_pdf`), the
    metadata title as written, the number of pages of the file, whether the text was cut at the
    character limit, and how many of the pages read were left out because the file does not name
    their letters (they show text all the same). Every string is untrusted data from the file."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    text: str
    title: str | None
    pages: int
    cut: bool
    unread_pages: int


def read_pdf(path: Path, *, max_chars: int) -> PdfText | None:
    """The visible text of the first MAX_PAGES pages of the PDF at `path`, at most `max_chars`
    characters, cleaned as every page text is; None when it cannot be read: damaged, protected
    by a password, or too slow or too large for the child. None says nothing about the content.
    """
    args = [sys.executable, "-I", "-c", _CHILD, str(Path(__file__).resolve().parent.parent)]
    args += [str(path), str(MAX_PAGES), str(max_chars)]
    # a character is at most 6 bytes in the JSON (`\u0001`)
    limit = 6 * (max_chars + MAX_TITLE_CHARS) + 1024
    try:
        done = run_tool(args, timeout_s=TIMEOUT_S, max_output_bytes=limit)
        if done.returncode != 0:
            return None
        read = PdfText.model_validate_json(done.stdout)
    except subprocess.TimeoutExpired, ToolOutputError, OSError, ValidationError:
        return None
    text = clean_lines(read.text)
    cut = read.cut or len(text) > max_chars
    return read.model_copy(update={"text": text[:max_chars], "cut": cut})


# --- The child process -----------------------------------------------------------------------


def child_main(argv: list[str]) -> None:
    """Read the file `argv[0]` (first `argv[1]` pages, `argv[2]` characters) and write a
    `PdfText` as JSON to stdout. Any failure is an uncaught exception: a non-zero exit."""
    path, max_pages, max_chars = argv
    _limit_memory()
    result = extract(Path(path).read_bytes(), int(max_pages), int(max_chars))
    sys.stdout.buffer.write(json.dumps(result.model_dump(), ensure_ascii=False).encode("utf-8"))


def _limit_memory() -> None:
    """Stop the child at MAX_MEMORY, so that a small file that unpacks to gigabytes fails alone.
    Windows has no such call, and a system that refuses the limit (macOS may) goes without it."""
    if sys.platform != "win32":
        import resource

        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY, MAX_MEMORY))


class _Text:
    """The characters kept so far, whitespace runs collapsed, up to `limit` characters."""

    def __init__(self, limit: int) -> None:
        self.parts: list[str] = []
        self.limit = limit
        self.cut = False  # a character was left out: nothing more is read

    def add(self, char: str) -> None:
        if not char.isspace():
            if len(self.parts) < self.limit:
                self.parts.append(char)
            else:
                self.cut = True
            return
        space = "\n" if char in "\r\n" else " "
        if not self.parts or not self.parts[-1].isspace():
            self.parts.append(space)
        elif space == "\n":
            self.parts[-1] = space


def extract(data: bytes, max_pages: int, max_chars: int) -> PdfText:
    """The visible characters of the PDF `data` (see the module docstring), before cleaning.
    Runs in the child process; raises what PDFium's wrapper raises on a file it cannot open."""
    import pypdfium2  # native code: loaded in the child only

    raw: Any = pypdfium2.raw
    document = pypdfium2.PdfDocument(data)
    count = len(document)
    found = _Text(max_chars)
    unread = 0
    for number in range(min(count, max_pages)):
        page = document[number]
        chars = _page_chars(raw, page)
        page.close()
        if chars is None:
            unread += 1
            continue
        for char in chars:
            found.add(char)
            if found.cut:
                break
        if found.cut:
            break
        found.add("\n")
    # On Windows PDFium gives a character past U+FFFF as two surrogates: join them everywhere.
    text = "".join(found.parts)
    return PdfText(
        text=text.encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace"),
        title=_title(raw, document),
        pages=count,
        cut=found.cut,
        unread_pages=unread,
    )


def _title(raw: Any, document: Any) -> str | None:
    size = raw.FPDF_GetMetaText(document, b"Title", None, 0)
    if size <= 2:  # a UTF-16 terminator only
        return None
    buffer = ctypes.create_string_buffer(size)
    raw.FPDF_GetMetaText(document, b"Title", buffer, size)
    title: str = buffer.raw[: size - 2].decode("utf-16-le", "replace")
    return title[:MAX_TITLE_CHARS]


def _page_chars(raw: Any, page: Any) -> list[str] | None:
    """The page's visible characters and its white space, with U+FFFD for each one that the file
    does not name; None when these are more than MAX_UNNAMED of the visible ones.

    Hidden text objects are switched off before the text is read, so PDFium itself puts the space
    where they stood ("12", hidden "XXX", "000" never reads "12000"), and a visible line drawn over
    an identical hidden one is not taken for its duplicate and lost."""
    box = raw.FS_RECTF()  # crop box within media box, both inherited from the page tree
    if not raw.FPDF_GetPageBoundingBox(page, box):
        raise ValueError("a page without a box")
    _switch_off(raw, _unpainted(raw, page))
    textpage = page.get_textpage()
    while small := _small(raw, textpage):  # what a switched-off object covered can be small too
        _switch_off(raw, small)
        textpage.close()
        textpage = page.get_textpage()
    chars: list[str] = []
    kept = unnamed = 0
    left_out = False  # characters outside the page since the last one kept
    for index in range(raw.FPDFText_CountChars(textpage)):
        char = chr(raw.FPDFText_GetUnicode(textpage, index))
        drawn = not raw.FPDFText_IsGenerated(textpage, index) and bool(
            raw.FPDFText_GetTextObject(textpage, index)
        )
        if drawn and _unnamed(raw, textpage, index, char):
            char = _UNKNOWN
            nameless = True
        elif char in (_HYPHEN, "\0"):
            continue
        elif char.isspace():
            chars.append(char)
            continue
        elif not drawn:
            continue  # nothing says how it is drawn
        else:
            nameless = False
        if _inside(raw, textpage, index, box):
            if left_out:
                chars.append(" ")  # the line left the page and came back
            left_out = False
            chars.append(char)
            kept += _counts(char)
            unnamed += nameless
        else:
            left_out = True
    textpage.close()
    return None if unnamed > MAX_UNNAMED * kept else chars


@functools.cache
def _counts(char: str) -> bool:
    """Whether a kept character counts in the share of unnamed ones: not when the cleaning drops it
    as invisible. Of the two halves in which Windows gives a character past U+FFFF, one counts."""
    return "\ud800" <= char <= "\udbff" or bool(strip_invisible(char, multiline=True))


def _unnamed(raw: Any, textpage: Any, index: int, char: str) -> bool:
    """Whether the file does not say which character the drawn glyph at `index` is, so that `char`
    is only its code. PDFium has a flag for it, but does not set it for the code 0, which it gives
    as U+0000. Where `char` is white space or U+0000, a glyph that draws nothing is not counted as
    unnamed: it is the space of a font without names, or nothing at all. When nobody can tell
    (`_draws`), white space stays white space, and U+0000, which would be dropped and join what
    stands around it, is unnamed."""
    if char != "\0" and raw.FPDFText_HasUnicodeMapError(textpage, index) != 1:
        return False
    if char == "\0":
        return _draws(raw, textpage, index) is not False
    return not char.isspace() or _draws(raw, textpage, index) is True


def _draws(raw: Any, textpage: Any, index: int) -> bool | None:
    """Whether the glyph has a height and a width of its own, more than EMPTY_GLYPH of its size.

    Its box is parallel to the page, so that of an empty glyph is thick as soon as the text is
    tilted: the glyph's own sides are computed back through the text matrix. For text turned by
    about 45 degrees every glyph has the same box, so nobody can tell: None."""
    box, matrix = _box(raw, textpage, index), raw.FS_MATRIX()
    size = abs(raw.FPDFText_GetFontSize(textpage, index))
    if box is None or not size or not raw.FPDFText_GetMatrix(textpage, index, matrix):
        return False
    a, b, c, d = (abs(value) for value in (matrix.a, matrix.b, matrix.c, matrix.d))
    across, up = (box[1] - box[0]) / size, (box[3] - box[2]) / size
    # across = width * a + height * c, and up = width * b + height * d
    scale = a * d - b * c
    if abs(scale) <= 0.1 * (a * d + b * c):
        return None
    width, height = (across * d - up * c) / scale, (up * a - across * b) / scale
    return bool(min(width, height) > EMPTY_GLYPH)


def _switch_off(raw: Any, handles: list[Any]) -> None:
    for handle in handles:
        if not raw.FPDFPageObj_SetIsActive(handle, False):
            raise ValueError("a hidden text object cannot be switched off")


def _unpainted(raw: Any, page: Any) -> list[Any]:
    """The page's text objects that paint nothing: an invisible render mode, a zero alpha, or a
    place inside a form XObject whose own alpha is zero (a transparency group starts its content
    at full alpha, so the text object alone looks opaque)."""
    found: list[Any] = []
    pending = [
        (raw.FPDFPage_GetObject(page, i), False) for i in range(raw.FPDFPage_CountObjects(page))
    ]
    while pending:
        handle, hidden = pending.pop()
        kind = raw.FPDFPageObj_GetType(handle)
        if kind == raw.FPDF_PAGEOBJ_TEXT and (hidden or not _painted(raw, handle)):
            found.append(handle)
        elif kind == raw.FPDF_PAGEOBJ_FORM:
            hidden = hidden or _alpha(raw.FPDFPageObj_GetFillColor, handle) == 0
            pending += [
                (raw.FPDFFormObj_GetObject(handle, i), hidden)
                for i in range(raw.FPDFFormObj_CountObjects(handle))
            ]
    return found


def _painted(raw: Any, handle: Any) -> bool:
    """Whether the text object's render mode fills or strokes with an alpha above zero."""
    mode = raw.FPDFTextObj_GetTextRenderMode(handle)
    return (mode in _FILLED and _alpha(raw.FPDFPageObj_GetFillColor, handle) > 0) or (
        mode in _STROKED and _alpha(raw.FPDFPageObj_GetStrokeColor, handle) > 0
    )


def _alpha(read: Callable[..., int], handle: Any) -> int:
    """The alpha (0 to 255) a PDFium colour getter gives; 0 when it knows no colour."""
    values = [ctypes.c_uint(0) for _ in range(4)]
    return values[3].value if read(handle, *values) else 0


def _small(raw: Any, textpage: Any) -> list[Any]:
    """The text objects smaller than MIN_SIZE_PT on the page: the font size through the matrices of
    the text and its forms, by the smaller of the glyph's two scales, so that text squeezed flat in
    one direction is small. A page's `UserUnit` is not read.

    The glyphs of a font that holds no font file (Type 3) are drawings in a scale of its own. Its
    size is that of its largest glyph on this page, at MIN_GLYPH_PT: measured by font and not by
    text object, so that a decimal point drawn alone is judged with the digits around it."""
    sizes: dict[int, tuple[Any, float, int | None]] = {}  # object: its size, its font if Type 3
    largest: dict[int, float] = {}  # of each such font, the largest glyph side per point of size
    longer: dict[int, float] = {}  # and of each object the size by the longer scale
    for index in range(raw.FPDFText_CountChars(textpage)):
        handle = raw.FPDFText_GetTextObject(textpage, index)
        if not handle:
            continue
        address = ctypes.addressof(handle.contents)
        if address not in sizes:
            font = raw.FPDFTextObj_GetFont(handle)
            length = ctypes.c_size_t(0)
            drawn = not raw.FPDFFont_GetFontData(font, None, 0, length) or length.value == 0
            shorter, longer[address] = _size(raw, textpage, index)
            key = ctypes.addressof(font.contents) if drawn and font else None
            sizes[address] = (handle, shorter, key)
        key = sizes[address][2]
        if key is not None and longer[address] > 0:
            box = _box(raw, textpage, index)
            side = 0.0 if box is None else max(box[1] - box[0], box[3] - box[2])
            largest[key] = max(largest.get(key, 0.0), side / longer[address])
    return [
        handle
        for handle, size, key in sizes.values()
        if (size < MIN_SIZE_PT if key is None else size * largest.get(key, 0.0) < MIN_GLYPH_PT)
    ]


def _size(raw: Any, textpage: Any, index: int) -> tuple[float, float]:
    """The font size on the page by the glyph's shorter and by its longer scale."""
    matrix = raw.FS_MATRIX()
    if not raw.FPDFText_GetMatrix(textpage, index, matrix):
        return 0.0, 0.0
    longest = max(math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d))
    if longest == 0:
        return 0.0, 0.0
    size = abs(raw.FPDFText_GetFontSize(textpage, index))
    return size * abs(matrix.a * matrix.d - matrix.b * matrix.c) / longest, size * longest


def _box(raw: Any, textpage: Any, index: int) -> tuple[float, float, float, float] | None:
    """The character's box (left, right, bottom, top) in the page's units, None if unknown."""
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    if not raw.FPDFText_GetCharBox(textpage, index, left, right, bottom, top):
        return None
    return left.value, right.value, bottom.value, top.value


def _inside(raw: Any, textpage: Any, index: int, page_box: Any) -> bool:
    """Whether the centre of the character's box lies in the page's box."""
    box = _box(raw, textpage, index)
    if box is None:
        return False
    x, y = (box[0] + box[1]) / 2, (box[2] + box[3]) / 2
    return bool(page_box.left <= x <= page_box.right and page_box.bottom <= y <= page_box.top)
