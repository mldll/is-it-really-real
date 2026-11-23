"""Pixel forensics on numpy arrays: error level analysis and noise residual (M4-01), JPEG
double compression (M4-02), copy-move (M4-03); ADR-0021.

Pure functions on decoded pixels (no file I/O; the JPEG re-save of ELA and the map PNGs are
encoded in memory with Pillow). `forensics.py` decodes the subject's stored pixels and writes
the record; `board.py` never imports this module (it needs OpenCV, numpy and Pillow).

Both methods compare blocks of one picture with the rest of the same picture by a robust
z-score (median and MAD of the picture's blocks), and `ranked_regions` turns the blocks beyond
a threshold into ranked regions. A region says that a block statistic stands out there, not
why: edges, text and saturated areas raise ELA; exposure, focus, denoising and smooth areas
(sky) change the noise level of genuine photos. Thresholds were measured on real photos in M4-06
(ADR-0021, amendments of 2026-11-12 and 2026-11-13): unedited photos still get regions.

Summary keys (rounded by the caller):

- `ela`: `block_median`, `block_mad` (of the 16 px block means of the largest absolute channel
  difference to the re-save), `flagged_fraction` (blocks with z >= `ELA_Z_MIN`), `scale` (1.0).
- `jpeg_dq`: a structured summary (`forensics_model.JpegDqSummary`), the global reading only;
  no regions and no map (JPEG ghosts switched off, ADR-0021 as amended).
- `copy_move`: a structured summary (`forensics_model.CopyMoveSummary`, from
  `copy_move_pairs`): pairs of areas that match each other under one similarity transform,
  `keypoints`, `matches`, `scale`; its regions are the pairs' two boxes and its map is a mask.
  A pair says two areas match, not which one is the original or that either was copied.
- `noise`: `sigma_median` (median noise sigma of the defined blocks), `log_mad` (MAD of their
  ln sigma), `defined_fraction` (blocks with enough low-gradient unclipped pixels),
  `flagged_fraction` (defined blocks with |z| >= `NOISE_Z_MIN`), `scale` (below 1 when the
  picture was area-reduced to at most `MAX_PIXELS`: the nominal linear ratio
  sqrt(MAX_PIXELS / pixels); the reduced size is floored, and regions are mapped back with the
  ratio of the actual sizes). Without any defined block, `sigma_median` and `log_mad` are
  absent.

Results are deterministic for one build of OpenCV, numpy and Pillow (one OpenCV thread; the
only randomness, copy-move's RANSAC, is seeded before every fit); other builds, in particular
another libjpeg in Pillow or another OpenCV (SIFT, RANSAC: B-106), can change the last digits.
"""

import io
import itertools
import math
import warnings
from dataclasses import dataclass
from typing import Any, Literal

import cv2
import numpy as np
from numpy.typing import NDArray
from PIL import Image

from irr_common.forensics_model import (
    COPY_MOVE_BOX_MARGIN_PX as COPY_MOVE_BOX_MARGIN_PX,  # re-exported (B-168); pydantic-only home
)
from irr_common.jpegfp import ZIGZAG

_cv: Any = cv2  # OpenCV's stubs type results loosely; results are converted where used

MAD_SCALE = 1.4826  # MAD -> standard deviation of a normal distribution
MEAN_ABS_SCALE = math.sqrt(math.pi / 2)  # mean |x| -> standard deviation of a normal distribution
MAX_PIXELS = 40_000_000  # ELA above this is not applicable; noise runs on a reduced copy

# ELA (M4-01 spec; kept after M4-06: a region on 1 of 43 real originals).
ELA_QUALITY = 90
ELA_SUBSAMPLING = 2  # Pillow's code for 4:2:0
ELA_BLOCK = 16
ELA_Z_MIN = 6.0
ELA_MIN_BLOCKS = 4
ELA_MAD_FLOOR = 0.5  # added to 1.4826 * MAD in the z denominator (grey levels)
ELA_MAP_Z = 12.0  # map: clip(z, 0, 12) * 255 / 12

# Noise residual (M4-01 spec; estimator and threshold from M4-15).
NOISE_BLOCK = 32
NOISE_Z_MIN = 6.0  # M4-15: 4 of 43 M4-06 originals (was 3.0)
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

Direction = Literal["high", "low"]
Floats = NDArray[np.float64]
Bytes8 = NDArray[np.uint8]


class TooSmallError(ValueError):
    """The picture has no whole block for the method."""


