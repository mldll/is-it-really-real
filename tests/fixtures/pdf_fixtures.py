"""Synthetic PDF files for the tests of `irr_common/pdf_text.py` and `fetch.py` (task M11-02).

Written byte by byte with the standard library, so a test says exactly what each file draws and
how. No third-party content: the words are made up here, and no font file is embedded (the text
uses the standard font Helvetica with a `ToUnicode` map, so any script can be written; what the
glyphs look like is not what is tested). The same arguments give the same bytes.

    from tests.fixtures.pdf_fixtures import Page, line, pdf
    data = pdf([Page(line("Flood in the old town.", y=700))])
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

LETTER = (0, 0, 612, 792)
# The padding string of the standard security handler (ISO 32000-1, 7.6.3.3, algorithm 2).
_PAD = bytes.fromhex("28BF4E5E4E758A4164004E56FFFA01082E2E00B6D0683E802F0CA9FE6453697A")


@dataclass(frozen=True)
class Text:
    """Words and the operators that draw them; `{}` in `operators` is the string shown."""

    words: str
    operators: str


@dataclass(frozen=True)
class Page:
    """One page: its texts in drawing order. `extra` goes into the page's dictionary as written
    (`/CropBox [...]`, `/Rotate 90`); a page with `media_box` None inherits the document's."""

    texts: Sequence[Text]
    extra: str = ""
    media_box: tuple[int, int, int, int] | None = LETTER


@dataclass
class _Font:
    """One byte code per character used, from 33 on; the `ToUnicode` map says which it is. The
    characters of `unnamed` have the code given there, and nothing says which they are."""

    unnamed: Mapping[str, int] = field(default_factory=dict)
    codes: dict[str, int] = field(default_factory=dict)

    def _code(self, char: str) -> int:
        if char in self.unnamed:
            return self.unnamed[char]
        if char == " ":
            return 32
        if char not in self.codes:
            taken = {*self.unnamed.values(), *self.codes.values()}
            free = (code for code in range(33, 256) if code not in taken)
            if (code := next(free, None)) is None:
                raise ValueError("a test PDF holds at most 223 different characters")
            self.codes[char] = code
        return self.codes[char]

    def show(self, words: str) -> str:
        return f"<{''.join(f'{self._code(char):02x}' for char in words)}>"

    def to_unicode(self) -> bytes:
        rows = [] if 32 in self.unnamed.values() else ["<20> <0020>"]
        rows += [
            f"<{code:02x}> <{char.encode('utf-16-be').hex()}>" for char, code in self.codes.items()
        ]
        blocks = [rows[i : i + 100] for i in range(0, len(rows), 100)]
        mapped = "\n".join(f"{len(b)} beginbfchar\n" + "\n".join(b) + "\nendbfchar" for b in blocks)
        return (
            "/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n"
            "/CMapName /Test def /CMapType 2 def\n"
            f"1 begincodespacerange <00> <ff> endcodespacerange\n{mapped}\n"
            "endcmap end end"
        ).encode("ascii")


def line(
    words: str,
    *,
    y: float = 700,
    x: float = 72,
    size: float = 12,
    before: str = "",
    render: int = 0,
) -> Text:
    """`words` at `x`, `y` in `size` points and text render mode `render`, after the operators
    `before` (a graphics state, a colour)."""
    return Text(words, f"q {before} BT /F1 {size} Tf {render} Tr {x} {y} Td {{}} Tj ET Q")


def _rc4(key: bytes, data: bytes) -> bytes:
    state = list(range(256))
    j = 0
    for i in range(256):
        j = (j + state[i] + key[i % len(key)]) % 256
        state[i], state[j] = state[j], state[i]
    out = bytearray()
    i = j = 0
    for byte in data:
        i = (i + 1) % 256
        j = (j + state[i]) % 256
        state[i], state[j] = state[j], state[i]
        out.append(byte ^ state[(state[i] + state[j]) % 256])
    return bytes(out)


def _stream(data: bytes, entries: str = "") -> bytes:
    return b"<< %s /Length %d >>\nstream\n%s\nendstream" % (entries.encode(), len(data), data)


def _type3(font: _Font, scale: float, glyph: int) -> bytes:
    """The Type 3 font of the codes `font` gave out, each drawn by the object `glyph` (a full stop
    by the one after it, an unnamed space by the empty one after that). Its glyph names (`/g48`)
    mean nothing to a reader. It names a
    `/BaseFont`, which such a font has no use for, so nothing can tell it by a missing name."""
    drawn = {code: char for char, code in (*font.codes.items(), *font.unnamed.items())}
    codes = sorted(drawn)
    names = " ".join(f"{code} /g{code}" for code in codes)
    objects = {".": glyph + 1, " ": glyph + 2}
    procs = " ".join(f"/g{code} {objects.get(drawn[code], glyph)} 0 R" for code in codes)
    named = "/ToUnicode 4 0 R" if font.codes else ""
    return (
        "<< /Type /Font /Subtype /Type3 /BaseFont /Helvetica /FontBBox [0 0 1000 1000] "
        f"/FontMatrix [{scale:.6f} 0 0 {scale:.6f} 0 0] /FirstChar {codes[0]} "
        f"/LastChar {codes[-1]} /Widths [{'1000 ' * (codes[-1] - codes[0] + 1)}] "
        f"/Encoding << /Differences [{names}] >> /CharProcs << {procs} >> {named} >>"
    ).encode("ascii")


