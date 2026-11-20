"""Media types sniffed from a file's first bytes, without Pillow (M2-01; moved here in M6-06).

`media` re-exports `sniff_media_type` and `SNIFF_BYTES`; the board imports this module, which
needs only the standard library, to tell a picture from other files (ADR-0028 Q1: an
`observed` item cites a picture).
"""

import struct

__all__ = ["IMAGE_TYPES", "SNIFF_BYTES", "sniff_media_type"]

SNIFF_BYTES = 64
# Every image type `sniff_media_type` names; anything else (video, text, unknown) is no picture.
IMAGE_TYPES = frozenset(
    {"image/jpeg", "image/png", "image/gif", "image/webp", "image/tiff", "image/heif", "image/avif"}
)

_HEIF_BRANDS = frozenset({b"heic", b"heix", b"mif1"})
_AVIF_BRANDS = frozenset({b"avif"})
_QUICKTIME_BOXES = frozenset({b"moov", b"mdat", b"wide"})


def sniff_media_type(head: bytes) -> str | None:
    """Media type from the file's first 64 bytes (more are ignored), or None if unrecognised.

    Images: image/jpeg, image/png, image/gif, image/webp, image/tiff, image/heif (`ftyp` brands
    heic, heix, mif1), image/avif (brand avif, or mif1 listing avif as compatible). Video:
    video/quicktime (brand `qt  `, or a file starting with a `moov`, `mdat` or `wide` box),
    video/mp4 (any other `ftyp` brand), video/webm (EBML header; Matroska files report webm
    too). Text, playlists (HLS `#EXTM3U`, ffconcat), SVG, BMP and anything else give None.
    The answer names the container the bytes announce; it does not prove the rest of the file
    is valid.
    """
    head = head[:SNIFF_BYTES]
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    if head.startswith(b"RIFF") and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if head.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm"
    box = head[4:8]
    if box == b"ftyp" and len(head) >= 12:
        return _sniff_ftyp(head)
    if box in _QUICKTIME_BOXES:
        return "video/quicktime"
    return None


def _sniff_ftyp(head: bytes) -> str:
    """Type of an ISO base media file from its `ftyp` box (major and compatible brands)."""
    (box_size,) = struct.unpack(">I", head[0:4])
    start = 8
    if box_size == 1:  # 64-bit size follows the box type
        box_size = int.from_bytes(head[8:16], "big")
        start = 16
    major = head[start : start + 4]
    end = min(max(box_size, start + 8), len(head))
    compatible = {head[i : i + 4] for i in range(start + 8, end - 3, 4)}
    if major in _AVIF_BRANDS or (major == b"mif1" and compatible & _AVIF_BRANDS):
        return "image/avif"
    if major in _HEIF_BRANDS:
        return "image/heif"
    if major == b"qt  ":
        return "video/quicktime"
    return "video/mp4"