@dataclass(frozen=True)
class RegionBox:
    """A region before ranking: bounding box of its blocks in pixels, its score (the mean of
    the method's block scores, e.g. |z|), its number of blocks and direction."""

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
    """Per `block` px block: the noise sigma (sqrt(pi / 2) * mean |L - median3(L)|, floored
    at 0.25) over its low-gradient unclipped pixels, and whether the block is defined (at least
    256 such pixels). Low-gradient: the Sobel magnitude of a Gaussian-blurred copy (sigma 2) at
    most the median of that magnitude within the block. Partial edge blocks are left out.
    The mean, not the median, of the integer residual: a median moves in steps of 0.5, so most
    blocks of a phone photo shared one sigma, the spread of ln sigma was 0 and one step scored
    |z| 8 to 36 (M4-06: regions on 36 of 43 camera originals; ADR-0021 section 5 as amended on
    2026-11-13)."""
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
            mean = np.nanmean(masked, axis=2)
        ok = counts >= NOISE_MIN_PIXELS
        first = top // block
        defined[first : first + n] = ok
        sigmas[first : first + n] = np.where(
            ok, np.maximum(NOISE_SIGMA_FLOOR, MEAN_ABS_SCALE * np.nan_to_num(mean)), 0.0
        )
    return sigmas, defined


def noise(rgb: Bytes8, limit: int, max_pixels: int = MAX_PIXELS) -> Measure:
    """Noise residual of RGB pixels (ADR-0021 section 5): per 32 px block the noise sigma of
    low-gradient unclipped pixels, robust z of ln sigma against the defined blocks, regions
    with |z| >= `NOISE_Z_MIN` (6) and at least 4 blocks in both directions (`high`: noisier than
    the rest, `low`: smoother). Above `max_pixels` it runs on an area-reduced copy (`scale` < 1)
    and the regions are mapped back to full-size pixels. Raises TooSmallError for a picture
    smaller than one block."""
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
# `periodic` when the median score reaches this; kept after M4-06: 5 of 43 real originals (three
# iPhone 6 photos and a OnePlus 3 photo score 0.165-0.21), so such a photo can be `periodic`
# when saved once.
DQ_PERIODIC = 0.15
# The local reading of the M4-02 spec (JPEG ghosts) is switched off (ADR-0021 as amended on
# 2026-11-09): on real photos it marked areas of most untouched pictures and found a pasted area
# in about half of the cases it is meant for. Its candidate redesign is parked as
# docs/dev/IDEAS.md I-016 (`scripts/dev/ghost_variants.py` measures it).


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


def jpeg_dq(luma: Bytes8, table: tuple[int, ...]) -> Periodicity:
    """The `jpeg_dq` reading of one JPEG (ADR-0021 section 5, as amended): the periodicity of
    its luminance DCT coefficient histograms (`dct_histogram_periodicity`). It gives no regions
    and no map: it says whether the file was compressed at least twice with different tables,
    nothing about where. `periodic` False does not mean the file was saved once: a second save
    at a lower quality, or a resize, often leaves little periodicity. Raises TooSmallError for a
    plane without a whole 8x8 block."""
    if luma.shape[0] < 8 or luma.shape[1] < 8:
        raise TooSmallError("smaller than one block")
    return dct_histogram_periodicity(luma, table)


# --- Copy-move (M4-03) -----------------------------------------------------------------------

CM_FEATURES = 8000  # SIFT keeps the 8000 strongest keypoints
CM_NEIGHBOURS = 10  # k nearest descriptors (the keypoint itself among them)
CM_RATIO = 0.5  # g2NN: keep d_i while d_i / d_(i+1) < 0.5 (Amerini et al. 2011)
CM_MIN_DISTANCE = 32.0  # px at analysed scale: closer keypoint pairs are dropped
CM_REPROJ_PX = 3.0
CM_ITERATIONS = 2000
CM_CONFIDENCE = 0.995
CM_MIN_INLIERS = 8
CM_SCALE_MIN = 0.5
CM_SCALE_MAX = 2.0
CM_MIN_TRANSLATION = 32.0  # px at analysed scale, between the inliers' centroids
CM_MAX_TRANSFORMS = 5
CM_CORRELATION_MIN = 0.8
CM_MAX_SIDE = 2048  # longer side above this: analysed on an area-reduced copy
CM_UNIT_BAND = 0.01  # scale in [0.99, 1.01]: oriented by the move, not by the scale
CM_RNG_SEED = 0


@dataclass(frozen=True)
class PixelBox:
    """A bounding box in full-size stored pixels."""

    x: int
    y: int
    width: int
    height: int


