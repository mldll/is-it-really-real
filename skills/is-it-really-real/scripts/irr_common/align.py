"""Geometric alignment and local differences of two pictures (ADR-0016 section 1, M3-03).

`match.py` compares the subject with a candidate in two steps here, both on luminance:

1. **Geometry** (`geometry`), without looking at differences: `same_size` (equal pixel size),
   `scaled` (aspect ratios within 1 %; the larger is resampled to the smaller), or
   `similarity` (rotation at most 2 degrees, found with ORB features and RANSAC, at least 25
   inliers; the smaller covers at least 20 % of the larger's area). The transform maps the
   candidate into the subject's pixels. A candidate that does not align this way is tried
   turned upright (when ORB finds it turned by a quarter turn, within the same 2 degrees) and
   mirrored left to right (M3-12); the geometry then records `quarter_turns` and `mirrored`,
   and everything else is measured on the candidate as turned or mirrored.
2. **Local difference** (`compare`): on the aligned overlap (for a similarity transform, both
   pictures smoothed alike before the warp, `RESAMPLE_SIGMA`), reduced to 512 px on the longer
   side, the mean absolute luminance difference of each 16x16 block is compared with
   3 x the median block difference + 8 (of 255), so global recompression noise and small
   brightness shifts are discounted. The flagged blocks give the regions (8 neighbours) and the
   PSNR over the overlap, and over its unflagged blocks. A pair this comparison gives no pixel
   class (`pixel_class`) is compared again (M3-18): a much larger candidate first reduced by
   area averaging, then the candidate's tones mapped onto the subject's by one gain and offset.
   These fallbacks are used only when they reach `recompressed`, `resized` or `crop`, never
   `edited`, and change the pixels compared, not the geometry.

Results are deterministic for one OpenCV build (fixed RNG seed, one thread); other builds can
differ in the last digits, which is why classes rely on margins, not exact values. A result
says how two pictures relate pixel by pixel, not which one is older, nor which one was changed.
OpenCV and numpy only; `board.py` never imports this module.
"""

import math
from dataclasses import dataclass, replace
from typing import Any, Literal

import cv2
import numpy as np
from numpy.typing import NDArray

# OpenCV's stubs type most results loosely; calls go through this handle and results are
# converted to typed numpy arrays where they are used.
_cv: Any = cv2

# Thresholds of ADR-0016 section 1 (provisional; measured on real copies in M3-08).
ASPECT_TOLERANCE = 0.01  # ADR-0016 s1: `scaled` when aspect ratios differ by at most 1 %
MAX_ROTATION_DEG = 2.0  # ADR-0016 s1: similarity transforms rotate by at most 2 degrees
MIN_OVERLAP = 0.20  # ADR-0016 s1: the smaller covers at least 20 % of the larger's area
ORB_FEATURES = 2000  # ADR-0016 s1
RANSAC_REPROJ_PX = 3.0  # ADR-0016 s1
RANSAC_SEED = 0  # ADR-0016 s1: fixed OpenCV RNG seed
MIN_INLIERS = 25  # ADR-0016 s1
BLOCK_PX = 16  # ADR-0016 s1: block size on the reduced overlap
REDUCED_SIDE = 512  # ADR-0016 s1: the overlap's longer side is reduced to this
BLOCK_FACTOR = 3.0  # ADR-0016 s1: a block is flagged above 3 x median + 8
BLOCK_OFFSET = 8.0  # ADR-0016 s1
MIN_REGION = 0.005  # ADR-0016 s1: a local difference covers at least 0.5 % of the overlap
MAX_REGION = 0.50  # ADR-0016 s1: ... and at most 50 %; above, the pair is not aligned
RESAMPLE_SIGMA = 1.2  # M3-03: Gaussian smoothing of both pictures before a similarity warp
FEATURE_SIDE = 1600  # features are found on copies reduced to this longer side (speed)
# Class floors of ADR-0016 section 1 (provisional; measured on real copies in M3-08).
PSNR_SAME_DB = 30.0  # ADR-0016 s1: `recompressed` and `resized`
PSNR_CROP_DB = 28.0  # ADR-0016 s1: `crop` and `edited` (over the unflagged blocks)
# Fallbacks of the comparison (M3-18, ADR-0016 section 1 as amended on 2026-11-03).
AREA_SCALE_MAX = 0.75  # a similarity candidate is area-reduced when its scale is below this
TONE_GAIN_MIN = 0.5  # the tone map's gain lies in [0.5, 2.0] (genuine pairs: 0.61-1.02)
TONE_GAIN_MAX = 2.0
SUPPORT_TOLERANCE = 0.02  # ORB's scale and translation agree with the geometry within 2 %

