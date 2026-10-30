"""JPEG fingerprint: segment layout, quantisation tables, estimated IJG quality, hints (M2-04).

A byte-level parser using the standard library only: it never decodes pixels and never raises
on bad input. Intake (`intake.py`) reports the result for every JPEG subject; matching (M3) and
forensics (M4) compare it between copies. The result describes how the file was encoded. It
does not say who made the file, whether the picture was edited, or whether it is genuine.
"""

import re
from collections.abc import Iterable

from irr_common.intake_model import (
    MAX_SEGMENTS,
    JpegFingerprint,
    JpegHint,
    JpegIdent,
    JpegParseError,
    JpegSegment,
    JpegSubsampling,
    QuantTable,
)

__all__ = [
    "HINT_MEANINGS",
    "IJG_CHROMA",
    "IJG_LUMA",
    "MAX_BASELINE",
    "MAX_EXTENDED",
    "MAX_MARKERS",
    "MAX_SEGMENTS",
    "ZIGZAG",
    "ijg_quality",
    "ijg_table",
    "jpeg_fingerprint",
]

# Position in natural (row-major) order of each zigzag index (ITU-T T.81 figure A.6).
ZIGZAG: tuple[int, ...] = (
    0, 1, 8, 16, 9, 2, 3, 10, 17, 24, 32, 25, 18, 11, 4, 5,
    12, 19, 26, 33, 40, 48, 41, 34, 27, 20, 13, 6, 7, 14, 21, 28,
    35, 42, 49, 56, 57, 50, 43, 36, 29, 22, 15, 23, 30, 37, 44, 51,
    58, 59, 52, 45, 38, 31, 39, 46, 53, 60, 61, 54, 47, 55, 62, 63,
)  # fmt: skip

# ITU-T T.81 Annex K tables K.1 (luminance) and K.2 (chrominance), natural order.
_ANNEX_K_LUMA = (
    16, 11, 10, 16, 24, 40, 51, 61,
    12, 12, 14, 19, 26, 58, 60, 55,
    14, 13, 16, 24, 40, 57, 69, 56,
    14, 17, 22, 29, 51, 87, 80, 62,
    18, 22, 37, 56, 68, 109, 103, 77,
    24, 35, 55, 64, 81, 104, 113, 92,
    49, 64, 78, 87, 103, 121, 120, 101,
    72, 92, 95, 98, 112, 100, 103, 99,
)  # fmt: skip
_ANNEX_K_CHROMA = (
    17, 18, 24, 47, 99, 99, 99, 99,
    18, 21, 26, 66, 99, 99, 99, 99,
    24, 26, 56, 99, 99, 99, 99, 99,
    47, 66, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
    99, 99, 99, 99, 99, 99, 99, 99,
)  # fmt: skip

# The Annex K tables in zigzag order, the order a DQT segment stores them.
IJG_LUMA: tuple[int, ...] = tuple(_ANNEX_K_LUMA[i] for i in ZIGZAG)
IJG_CHROMA: tuple[int, ...] = tuple(_ANNEX_K_CHROMA[i] for i in ZIGZAG)