@dataclass(frozen=True)
class CopyMoveMatch:
    """One accepted transform between two areas of one picture, unrounded.

    `source` and `target` bound the inliers' keypoints of each end (full-size pixels);
    `target ~ scale * R(rotation_deg) * source + t`, with `scale >= 0.99` by the canonical
    orientation, `rotation_deg` counter-clockwise positive as displayed (y down) and
    `translation` the shift of the inliers' centroid from source to target (full-size pixels).
    `correlation` is the zero-mean normalised correlation of the warped source with the target
    inside the target inliers' convex hull; `verified` when it is at least 0.8. The method
    cannot tell which area is the original: "source" and "target" only name the two ends."""

    source: PixelBox
    target: PixelBox
    inliers: int
    scale: float
    rotation_deg: float
    translation: tuple[float, float]
    correlation: float
    verified: bool


@dataclass(frozen=True)
class CopyMoveReading:
    """The `copy_move` reading of one picture: ranked pairs (at most 5), the number of SIFT
    keypoints and of g2NN keypoint pairs kept, the analysed `scale` (below 1 on a reduced
    copy) and the mask PNG at analysed scale (255 inside the inliers' convex hulls)."""

    pairs: list[CopyMoveMatch]
    keypoints: int
    matches: int
    scale: float
    mask_png: bytes


def reduce_side(grey: Bytes8, max_side: int = CM_MAX_SIDE) -> tuple[Bytes8, float]:
    """`grey` area-reduced so its longer side is at most `max_side` (unchanged when it fits),
    and the nominal linear scale `max_side / longer side`."""
    height, width = grey.shape
    longer = max(height, width)
    if longer <= max_side:
        return grey, 1.0
    scale = max_side / longer
    size = (
        max(1, min(max_side, round(width * scale))),
        max(1, min(max_side, round(height * scale))),
    )
    return np.asarray(_cv.resize(grey, size, interpolation=_cv.INTER_AREA), dtype=np.uint8), scale


def g2nn(neighbours: list[tuple[float, int]]) -> list[int]:
    """The generalised 2NN test (Amerini et al. 2011) on one keypoint's other neighbours,
    sorted by distance: walk `d_1 <= d_2 <= ...` and keep neighbour i while
    `d_i < CM_RATIO * d_(i+1)`; stop at the first ratio that fails (0 / 0 included). The last
    neighbour has no next distance and is never kept. So an area stamped twice or more (three
    or more similar instances, `d_1 ~ d_2`) gives no neighbour at all: only a single copy of an
    area is found (M4-03)."""
    kept: list[int] = []
    for (distance, index), (following, _) in itertools.pairwise(neighbours):
        if not distance < CM_RATIO * following:
            break
        kept.append(index)
    return kept


def _keypoint_pairs(image: Bytes8) -> tuple[Floats, NDArray[np.int64], int]:
    """SIFT keypoint positions, the g2NN pairs `(a, b)` with `a < b` at least
    `CM_MIN_DISTANCE` apart (each unordered pair once, sorted), and the keypoint count."""
    _cv.setNumThreads(1)
    _cv.setRNGSeed(CM_RNG_SEED)
    sift = _cv.SIFT_create(nfeatures=CM_FEATURES)
    keypoints, descriptors = sift.detectAndCompute(image, None)
    empty = np.zeros((0, 2), dtype=np.int64)
    points = np.array([k.pt for k in keypoints], dtype=np.float64).reshape(-1, 2)
    if descriptors is None or len(keypoints) < 2:
        return points, empty, len(keypoints)
    descriptors = np.asarray(descriptors, dtype=np.float32)
    k = min(CM_NEIGHBOURS, len(keypoints))
    rows = _cv.BFMatcher(_cv.NORM_L2).knnMatch(descriptors, descriptors, k=k)
    found: set[tuple[int, int]] = set()
    for a, row in enumerate(rows):
        others = sorted((float(m.distance), int(m.trainIdx)) for m in row if m.trainIdx != a)
        for b in g2nn(others):
            if math.dist(points[a], points[b]) >= CM_MIN_DISTANCE:
                found.add((min(a, b), max(a, b)))
    pairs = np.array(sorted(found), dtype=np.int64).reshape(-1, 2)
    return points, pairs, len(keypoints)


def _apply_affine(matrix: Floats, points: Floats) -> Floats:
    return points @ matrix[:, :2].T + matrix[:, 2]