Relation = Literal["same_size", "scaled", "similarity"]
PixelClass = Literal["recompressed", "resized", "crop", "edited"]
Grey = NDArray[np.float32]

_WHOLE_BY_RELATION: dict[str, PixelClass] = {
    "same_size": "recompressed",
    "scaled": "resized",
    "similarity": "crop",
}
_WHOLE: frozenset[str] = frozenset(_WHOLE_BY_RELATION.values())


@dataclass(frozen=True)
class Geometry:
    """How the candidate maps into the subject's pixels. `matrix` is the 2x3 affine transform
    (candidate pixel -> subject pixel), `overlap` the share of the larger picture covered by
    the smaller (in subject pixels), `covers_subject` whether the subject lies inside the
    candidate. `quarter_turns` (0-3) and `mirrored` give the candidate's orientation relative to
    the subject: it lies over the subject turned by that many quarter turns counter-clockwise
    and then, if `mirrored`, mirrored left to right. They do not say which copy was turned or
    mirrored. When either is set, the other fields describe the candidate turned and mirrored
    back. A geometry says the pictures can be laid over each other, not that they agree."""

    relation: Relation
    matrix: NDArray[np.float64]
    scale: float
    rotation_deg: float
    overlap: float
    covers_subject: bool
    inliers: int
    quarter_turns: int = 0
    mirrored: bool = False


@dataclass(frozen=True)
class Comparison:
    """The block comparison of an aligned pair on the reduced overlap.

    `flagged` is the block grid (True = flagged), `valid` the blocks fully inside the overlap,
    `regions` the number of 8-connected flagged regions (every one counts, however small:
    ADR-0016 section 1), `area` the flagged share of the valid blocks, `psnr_db` the luminance
    PSNR over the overlap and `psnr_unflagged_db` over its unflagged blocks (inf when they are
    equal). `bbox` (x, y, w, h, subject pixels) bounds the flagged blocks, None without any.
    `reduction` maps reduced pixels to subject pixels and `origin` is the overlap's top-left
    corner in subject pixels. `tone_gain` and `tone_offset` are the map applied to the
    candidate's luminance before the blocks were compared (`gain * b + offset`, M3-18): 1.0 and
    0.0 unless the tone-mapped fallback was used. They say how the tones were mapped, not that
    the copies have the same tones.
    """

    flagged: NDArray[np.bool_]
    valid: NDArray[np.bool_]
    regions: int
    area: float
    psnr_db: float
    psnr_unflagged_db: float
    bbox: tuple[int, int, int, int] | None
    reduction: float
    origin: tuple[int, int]
    tone_gain: float = 1.0
    tone_offset: float = 0.0

    @property
    def blocks(self) -> int:
        return int(self.flagged.sum())

    @property
    def local_difference(self) -> bool:
        """One connected region covering 0.5-50 % of the overlap (ADR-0016 section 1)."""
        return self.regions == 1 and MIN_REGION <= self.area <= MAX_REGION

    @property
    def aligned(self) -> bool:
        """False when more than 50 % of the overlap is flagged: the layers do not agree."""
        return self.area <= MAX_REGION


def luminance(rgb: NDArray[np.uint8]) -> Grey:
    """ITU-R BT.601 luminance (as Pillow's `L`) of an RGB array, as float32 in 0-255."""
    weights = np.array([0.299, 0.587, 0.114], dtype=np.float32)
    return (rgb.astype(np.float32) @ weights).astype(np.float32)


def _configure() -> None:
    _cv.setNumThreads(1)  # thread scheduling must not change a result
    _cv.setRNGSeed(RANSAC_SEED)


