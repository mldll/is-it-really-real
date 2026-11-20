"""Media type sniffing, safe image decoding and thumbnails for untrusted files.

`intake.py`, `keyframes.py` and `revsearch.py` sniff a file's type here, once, from its first
bytes (never from its name). Images are decoded with a pixel guard and only by the Pillow
plugins of the types sniffed here, so an unusual format cannot reach a rarely used decoder (or
Ghostscript, which Pillow calls for EPS). Importing this module sets Pillow's own guard,
`PIL.Image.MAX_IMAGE_PIXELS`, to the skill's limit.

A decoded image tells what the pixels are, not where they came from: EXIF orientation is
applied as the file asks, and nothing here checks whether metadata is genuine.
"""

import io
import warnings
from pathlib import Path
from typing import NamedTuple

from PIL import ExifTags, Image, ImageOps

from irr_common.cli import BadInputError, RefusedError
from irr_common.intake_model import MAX_FRAMES_COUNTED, ImageInfo
from irr_common.perceptual import dhash, phash
from irr_common.sniff import SNIFF_BYTES as SNIFF_BYTES  # re-exported
from irr_common.sniff import sniff_media_type as sniff_media_type  # re-exported

MAX_IMAGE_PIXELS = 200_000_000  # larger images are refused (exit 4)
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS  # Pillow warns above this and fails above twice it

THUMBNAIL_QUALITY = 85

# Pillow plugins allowed to decode (JPEG also yields MPO, the multi-picture JPEG of cameras).
# HEIF needs a plugin and is not decoded; AVIF is decoded when this Pillow build supports it.
DECODE_FORMATS = ("JPEG", "PNG", "GIF", "WEBP", "TIFF", "AVIF")

# Exceptions Pillow's plugins raise on malformed data (UnidentifiedImageError is an OSError;
# the AVIF plugin raises RuntimeError from its decoder).
_DECODE_ERRORS = (
    OSError,
    ValueError,
    SyntaxError,
    EOFError,
    IndexError,
    KeyError,
    TypeError,
    RuntimeError,
)

# Modes that the hashes (`convert("L")`) and thumbnails (`convert("RGB")`/`"RGBA"`) accept.
# CIELab (`LAB`, from TIFF) converts to RGB only and is passed on as RGB; any other mode is
# refused as unsupported.
PIXEL_MODES = frozenset(
    {"1", "L", "LA", "P", "PA", "RGB", "RGBA", "RGBa", "RGBX", "CMYK", "YCbCr", "HSV", "I", "F"}
    | {"I;16", "I;16B", "I;16L", "I;16N"}
)
_MODES_VIA_RGB = frozenset({"LAB"})


class _Decoded(NamedTuple):
    image: Image.Image
    format: str
    mode: str
    n_frames: int
    orientation: int


def _decode(path: Path, *, orient: bool = True) -> _Decoded:
    """Decode frame 0 of `path` with the pixel guard and, with `orient`, apply its EXIF
    orientation."""
    formats = [name for name in DECODE_FORMATS if name in _registered_formats()]
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path, formats=formats) as img:
                width, height = img.size
                # Before counting frames: counting GIF frames loads frame 0.
                if width * height > MAX_IMAGE_PIXELS:
                    raise RefusedError(
                        f"image too large: {width}x{height} = {width * height} pixels "
                        f"(limit {MAX_IMAGE_PIXELS})",
                        hint="the size limit guards against decompression bombs",
                    )
                file_format = img.format or ""
                n_frames = _count_frames(img)
                img.seek(0)
                img.load()
                mode = img.mode
                if mode not in PIXEL_MODES | _MODES_VIA_RGB:
                    raise BadInputError(f"unsupported pixel mode {mode!r}: {path.name}")
                orientation = img.getexif().get(ExifTags.Base.Orientation, 1)
                image = ImageOps.exif_transpose(img) if orient else img.copy()
                if mode in _MODES_VIA_RGB:
                    image = image.convert("RGB")
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as err:
        raise RefusedError(f"image too large: {path.name}: {err}") from err
    except _DECODE_ERRORS as err:
        raise BadInputError(
            f"cannot decode image {path.name}: {type(err).__name__}: {err}",
            hint=f"supported image types: {', '.join(formats)}",
        ) from err
    if not isinstance(orientation, int) or not 1 <= orientation <= 8:
        orientation = 1  # Pillow applies only the values 1-8
    return _Decoded(image, file_format, mode, n_frames, orientation)


def _count_frames(img: Image.Image) -> int:
    """Number of frames, at most MAX_FRAMES_COUNTED. Leaves the image at some frame.

    A malformed page header met while counting makes the whole file undecodable (exit 2), even
    when frame 0 is intact, as Pillow's own `n_frames` would.
    """
    if img.format != "TIFF":
        return max(1, min(int(getattr(img, "n_frames", 1)), MAX_FRAMES_COUNTED))
    count = 1  # TIFF: seek page by page (reads only the page headers) up to the cap
    while count < MAX_FRAMES_COUNTED:
        try:
            img.seek(count)
        except EOFError:
            break
        count += 1
    return count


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


def open_image_stored(path: Path) -> Image.Image:
    """Decode frame 0 of the image at `path` as stored, without applying EXIF orientation.

    The same guarded decode and errors as `open_image`. Pixel forensics need the stored pixel
    grid (a JPEG's 8 px blocks lie on it); coordinates in it differ from the displayed picture
    when the file's orientation is not 1 (`ImageInfo.orientation` says how to map them).
    """
    return _decode(path, orient=False).image