def _fit(src: Floats, dst: Floats) -> tuple[Floats, NDArray[np.bool_]] | None:
    """RANSAC similarity `src -> dst` (seeded) and its inlier mask, or None."""
    _cv.setRNGSeed(CM_RNG_SEED)
    matrix, mask = _cv.estimateAffinePartial2D(
        src, dst, method=_cv.RANSAC, ransacReprojThreshold=CM_REPROJ_PX,
        maxIters=CM_ITERATIONS, confidence=CM_CONFIDENCE,
    )  # fmt: skip
    if matrix is None or mask is None:
        return None
    return np.asarray(matrix, dtype=np.float64), np.asarray(mask, dtype=bool).ravel()


def _scale_of(matrix: Floats) -> float:
    return math.hypot(float(matrix[0, 0]), float(matrix[1, 0]))


def _rotation_of(matrix: Floats) -> float:
    """Degrees, counter-clockwise positive as displayed (y down): `cv2.getRotationMatrix2D`'s
    sign convention."""
    return math.degrees(math.atan2(-float(matrix[1, 0]), float(matrix[0, 0])))


def _canonical(src: Floats, dst: Floats, matrix: Floats) -> tuple[Floats, Floats, Floats]:
    """The two ends and their transform in canonical orientation (M4-03 spec, step 3): a
    transform with scale below 0.99 is inverted (the ends swap), so `scale >= 0.99`; at a scale
    in [0.99, 1.01] the ends are ordered so the larger component (by magnitude) of the centroid
    shift from source to target is positive (a tie goes to x)."""
    scale = _scale_of(matrix)
    swap = scale < 1.0 - CM_UNIT_BAND
    if not swap and scale <= 1.0 + CM_UNIT_BAND:
        shift = dst.mean(axis=0) - src.mean(axis=0)
        main = 0 if abs(shift[0]) >= abs(shift[1]) else 1
        swap = bool(shift[main] < 0)
    if not swap:
        return src, dst, matrix
    inverse = np.asarray(_cv.invertAffineTransform(matrix), dtype=np.float64)
    return dst, src, inverse


def _hull_mask(points: Floats, shape: tuple[int, int]) -> Bytes8:
    """255 inside the convex hull of `points` (pixel centres rounded), 0 elsewhere."""
    mask = np.zeros(shape, dtype=np.uint8)
    hull = _cv.convexHull(np.round(points).astype(np.int32).reshape(-1, 1, 2))
    _cv.fillConvexPoly(mask, hull, 255)
    return mask


def _correlation(image: Bytes8, matrix: Floats, target: Floats) -> float:
    """Zero-mean normalised correlation of `image` warped by `matrix` (source onto target)
    with `image` itself, inside the target points' convex hull where the warp has source
    pixels; 0.0 when undefined (fewer than two pixels, or no variance)."""
    height, width = image.shape
    hull = _hull_mask(target, (height, width)) > 0
    warped = _cv.warpAffine(image.astype(np.float32), matrix, (width, height),
                            flags=_cv.INTER_LINEAR, borderMode=_cv.BORDER_CONSTANT)  # fmt: skip
    valid = _cv.warpAffine(np.ones((height, width), np.float32), matrix, (width, height),
                           flags=_cv.INTER_NEAREST, borderMode=_cv.BORDER_CONSTANT)  # fmt: skip
    inside = hull & (np.asarray(valid) > 0.5)
    if int(inside.sum()) < 2:
        return 0.0
    a = np.asarray(warped, dtype=np.float64)[inside]
    b = image.astype(np.float64)[inside]
    a -= a.mean()
    b -= b.mean()
    denominator = math.sqrt(float((a * a).sum()) * float((b * b).sum()))
    return float((a * b).sum()) / denominator if denominator > 0 else 0.0


def _full_box(points: Floats, factor: tuple[float, float], full: tuple[int, int]) -> PixelBox:
    """The bounding box of `points` (analysed pixels) in full-size pixels, rounded outward."""
    low, high = np.min(points, axis=0), np.max(points, axis=0)
    x0 = math.floor(float(low[0]) * factor[0])
    y0 = math.floor(float(low[1]) * factor[1])
    x1 = min(full[0], math.ceil(float(high[0]) * factor[0]))
    y1 = min(full[1], math.ceil(float(high[1]) * factor[1]))
    x0, y0 = max(0, min(x0, full[0] - 1)), max(0, min(y0, full[1] - 1))
    return PixelBox(x0, y0, max(1, x1 - x0), max(1, y1 - y0))


