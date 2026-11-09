"""Pixel forensics on numpy arrays: error level analysis and noise residual (M4-01), JPEG
double compression (M4-02); ADR-0021.

Pure functions on decoded pixels (no file I/O; the JPEG re-save of ELA and the map PNGs are
encoded in memory with Pillow). `forensics.py` decodes the subject's stored pixels and writes
the record; `board.py` never imports this module (it needs OpenCV, numpy and Pillow).

Both methods compare blocks of one picture with the rest of the same picture by a robust
z-score (median and MAD of the picture's blocks), and `ranked_regions` turns the blocks beyond
a threshold into ranked regions. A region says that a block statistic stands out there, not
why: edges, text and saturated areas raise ELA; exposure, focus, denoising and smooth areas
(sky) change the noise level of genuine photos. Thresholds are provisional (ADR-0021
section 4, measured in M4-06).

Summary keys (rounded by the caller):

- `ela`: `block_median`, `block_mad` (of the 16 px block means of the largest absolute channel
  difference to the re-save), `flagged_fraction` (blocks with z >= `ELA_Z_MIN`), `scale` (1.0).
- `jpeg_dq`: a structured summary (`forensics_model.JpegDqSummary`; `jpeg_dq` documents it).
- `noise`: `sigma_median` (median noise sigma of the defined blocks), `log_mad` (MAD of their
  ln sigma), `defined_fraction` (blocks with enough low-gradient unclipped pixels),
  `flagged_fraction` (defined blocks with |z| >= `NOISE_Z_MIN`), `scale` (below 1 when the
  picture was area-reduced to at most `MAX_PIXELS`: the nominal linear ratio
  sqrt(MAX_PIXELS / pixels); the reduced size is floored, and regions are mapped back with the
  ratio of the actual sizes). Without any defined block, `sigma_median` and `log_mad` are
  absent.

Results are deterministic for one build of OpenCV, numpy and Pillow (one OpenCV thread, no
randomness); other builds, in particular another libjpeg in Pillow, can change the last digits.
"""

import io
import math
import warnings
from dataclasses import dataclass
from typing import Any, Literal

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from irr_common.jpegfp import ZIGZAG

_cv: Any = cv2  # OpenCV's stubs type results loosely; results are converted where used

MAD_SCALE = 1.4826  # MAD -> standard deviation of a normal distribution
MAX_PIXELS = 40_000_000  # ELA above this is not applicable; noise runs on a reduced copy

# ELA (M4-01 spec; provisional, M4-06).
ELA_QUALITY = 90
ELA_SUBSAMPLING = 2  # Pillow's code for 4:2:0
ELA_BLOCK = 16
ELA_Z_MIN = 6.0
ELA_MIN_BLOCKS = 4
ELA_MAD_FLOOR = 0.5  # added to 1.4826 * MAD in the z denominator (grey levels)
ELA_MAP_Z = 12.0  # map: clip(z, 0, 12) * 255 / 12

# Noise residual (M4-01 spec; provisional, M4-06).
NOISE_BLOCK = 32
NOISE_Z_MIN = 3.0
NOISE_MIN_BLOCKS = 4
NOISE_MEDIAN_KERNEL = 3
NOISE_BLUR_SIGMA = 2.0  # the gradient is taken on a blurred copy, so it follows the scene
NOISE_MIN_PIXELS = 256  # low-gradient unclipped pixels a block needs to be defined
NOISE_SIGMA_FLOOR = 0.25
NOISE_MAD_FLOOR = 0.05  # added to 1.4826 * MAD of ln sigma in the z denominator
NOISE_CLIP_LOW = 5  # pixels with L <= 5 or L >= 250 are left out (clipped)
NOISE_CLIP_HIGH = 250
NOISE_MAP_Z = 6.0  # map: 128 + clip(z, -6, 6) * 127 / 6

_BAND_BLOCKS = 8  # block rows processed at once (bounds memory on large pictures)
_NOISE_MARGIN = 16  # rows of context above and below a band (blur radius 8 + Sobel 1)

Direction = Literal["high", "low", "differs"]
Floats = NDArray[np.float64]
Bytes8 = NDArray[np.uint8]


class TooSmallError(ValueError):
    """The picture has no whole block for the method."""


@dataclass(frozen=True)
class RegionBox:
    """A region before ranking: bounding box of its blocks in pixels, its score (the mean of
    the method's block scores: |z|, or the ghost depth), its number of blocks and direction."""

    x: int
    y: int
    width: int
    height: int
    score: float
    blocks: int
    direction: Direction