def _corners(width: int, height: int) -> NDArray[np.float64]:
    return np.array([[0, 0], [width, 0], [width, height], [0, height]], dtype=np.float64)


def _apply(matrix: NDArray[np.float64], points: NDArray[np.float64]) -> NDArray[np.float64]:
    return points @ matrix[:, :2].T + matrix[:, 2]


def _polygon_area(points: NDArray[np.float64]) -> float:
    x, y = points[:, 0], points[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def _clip(polygon: NDArray[np.float64], width: int, height: int) -> NDArray[np.float64]:
    """Sutherland-Hodgman clip of a convex polygon to the rectangle [0, width] x [0, height]."""
    points: list[tuple[float, float]] = [(float(x), float(y)) for x, y in polygon]
    # (axis, bound, keep values at or above the bound)
    for axis, bound, above in ((0, 0.0, True), (0, float(width), False), (1, 0.0, True),
                               (1, float(height), False)):  # fmt: skip

        def inside(p: tuple[float, float], axis: int = axis, bound: float = bound,
                   above: bool = above) -> bool:  # fmt: skip
            return p[axis] >= bound if above else p[axis] <= bound

        result: list[tuple[float, float]] = []
        for i, current in enumerate(points):
            previous = points[i - 1]
            if inside(current):
                if not inside(previous):
                    result.append(_cut(previous, current, axis, bound))
                result.append(current)
            elif inside(previous):
                result.append(_cut(previous, current, axis, bound))
        points = result
        if not points:
            break
    return np.array(points, dtype=np.float64).reshape(-1, 2)


def _cut(
    a: tuple[float, float], b: tuple[float, float], axis: int, value: float
) -> tuple[float, float]:
    t = (value - a[axis]) / (b[axis] - a[axis])
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))


def _reduced(grey: Grey, side: int) -> tuple[NDArray[np.uint8], float]:
    """`grey` as uint8, reduced so its longer side is at most `side`; and the factor applied."""
    height, width = grey.shape
    factor = min(1.0, side / max(width, height))
    image = np.clip(np.rint(grey), 0, 255).astype(np.uint8)
    if factor < 1.0:
        size = (max(1, round(width * factor)), max(1, round(height * factor)))
        image = _cv.resize(image, size, interpolation=_cv.INTER_AREA)
    return image, factor


def _estimate(subject: Grey, candidate: Grey) -> tuple[NDArray[np.float64], int] | None:
    """ORB + RANSAC similarity transform candidate -> subject with its inlier count (at least
    `MIN_INLIERS`), whatever its rotation, or None."""
    _configure()
    s_img, s_factor = _reduced(subject, FEATURE_SIDE)
    c_img, c_factor = _reduced(candidate, FEATURE_SIDE)
    orb = _cv.ORB_create(nfeatures=ORB_FEATURES)
    s_kp, s_desc = orb.detectAndCompute(s_img, None)
    c_kp, c_desc = orb.detectAndCompute(c_img, None)
    if s_desc is None or c_desc is None or len(s_kp) < MIN_INLIERS or len(c_kp) < MIN_INLIERS:
        return None
    matcher = _cv.BFMatcher(_cv.NORM_HAMMING, crossCheck=True)
    matches = sorted(matcher.match(c_desc, s_desc), key=lambda m: (m.distance, m.queryIdx))
    if len(matches) < MIN_INLIERS:
        return None
    src = np.array([c_kp[m.queryIdx].pt for m in matches], dtype=np.float64) / c_factor
    dst = np.array([s_kp[m.trainIdx].pt for m in matches], dtype=np.float64) / s_factor
    _cv.setRNGSeed(RANSAC_SEED)
    matrix, mask = _cv.estimateAffinePartial2D(
        src,
        dst,
        method=_cv.RANSAC,
        ransacReprojThreshold=RANSAC_REPROJ_PX,
        maxIters=2000,
        confidence=0.995,
        refineIters=10,
    )
    if matrix is None or mask is None:
        return None
    inliers = int(mask.sum())
    if inliers < MIN_INLIERS:
        return None
    return np.asarray(matrix, dtype=np.float64), inliers


def _rotation_deg(matrix: NDArray[np.float64]) -> float:
    return math.degrees(math.atan2(float(matrix[1, 0]), float(matrix[0, 0])))