def _transforms(points: Floats, pairs: NDArray[np.int64]) -> list[tuple[Floats, Floats, Floats]]:
    """The accepted transforms as `(source points, target points, matrix)` of their inliers,
    in canonical orientation.

    Step 3 of the spec: RANSAC on the remaining pairs, each ordered by keypoint index. A pair
    whose keypoints fit the transform in the other order is the same copy seen from its other
    end, so it joins the inliers swapped and the transform is fitted again on all of them;
    without this one copy could come back as a second, inverse transform. A transform with at
    least 8 inliers, scale in [0.5, 2] and a centroid shift of at least 32 px is accepted; its
    candidate pairs are removed either way, and the walk stops below 8 inliers or after 5
    accepted transforms."""
    remaining = pairs
    accepted: list[tuple[Floats, Floats, Floats]] = []
    while len(remaining) >= CM_MIN_INLIERS and len(accepted) < CM_MAX_TRANSFORMS:
        src, dst = points[remaining[:, 0]], points[remaining[:, 1]]
        first = _fit(src, dst)
        if first is None or int(first[1].sum()) < CM_MIN_INLIERS:
            break
        matrix = first[0]
        forward = np.linalg.norm(_apply_affine(matrix, src) - dst, axis=1) <= CM_REPROJ_PX
        backward = np.linalg.norm(_apply_affine(matrix, dst) - src, axis=1) <= CM_REPROJ_PX
        candidate = forward | backward
        if int(candidate.sum()) < CM_MIN_INLIERS:  # RANSAC's refinement moved off its inliers
            break
        swap = backward & ~forward
        o_src = np.where(swap[:, None], dst, src)[candidate]
        o_dst = np.where(swap[:, None], src, dst)[candidate]
        remaining = remaining[~candidate]
        refit = _fit(o_src, o_dst)
        if refit is None:
            continue
        keep = np.linalg.norm(_apply_affine(refit[0], o_src) - o_dst, axis=1) <= CM_REPROJ_PX
        if int(keep.sum()) < CM_MIN_INLIERS:
            continue
        a, b, oriented = _canonical(o_src[keep], o_dst[keep], refit[0])
        scale = _scale_of(oriented)
        shift = float(np.linalg.norm(b.mean(axis=0) - a.mean(axis=0)))
        if CM_SCALE_MIN <= scale <= CM_SCALE_MAX and shift >= CM_MIN_TRANSLATION:
            accepted.append((a, b, oriented))
    return accepted


def copy_move_pairs(grey: Bytes8) -> CopyMoveReading:
    """Copy-move detection on grey levels (ADR-0021 section 5, M4-03): pairs of areas of one
    picture that are copies of each other (moved, possibly scaled or turned).

    SIFT keypoints (8000) matched against the picture itself (g2NN, ratio 0.5, pairs at least
    32 px apart), clustered by RANSAC similarity transforms (3 px, at least 8 inliers, scale in
    [0.5, 2], at least 32 px apart, at most 5), each verified by correlation (>= 0.8). A
    picture whose longer side exceeds 2048 px is analysed on an area-reduced copy; boxes and
    translations are given in full-size pixels, the mask at analysed scale.

    A pair says two areas match each other, not that one was copied: repeated objects and
    textures (windows, tiles, crowds, text) and symmetric scenes give pairs on genuine photos.
    No pair does not say the picture is unedited: areas without texture (sky, walls) are copied
    without being seen."""
    height, width = grey.shape
    image, scale = reduce_side(np.ascontiguousarray(grey))
    a_height, a_width = image.shape
    factor = (width / a_width, height / a_height)
    points, pairs, keypoints = _keypoint_pairs(image)
    mask = np.zeros((a_height, a_width), dtype=np.uint8)
    found: list[CopyMoveMatch] = []
    for src, dst, matrix in _transforms(points, pairs):
        correlation = _correlation(image, matrix, dst)
        shift = (dst.mean(axis=0) - src.mean(axis=0)) * np.asarray(factor)
        found.append(
            CopyMoveMatch(
                source=_full_box(src, factor, (width, height)),
                target=_full_box(dst, factor, (width, height)),
                inliers=len(src), scale=_scale_of(matrix), rotation_deg=_rotation_of(matrix),
                translation=(float(shift[0]), float(shift[1])), correlation=correlation,
                verified=correlation >= CM_CORRELATION_MIN,
            )
        )  # fmt: skip
        mask |= _hull_mask(src, mask.shape) | _hull_mask(dst, mask.shape)
    found.sort(key=lambda p: (not p.verified, -p.inliers, -p.correlation, p.source.y,
                              p.source.x, p.target.y, p.target.x))  # fmt: skip
    return CopyMoveReading(found, keypoints, len(pairs), scale, png_bytes(mask, "L"))