def pdf(
    pages: Sequence[Page],
    *,
    title: str | None = None,
    password: str | None = None,
    states: str = "",
    forms: Sequence[tuple[Text, str]] = (),
    root: str = "",
    type3: float | None = None,
    unnamed: Mapping[str, int] | None = None,
) -> bytes:
    """The file: `pages`, the metadata title `title`, encrypted for the user password `password`
    (40-bit RC4). `states` are entries of the pages' `/ExtGState` (`/T0 << /ca 0 >>`), `forms`
    the form XObjects `/X0`, `/X1`, ... (a text and further dictionary entries), `root` further
    entries of the document's catalog. With `type3` the font is a Type 3 one: every glyph is a
    square of 700 units (a full stop one of 106), scaled by that factor in the font's own matrix.
    `unnamed` makes characters of `pages` and `forms` glyphs that the font does not name, each with
    its code (0 to 255); the font is then a Type 3 one, and names nothing at all when every
    character is there."""
    font = _Font(unnamed or {})
    if unnamed and type3 is None:
        type3 = 0.001
    first_page = 6 + len(forms)
    kids = " ".join(f"{first_page + 2 * i} 0 R" for i in range(len(pages)))
    names = " ".join(f"/X{i} {6 + i} 0 R" for i in range(len(forms)))
    shared = f"/Font << /F1 3 0 R >> /ExtGState << {states} >>"
    contents = [
        "\n".join(t.operators.replace("{}", font.show(t.words)) for t in page.texts).encode()
        for page in pages
    ]
    drawn = [t.operators.replace("{}", font.show(t.words)).encode() for t, _ in forms]
    info = "" if title is None else f"/Title <feff{title.encode('utf-16-be').hex()}>"
    objects: list[bytes] = [
        f"<< /Type /Catalog /Pages 2 0 R {root} >>".encode(),
        (
            f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} /MediaBox [0 0 612 792] "
            f"/Resources << {shared} /XObject << {names} >> >> >>"
        ).encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 4 0 R >>"
        if type3 is None
        else _type3(font, type3, 6 + len(forms) + 2 * len(pages)),
        _stream(font.to_unicode()),
        f"<< {info} >>".encode(),
    ]
    objects += [
        _stream(
            data,
            "/Type /XObject /Subtype /Form /BBox [0 0 612 792] "
            f"/Resources << {shared} >> {entries}",
        )
        for data, (_, entries) in zip(drawn, forms, strict=True)
    ]
    for i, page in enumerate(pages):
        box = "" if page.media_box is None else f"/MediaBox [{' '.join(map(str, page.media_box))}]"
        objects.append(
            (
                f"<< /Type /Page /Parent 2 0 R {box} {page.extra} "
                f"/Contents {first_page + 2 * i + 1} 0 R >>"
            ).encode()
        )
        objects.append(_stream(contents[i]))
    if type3 is not None:
        objects.append(_stream(b"1000 0 0 0 700 700 d1 0 0 700 700 re f"))
        objects.append(_stream(b"1000 0 0 0 106 106 d1 0 0 106 106 re f"))
        objects.append(_stream(b"1000 0 0 0 0 0 d1"))
    trailer = f"/Size {len(objects) + 1} /Root 1 0 R /Info 5 0 R"
    if password is not None:
        objects, trailer = _encrypted(objects, trailer, password)
    out = bytearray(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< %s >>\nstartxref\n%d\n%%%%EOF\n" % (trailer.encode(), start)
    return bytes(out)


def _encrypted(objects: list[bytes], trailer: str, password: str) -> tuple[list[bytes], str]:
    """The objects with their streams encrypted (standard security handler, revision 2), and the
    trailer that names the encryption dictionary. Strings are left as they are: a reader cannot
    open the file without the password, which is all the tests need."""
    padded = (password.encode("ascii") + _PAD)[:32]
    owner = _rc4(hashlib.md5(padded).digest()[:5], padded)  # noqa: S324 - the format's own hash
    file_id = b"0123456789abcdef"
    seed = padded + owner + (-4).to_bytes(4, "little", signed=True) + file_id
    key = hashlib.md5(seed).digest()[:5]  # noqa: S324 - the format's own hash
    sealed = []
    for number, body in enumerate(objects, start=1):
        head, mark, rest = body.partition(b"\nstream\n")
        if mark:
            data = rest.removesuffix(b"\nendstream")
            salt = number.to_bytes(3, "little") + b"\0\0"
            own = hashlib.md5(key + salt).digest()[:10]  # noqa: S324 - the format's own hash
            body = head + mark + _rc4(own, data) + b"\nendstream"
        sealed.append(body)
    sealed.append(
        b"<< /Filter /Standard /V 1 /R 2 /O <%s> /U <%s> /P -4 >>"
        % (owner.hex().encode(), _rc4(key, _PAD).hex().encode())
    )
    number = len(sealed)
    size = trailer.replace(f"/Size {number}", f"/Size {number + 1}")
    ident = file_id.hex()
    return sealed, f"{size} /Encrypt {number} 0 R /ID [<{ident}> <{ident}>]"