def _quarter_turns(subject: Grey, candidate: Grey) -> int | None:
    """How many quarter turns counter-clockwise (1-3) `candidate` is turned from `subject`, when
    ORB finds it turned by a quarter turn within `MAX_ROTATION_DEG`; else None (M3-12)."""
    found = _estimate(subject, candidate)
    if found is None:
        return None
    rotation = _rotation_deg(found[0])
    turns = round(rotation / 90.0)
    if turns % 4 == 0 or abs(rotation - 90.0 * turns) > MAX_ROTATION_DEG:
        return None
    return turns % 4


def _similarity(subject: Grey, candidate: Grey) -> Geometry | None:
    """ORB + RANSAC similarity transform candidate -> subject, or None (ADR-0016 section 1)."""
    found = _estimate(subject, candidate)
    if found is None:
        return None
    matrix, inliers = found
    a, b = float(matrix[0, 0]), float(matrix[1, 0])
    scale = math.hypot(a, b)
    rotation = _rotation_deg(matrix)
    if abs(rotation) > MAX_ROTATION_DEG or scale <= 0:
        return None
    s_h, s_w = subject.shape
    c_h, c_w = candidate.shape
    footprint = _apply(matrix, _corners(c_w, c_h))
    inside = _clip(footprint, s_w, s_h)
    shared = _polygon_area(inside) if len(inside) >= 3 else 0.0
    larger = max(float(s_w * s_h), _polygon_area(footprint))
    overlap = shared / larger if larger > 0 else 0.0
    if overlap < MIN_OVERLAP:
        return None
    inverse = np.asarray(_cv.invertAffineTransform(matrix), dtype=np.float64)
    subject_in_candidate = _apply(inverse, _corners(s_w, s_h))
    tolerance = 2.0  # pixels of the candidate
    covers = bool(
        (subject_in_candidate[:, 0] >= -tolerance).all()
        and (subject_in_candidate[:, 0] <= c_w + tolerance).all()
        and (subject_in_candidate[:, 1] >= -tolerance).all()
        and (subject_in_candidate[:, 1] <= c_h + tolerance).all()
    )
    return Geometry("similarity", matrix, scale, rotation, overlap, covers, inliers)