@dataclass(frozen=True)
class Measure:
    """One method's outcome on one picture: `summary` (unrounded), ranked `regions` (at most
    `limit`), the share of the whole-block grid each region covers (`fractions`), and the map
    PNG bytes."""

    summary: dict[str, Any]
    regions: list[RegionBox]
    fractions: list[float]
    map_png: bytes


def configure() -> None:
    """One OpenCV thread, so results do not depend on scheduling."""
    _cv.setNumThreads(1)


# --- Shared ----------------------------------------------------------------------------------


def robust_z(
    values: Floats, defined: NDArray[np.bool_], mad_floor: float
) -> tuple[Floats, float, float]:
    """`(v - median) / (1.4826 * MAD + mad_floor)` over the defined values (NaN elsewhere),
    with the median and MAD. Raises ValueError when no value is defined."""
    if not defined.any():
        raise ValueError("no defined block")
    used = values[defined]
    median = float(np.median(used))
    mad = float(np.median(np.abs(used - median)))
    z = np.full(values.shape, np.nan, dtype=np.float64)
    z[defined] = (values[defined] - median) / (MAD_SCALE * mad + mad_floor)
    return z, median, mad


def mask_regions(
    mask: NDArray[np.bool_],
    scores: Floats,
    block: int,
    min_blocks: int,
    direction: Direction,
) -> list[RegionBox]:
    """The 4-connected components of `mask` blocks that have at least `min_blocks` blocks,
    scored by the mean of `scores` over their blocks and ranked by score, then block count,
    then `y`, then `x`. Boxes are in pixels of the block grid (`block` px per block). All
    components are returned; the caller keeps the first ten (`top_regions`)."""
    if not mask.any():
        return []
    count, labels, stats, _ = _cv.connectedComponentsWithStats(
        mask.astype(np.uint8), connectivity=4
    )
    labels = np.asarray(labels)
    found: list[RegionBox] = []
    for label in range(1, int(count)):
        left, top, width, height, area = (int(v) for v in np.asarray(stats)[label])
        if area < min_blocks:
            continue
        score = float(scores[labels == label].mean())
        found.append(
            RegionBox(left * block, top * block, width * block, height * block, score, area,
                      direction)
        )  # fmt: skip
    return sorted(found, key=_rank_key)


def ranked_regions(
    z: Floats, block: int, sign: int, z_min: float, min_blocks: int
) -> list[RegionBox]:
    """`mask_regions` of the blocks with `z >= z_min` (`sign` 1, direction `high`) or
    `z <= -z_min` (`sign` -1, `low`), scored by mean |z| (NaN blocks never count)."""
    if sign not in (1, -1):
        raise ValueError(f"sign must be 1 or -1, got {sign}")
    with np.errstate(invalid="ignore"):
        mask = (z * sign >= z_min) & ~np.isnan(z)
    direction: Direction = "high" if sign == 1 else "low"
    return mask_regions(mask, np.abs(np.nan_to_num(z)), block, min_blocks, direction)


def _rank_key(region: RegionBox) -> tuple[float, int, int, int, str]:
    return (-region.score, -region.blocks, region.y, region.x, region.direction)


def top_regions(regions: list[RegionBox], limit: int) -> list[RegionBox]:
    """The first `limit` regions of both directions in rank order."""
    return sorted(regions, key=_rank_key)[:limit]


def png_bytes(pixels: Bytes8, mode: str) -> bytes:
    """PNG bytes of an 8-bit `L` or `LA` array (deterministic for one Pillow build)."""
    buffer = io.BytesIO()
    Image.fromarray(pixels, mode).save(buffer, "PNG")
    return buffer.getvalue()


