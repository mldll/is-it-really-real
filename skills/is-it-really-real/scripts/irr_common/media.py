"""Media type sniffing, safe image decoding and thumbnails for untrusted files.

`intake.py` and `keyframes.py` sniff a file's type here, once, from its first bytes (never from
its name). Images are decoded with a pixel guard and only by the Pillow plugins of the types
sniffed here, so an unusual format cannot reach a rarely used decoder (or Ghostscript, which
Pillow calls for EPS). Importing this module sets Pillow's own guard,
`PIL.Image.MAX_IMAGE_PIXELS`, to the skill's limit.

A decoded image tells what the pixels are, not where they came from: EXIF orientation is
applied as the file asks, and nothing here checks whether metadata is genuine.
"""

import io
import struct
import warnings
from pathlib import Path
from typing import NamedTuple

from PIL import ExifTags, Image, ImageOps

from irr_common.cli import BadInputError, RefusedError
from irr_common.intake_model import ImageInfo
from irr_common.perceptual import dhash, phash

MAX_IMAGE_PIXELS = 200_000_000  # larger images are refused (exit 4)
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS  # Pillow warns above this and fails above twice it

SNIFF_BYTES = 64
THUMBNAIL_QUALITY = 85

# Pillow plugins allowed to decode (JPEG also yields MPO, the multi-picture JPEG of cameras).
# HEIF needs a plugin and is not decoded; AVIF is decoded when this Pillow build supports it.
DECODE_FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "TIFF", "AVIF")

# Exceptions Pillow's plugins raise on malformed data (UnidentifiedImageError is an OSError).
_DECODE_ERRORS = (OSError, ValueError, SyntaxError, EOFError, IndexError, KeyError, TypeError)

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
    major = head[8:12]
    (box_size,) = struct.unpack(">I", head[0:4])
    end = min(max(box_size, 16), len(head))
    compatible = {head[i : i + 4] for i in range(16, end - 3, 4)}
    if major in _AVIF_BRANDS or (major == b"mif1" and compatible & _AVIF_BRANDS):
        return "image/avif"
    if major in _HEIF_BRANDS:
        return "image/heif"
    if major == b"qt  ":
        return "video/quicktime"
    return "video/mp4"


class _Decoded(NamedTuple):
    image: Image.Image
    format: str
    mode: str
    n_frames: int
    orientation: int


def _decode(path: Path) -> _Decoded:
    """Decode frame 0 of `path` with the pixel guard and apply its EXIF orientation."""
    formats = [name for name in DECODE_FORMATS if name in _registered_formats()]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path, formats=formats) as img:
                width, height = img.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise RefusedError(
                        f"image too large: {width}x{height} = {width * height} pixels "
                        f"(limit {MAX_IMAGE_PIXELS})",
                        hint="the size limit guards against decompression bombs",
                    )
                file_format = img.format or ""
                n_frames = int(getattr(img, "n_frames", 1))
                img.seek(0)
                img.load()
                mode = img.mode
                orientation = img.getexif().get(ExifTags.Base.Orientation, 1)
                image = ImageOps.exif_transpose(img)
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as err:
        raise RefusedError(f"image too large: {path.name}: {err}") from err
    except _DECODE_ERRORS as err:
        raise BadInputError(
            f"cannot decode image {path.name}: {type(err).__name__}: {err}",
            hint=f"supported image types: {', '.join(formats)}",
        ) from err
    if not isinstance(orientation, int) or not 1 <= orientation <= 8:
        orientation = 1  # Pillow applies only the values 1-8
    return _Decoded(image, file_format, mode, max(n_frames, 1), orientation)


def _registered_formats() -> set[str]:
    Image.init()
    return set(Image.OPEN)


def open_image(path: Path) -> Image.Image:
    """Decode frame 0 of the image at `path`, oriented as its EXIF asks.

    Raises RefusedError (exit 4) when frame 0 has more than MAX_IMAGE_PIXELS pixels (checked
    before decoding) or Pillow reports a decompression bomb, and BadInputError (exit 2) when
    the file is missing, unreadable, truncated or not one of the decoded types. The returned
    image is detached from the file. Later frames of an animation are not read.
    """
    return _decode(path).image


def image_info(path: Path) -> ImageInfo:
    """Size, mode, format, orientation, frame count and perceptual hashes of an image file.

    Same errors as `open_image`. Deterministic for a given file and Pillow build.
    """
    decoded = _decode(path)
    width, height = decoded.image.size
    return ImageInfo(
        width=width,
        height=height,
        mode=decoded.mode,
        format=decoded.format,
        orientation=decoded.orientation,
        n_frames=decoded.n_frames,
        phash=phash(decoded.image),
        dhash=dhash(decoded.image),
    )


def make_thumbnail(image: Image.Image, max_side: int = 512) -> bytes:
    """JPEG bytes (quality 85, RGB) of `image` scaled to fit `max_side`, never enlarged.

    Transparent pixels are composited on white. The thumbnail is for people to look at; it
    keeps no metadata and is not suitable for forensic measurements.
    """
    if max_side < 1:
        raise ValueError(f"max_side must be at least 1, got {max_side}")
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        rgb = Image.alpha_composite(white, rgba).convert("RGB")
    else:
        rgb = image.convert("RGB")
    rgb.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    rgb.save(buffer, "JPEG", quality=THUMBNAIL_QUALITY)
    return buffer.getvalue()