def geometry(subject: Grey, candidate: Grey) -> Geometry | None:
    """Step 1 of ADR-0016 section 1: the relation of `candidate` to `subject`, or None when
    the pictures cannot be laid over each other. Never looks at differences."""
    s_h, s_w = subject.shape
    c_h, c_w = candidate.shape
    if (s_w, s_h) == (c_w, c_h):
        identity = np.array([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
        return Geometry("same_size", identity, 1.0, 0.0, 1.0, True, 0)
    s_aspect, c_aspect = s_w / s_h, c_w / c_h
    if abs(s_aspect - c_aspect) <= ASPECT_TOLERANCE * s_aspect:
        sx, sy = s_w / c_w, s_h / c_h
        matrix = np.array([[sx, 0.0, 0.0], [0.0, sy, 0.0]])
        return Geometry("scaled", matrix, (sx + sy) / 2, 0.0, 1.0, True, 0)
    return _similarity(subject, candidate)


def _psnr(a: Grey, b: Grey) -> float:
    if a.size == 0:
        return math.inf
    mse = float(np.mean((a.astype(np.float64) - b.astype(np.float64)) ** 2))
    return math.inf if mse == 0 else 10.0 * math.log10(255.0**2 / mse)


@dataclass(frozen=True)
class _Overlap:
    """The aligned overlap, reduced and cut to whole blocks, before any block is compared."""

    a: Grey  # subject pixels
    b: Grey  # candidate pixels laid over them
    valid: NDArray[np.bool_]  # block grid: blocks fully inside the overlap
    origin: tuple[int, int]  # the overlap's top-left corner in subject pixels
    reduction: float  # reduced pixels -> subject pixels
    subject_size: tuple[int, int]


def _overlap(
    subject: Grey, candidate: Grey, geo: Geometry, matrix: NDArray[np.float64]
) -> _Overlap | Comparison:
    """The overlap of `candidate` laid over `subject` by `geo.relation` and `matrix`; a
    Comparison without any valid block (the early returns of `compare`) when there is none."""
    s_h, s_w = subject.shape
    if geo.relation == "same_size":
        a, b = subject, candidate
        valid_px = np.ones(subject.shape, dtype=bool)
        scale_to_subject = 1.0
    elif geo.relation == "scaled":
        c_h, c_w = candidate.shape
        if c_w * c_h > s_w * s_h:  # resample the larger to the smaller
            a = subject
            b = _cv.resize(candidate, (s_w, s_h), interpolation=_cv.INTER_AREA)
            scale_to_subject = 1.0
        else:
            a = _cv.resize(subject, (c_w, c_h), interpolation=_cv.INTER_AREA)
            b = candidate
            scale_to_subject = s_w / c_w
        valid_px = np.ones(a.shape, dtype=bool)
    else:
        # Warping resamples the candidate; both pictures are smoothed alike first, so the
        # interpolation's peaks at sharp edges are not flagged as differences (M3-03).
        subject = _cv.GaussianBlur(subject, (0, 0), RESAMPLE_SIGMA)
        candidate = _cv.GaussianBlur(candidate, (0, 0), RESAMPLE_SIGMA)
        b = _cv.warpAffine(candidate, matrix, (s_w, s_h), flags=_cv.INTER_LINEAR, borderValue=0.0)
        ones = np.ones(candidate.shape, dtype=np.uint8)
        footprint = _cv.warpAffine(ones, matrix, (s_w, s_h), flags=_cv.INTER_NEAREST)
        footprint = _cv.erode(footprint, np.ones((5, 5), np.uint8))  # drop resampled borders
        a, valid_px = subject, footprint.astype(bool)
        scale_to_subject = 1.0
    ys, xs = np.nonzero(valid_px)
    if ys.size == 0:
        empty = np.zeros((0, 0), dtype=bool)
        return Comparison(empty, empty, 0, 1.0, 0.0, 0.0, None, 1.0, (0, 0))
    y0, y1, x0, x1 = int(np.min(ys)), int(np.max(ys)) + 1, int(np.min(xs)), int(np.max(xs)) + 1
    a, b, valid_px = a[y0:y1, x0:x1], b[y0:y1, x0:x1], valid_px[y0:y1, x0:x1]
    height, width = a.shape
    factor = min(1.0, REDUCED_SIDE / max(width, height))
    size = (max(1, round(width * factor)), max(1, round(height * factor)))
    if factor < 1.0:
        a = _cv.resize(a, size, interpolation=_cv.INTER_AREA)
        b = _cv.resize(b, size, interpolation=_cv.INTER_AREA)
        valid_px = _cv.resize(valid_px.astype(np.uint8), size, interpolation=_cv.INTER_NEAREST)
        valid_px = valid_px.astype(bool)
    rows, cols = a.shape[0] // BLOCK_PX, a.shape[1] // BLOCK_PX
    if rows == 0 or cols == 0:
        empty = np.zeros((0, 0), dtype=bool)
        return Comparison(empty, empty, 0, 1.0, 0.0, 0.0, None, 1.0, (x0, y0))
    shape = (rows, BLOCK_PX, cols, BLOCK_PX)
    crop = (slice(0, rows * BLOCK_PX), slice(0, cols * BLOCK_PX))
    valid = valid_px[crop].reshape(shape).all(axis=(1, 3))
    if not valid.any():
        return Comparison(valid, valid, 0, 1.0, 0.0, 0.0, None, 1.0, (x0, y0))
    reduction = scale_to_subject / factor
    return _Overlap(a[crop], b[crop], valid, (x0, y0), reduction, (s_w, s_h))


def _blocks(
    ov: _Overlap, b: NDArray[np.floating[Any]], gain: float = 1.0, offset: float = 0.0
) -> Comparison:
    """The block comparison of the overlap's subject pixels with `b` (ADR-0016 section 1)."""
    a, valid = ov.a, ov.valid
    rows, cols = valid.shape
    shape = (rows, BLOCK_PX, cols, BLOCK_PX)
    diff = np.abs(a.astype(np.float64) - b.astype(np.float64))
    block_diff = diff.reshape(shape).mean(axis=(1, 3))
    threshold = BLOCK_FACTOR * float(np.median(block_diff[valid])) + BLOCK_OFFSET
    flagged = (block_diff > threshold) & valid
    count, _ = _cv.connectedComponents(flagged.astype(np.uint8), connectivity=8)
    regions = int(count) - 1
    area = float(flagged.sum()) / float(valid.sum())
    pixel_valid = np.repeat(np.repeat(valid, BLOCK_PX, axis=0), BLOCK_PX, axis=1)
    pixel_flagged = np.repeat(np.repeat(flagged, BLOCK_PX, axis=0), BLOCK_PX, axis=1)
    psnr_all = _psnr(a[pixel_valid], b[pixel_valid])
    keep = pixel_valid & ~pixel_flagged
    psnr_unflagged = _psnr(a[keep], b[keep])
    x0, y0 = ov.origin
    s_w, s_h = ov.subject_size
    reduction = ov.reduction
    bbox = None
    if flagged.any():
        f_rows, f_cols = np.nonzero(flagged)
        bx0 = x0 + round(int(np.min(f_cols)) * BLOCK_PX * reduction)
        by0 = y0 + round(int(np.min(f_rows)) * BLOCK_PX * reduction)
        bx1 = x0 + round((int(np.max(f_cols)) + 1) * BLOCK_PX * reduction)
        by1 = y0 + round((int(np.max(f_rows)) + 1) * BLOCK_PX * reduction)
        bbox = (bx0, by0, min(bx1, s_w) - bx0, min(by1, s_h) - by0)
    return Comparison(
        flagged, valid, regions, area, psnr_all, psnr_unflagged, bbox, reduction, (x0, y0),
        gain, offset,
    )  # fmt: skip


def pixel_class(geo: Geometry, cmp: Comparison) -> PixelClass | None:
    """The pixel row of ADR-0016's class table that `cmp` reaches for `geo`, or None.

    A whole class (`recompressed`, `resized`, `crop` by relation) needs no local difference (no
    flagged region, or one smaller than `MIN_REGION`) and the relation's PSNR floor over the
    overlap; `edited` needs one local difference and `PSNR_CROP_DB` over the unflagged blocks.
    Two or more regions, however small, give none. `identical` (same file) and the hash class
    are decided by `match.py`. A class says how the pixels compare, not which copy is older or
    which one was changed.
    """
    if not cmp.aligned:
        return None
    if cmp.regions == 0 or (cmp.regions == 1 and cmp.area < MIN_REGION):
        floor = PSNR_CROP_DB if geo.relation == "similarity" else PSNR_SAME_DB
        if cmp.psnr_db < floor:
            return None
        return _WHOLE_BY_RELATION[geo.relation]
    if cmp.local_difference and cmp.psnr_unflagged_db >= PSNR_CROP_DB:
        return "edited"
    return None


def _area_reduced(subject: Grey, candidate: Grey, geo: Geometry) -> _Overlap | Comparison:
    """The overlap with the candidate first reduced by area averaging to about the subject's
    scale, the transform adjusted to it (Interface 3 of M3-18)."""
    c_h, c_w = candidate.shape
    size = (max(1, round(c_w * geo.scale)), max(1, round(c_h * geo.scale)))
    reduced = np.asarray(
        _cv.resize(candidate, size, interpolation=_cv.INTER_AREA), dtype=np.float32
    )
    matrix = geo.matrix.copy()
    matrix[:, 0] /= size[0] / c_w
    matrix[:, 1] /= size[1] / c_h
    return _overlap(subject, reduced, geo, matrix)


def _tone_map(ov: _Overlap) -> tuple[float, float] | None:
    """Gain and offset of the global linear map of the candidate's tones onto the subject's
    (matching mean and standard deviation over the valid blocks), or None when the candidate is
    flat there or the gain lies outside [`TONE_GAIN_MIN`, `TONE_GAIN_MAX`]."""
    mask = np.repeat(np.repeat(ov.valid, BLOCK_PX, axis=0), BLOCK_PX, axis=1)
    a = ov.a[mask].astype(np.float64)
    b = ov.b[mask].astype(np.float64)
    spread = float(np.std(b))
    if spread == 0.0:
        return None
    gain = float(np.std(a)) / spread
    if not TONE_GAIN_MIN <= gain <= TONE_GAIN_MAX:
        return None
    return gain, float(np.mean(a)) - gain * float(np.mean(b))


def _orb_supports(subject: Grey, candidate: Grey, geo: Geometry) -> bool:
    """ORB features agree with the geometry: a similarity has its inliers already; for
    `same_size` and `scaled` (laid over by size alone), an ORB transform must exist with
    `MIN_INLIERS` inliers, a rotation within `MAX_ROTATION_DEG`, and a scale and translation
    within `SUPPORT_TOLERANCE` of the geometry's (relative to the scale and to the subject's
    width and height)."""
    if geo.relation == "similarity":
        return geo.inliers >= MIN_INLIERS
    found = _estimate(subject, candidate)
    if found is None:
        return False
    matrix, _ = found
    scale = math.hypot(float(matrix[0, 0]), float(matrix[1, 0]))
    s_h, s_w = subject.shape
    return (
        abs(_rotation_deg(matrix)) <= MAX_ROTATION_DEG
        and abs(scale - geo.scale) <= SUPPORT_TOLERANCE * geo.scale
        and abs(float(matrix[0, 2]) - float(geo.matrix[0, 2])) <= SUPPORT_TOLERANCE * s_w
        and abs(float(matrix[1, 2]) - float(geo.matrix[1, 2])) <= SUPPORT_TOLERANCE * s_h
    )


def compare(subject: Grey, candidate: Grey, geo: Geometry) -> Comparison:
    """Step 2 of ADR-0016 section 1: block differences of the aligned overlap.

    For `scaled`, the larger picture is resampled to the smaller's size (INTER_AREA); for
    `similarity`, the candidate is warped into the subject's pixels and compared inside its
    footprint. The overlap's bounding box is reduced to `REDUCED_SIDE` before blocks are taken.

    This plain comparison is returned when it reaches a pixel class (`pixel_class`) or has no
    valid block. Otherwise two fallbacks are tried (M3-18), and used only when they reach a
    whole class (`recompressed`, `resized`, `crop`), never `edited`:

    1. for a `similarity` with `geo.scale < AREA_SCALE_MAX`, the candidate reduced by area
       averaging to the subject's scale before the warp (a much larger candidate aliases);
    2. the candidate's tones mapped onto the subject's by one global gain and offset
       (`tone_gain`, `tone_offset`), on the area-reduced pixels when step 1 applied; used only
       when ORB also supports the geometry (`_orb_supports`), so low-contrast scenes laid over
       by their gradient alone gain nothing.

    Otherwise the plain comparison is returned. A fallback changes the pixels compared, never
    the geometry. A whole class through a fallback does not say the copies have the same size
    or tones; an edit on a much larger or tone-changed copy is not recognised as one.
    """
    plain_ov = _overlap(subject, candidate, geo, geo.matrix)
    if isinstance(plain_ov, Comparison):
        return plain_ov
    plain = _blocks(plain_ov, plain_ov.b)
    if pixel_class(geo, plain) is not None:
        return plain
    base = plain_ov
    if geo.relation == "similarity" and geo.scale < AREA_SCALE_MAX:
        area_ov = _area_reduced(subject, candidate, geo)
        if isinstance(area_ov, _Overlap):
            area = _blocks(area_ov, area_ov.b)
            if pixel_class(geo, area) in _WHOLE:
                return area
            base = area_ov
    tone = _tone_map(base)
    if tone is None:
        return plain
    gain, offset = tone
    mapped = np.clip(gain * base.b.astype(np.float64) + offset, 0.0, 255.0)
    toned = _blocks(base, mapped, gain, offset)
    if pixel_class(geo, toned) in _WHOLE and _orb_supports(subject, candidate, geo):
        return toned
    return plain


def mask_png(comparison: Comparison, subject_size: tuple[int, int]) -> bytes:
    """A PNG the size of the subject, white where blocks are flagged, black elsewhere."""
    width, height = subject_size
    mask = np.zeros((height, width), dtype=np.uint8)
    step = BLOCK_PX * comparison.reduction
    x0, y0 = comparison.origin
    for row, col in zip(*np.nonzero(comparison.flagged), strict=True):
        left, top = x0 + round(col * step), y0 + round(row * step)
        right, bottom = x0 + round((col + 1) * step), y0 + round((row + 1) * step)
        mask[top : min(bottom, height), left : min(right, width)] = 255
    ok, encoded = _cv.imencode(".png", mask, [_cv.IMWRITE_PNG_COMPRESSION, 9])
    if not ok:  # pragma: no cover - encoding a uint8 array cannot fail
        raise RuntimeError("cannot encode the difference mask")
    return bytes(encoded.tobytes())


FALLBACK_PSNR_DB = 28.0  # below this the cheap relation does not lay the pictures over each other


def _lays_over(pair: tuple[Geometry, Comparison] | None) -> bool:
    """The pair is laid over the subject well enough for an aligned class to be possible."""
    return pair is not None and pair[1].aligned and pair[1].psnr_unflagged_db >= FALLBACK_PSNR_DB


def align_pair(subject: Grey, candidate: Grey) -> tuple[Geometry, Comparison] | None:
    """Steps 1 and 2 for one pair: the geometry and its block comparison, or None.

    The candidate is first aligned as it is (`_align_upright`). When that does not lay it over
    the subject, it is tried turned upright, when ORB finds it turned by a quarter turn, and then
    mirrored left to right (turned upright too, if needed): recycled copies are often
    republished that way (M3-12, ADR-0016 section 1). A turned or mirrored attempt is used only
    when it lays the pictures over each other, so a pair that aligns as it is never changes, and
    an unrelated picture gains nothing from the extra attempts but their time. Of the attempts
    that lay over, the one with the smallest flagged area wins (then the higher unflagged PSNR,
    then turned before mirrored): a mirror of a nearly symmetric picture can also lay over
    turned by 180 degrees with one region flagged, and that region is the orientation, not an
    edit (M3-12 audit).
    """
    direct = _align_upright(subject, candidate)
    if _lays_over(direct):
        return direct
    found: list[tuple[Geometry, Comparison]] = []
    for mirrored in (False, True):
        base = np.ascontiguousarray(candidate[:, ::-1]) if mirrored else candidate
        turns = _quarter_turns(subject, base)
        if turns is None and not mirrored:
            continue  # the candidate as it is was tried above
        upright = base if turns is None else np.ascontiguousarray(np.rot90(base, -turns))
        pair = _align_upright(subject, upright)
        if pair is not None and _lays_over(pair):
            geo, cmp = pair
            found.append((replace(geo, quarter_turns=turns or 0, mirrored=mirrored), cmp))
    if not found:
        return direct
    best = min(
        range(len(found)), key=lambda n: (found[n][1].area, -found[n][1].psnr_unflagged_db, n)
    )
    return found[best]


def _align_upright(subject: Grey, candidate: Grey) -> tuple[Geometry, Comparison] | None:
    """Steps 1 and 2 for a candidate as it is (rotated by at most `MAX_ROTATION_DEG`).

    `same_size` and `scaled` are tried first (they need no features). They assume the whole
    frame was kept, so when their overlap does not agree (more than 50 % flagged, or a PSNR of
    the unflagged blocks below `FALLBACK_PSNR_DB`, the lowest PSNR any aligned class accepts),
    a similarity transform is tried as well and used when it lays the pictures over each other
    better: a central crop keeps the aspect ratio, so it would otherwise pass as `scaled`.
    """
    first = geometry(subject, candidate)
    if first is None:
        return None
    first_cmp = compare(subject, candidate, first)
    if first.relation == "similarity" or (
        first_cmp.aligned and first_cmp.psnr_unflagged_db >= FALLBACK_PSNR_DB
    ):
        return first, first_cmp
    second = _similarity(subject, candidate)
    if second is None:
        return first, first_cmp
    second_cmp = compare(subject, candidate, second)
    if second_cmp.aligned and second_cmp.psnr_unflagged_db > first_cmp.psnr_unflagged_db:
        return second, second_cmp
    return first, first_cmp