class JpegLuma(NamedTuple):
    """The luminance plane of a JPEG as decoded without colour conversion (stored orientation),
    the quantisation table id of its first component (None when Pillow gives none) and its
    tables by id in natural (row-major) order, as Pillow reads them."""

    luma: Image.Image  # mode L
    table_id: int | None
    tables: dict[int, tuple[int, ...]]


def open_jpeg_luma(path: Path) -> JpegLuma | None:
    """The first component of the JPEG at `path` as the decoder produced it (Pillow
    `draft("YCbCr")`: no colour conversion, no EXIF orientation), or None when the file's
    colour space has no luminance plane (CMYK, YCCK, or RGB coded without a colour transform:
    Adobe transform 0 or components named R, G, B). Same guard and errors as `open_image`
    (exit 4 above the pixel limit, exit 2 for a file that is not a decodable JPEG).

    The plane is what the last compression's coefficients decode to; it is fit for reading the
    DCT of that compression, not for looking at.
    """
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(path, formats=["JPEG"]) as img:
                width, height = img.size
                if width * height > MAX_IMAGE_PIXELS:
                    raise RefusedError(
                        f"image too large: {width}x{height} = {width * height} pixels "
                        f"(limit {MAX_IMAGE_PIXELS})",
                        hint="the size limit guards against decompression bombs",
                    )
                if img.mode not in ("L", "RGB", "YCbCr") or _rgb_coded(img):
                    return None
                img.draft("YCbCr", img.size)
                img.load()
                luma = img.getchannel(0) if img.mode != "L" else img.copy()
                layers = getattr(img, "layer", None) or []
                table_id = int(layers[0][3]) if layers else None
                quantization = getattr(img, "quantization", None) or {}
                tables = {int(k): tuple(int(v) for v in t) for k, t in quantization.items()}
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as err:
        raise RefusedError(f"image too large: {path.name}: {err}") from err
    except _DECODE_ERRORS as err:
        raise BadInputError(f"cannot decode JPEG {path.name}: {type(err).__name__}: {err}") from err
    return JpegLuma(luma, table_id, tables)


def _rgb_coded(img: Image.Image) -> bool:
    """Whether a JPEG stores R, G, B planes instead of a luminance and two chroma planes."""
    if img.info.get("adobe_transform") == 0 and img.mode == "RGB":
        return True
    ids = [int(layer[0]) for layer in getattr(img, "layer", None) or []]
    return ids == [ord("R"), ord("G"), ord("B")]


def image_info(path: Path) -> ImageInfo:
    """Size, mode, format, orientation, frame count and perceptual hashes of an image file.

    Same errors as `open_image`. Deterministic for a given file and Pillow build.
    """
    return inspect_image(path)[0]


def decodes(media_type: str) -> bool:
    """True when this Pillow build decodes images of the sniffed `media_type`.

    False for HEIF (needs a plugin), for AVIF on a Pillow without AVIF support, and for every
    type that is not an image. True does not mean that a given file is decodable.
    """
    plugin = {
        "image/jpeg": "JPEG",
        "image/png": "PNG",
        "image/gif": "GIF",
        "image/webp": "WEBP",
        "image/tiff": "TIFF",
        "image/avif": "AVIF",
    }.get(media_type)
    return plugin is not None and plugin in _registered_formats()


def inspect_image(path: Path) -> tuple[ImageInfo, Image.Image]:
    """`image_info` and the decoded, oriented frame 0 (`open_image`) from one decode.

    Same errors as `open_image`.
    """
    decoded = _decode(path)
    width, height = decoded.image.size
    info = ImageInfo(
        width=width,
        height=height,
        mode=decoded.mode,
        format=decoded.format,
        orientation=decoded.orientation,
        n_frames=decoded.n_frames,
        phash=phash(decoded.image),
        dhash=dhash(decoded.image),
    )
    return info, decoded.image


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


REENCODE_QUALITY = 90
REENCODE_MAX_SIDE = 2048


def reencode_without_metadata(
    image: Image.Image, *, quality: int = REENCODE_QUALITY, max_side: int = REENCODE_MAX_SIDE
) -> bytes:
    """JPEG bytes (RGB) of `image` scaled to fit `max_side`, with no metadata at all.

    The copy to send to a search engine (ADR-0014 decision 4): the pixels are copied into a new
    image, so no EXIF (GPS, camera serial), XMP, ICC profile, comment or C2PA manifest of the
    source can travel with it. Transparent pixels are composited on white; never enlarged.
    Deterministic for a given image and Pillow build. The copy is not the subject: it is fit
    for searching, not for any measurement.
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
    clean = Image.new("RGB", rgb.size)
    clean.paste(rgb)
    buffer = io.BytesIO()
    clean.save(buffer, "JPEG", quality=quality)
    return buffer.getvalue()


PNG_COMPRESS_LEVEL = 6


def png_without_metadata(image: Image.Image) -> bytes:
    """PNG bytes (RGB, full size) of `image`, with no metadata at all.

    The copy a detector plugin reads (ADR-0021 section 7), the lossless counterpart of
    `reencode_without_metadata`: the pixels are copied into a new image, so no EXIF, XMP, ICC
    profile, text chunk or C2PA manifest of the source travels with it, and the PNG holds only
    its image chunks. Transparent pixels are composited on white; the size is kept.
    Deterministic for a given image and Pillow build. The copy is what the plugin measured, not
    the subject: its pixels equal the subject's (as RGB), its bytes do not.
    """
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        white = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
        rgb = Image.alpha_composite(white, rgba).convert("RGB")
    else:
        rgb = image.convert("RGB")
    clean = Image.new("RGB", rgb.size)
    clean.paste(rgb)
    buffer = io.BytesIO()
    clean.save(buffer, "PNG", optimize=False, compress_level=PNG_COMPRESS_LEVEL)
    return buffer.getvalue()