# What each hint says, and what it does not say. Hints are descriptions of the encoding, never
# gate tags: none of them is evidence of manipulation or of authenticity on its own.
HINT_MEANINGS: dict[JpegHint, str] = {
    "IJG_STANDARD_TABLES": (
        "every quantisation table is an Annex K table scaled the IJG (libjpeg) way, typical of "
        "software built on libjpeg; it is not evidence of editing: many phones and cameras use "
        "these tables too"
    ),
    "NON_STANDARD_TABLES": (
        "at least one table is no scaled Annex K table, typical of camera firmware or another "
        "encoder; it does not identify the device and does not show the file is an original"
    ),
    "NO_EXIF": (
        "no APP1 Exif segment; metadata is stripped by most sharing sites and editors, so its "
        "absence says nothing about how the picture was made"
    ),
    "PHOTOSHOP_IRB": (
        "an APP13 Photoshop 3.0 resource block, written by Adobe software and by other tools "
        "that store IPTC data there; it does not show the picture was edited"
    ),
    "ADOBE_APP14": (
        "an APP14 Adobe segment (colour transform flag), written by Adobe and other encoders; "
        "it does not show the picture was edited"
    ),
    "C2PA_JUMBF": (
        "an APP11 JUMBF box of the C2PA manifest-store type; the manifest may be invalid, "
        "untrusted or copied, which only C2PA validation (`irr_common.c2pa_read`) decides"
    ),
    "TRAILING_DATA": (
        "bytes after the first image's end marker: further images of an MPF file, a thumbnail, "
        "padding, or appended data; it does not say what the bytes are"
    ),
    "MPF_MULTI_IMAGE": (
        "an APP2 MPF segment: the file declares further images (depth maps, previews, gain "
        "maps), common for phone photos; it says nothing about the main picture's history"
    ),
}

# libjpeg's quality range and its quantisation clamps: 255 with force_baseline (8-bit tables),
# 32767 without it, where libjpeg writes a 16-bit table once an entry exceeds 255 (quality <= 23).
_QUALITIES = range(1, 101)
MAX_BASELINE = 255
MAX_EXTENDED = 32767
# Standalone markers (TEM, RST) and markers between scans are handled one at a time; this bounds
# the work a crafted file can cause (a real progressive file has a few dozen).
MAX_MARKERS = 10_000

_SOI = 0xD8
_EOI = 0xD9
_SOS = 0xDA
_DQT = 0xDB
_DRI = 0xDD
_SOF_MARKERS = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
_STANDALONE = frozenset({0x01, *range(0xD0, 0xD8)})  # TEM, RST0-7: no length field
_NAMES = {0xC4: "DHT", 0xC8: "JPG", 0xCC: "DAC", _SOS: "SOS", _DQT: "DQT", 0xDC: "DNL"}
_NAMES |= {_DRI: "DRI", 0xDE: "DHP", 0xDF: "EXP", 0xFE: "COM"}

# A marker inside entropy-coded data: 0xFF followed by anything but stuffing (0x00), a restart
# marker (RST0-7) or a fill byte (another 0xFF, which this pattern then matches itself).
_MARKER_IN_SCAN = re.compile(rb"\xff[\x01-\xcf\xd8-\xfe]")
_FILL = re.compile(rb"\xff{2,}")

# APPn signatures: (marker, payload prefix) -> ident. APP11 JUMBF is checked separately.
_APP_SIGNATURES: tuple[tuple[int, bytes, JpegIdent], ...] = (
    (0xE0, b"JFIF\x00", "JFIF"),
    (0xE1, b"Exif\x00", "Exif"),
    (0xE1, b"http://ns.adobe.com/xap/1.0/\x00", "XMP"),
    (0xE1, b"http://ns.adobe.com/xmp/extension/\x00", "ExtendedXMP"),
    (0xE2, b"ICC_PROFILE\x00", "ICC_PROFILE"),
    (0xE2, b"MPF\x00", "MPF"),
    (0xED, b"Photoshop 3.0\x00", "Photoshop 3.0"),
    (0xEE, b"Adobe", "Adobe"),
)
_APP11 = 0xEB
# JPEG XT APP11: common identifier "JP", box instance (2), sequence number (4), then a JUMBF
# superbox header (LBox 4, TBox "jumb"); the first segment's description box ("jumd") follows
# with its 16-byte type, which for a C2PA manifest store begins with "c2pa". A superbox with
# LBox 1 (an 8-byte XLBox) is not recognised; c2pa-rs does not write one.
_JUMBF_TBOX = slice(12, 16)
_JUMD_TBOX = slice(20, 24)
_JUMD_TYPE = slice(24, 28)