def _block_rows(height: int, block: int) -> range:
    """First pixel rows of bands of `_BAND_BLOCKS` whole block rows."""
    return range(0, (height // block) * block, _BAND_BLOCKS * block)


# --- ELA -------------------------------------------------------------------------------------


def jpeg_roundtrip(rgb: Bytes8, quality: int = ELA_QUALITY) -> Bytes8:
    """`rgb` saved once as JPEG (Pillow, 4:2:0, no `optimize`, no EXIF or ICC) and decoded."""
    buffer = io.BytesIO()
    Image.fromarray(rgb, "RGB").save(buffer, "JPEG", quality=quality, subsampling=ELA_SUBSAMPLING)
    buffer.seek(0)
    with Image.open(buffer) as again:
        again.load()
        return np.asarray(again if again.mode == "RGB" else again.convert("RGB"), dtype=np.uint8)


def ela_blocks(rgb: Bytes8, resaved: Bytes8, block: int = ELA_BLOCK) -> Floats:
    """Per `block` px block (partial edge blocks left out): the mean over its pixels of the
    largest absolute channel difference between `rgb` and `resaved`."""
    height, width = rgb.shape[:2]
    rows, cols = height // block, width // block
    out = np.zeros((rows, cols), dtype=np.float64)
    for top in _block_rows(height, block):
        bottom = min(top + _BAND_BLOCKS * block, rows * block)
        a = rgb[top:bottom, : cols * block].astype(np.int16)
        b = resaved[top:bottom, : cols * block].astype(np.int16)
        diff = np.abs(a - b).max(axis=2).astype(np.float64)
        n = (bottom - top) // block
        out[top // block : top // block + n] = diff.reshape(n, block, cols, block).mean(axis=(1, 3))
    return out


def ela(rgb: Bytes8, limit: int) -> Measure:
    """Error level analysis of stored RGB pixels of a JPEG (ADR-0021 section 5): one re-save at
    quality 90, block means of the largest channel difference, robust z against the picture's
    blocks, regions of z >= 6 with at least 4 blocks (direction `high` only). Raises
    TooSmallError for a picture smaller than one block."""
    height, width = rgb.shape[:2]
    if height < ELA_BLOCK or width < ELA_BLOCK:
        raise TooSmallError("smaller than one block")
    values = ela_blocks(rgb, jpeg_roundtrip(rgb))
    defined = np.ones(values.shape, dtype=bool)
    z, median, mad = robust_z(values, defined, ELA_MAD_FLOOR)
    found = ranked_regions(z, ELA_BLOCK, 1, ELA_Z_MIN, ELA_MIN_BLOCKS)
    regions = top_regions(found, limit)
    total = values.size
    grey = np.round(np.clip(z, 0.0, ELA_MAP_Z) * 255.0 / ELA_MAP_Z).astype(np.uint8)
    return Measure(
        summary={
            "block_median": median,
            "block_mad": mad,
            "flagged_fraction": float((z >= ELA_Z_MIN).sum()) / total,
            "scale": 1.0,
        },
        regions=regions,
        fractions=[r.blocks / total for r in regions],
        map_png=png_bytes(grey, "L"),
    )


# --- Noise residual --------------------------------------------------------------------------


def luminance(rgb: Bytes8) -> Bytes8:
    """Pillow's `convert("L")` (ITU-R 601 integer weights) of RGB pixels."""
    return np.asarray(Image.fromarray(rgb, "RGB").convert("L"), dtype=np.uint8)


def reduce_to(rgb: Bytes8, max_pixels: int) -> tuple[Bytes8, float]:
    """`rgb` area-reduced to at most `max_pixels` pixels (unchanged when it fits) and the
    linear scale used."""
    height, width = rgb.shape[:2]
    if height * width <= max_pixels:
        return rgb, 1.0
    scale = math.sqrt(max_pixels / (height * width))
    size = (max(1, math.floor(width * scale)), max(1, math.floor(height * scale)))
    while size[0] * size[1] > max_pixels:  # floating-point rounding at the limit
        size = (size[0] - 1, size[1])
    reduced = np.asarray(_cv.resize(rgb, size, interpolation=_cv.INTER_AREA), dtype=np.uint8)
    return reduced, scale


def noise_sigmas(grey: Bytes8, block: int = NOISE_BLOCK) -> tuple[Floats, NDArray[np.bool_]]:
    """Per `block` px block: the noise sigma (1.4826 * median |L - median3(L)|, floored at
    0.25) over its low-gradient unclipped pixels, and whether the block is defined (at least
    256 such pixels). Low-gradient: the Sobel magnitude of a Gaussian-blurred copy (sigma 2) at
    most the median of that magnitude within the block. Partial edge blocks are left out."""
    height, width = grey.shape
    rows, cols = height // block, width // block
    sigmas = np.zeros((rows, cols), dtype=np.float64)
    defined = np.zeros((rows, cols), dtype=bool)
    for top in _block_rows(height, block):
        bottom = min(top + _BAND_BLOCKS * block, rows * block)
        lo, hi = max(0, top - _NOISE_MARGIN), min(height, bottom + _NOISE_MARGIN)
        band = np.ascontiguousarray(grey[lo:hi])
        residual = band.astype(np.int16) - np.asarray(
            _cv.medianBlur(band, NOISE_MEDIAN_KERNEL), dtype=np.int16
        )
        blurred = _cv.GaussianBlur(band.astype(np.float32), (0, 0), NOISE_BLUR_SIGMA)
        dx = _cv.Sobel(blurred, _cv.CV_32F, 1, 0, ksize=3)
        dy = _cv.Sobel(blurred, _cv.CV_32F, 0, 1, ksize=3)
        magnitude = np.asarray(_cv.magnitude(dx, dy), dtype=np.float32)
        n = (bottom - top) // block
        crop = slice(top - lo, bottom - lo)

        def blocks(a: NDArray[Any], n: int = n, crop: slice = crop) -> NDArray[Any]:
            return (
                a[crop, : cols * block]
                .reshape(n, block, cols, block)
                .transpose(0, 2, 1, 3)
                .reshape(n, cols, block * block)
            )

        mag = blocks(magnitude)
        lum = blocks(band)
        res = np.abs(blocks(residual)).astype(np.float64)
        keep = (mag <= np.median(mag, axis=2, keepdims=True)) & (lum > NOISE_CLIP_LOW)
        keep &= lum < NOISE_CLIP_HIGH
        counts = keep.sum(axis=2)
        masked = np.where(keep, res, np.nan)
        with warnings.catch_warnings():  # an undefined block may have no kept pixel
            warnings.simplefilter("ignore", RuntimeWarning)
            med = np.nanmedian(masked, axis=2)
        ok = counts >= NOISE_MIN_PIXELS
        first = top // block
        defined[first : first + n] = ok
        sigmas[first : first + n] = np.where(
            ok, np.maximum(NOISE_SIGMA_FLOOR, MAD_SCALE * np.nan_to_num(med)), 0.0
        )
    return sigmas, defined


def noise(rgb: Bytes8, limit: int, max_pixels: int = MAX_PIXELS) -> Measure:
    """Noise residual of RGB pixels (ADR-0021 section 5): per 32 px block the noise sigma of
    low-gradient unclipped pixels, robust z of ln sigma against the defined blocks, regions
    with |z| >= 3 and at least 4 blocks in both directions (`high`: noisier than the rest,
    `low`: smoother). Above `max_pixels` it runs on an area-reduced copy (`scale` < 1) and the
    regions are mapped back to full-size pixels. Raises TooSmallError for a picture smaller
    than one block."""
    height, width = rgb.shape[:2]
    reduced, scale = reduce_to(rgb, max_pixels)
    r_height, r_width = reduced.shape[:2]
    if r_height < NOISE_BLOCK or r_width < NOISE_BLOCK:
        raise TooSmallError("smaller than one block")
    sigmas, defined = noise_sigmas(luminance(reduced))
    total = sigmas.size
    alpha = np.where(defined, 255, 0).astype(np.uint8)
    if not defined.any():
        grey = np.full(sigmas.shape, 128, dtype=np.uint8)
        return Measure(
            summary={"defined_fraction": 0.0, "flagged_fraction": 0.0, "scale": scale},
            regions=[],
            fractions=[],
            map_png=png_bytes(np.dstack([grey, alpha]), "LA"),
        )
    logs = np.log(np.where(defined, sigmas, 1.0))
    z, median, mad = robust_z(logs, defined, NOISE_MAD_FLOOR)
    found = ranked_regions(z, NOISE_BLOCK, 1, NOISE_Z_MIN, NOISE_MIN_BLOCKS)
    found += ranked_regions(z, NOISE_BLOCK, -1, NOISE_Z_MIN, NOISE_MIN_BLOCKS)
    regions = top_regions(found, limit)
    fractions = [r.blocks / total for r in regions]
    if scale < 1.0:
        regions = [_full_size(r, (r_width, r_height), (width, height)) for r in regions]
    with np.errstate(invalid="ignore"):
        flagged = int((np.abs(z) >= NOISE_Z_MIN).sum())
    shown = np.nan_to_num(np.clip(z, -NOISE_MAP_Z, NOISE_MAP_Z))
    grey = np.round(128.0 + shown * 127.0 / NOISE_MAP_Z).astype(np.uint8)
    return Measure(
        summary={
            "sigma_median": math.exp(median),
            "log_mad": mad,
            "defined_fraction": float(defined.sum()) / total,
            "flagged_fraction": flagged / int(defined.sum()),
            "scale": scale,
        },
        regions=regions,
        fractions=fractions,
        map_png=png_bytes(np.dstack([grey, alpha]), "LA"),
    )


def _full_size(region: RegionBox, reduced: tuple[int, int], full: tuple[int, int]) -> RegionBox:
    """`region` (pixels of the reduced copy) in full-size pixels, rounded outward."""
    fx, fy = full[0] / reduced[0], full[1] / reduced[1]
    x0, y0 = math.floor(region.x * fx), math.floor(region.y * fy)
    x1 = min(full[0], math.ceil((region.x + region.width) * fx))
    y1 = min(full[1], math.ceil((region.y + region.height) * fy))
    return RegionBox(x0, y0, x1 - x0, y1 - y0, region.score, region.blocks, region.direction)


# --- JPEG double compression (M4-02) ---------------------------------------------------------

DQ_POSITIONS = 15  # the first 15 AC positions in zigzag order
DQ_MAX_VALUE = 32  # histogram of |d| for d = 0..32
DQ_MIN_NONZERO = 1000  # blocks with a non-zero value a position needs to be defined
DQ_PERIODIC = 0.15  # `periodic` when the median score reaches this (provisional)
GHOST_QUALITIES = tuple(range(50, 100, 5))  # re-saves at 50, 55, ..., 95
GHOST_BLOCK = 16
GHOST_DEPTH = 0.1  # smallest rise to both neighbours on the normalised curve
GHOST_BELOW = 90  # a ghost lies at a quality below this
GHOST_FLAT_STD = 2.0  # blocks with a luminance standard deviation below this are undefined
GHOST_MIN_BLOCKS = 4
NO_GHOST = 0  # ghost quality grid value for "no ghost"


def dct8() -> Floats:
    """The orthonormal 8-point DCT-II matrix (`M @ x @ M.T` transforms an 8x8 block)."""
    k = np.arange(8, dtype=np.float64)[:, None]
    i = np.arange(8, dtype=np.float64)[None, :]
    matrix: Floats = np.sqrt(2.0 / 8.0) * np.cos(np.pi * k * (2.0 * i + 1.0) / 16.0)
    matrix[0] /= np.sqrt(2.0)
    return matrix


@dataclass(frozen=True)
class Frequency:
    """The periodicity of one AC position: zigzag index, table step, period and score (None
    when undefined)."""

    zigzag: int
    step: int
    period: float | None
    score: float | None


@dataclass(frozen=True)
class Periodicity:
    """The global reading: one `Frequency` per position, their median score (None without a
    defined position) and the number of 8x8 blocks read."""

    frequencies: list[Frequency]
    periodicity: float | None
    blocks: int

    @property
    def periodic(self) -> bool:
        return self.periodicity is not None and self.periodicity >= DQ_PERIODIC


def coefficient_histograms(
    luma: Bytes8, steps: Floats, zigzag: tuple[int, ...] = ZIGZAG
) -> tuple[NDArray[np.int64], NDArray[np.int64], int]:
    """For the first `DQ_POSITIONS` AC positions (zigzag order; `zigzag[k]` is the natural
    index of zigzag index k): the histogram of |round(DCT(Y - 128) / step)| for 0..32 (larger
    values in no bin) and the count of non-zero values, over every whole 8x8 block. `steps` is
    the luminance table in natural order, as an 8x8 array."""
    matrix = dct8()
    height, width = luma.shape
    rows, cols = height // 8, width // 8
    natural = [zigzag[k] for k in range(1, DQ_POSITIONS + 1)]
    hist = np.zeros((DQ_POSITIONS, DQ_MAX_VALUE + 1), dtype=np.int64)
    nonzero = np.zeros(DQ_POSITIONS, dtype=np.int64)
    band = _BAND_BLOCKS * 8
    for top in range(0, rows * 8, band):
        bottom = min(top + band, rows * 8)
        n = (bottom - top) // 8
        blocks = (
            luma[top:bottom, : cols * 8].astype(np.float64).reshape(n, 8, cols, 8)
            .transpose(0, 2, 1, 3) - 128.0
        )  # fmt: skip
        quantised = np.rint((matrix @ blocks @ matrix.T) / steps).reshape(n * cols, 64)
        for k, index in enumerate(natural):
            values = np.abs(quantised[:, index]).astype(np.int64)
            nonzero[k] += int((values != 0).sum())
            kept = values[values <= DQ_MAX_VALUE]
            hist[k] += np.bincount(kept, minlength=DQ_MAX_VALUE + 1)
    return hist, nonzero, rows * cols


def histogram_period(hist: NDArray[np.int64]) -> tuple[float, float]:
    """(period, score) of one histogram `h(0..V)`: `h' = h[1:] - moving_average_3(h[1:])`
    (edges padded with their own value), the largest magnitude of the real FFT of `h'` at
    frequencies 2..V/2 divided by `sum(h[1:])`; period = len(h') / that frequency."""
    tail = hist[1:].astype(np.float64)
    smooth = np.convolve(np.pad(tail, 1, mode="edge"), np.ones(3) / 3.0, mode="valid")
    spectrum = np.abs(np.fft.rfft(tail - smooth))
    top = DQ_MAX_VALUE // 2
    frequency = 2 + int(np.argmax(spectrum[2 : top + 1]))
    total = float(tail.sum())
    score = float(spectrum[frequency]) / total if total > 0 else 0.0
    return round(len(tail) / frequency, 1), score


def dct_histogram_periodicity(
    luma: Bytes8, table: tuple[int, ...], zigzag: tuple[int, ...] = ZIGZAG
) -> Periodicity:
    """The global reading of `jpeg_dq` (Popescu and Farid 2004): how periodic the histograms of
    the quantised luminance DCT coefficients are. `luma` is the decoded luminance plane (no
    colour conversion), `table` the luminance quantisation table in natural order. A periodic
    reading says the file was compressed at least twice with different tables (nearly every
    shared photo), not where or whether it was edited."""
    steps = np.asarray(table, dtype=np.float64).reshape(8, 8)
    hist, nonzero, blocks = coefficient_histograms(luma, steps, zigzag)
    found: list[Frequency] = []
    for k in range(DQ_POSITIONS):
        step = int(table[zigzag[k + 1]])
        if nonzero[k] < DQ_MIN_NONZERO:
            found.append(Frequency(k + 1, step, None, None))
            continue
        period, score = histogram_period(hist[k])
        found.append(Frequency(k + 1, step, period, score))
    scores = [f.score for f in found if f.score is not None]
    return Periodicity(found, float(np.median(scores)) if scores else None, blocks)


@dataclass(frozen=True)
class Ghosts:
    """The local reading per 16 px block: ghost quality (`NO_GHOST` when none), its depth,
    whether the block is defined, and the dominant ghost quality (`NO_GHOST`: none)."""

    quality: NDArray[np.int64]
    depth: Floats
    defined: NDArray[np.bool_]
    dominant: int


def ghost_curves(rgb: Bytes8, block: int = GHOST_BLOCK) -> Floats:
    """Per block and quality of `GHOST_QUALITIES`: the mean over the block's pixels of the
    mean squared channel difference between `rgb` and its re-save at that quality (Pillow,
    4:2:0, no `optimize`). Shape (rows, cols, qualities)."""
    height, width = rgb.shape[:2]
    rows, cols = height // block, width // block
    curves = np.zeros((rows, cols, len(GHOST_QUALITIES)), dtype=np.float64)
    for q, quality in enumerate(GHOST_QUALITIES):
        resaved = jpeg_roundtrip(rgb, quality)
        for top in _block_rows(height, block):
            bottom = min(top + _BAND_BLOCKS * block, rows * block)
            n = (bottom - top) // block
            # Integer sums (exact): squared channel differences summed per block, then one
            # division by the pixels and channels counted.
            diff = rgb[top:bottom, : cols * block].astype(np.int16)
            diff -= resaved[top:bottom, : cols * block]
            wide = diff.astype(np.int32)
            wide *= wide
            squared = wide[..., 0] + wide[..., 1] + wide[..., 2]
            sums = squared.reshape(n, block, cols, block).sum(axis=3).sum(axis=1)
            first = top // block
            curves[first : first + n, :, q] = sums / (3.0 * block * block)
    return curves


def jpeg_ghosts(rgb: Bytes8) -> Ghosts:
    """The local reading of `jpeg_dq` (JPEG ghosts, Farid 2009). Each block's curve over the
    re-save qualities is normalised to [0, 1]; a ghost is a local minimum at a quality below 90
    whose smaller rise to its two neighbours is at least 0.1, and the block's ghost is the
    lowest such quality. Flat curves and blocks with a luminance standard deviation below 2
    are undefined. The dominant ghost is the most frequent value (no ghost included) among the
    defined blocks; ties go to the lower quality, no ghost last."""
    curves = ghost_curves(rgb)
    low = curves.min(axis=2, keepdims=True)
    span = curves.max(axis=2, keepdims=True) - low
    varying = span[..., 0] > 0
    normal = np.where(span > 0, (curves - low) / np.where(span > 0, span, 1.0), 0.0)
    rows, cols = curves.shape[:2]
    quality = np.full((rows, cols), NO_GHOST, dtype=np.int64)
    depth = np.zeros((rows, cols), dtype=np.float64)
    for k in range(1, len(GHOST_QUALITIES) - 1):
        if GHOST_QUALITIES[k] >= GHOST_BELOW:
            break
        rise = np.minimum(normal[..., k - 1] - normal[..., k], normal[..., k + 1] - normal[..., k])
        hit = (rise >= GHOST_DEPTH) & (quality == NO_GHOST)
        quality[hit] = GHOST_QUALITIES[k]
        depth[hit] = rise[hit]
    grey = luminance(rgb)[: rows * GHOST_BLOCK, : cols * GHOST_BLOCK].astype(np.float64)
    spread = grey.reshape(rows, GHOST_BLOCK, cols, GHOST_BLOCK).std(axis=(1, 3))
    defined = varying & (spread >= GHOST_FLAT_STD)
    dominant = NO_GHOST
    if defined.any():
        values, counts = np.unique(quality[defined], return_counts=True)
        # most frequent first; then the lower quality; no ghost (0) last
        order = sorted(zip(values.tolist(), counts.tolist(), strict=True),
                       key=lambda vc: (-vc[1], vc[0] == NO_GHOST, vc[0]))  # fmt: skip
        dominant = int(order[0][0])
    return Ghosts(quality, depth, defined, dominant)


def jpeg_dq(luma: Bytes8, table: tuple[int, ...], rgb: Bytes8, limit: int) -> Measure:
    """Both readings of `jpeg_dq` on one JPEG (ADR-0021 section 5). `summary` holds the global
    reading (`periodicity`, `periodic`, `blocks`, `frequencies` as `Frequency` items) and the
    local one (`dominant_ghost`, None for no ghost; `ghost_defined_fraction`;
    `ghost_flagged_fraction`). Regions: components of at least 4 defined blocks whose ghost
    differs from the dominant one (`direction: "differs"`), scored by the mean ghost depth,
    where a block without a ghost in a picture whose dominant ghost exists counts 1.0. Raises
    TooSmallError for a picture without a whole 16 px block."""
    height, width = rgb.shape[:2]
    if height < GHOST_BLOCK or width < GHOST_BLOCK:
        raise TooSmallError("smaller than one block")
    reading = dct_histogram_periodicity(luma, table)
    ghosts = jpeg_ghosts(rgb)
    flagged = ghosts.defined & (ghosts.quality != ghosts.dominant)
    scores = np.where(ghosts.quality == NO_GHOST, 1.0, ghosts.depth)
    found = mask_regions(flagged, scores, GHOST_BLOCK, GHOST_MIN_BLOCKS, "differs")
    regions = top_regions(found, limit)
    total = ghosts.quality.size
    defined = int(ghosts.defined.sum())
    shown = ghosts.defined & (ghosts.quality != NO_GHOST)
    span = GHOST_QUALITIES[-1] - GHOST_QUALITIES[0]
    grey = np.where(shown, np.round((ghosts.quality - GHOST_QUALITIES[0]) * 255.0 / span), 0)
    alpha = np.where(shown, 255, 0)
    pixels = np.dstack([grey.astype(np.uint8), alpha.astype(np.uint8)])
    return Measure(
        summary={
            "frequencies": reading.frequencies,
            "periodicity": reading.periodicity,
            "periodic": reading.periodic,
            "blocks": reading.blocks,
            "dominant_ghost": None if ghosts.dominant == NO_GHOST else ghosts.dominant,
            "ghost_defined_fraction": defined / total,
            "ghost_flagged_fraction": int(flagged.sum()) / defined if defined else 0.0,
        },
        regions=regions,
        fractions=[r.blocks / total for r in regions],
        map_png=png_bytes(pixels, "LA"),
    )
