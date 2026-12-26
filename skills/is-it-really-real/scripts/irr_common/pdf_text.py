"""The text a reader of a PDF sees (M11-02, ADR-0039 section 2), read in a child process.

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

Known limits (the text is untrusted data either way): text in the colour of its background or
under a picture is kept, since the background is not known; so is the text of a layer (optional
content) that viewers do not show; and the text is what the file says its glyphs mean (the font's
Unicode map, `ActualText`), which can differ from the shapes drawn. Tables lose their columns.

The result is what the page shows, not what is true, and an empty one says only that there was no
visible text to read.
"""

import ctypes
import json
import math
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from irr_common.tools import ToolOutputError, run_tool
from irr_common.visible_text import clean_lines

PDF_MARKER = b"%PDF-"
MARKER_WINDOW = 1024  # the marker lies within the first bytes, as PDF readers accept it
MAX_PAGES = 300
MIN_SIZE_PT = 1.0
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


class PdfText(BaseModel):
    """What the child read: the visible text (raw from the child, cleaned by `read_pdf`), the
    metadata title as written, the number of pages of the file, and whether the text was cut at
    the character limit. Every string is untrusted data from the file."""

    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)

    text: str
    title: str | None
    pages: int
    cut: bool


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
    result = extract(Path(path).read_bytes(), int(max_pages), int(max_chars))
    sys.stdout.buffer.write(json.dumps(result.model_dump(), ensure_ascii=False).encode("utf-8"))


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
    for number in range(min(count, max_pages)):
        page = document[number]
        textpage = page.get_textpage()
        _read_page(raw, page, textpage, found)
        textpage.close()
        page.close()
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
    )


def _title(raw: Any, document: Any) -> str | None:
    size = raw.FPDF_GetMetaText(document, b"Title", None, 0)
    if size <= 2:  # a UTF-16 terminator only
        return None
    buffer = ctypes.create_string_buffer(size)
    raw.FPDF_GetMetaText(document, b"Title", buffer, size)
    title: str = buffer.raw[: size - 2].decode("utf-16-le", "replace")
    return title[:MAX_TITLE_CHARS]


def _read_page(raw: Any, page: Any, textpage: Any, found: _Text) -> None:
    """Add the page's visible characters to `found`. A dropped space stays a space: it has
    nothing to hide, and the words around it are apart on the page."""
    box = raw.FS_RECTF()  # crop box within media box, both inherited from the page tree
    if not raw.FPDF_GetPageBoundingBox(page, box):
        raise ValueError("a page without a box")
    transparent = _in_transparent_forms(raw, page)
    painted: dict[int, bool] = {}  # by text object: whether its characters are painted at all
    for index in range(raw.FPDFText_CountChars(textpage)):
        if found.cut:
            return
        char = chr(raw.FPDFText_GetUnicode(textpage, index))
        if char == _HYPHEN:
            continue
        if char.isspace():
            found.add(char)
            continue
        if raw.FPDFText_IsGenerated(textpage, index):
            continue
        handle = raw.FPDFText_GetTextObject(textpage, index)
        if not handle:
            continue  # nothing says how it is drawn
        address = ctypes.addressof(handle.contents)
        if address not in painted:
            painted[address] = address not in transparent and _painted(raw, textpage, index, handle)
        if painted[address] and _inside(raw, textpage, index, box):
            found.add(char)


def _painted(raw: Any, textpage: Any, index: int, handle: Any) -> bool:
    """Whether the text object `handle` of the character `index` is painted in a render mode and
    with an alpha that show, at MIN_SIZE_PT or more."""
    mode = raw.FPDFTextObj_GetTextRenderMode(handle)
    shows = (mode in _FILLED and _alpha(raw.FPDFText_GetFillColor, textpage, index) > 0) or (
        mode in _STROKED and _alpha(raw.FPDFText_GetStrokeColor, textpage, index) > 0
    )
    if not shows:
        return False
    matrix = raw.FS_MATRIX()
    if not raw.FPDFText_GetMatrix(textpage, index, matrix):
        return False
    # The smaller of the glyph's two scales, so that text squeezed flat in one direction is small.
    longest = max(math.hypot(matrix.a, matrix.b), math.hypot(matrix.c, matrix.d))
    if longest == 0:
        return False
    scale = abs(matrix.a * matrix.d - matrix.b * matrix.c) / longest
    size: float = abs(raw.FPDFText_GetFontSize(textpage, index)) * scale
    return size >= MIN_SIZE_PT


def _alpha(read: Callable[..., int], *where: Any) -> int:
    """The alpha (0 to 255) a PDFium colour getter gives; 0 when it knows no colour."""
    values = [ctypes.c_uint(0) for _ in range(4)]
    return values[3].value if read(*where, *values) else 0


def _inside(raw: Any, textpage: Any, index: int, box: Any) -> bool:
    left, right, bottom, top = (ctypes.c_double() for _ in range(4))
    if not raw.FPDFText_GetCharBox(textpage, index, left, right, bottom, top):
        return False
    x, y = (left.value + right.value) / 2, (bottom.value + top.value) / 2
    return bool(box.left <= x <= box.right and box.bottom <= y <= box.top)


def _in_transparent_forms(raw: Any, page: Any) -> set[int]:
    """The addresses of the objects drawn inside a form XObject whose own alpha is zero: a
    transparency group starts its content at full alpha, so the text object alone looks opaque."""
    found: set[int] = set()
    pending = [
        (raw.FPDFPage_GetObject(page, i), False) for i in range(raw.FPDFPage_CountObjects(page))
    ]
    while pending:
        handle, hidden = pending.pop()
        if not handle:
            continue
        if hidden:
            found.add(ctypes.addressof(handle.contents))
        if raw.FPDFPageObj_GetType(handle) != raw.FPDF_PAGEOBJ_FORM:
            continue
        hidden = hidden or _alpha(raw.FPDFPageObj_GetFillColor, handle) == 0
        pending += [
            (raw.FPDFFormObj_GetObject(handle, i), hidden)
            for i in range(raw.FPDFFormObj_CountObjects(handle))
        ]
    return found