def ijg_table(base: Iterable[int], quality: int, clamp: int = MAX_BASELINE) -> tuple[int, ...]:
    """Scale an Annex K table to an IJG quality (1-100) as libjpeg's `jpeg_set_quality` does.

    Integer arithmetic as in libjpeg, clamped to 1-`clamp` (255 with force_baseline, 32767
    for a 16-bit table). The result is the
    table a libjpeg-based encoder writes at that quality; another encoder may write the same
    table, so a match does not name the software.
    """
    if quality not in _QUALITIES:
        raise ValueError(f"quality must be 1-100, got {quality}")
    scale = 5000 // quality if quality < 50 else 200 - 2 * quality
    return tuple(max(1, min(clamp, (t * scale + 50) // 100)) for t in base)


def ijg_quality(
    values: Iterable[int], base: Iterable[int], clamp: int = MAX_BASELINE
) -> tuple[int, bool]:
    """The IJG quality whose scaled `base` table is nearest to `values`, and whether it is exact.

    Nearest by sum of absolute differences; ties go to the higher quality. Both tables in the
    same order. A non-exact result is the closest standard setting, not the encoder's setting.
    """
    table, reference = tuple(values), tuple(base)
    best_q, best_sad = 0, -1
    for q in _QUALITIES:
        sad = sum(abs(a - b) for a, b in zip(table, ijg_table(reference, q, clamp), strict=True))
        if best_sad < 0 or sad <= best_sad:
            best_q, best_sad = q, sad
    return best_q, best_sad == 0


def _marker_name(marker: int) -> str:
    if marker in _SOF_MARKERS:
        return f"SOF{marker - 0xC0}"
    if 0xE0 <= marker <= 0xEF:
        return f"APP{marker - 0xE0}"
    if 0xF0 <= marker <= 0xFD:
        return f"JPG{marker - 0xF0}"
    return _NAMES.get(marker, f"RES{marker:02X}")


def _app_ident(marker: int, payload: bytes) -> JpegIdent | None:
    for app, prefix, ident in _APP_SIGNATURES:
        if marker == app and payload.startswith(prefix):
            return ident
    if marker == _APP11 and payload[:2] == b"JP" and payload[_JUMBF_TBOX] == b"jumb":
        return "JUMBF"
    return None


def _is_c2pa_jumbf(payload: bytes) -> bool:
    # Only the C2PA manifest-store type, not any JUMBF box: a non-C2PA box would otherwise read
    # "C2PA_JUMBF" beside a C2PA result with no manifest (M2-04, approved by the maintainer).
    return payload[_JUMD_TBOX] == b"jumd" and payload[_JUMD_TYPE] == b"c2pa"


def _parse_dqt(payload: bytes) -> list[tuple[int, int, tuple[int, ...]]] | None:
    """(id, precision, values in zigzag order) per table, or None when the segment is malformed."""
    tables: list[tuple[int, int, tuple[int, ...]]] = []
    pos = 0
    while pos < len(payload):
        precision, table_id = payload[pos] >> 4, payload[pos] & 0x0F
        size = 128 if precision == 1 else 64
        if precision > 1 or table_id > 3 or pos + 1 + size > len(payload):
            return None
        raw = payload[pos + 1 : pos + 1 + size]
        if precision == 1:
            values = tuple(int.from_bytes(raw[i : i + 2], "big") for i in range(0, 128, 2))
        else:
            values = tuple(raw)
        tables.append((table_id, precision, values))
        pos += 1 + size
    return tables or None


def _parse_sof(payload: bytes) -> tuple[int, int, list[tuple[int, int, int]]] | None:
    """(width, height, [(h, v, table id)] per component), or None when malformed."""
    if len(payload) < 6:
        return None
    height = int.from_bytes(payload[1:3], "big")
    width = int.from_bytes(payload[3:5], "big")
    count = payload[5]
    if count == 0 or len(payload) != 6 + 3 * count:
        return None
    components = []
    for i in range(count):
        sampling, table_id = payload[7 + 3 * i], payload[8 + 3 * i]
        components.append((sampling >> 4, sampling & 0x0F, table_id))
    return width, height, components


_RATIOS: dict[tuple[int, int], JpegSubsampling] = {
    (1, 1): "4:4:4",
    (2, 1): "4:2:2",
    (2, 2): "4:2:0",
    (4, 1): "4:1:1",
}


def _subsampling(components: list[tuple[int, int, int]]) -> JpegSubsampling | None:
    """J:a:b notation from the sampling factors; None for a single (greyscale) component.

    Luma factors are divided by the (equal) chroma factors, so a file with every component at
    2x2 is 4:4:4; unequal chroma factors give `other`.
    """
    if len(components) < 2:
        return None
    (h, v, _), others = components[0], {(ch, cv) for ch, cv, _ in components[1:]}
    if len(others) != 1:
        return "other"
    ((ch, cv),) = others
    if ch == 0 or cv == 0 or h % ch or v % cv:
        return "other"
    return _RATIOS.get((h // ch, v // cv), "other")


def _find_eoi(data: bytes, pos: int) -> int | JpegParseError:
    """Offset just past the EOI that ends the image whose first scan starts at `pos`.

    Skips entropy-coded data and the marker segments between scans (progressive files). A parse
    error when the data ends first (or a segment length runs past the end) or more than
    `MAX_MARKERS` markers come before the EOI.
    """
    missing: JpegParseError = "no EOI marker after the first SOS"
    for _ in range(MAX_MARKERS):
        match = _MARKER_IN_SCAN.search(data, pos)
        if match is None:
            return missing
        marker = data[match.start() + 1]
        if marker == _EOI:
            return match.end()
        if marker in _STANDALONE or marker == _SOI:
            pos = match.end()
            continue
        if match.end() + 2 > len(data):
            return missing
        length = int.from_bytes(data[match.end() : match.end() + 2], "big")
        if length < 2 or match.end() + length > len(data):
            return missing
        pos = match.end() + length
    return "more than 10000 markers after the first SOS"  # MAX_MARKERS


class _Parse:
    """Mutable state of one parse; `result()` freezes it into a `JpegFingerprint`."""

    def __init__(self) -> None:
        self.segments: list[JpegSegment] = []
        self.tables: dict[int, tuple[int, tuple[int, ...]]] = {}
        self.sof: str | None = None
        self.width: int | None = None
        self.height: int | None = None
        self.components: list[tuple[int, int, int]] = []
        self.restart_interval: int | None = None
        self.c2pa = False
        self.reached_sos = False
        self.trailing_bytes = 0
        self.error: JpegParseError | None = None

    def result(self) -> JpegFingerprint:
        luma_id = self.components[0][2] if self.components else 0
        quant_tables = []
        for table_id in sorted(self.tables):
            precision, values = self.tables[table_id]
            base = IJG_LUMA if table_id == luma_id else IJG_CHROMA
            clamp = MAX_EXTENDED if precision == 1 else MAX_BASELINE
            quality, exact = ijg_quality(values, base, clamp)
            quant_tables.append(
                QuantTable(
                    id=table_id,
                    precision=precision,
                    values=list(values),
                    ijg_quality=quality,
                    ijg_exact=exact,
                )
            )
        luma = next((t for t in quant_tables if t.id == luma_id), None)
        return JpegFingerprint(
            is_jpeg=True,
            segments=self.segments,
            sof=self.sof,
            width=self.width,
            height=self.height,
            subsampling=_subsampling(self.components),
            quant_tables=quant_tables,
            estimated_quality=luma.ijg_quality if luma else None,
            restart_interval=self.restart_interval,
            trailing_bytes=self.trailing_bytes,
            hints=self._hints(quant_tables),
            parse_error=self.error,
        )

    def _hints(self, quant_tables: list[QuantTable]) -> list[JpegHint]:
        idents = {s.ident for s in self.segments}
        hints: set[JpegHint] = set()
        if quant_tables:
            exact = all(t.ijg_exact for t in quant_tables)
            hints.add("IJG_STANDARD_TABLES" if exact else "NON_STANDARD_TABLES")
        if self.reached_sos and "Exif" not in idents:  # absence only once the headers are read
            hints.add("NO_EXIF")
        if "Photoshop 3.0" in idents:
            hints.add("PHOTOSHOP_IRB")
        if "Adobe" in idents:
            hints.add("ADOBE_APP14")
        if self.c2pa:
            hints.add("C2PA_JUMBF")
        if self.trailing_bytes:
            hints.add("TRAILING_DATA")
        if "MPF" in idents:
            hints.add("MPF_MULTI_IMAGE")
        return sorted(hints)

    def segment(self, marker: int, payload: bytes) -> JpegParseError | None:
        """Record one segment; a parse error for a malformed DQT, SOF or DRI."""
        ident = _app_ident(marker, payload) if 0xE0 <= marker <= 0xEF else None
        self.segments.append(
            JpegSegment(marker=_marker_name(marker), length=len(payload) + 2, ident=ident)
        )
        if ident == "JUMBF" and _is_c2pa_jumbf(payload):
            self.c2pa = True
        if marker == _DQT:
            tables = _parse_dqt(payload)
            if tables is None:
                return "malformed DQT segment"
            for table_id, precision, values in tables:
                self.tables[table_id] = (precision, values)
        elif marker in _SOF_MARKERS and self.sof is None:
            sof = _parse_sof(payload)
            if sof is None:
                return "malformed SOF segment"
            self.sof = _marker_name(marker)
            self.width, self.height, self.components = sof
        elif marker == _DRI:
            if len(payload) != 2:
                return "malformed DRI segment"
            self.restart_interval = int.from_bytes(payload, "big")
        return None


def _parse(data: bytes, state: _Parse) -> JpegParseError | None:
    """Walk the marker segments from after SOI to the first SOS, then find the EOI."""
    pos, standalone = 2, 0
    while True:
        if (fill := _FILL.match(data, pos)) is not None:
            pos = fill.end() - 1  # fill bytes before a marker: keep the last 0xFF
        if pos + 2 > len(data):
            return "file ends inside the marker segments"
        if data[pos] != 0xFF:
            return "expected a marker"
        marker = data[pos + 1]
        pos += 2
        if marker in _STANDALONE:
            standalone += 1
            if standalone > MAX_MARKERS:
                return "more than 10000 standalone markers before the first SOS"  # MAX_MARKERS
            continue
        if marker == _SOI:
            return "SOI marker inside the file"
        if marker == _EOI:
            return "EOI before the first SOS"
        if pos + 2 > len(data):
            return "file ends inside the marker segments"
        length = int.from_bytes(data[pos : pos + 2], "big")
        if length < 2:
            return "segment length below 2"
        if pos + length > len(data):
            return "segment length runs past the end of the file"
        if len(state.segments) == MAX_SEGMENTS:
            return "more than 1000 segments before the first SOS"  # MAX_SEGMENTS
        error = state.segment(marker, data[pos + 2 : pos + length])
        if error is not None:
            return error
        pos += length
        if marker == _SOS:
            state.reached_sos = True
            end = _find_eoi(data, pos)
            if isinstance(end, str):
                return end
            state.trailing_bytes = len(data) - end
            return None


def jpeg_fingerprint(data: bytes) -> JpegFingerprint:
    """Describe how the JPEG in `data` was encoded; never raises on malformed input.

    Data without a SOI marker gives `is_jpeg=False` and nothing else. A malformed file gives
    the fields read before the problem and a fixed `parse_error` message. The result depends on
    the bytes only (no pixels are decoded): it says which tables, layout and segments the
    encoder wrote, not whether the picture was edited or who made it (`HINT_MEANINGS`).
    """
    if data[:2] != b"\xff\xd8":
        return JpegFingerprint(
            is_jpeg=False,
            segments=[],
            sof=None,
            width=None,
            height=None,
            subsampling=None,
            quant_tables=[],
            estimated_quality=None,
            restart_interval=None,
            trailing_bytes=0,
            hints=[],
            parse_error=None,
        )
    state = _Parse()
    state.error = _parse(data, state)
    return state.result()
