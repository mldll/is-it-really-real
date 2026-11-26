"""Geometric alignment and local differences of two pictures (ADR-0016 section 1, M3-03).

`match.py` compares the subject with a candidate in two steps here, both on luminance:

1. **Geometry** (`geometry`), without looking at differences: `same_size` (equal pixel size),
   `scaled` (aspect ratios within 1 %; the larger is resampled to the smaller), or
   `similarity` (rotation at most 2 degrees, found with ORB features and RANSAC, at least 25
   inliers, refined by least squares on the inliers until they are stable, ADR-0030 section 5;
   the smaller covers at least 20 % of the larger's area). The transform maps the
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
differ (M3-08: PSNR up to 1.3 dB and one class change between the Windows and Linux builds of
OpenCV 4.14.0, B-106), which is why classes rely on margins, not exact values. A result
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

# Thresholds of ADR-0016 section 1 (provisional; M3-08 numbers in docs/VALIDATION.md, B-134).
ASPECT_TOLERANCE = 0.01  # ADR-0016 s1: `scaled` when aspect ratios differ by at most 1 %
MAX_ROTATION_DEG = 2.0  # ADR-0016 s1: similarity transforms rotate by at most 2 degrees
MIN_OVERLAP = 0.20  # ADR-0016 s1: the smaller covers at least 20 % of the larger's area
ORB_FEATURES = 2000  # ADR-0016 s1
RANSAC_REPROJ_PX = 3.0  # ADR-0016 s1
RANSAC_SEED = 0  # ADR-0016 s1: fixed OpenCV RNG seed
REFINE_ROUNDS = 20  # ADR-0030 s5: least-squares refits of the RANSAC transform at most
MIN_INLIERS = 25  # ADR-0016 s1
BLOCK_PX = 16  # ADR-0016 s1: block size on the reduced overlap
REDUCED_SIDE = 512  # ADR-0016 s1: the overlap's longer side is reduced to this
BLOCK_FACTOR = 3.0  # ADR-0016 s1: a block is flagged above 3 x median + 8
BLOCK_OFFSET = 8.0  # ADR-0016 s1
MIN_REGION = 0.005  # ADR-0016 s1: a local difference covers at least 0.5 % of the overlap
MAX_REGION = 0.50  # ADR-0016 s1: ... and at most 50 %; above, the pair is not aligned
RESAMPLE_SIGMA = 1.2  # M3-03: Gaussian smoothing of both pictures before a similarity warp
FEATURE_SIDE = 1600  # features are found on copies reduced to this longer side (speed)
# Class floors of ADR-0016 section 1 (provisional; M3-08 numbers in docs/VALIDATION.md, B-134).
PSNR_SAME_DB = 30.0  # ADR-0016 s1: `recompressed` and `resized`
PSNR_CROP_DB = 28.0  # ADR-0016 s1: `crop` and `edited` (over the unflagged blocks)
FALLBACK_PSNR_DB = 28.0  # below this the cheap relation does not lay the pictures over each other
# Fallbacks of the comparison (M3-18, ADR-0016 section 1 as amended on 2026-11-03).
AREA_SCALE_MAX = 0.75  # a similarity candidate is area-reduced when its scale is below this
TONE_GAIN_MIN = 0.5  # the tone map's gain lies in [0.5, 2.0] (genuine pairs: 0.61-1.02)
TONE_GAIN_MAX = 2.0
SUPPORT_TOLERANCE = 0.02  # ORB's scale and translation agree with the geometry within 2 %
SUPPORT_CELLS = 4  # ... and its inliers spread over at least 4 cells of a 3x3 grid of the overlap
SUPPORT_CELL_INLIERS = 3  # a cell counts with at least 3 inliers
SUPPORT_INNER_BAND = 0.15  # ... and over at least 2 cells of the overlap without its outer 15 %
SUPPORT_INNER_CELLS = 2  # band, where publishers put logos and tickers (second audit)
TONE_FIT_ROUNDS = 3  # the tone map is refitted without the pixels it does not explain ...
TONE_TRIM = 3.0  # ... those whose residual is beyond 3 robust standard deviations (MAD),
TONE_TRIM_MAX = 8.0  # ... and at most 8 levels from the median residual (second audit)
TONE_CLIP_LOW = 2.0  # candidate luminance at or beyond these is clipped: it bounds the
TONE_CLIP_HIGH = 253.0  # subject's value instead of giving it, and is left out of the fit
REFINE_MAX_SHARE = 0.02  # the area fallback's ECC refinement moves no subject corner further
# than 2 % of the subject's longer side (measured: at most 1 % on the synthetic copies)
ECC_SIDE = 1024  # ECC runs on copies reduced to this longer side (speed)
ECC_LEVELS = 3  # ... at 1/4, 1/2 and full scale (coarse to fine: a wider capture range)
ECC_ITERATIONS = 100  # per level
ECC_EPS = 1e-6
# Near a limit (ADR-0023 section 4.3, B-106): a class decided this close to its PSNR limit, or to
# the region minimum, is marked; OpenCV builds differ by up to 1.3 dB (M3-08). Nothing reads the
# mark to decide a class or a gate.
NEAR_PSNR_DB = 1.5
NEAR_REGION = 0.002  # 0.2 percentage points of the overlap
# A border overlay (ADR-0030 section 1, M6-18): an `edited` pair whose one region touches the
# border of the compared overlap and covers at most 5 % of it is a publisher's mark (a logo, a
# caption bar, a watermark), classed `near_duplicate` with `overlay: true` by `match.py`.
OVERLAY_MAX_AREA = 0.05
# A small residual (ADR-0030 section 5, M6-19): an `edited` pair that is not a border overlay,
# whose flagged blocks cover at most 1.5 % of the overlap while the rest meets its whole class's
# PSNR floor, is near a limit (`small_residual`).
NEAR_EDIT_AREA = 0.015
# The tone-mapped fallback depends on the build as a whole (M4-06, ADR-0023 section 4.3 as amended
# on 2026-11-12): the same pair had ORB support over 6 grid cells on Windows and 3 on Linux, and
# 0 flagged regions on Windows and 2 on Linux. Every row it decided or refused is marked.

Relation = Literal["same_size", "scaled", "similarity"]
PixelClass = Literal["recompressed", "resized", "crop", "edited"]
Grey = NDArray[np.float32]


@dataclass(frozen=True)
class Variant:
    """Rule variants for measurement only (ADR-0023 section 4.1, B-134; M4-06 decides whether
    either is adopted). The defaults are the rules `match.py` uses; `scripts/dev/match_variants.py`
    sets the others.

    `spread_detail`: the spread rule of `_orb_supports` counts only the grid cells where the
    subject has detail (at least `SUPPORT_CELL_INLIERS` of its ORB keypoints), so a copy whose
    overlap is half textureless (black space) is not refused for the cells where no feature can
    exist. `tone_curve`: the tone-mapped fallback fits a monotone non-decreasing curve
    (isotonic regression of subject on candidate luminance) instead of one gain and offset, so a
    rendering with another gamma can be laid over; the gain bounds do not apply to it. Both stay
    measurement switches (I-015): M4-14 found that the curve hides local changes the linear map
    keeps (the M3-18 attacks: a dodge over half the frame, a faint paste, an object in a blown
    sky become whole classes) and decides the C3 Earth Observatory copy differently on Windows
    and Linux (ORB support over 6 against 3 grid cells)."""

    spread_detail: bool = False
    tone_curve: bool = False


TODAY = Variant()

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
    # A fallback reached a whole class that a safeguard refused (the gain bounds of the tone fit,
    # or ORB's support of the geometry): the pair stays unmatched, and this says why (B-134).
    safeguard_rejected: bool = False
    # The comparison is the tone-mapped fallback's (`"tone"`), the area-reduced one's (`"area"`),
    # or the plain one (None).
    fallback: Literal["area", "tone"] | None = None
    # A plain comparison returned because the tone-mapped one was refused (`safeguard_rejected`)
    # or came near a whole class: another build can decide the pair the other way (B-106).
    tone_near: bool = False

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
    found = _estimate_points(subject, candidate)
    return None if found is None else (found[0], len(found[1]))


def _estimate_points(
    subject: Grey, candidate: Grey
) -> tuple[NDArray[np.float64], NDArray[np.float64]] | None:
    """As `_estimate`, with the inliers' positions in subject pixels instead of their count.

    The transform is RANSAC's, refined by `refine_similarity` (ADR-0030 section 5): the result
    depends on the matched points, not on which samples RANSAC drew."""
    found = _matches(subject, candidate)
    if found is None:
        return None
    src, dst = found
    matrix = _ransac(src, dst)
    if matrix is None:
        return None
    refined = refine_similarity(src, dst, matrix)
    if refined is None:
        return None
    matrix, keep = refined
    return matrix, dst[keep]


def _matches(
    subject: Grey, candidate: Grey
) -> tuple[NDArray[np.float64], NDArray[np.float64]] | None:
    """ORB matches candidate -> subject (cross-checked, sorted by distance), as point pairs in
    full-size pixels (candidate, subject); None with fewer than `MIN_INLIERS` of them."""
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
    return src, dst


def _ransac(src: NDArray[np.float64], dst: NDArray[np.float64]) -> NDArray[np.float64] | None:
    """OpenCV's RANSAC similarity transform src -> dst, or None (ADR-0016 section 1). Which
    samples it draws depends on the build and on the order of the points; `refine_similarity`
    removes that dependence."""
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
    if matrix is None or mask is None or int(np.asarray(mask).sum()) < MIN_INLIERS:
        return None
    return np.asarray(matrix, dtype=np.float64)


def _residuals(
    matrix: NDArray[np.float64], src: NDArray[np.float64], dst: NDArray[np.float64]
) -> NDArray[np.float64]:
    return np.asarray(np.hypot(*(_apply(matrix, src) - dst).T), dtype=np.float64)


def least_squares_similarity(
    src: NDArray[np.float64], dst: NDArray[np.float64]
) -> NDArray[np.float64]:
    """The similarity transform (rotation, one scale, translation; no mirror) that maps `src`
    onto `dst` with the least summed squared distance, in closed form: centred sums, no
    iterative solver, so the result is the same wherever numpy runs (to rounding)."""
    src_mean, dst_mean = src.mean(axis=0), dst.mean(axis=0)
    a0, b0 = src - src_mean, dst - dst_mean
    norm = float((a0**2).sum())
    if norm == 0.0:
        raise ValueError("the source points coincide")
    a = float((a0[:, 0] * b0[:, 0] + a0[:, 1] * b0[:, 1]).sum()) / norm
    b = float((a0[:, 0] * b0[:, 1] - a0[:, 1] * b0[:, 0]).sum()) / norm
    rot = np.array([[a, -b], [b, a]], dtype=np.float64)
    shift = dst_mean - rot @ src_mean
    return np.hstack([rot, shift[:, None]])


def refine_similarity(
    src: NDArray[np.float64], dst: NDArray[np.float64], matrix: NDArray[np.float64]
) -> tuple[NDArray[np.float64], NDArray[np.bool_]] | None:
    """`matrix` (src -> dst) refined deterministically (ADR-0030 section 5, M6-19): the inliers
    are every point pair within `RANSAC_REPROJ_PX` of the transform, the transform is refitted to
    them by least squares (`least_squares_similarity`), and both steps repeat until the inlier
    set stops changing (at most `REFINE_ROUNDS` rounds). The inliers are taken from all pairs
    each round, so two RANSAC solutions near the same transform reach the same fixed point,
    whichever samples they drew. Returns the transform and the inlier mask, or None with fewer
    than `MIN_INLIERS` inliers. It refines where the pictures lie over each other; it does not
    say they agree."""
    keep = _residuals(matrix, src, dst) <= RANSAC_REPROJ_PX
    fitted = keep
    for _ in range(REFINE_ROUNDS):
        if int(keep.sum()) < MIN_INLIERS:
            return None
        try:
            matrix = least_squares_similarity(src[keep], dst[keep])
        except ValueError:
            return None
        fitted = keep  # the inliers `matrix` was fitted to
        keep = _residuals(matrix, src, dst) <= RANSAC_REPROJ_PX
        if bool((keep == fitted).all()):
            break
    return matrix, fitted


def _subject_detail(subject: Grey) -> NDArray[np.float64]:
    """Positions (subject pixels) of the subject's ORB keypoints, found as `_estimate_points`
    finds them: where the subject has detail (`Variant.spread_detail`, measurement only)."""
    _configure()
    s_img, s_factor = _reduced(subject, FEATURE_SIDE)
    keypoints = _cv.ORB_create(nfeatures=ORB_FEATURES).detect(s_img, None)
    return np.array([kp.pt for kp in keypoints], dtype=np.float64).reshape(-1, 2) / s_factor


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


def touches_border(cmp: Comparison) -> bool:
    """True when a flagged block lies at the border of the compared overlap: in the outer row
    or column of the block grid, or next to (4 neighbours) a block outside the overlap (the
    edge of a warped candidate). It says where the difference lies, not what it is."""
    flagged, valid = cmp.flagged, cmp.valid
    if not flagged.any():
        return False
    inside = np.pad(valid, 1, constant_values=False)
    edge = ~(inside[:-2, 1:-1] & inside[2:, 1:-1] & inside[1:-1, :-2] & inside[1:-1, 2:])
    return bool((flagged & edge).any())


def is_overlay(geo: Geometry, cmp: Comparison) -> bool:
    """True when `cmp` gives `edited` (one region of 0.5-50 %, `PSNR_CROP_DB` over the unflagged
    blocks) and that region touches the overlap's border (`touches_border`) and covers at most
    `OVERLAY_MAX_AREA` of it (ADR-0030 section 1): a difference confined to one region at the
    border, as a logo, a caption bar or a watermark a publisher adds. `match.py` classes such a
    pair `near_duplicate` with `overlay: true` unless it is near a limit (`near_threshold`, the
    flags existing before ADR-0030; such a row stays `edited`). It says the pictures agree
    outside one border region, not that the region is a logo: a real edit confined there reads
    the same (the stated cost of ADR-0030)."""
    return (
        pixel_class(geo, cmp) == "edited" and cmp.area <= OVERLAY_MAX_AREA and touches_border(cmp)
    )


def small_residual(geo: Geometry, cmp: Comparison) -> bool:
    """True when `cmp` gives `edited` with a difference too small to rest on (ADR-0030 section
    5, M6-19): its flagged blocks cover at most `NEAR_EDIT_AREA` of the overlap while the PSNR
    outside them meets the floor of the whole class of its relation (`PSNR_SAME_DB` for
    `same_size` and `scaled`, `PSNR_CROP_DB` for `similarity`). A residual of the alignment can
    cross the `edited` limit on another build (the Linux replay of M6-05 R1: `crop` on Windows,
    `edited` on Linux), so `match.py` marks such a row near a limit; it reads this only for a row
    that is not a border overlay (`is_overlay` is decided first). It says the class has little
    margin, not that the region is no edit."""
    if pixel_class(geo, cmp) != "edited" or cmp.area > NEAR_EDIT_AREA:
        return False
    floor = PSNR_CROP_DB if geo.relation == "similarity" else PSNR_SAME_DB
    return cmp.psnr_unflagged_db >= floor


def _homogeneous(matrix: NDArray[np.float64]) -> NDArray[np.float64]:
    return np.vstack([matrix, [0.0, 0.0, 1.0]])


def _refine(
    subject: Grey, candidate: Grey, matrix: NDArray[np.float64]
) -> NDArray[np.float64] | None:
    """`matrix` (candidate -> subject) corrected by an affine ECC alignment of the warped
    candidate onto the subject, or None when ECC does not converge or moves a corner of the
    subject by more than `REFINE_MAX_SHARE` of its longer side (M3-18). ORB's transform is
    accurate to a few pixels; laid over a much larger candidate, that is enough to flag sharp
    edges, so the comparison refines it to sub-pixel accuracy. Both pictures are smoothed by
    `RESAMPLE_SIGMA` and reduced to `ECC_SIDE` first; ECC runs coarse to fine over
    `ECC_LEVELS` levels. The refinement changes the pixels compared, not the geometry."""
    _configure()
    s_h, s_w = subject.shape
    blurred = _cv.GaussianBlur(candidate, (0, 0), RESAMPLE_SIGMA)
    warped = _cv.warpAffine(blurred, matrix, (s_w, s_h), flags=_cv.INTER_LINEAR)
    ones = np.ones(candidate.shape, dtype=np.uint8)
    mask = _cv.warpAffine(ones, matrix, (s_w, s_h), flags=_cv.INTER_NEAREST)
    template = _cv.GaussianBlur(subject, (0, 0), RESAMPLE_SIGMA)
    k = min(1.0, ECC_SIDE / max(s_w, s_h))
    if k < 1.0:
        size = (max(1, round(s_w * k)), max(1, round(s_h * k)))
        template = _cv.resize(template, size, interpolation=_cv.INTER_AREA)
        warped = _cv.resize(warped, size, interpolation=_cv.INTER_AREA)
        mask = _cv.resize(mask, size, interpolation=_cv.INTER_NEAREST)
    mask = _cv.erode(mask, np.ones((5, 5), np.uint8))
    warp = np.eye(2, 3, dtype=np.float64)
    criteria = (_cv.TERM_CRITERIA_COUNT | _cv.TERM_CRITERIA_EPS, ECC_ITERATIONS, ECC_EPS)
    for level in range(ECC_LEVELS - 1, -1, -1):
        t, w, m = template, warped, mask
        for _ in range(level):
            t, w = _cv.pyrDown(t), _cv.pyrDown(w)
            m = _cv.resize(m, (t.shape[1], t.shape[0]), interpolation=_cv.INTER_NEAREST)
        f = 2.0**-level  # pyrDown keeps pixel 2i at i: x_level = f x
        to_level = np.diag([f, f, 1.0])
        start = (to_level @ _homogeneous(warp) @ np.linalg.inv(to_level))[:2]
        try:
            _, found = _cv.findTransformECC(
                np.asarray(t, dtype=np.float32), np.asarray(w, dtype=np.float32),
                start.astype(np.float32), _cv.MOTION_AFFINE, criteria, m, 1,
            )  # fmt: skip
        except _cv.error:
            return None
        warp = (np.linalg.inv(to_level) @ _homogeneous(np.asarray(found, np.float64)) @ to_level)[
            :2
        ]
    # `warp` maps template pixels to warped pixels at scale k (pixel centres: x_k = k x + (k-1)/2).
    scale = np.array([[k, 0.0, (k - 1.0) / 2.0], [0.0, k, (k - 1.0) / 2.0], [0.0, 0.0, 1.0]])
    correction = np.linalg.inv(scale) @ _homogeneous(np.asarray(warp, np.float64)) @ scale
    refined = (np.linalg.inv(correction) @ _homogeneous(matrix))[:2]
    corners = _corners(s_w, s_h)
    inverse = np.asarray(_cv.invertAffineTransform(matrix), dtype=np.float64)
    moved = _apply(refined, _apply(inverse, corners)) - corners
    if float(np.abs(moved).max()) > REFINE_MAX_SHARE * max(s_w, s_h):
        return None
    return np.asarray(refined, dtype=np.float64)


def _area_reduced(subject: Grey, candidate: Grey, geo: Geometry) -> _Overlap | Comparison:
    """The overlap with the candidate first reduced by area averaging to about the subject's
    scale (M3-18). The transform is adjusted to the reduced candidate's pixel centres and
    refined to sub-pixel accuracy by `_refine` (unrefined when that fails); `geo` itself is
    not changed."""
    c_h, c_w = candidate.shape
    size = (max(1, round(c_w * geo.scale)), max(1, round(c_h * geo.scale)))
    reduced = np.asarray(_cv.resize(candidate, size, interpolation=_cv.INTER_AREA), np.float32)
    fx, fy = size[0] / c_w, size[1] / c_h
    # Reduced pixel centre u is candidate pixel centre (u + 0.5) / f - 0.5 (INTER_AREA).
    matrix = geo.matrix.copy()
    matrix[:, 0] /= fx
    matrix[:, 1] /= fy
    matrix[:, 2] = (
        geo.matrix[:, 2] + geo.matrix[:, 0] * (0.5 / fx - 0.5) + geo.matrix[:, 1] * (0.5 / fy - 0.5)
    )
    refined = _refine(subject, reduced, matrix)
    if refined is not None:
        # The refinement may correct ORB's scale, not the picture's proportions: the candidate
        # -> subject map stays a similarity within `ASPECT_TOLERANCE` (second audit: a
        # squeezed subject was laid over its original).
        stretch = np.linalg.svd(refined[:, :2] @ np.diag([fx, fy]), compute_uv=False)
        if float(stretch[0] / stretch[1]) > 1.0 + ASPECT_TOLERANCE:
            refined = None
    return _overlap(subject, reduced, geo, matrix if refined is None else refined)


def _tone_map(ov: _Overlap) -> tuple[float, float] | None:
    """Gain and offset of the global linear map of the candidate's tones onto the subject's,
    or None when the candidate is flat or the gain lies outside [`TONE_GAIN_MIN`,
    `TONE_GAIN_MAX`] (M3-18)."""
    fit = _tone_fit(ov)
    if fit is None or not TONE_GAIN_MIN <= fit[0] <= TONE_GAIN_MAX:
        return None
    return fit


def _tone_fit(ov: _Overlap) -> tuple[float, float] | None:
    """Gain and offset of `_tone_map` before its gain bounds; None for a flat candidate, or one
    whose every pixel is clipped (no pixel to fit: M4-12 audit).

    The map matches mean and standard deviation over the pixels of the valid blocks, then is
    refitted `TONE_FIT_ROUNDS - 1` times without the pixels it does not explain (residual
    beyond `TONE_TRIM` robust standard deviations of the median residual), so a local edit
    does not pull the map and is still flagged after it (M3-18 audit). Clipped highlights and
    shadows are left out the same way."""
    mask = np.repeat(np.repeat(ov.valid, BLOCK_PX, axis=0), BLOCK_PX, axis=1)
    a = ov.a[mask].astype(np.float64)
    b = ov.b[mask].astype(np.float64)
    keep = (b > TONE_CLIP_LOW) & (b < TONE_CLIP_HIGH)
    gain = offset = 0.0
    for round_ in range(TONE_FIT_ROUNDS):
        if not keep.any():
            return None
        spread = float(np.std(b[keep]))
        if spread == 0.0:
            return None
        gain = float(np.std(a[keep])) / spread
        offset = float(np.mean(a[keep])) - gain * float(np.mean(b[keep]))
        if round_ == TONE_FIT_ROUNDS - 1:
            break
        residual = a - (gain * b + offset)
        centre = float(np.median(residual))
        mad = float(np.median(np.abs(residual - centre)))
        window = min(max(TONE_TRIM * 1.4826 * mad, 1.0), TONE_TRIM_MAX)
        keep &= np.abs(residual - centre) <= window
    if not (math.isfinite(gain) and math.isfinite(offset)):
        return None
    return gain, offset


def _tone_curve(ov: _Overlap) -> NDArray[np.float64] | None:
    """Variant (b) of ADR-0023 section 4.1 (measurement only, `Variant.tone_curve`): the
    candidate's 256 luminance levels mapped onto the subject's by a monotone non-decreasing
    curve, the isotonic regression (pool adjacent violators) of the subject's luminance on the
    candidate's over the unclipped pixels of the valid blocks; levels without pixels are
    interpolated. None for a flat candidate. A non-decreasing curve cannot invert a picture."""
    mask = np.repeat(np.repeat(ov.valid, BLOCK_PX, axis=0), BLOCK_PX, axis=1)
    a = ov.a[mask].astype(np.float64)
    b = ov.b[mask].astype(np.float64)
    keep = (b > TONE_CLIP_LOW) & (b < TONE_CLIP_HIGH)
    a, b = a[keep], b[keep]
    if b.size == 0 or float(np.std(b)) == 0.0:
        return None
    level = np.clip(np.rint(b), 0, 255).astype(np.int64)
    counts = np.bincount(level, minlength=256).astype(np.float64)
    sums = np.bincount(level, weights=a, minlength=256)
    present = np.nonzero(counts)[0]
    # Pool adjacent violators over the present levels, weighted by their pixel counts.
    blocks: list[list[float]] = []  # [mean, weight, number of levels]
    for lv in present:
        blocks.append([sums[lv] / counts[lv], counts[lv], 1.0])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            m2, w2, n2 = blocks.pop()
            m1, w1, n1 = blocks.pop()
            blocks.append([(m1 * w1 + m2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    fitted = np.concatenate([np.full(int(n), m) for m, _, n in blocks])
    curve = np.interp(np.arange(256, dtype=np.float64), present.astype(np.float64), fitted)
    return np.asarray(curve, dtype=np.float64)


def _curved(ov: _Overlap, curve: NDArray[np.float64]) -> NDArray[np.float64]:
    """The candidate's pixels mapped by `curve` (linear between levels), clipped pixels as
    bounds as in `_mapped`."""
    a = ov.a.astype(np.float64)
    b = ov.b.astype(np.float64)
    mapped = np.interp(np.clip(b, 0.0, 255.0), np.arange(256, dtype=np.float64), curve)
    bound = ((b >= TONE_CLIP_HIGH) & (a > mapped)) | ((b <= TONE_CLIP_LOW) & (a < mapped))
    return np.where(bound, a, mapped)


def _mapped(ov: _Overlap, gain: float, offset: float) -> NDArray[np.float64]:
    """The candidate's pixels mapped by `gain * value + offset` (clipped to 0-255). Where the
    candidate is clipped (`TONE_CLIP_LOW`, `TONE_CLIP_HIGH`), the subject's own value is used
    when it lies beyond the mapped clip level: a blown-out pixel says only that the original
    was at least that bright (or dark), so it differs only when the subject is not."""
    a = ov.a.astype(np.float64)
    b = ov.b.astype(np.float64)
    mapped = np.clip(gain * b + offset, 0.0, 255.0)
    bound = ((b >= TONE_CLIP_HIGH) & (a > mapped)) | ((b <= TONE_CLIP_LOW) & (a < mapped))
    return np.where(bound, a, mapped)


def _cells(
    points: NDArray[np.float64], box: tuple[float, float, float, float]
) -> NDArray[np.bool_]:
    """The cells of the 3x3 grid over `box` (x0, y0, x1, y1) holding at least
    `SUPPORT_CELL_INLIERS` of `points` (row-major)."""
    x0, y0, x1, y1 = box
    cols = np.floor((points[:, 0] - x0) / max(x1 - x0, 1e-9) * 3).astype(int)
    rows = np.floor((points[:, 1] - y0) / max(y1 - y0, 1e-9) * 3).astype(int)
    inside = (cols >= 0) & (cols < 3) & (rows >= 0) & (rows < 3)
    counts = np.bincount(rows[inside] * 3 + cols[inside], minlength=9)
    return np.asarray(counts >= SUPPORT_CELL_INLIERS, dtype=bool)


def _spread(points: NDArray[np.float64], box: tuple[float, float, float, float]) -> int:
    """How many cells of the 3x3 grid over `box` (x0, y0, x1, y1) hold at least
    `SUPPORT_CELL_INLIERS` of `points`."""
    return int(_cells(points, box).sum())


def _spread_ok(
    points: NDArray[np.float64],
    detail: NDArray[np.float64],
    box: tuple[float, float, float, float],
    required: int,
    variant: Variant,
) -> bool:
    """`points` spread over at least `required` cells of the grid over `box`. With
    `variant.spread_detail` (measurement only), only cells where the subject has detail
    (`detail`, its ORB keypoints) are asked for: the requirement is the smaller of `required`
    and the number of such cells, and never below 1 (a box without detail is refused)."""
    found = _spread(points, box)
    if not variant.spread_detail:
        return found >= required
    textured = int(_cells(detail, box).sum())
    return found >= max(1, min(required, textured))


def _orb_supports(subject: Grey, candidate: Grey, geo: Geometry, variant: Variant = TODAY) -> bool:
    """ORB features agree with the geometry over the overlap (M3-18): an ORB transform with
    `MIN_INLIERS` inliers spread over at least `SUPPORT_CELLS` cells of a 3x3 grid of the
    overlap's bounding box (in subject pixels), so one shared patch (a watermark, a logo) is not
    enough, and over at least `SUPPORT_INNER_CELLS` cells of a 3x3 grid of that box without its
    outer `SUPPORT_INNER_BAND`, so an overlay a publisher puts along the edges of every picture
    (corner logos, a ticker) is not enough either. For `same_size` and `scaled` (laid over by
    size alone), that transform must also have a rotation within `MAX_ROTATION_DEG`, and a scale
    and translation within `SUPPORT_TOLERANCE` of the geometry's (relative to the scale and to
    the subject's width and height); a similarity is ORB's transform already."""
    found = _estimate_points(subject, candidate)
    if found is None:
        return False
    matrix, points = found
    detail = _subject_detail(subject) if variant.spread_detail else points
    s_h, s_w = subject.shape
    c_h, c_w = candidate.shape
    footprint = _clip(_apply(geo.matrix, _corners(c_w, c_h)), s_w, s_h)
    if len(footprint) < 3:
        return False
    low, high = np.min(footprint, axis=0), np.max(footprint, axis=0)
    box = (float(low[0]), float(low[1]), float(high[0]), float(high[1]))
    if not _spread_ok(points, detail, box, SUPPORT_CELLS, variant):
        return False
    x0, y0, x1, y1 = box
    dx, dy = SUPPORT_INNER_BAND * (x1 - x0), SUPPORT_INNER_BAND * (y1 - y0)
    inner = (x0 + dx, y0 + dy, x1 - dx, y1 - dy)
    if not _spread_ok(points, detail, inner, SUPPORT_INNER_CELLS, variant):
        return False
    if geo.relation == "similarity":
        return True
    scale = math.hypot(float(matrix[0, 0]), float(matrix[1, 0]))
    return (
        abs(_rotation_deg(matrix)) <= MAX_ROTATION_DEG
        and abs(scale - geo.scale) <= SUPPORT_TOLERANCE * geo.scale
        and abs(float(matrix[0, 2]) - float(geo.matrix[0, 2])) <= SUPPORT_TOLERANCE * s_w
        and abs(float(matrix[1, 2]) - float(geo.matrix[1, 2])) <= SUPPORT_TOLERANCE * s_h
    )


def compare(subject: Grey, candidate: Grey, geo: Geometry, variant: Variant = TODAY) -> Comparison:
    """Step 2 of ADR-0016 section 1: block differences of the aligned overlap.

    For `scaled`, the larger picture is resampled to the smaller's size (INTER_AREA); for
    `similarity`, the candidate is warped into the subject's pixels and compared inside its
    footprint. The overlap's bounding box is reduced to `REDUCED_SIDE` before blocks are taken.

    This plain comparison is returned when it reaches a whole class or has no valid block. When
    it reaches `edited` for a `similarity` with `geo.scale < AREA_SCALE_MAX` and its region is
    no larger than `MIN_REGION + NEAR_REGION` (0.7 %), a whole class of the area-reduced
    comparison (1. below) is preferred: a pure reduction of a much larger copy can show one
    small aliasing region (ADR-0023 section 4.2 as amended on 2026-11-11, B-135); a larger
    region stays `edited`, since a change of the finest detail of the much larger copy is
    averaged away by the reduction (M4-12 audit). For a
    pair without a pixel class, two fallbacks are tried (M3-18), and used only when they reach a
    whole class (`recompressed`, `resized`, `crop`), never `edited`:

    1. for a `similarity` with `geo.scale < AREA_SCALE_MAX`, the candidate reduced by area
       averaging to the subject's scale before the warp (a much larger candidate aliases), its
       transform refined to sub-pixel accuracy (`_refine`);
    2. the candidate's tones mapped onto the subject's by one global gain and offset
       (`tone_gain`, `tone_offset`; a trimmed fit, clipped pixels as bounds: `_tone_map`,
       `_mapped`), on the area-reduced pixels when step 1 applied; used only when the gain lies
       in its bounds and ORB also supports the geometry with inliers spread over the overlap
       (`_orb_supports`), so low-contrast scenes laid over by their gradient, or by one shared
       watermark, gain nothing.

    Otherwise the plain comparison is returned, with `safeguard_rejected` set when the tone map
    reached a whole class that the gain bounds or ORB's support refused (B-134). The returned
    comparison says which fallback decided it (`fallback`), and a plain one returned after a
    refused or nearly reached tone map is marked `tone_near` (M4-14, B-106): `near_threshold`
    reads both. A fallback
    changes the pixels compared, never the geometry. A whole class through a fallback does not
    say the copies have the same size or tones; an edit on a much larger or tone-changed copy is
    not recognised as one. `variant` is for measurement only (`Variant`); the default is the rule.
    """
    plain_ov = _overlap(subject, candidate, geo, geo.matrix)
    if isinstance(plain_ov, Comparison):
        return plain_ov
    plain = _blocks(plain_ov, plain_ov.b)
    found = pixel_class(geo, plain)
    if found in _WHOLE:
        return plain
    reduce = geo.relation == "similarity" and geo.scale < AREA_SCALE_MAX
    if found == "edited":
        if reduce and plain.area <= MIN_REGION + NEAR_REGION:
            area_ov = _area_reduced(subject, candidate, geo)
            if isinstance(area_ov, _Overlap):
                area = _blocks(area_ov, area_ov.b)
                if pixel_class(geo, area) in _WHOLE:
                    return replace(area, fallback="area")
        return plain
    base = plain_ov
    if reduce:
        area_ov = _area_reduced(subject, candidate, geo)
        if isinstance(area_ov, _Overlap):
            area = _blocks(area_ov, area_ov.b)
            if pixel_class(geo, area) in _WHOLE:
                return replace(area, fallback="area")
            base = area_ov
    if variant.tone_curve:
        curve = _tone_curve(base)
        if curve is None:
            return plain
        line = _tone_fit(base) or (1.0, 0.0)  # shown only: the curve is what is applied
        toned = _blocks(base, _curved(base, curve), *line)
        bounded = True
    else:
        fit = _tone_fit(base)
        if fit is None:
            return plain
        gain, offset = fit
        toned = _blocks(base, _mapped(base, gain, offset), gain, offset)
        bounded = TONE_GAIN_MIN <= gain <= TONE_GAIN_MAX
    if pixel_class(geo, toned) not in _WHOLE:
        return replace(plain, tone_near=True) if _toned_near(geo, toned) else plain
    if bounded and _orb_supports(subject, candidate, geo, variant):
        return replace(toned, fallback="tone")
    return replace(plain, safeguard_rejected=True, tone_near=True)


def _toned_near(geo: Geometry, toned: Comparison) -> bool:
    """A tone-mapped comparison that missed a whole class narrowly: its PSNR at most
    `NEAR_PSNR_DB` below the floor (or above it) and its flagged blocks no more than
    `MIN_REGION + NEAR_REGION` of the overlap, both (M4-06: two small regions over 0.521 % on
    Linux, none on Windows)."""
    if not toned.aligned:
        return False
    floor = PSNR_CROP_DB if geo.relation == "similarity" else PSNR_SAME_DB
    return toned.psnr_db >= floor - NEAR_PSNR_DB and toned.area <= MIN_REGION + NEAR_REGION


PixelReason = Literal["not_aligned", "safeguard_rejected", "pixels_differ"]


def unmatched_reason(pair: tuple[Geometry, Comparison] | None) -> PixelReason:
    """Why a pair that `pixel_class` gives no class is not confirmed as the same picture
    (ADR-0023 section 4.1, B-134, as amended on 2026-11-11), the first that applies: no allowed
    transform, or an overlap without a whole block to compare (`not_aligned`); a fallback
    reached a whole class that a safeguard refused (`safeguard_rejected`); else the pixels
    differ: a PSNR under the floors, or several separate regions (`pixels_differ`). There is no
    "more than half flagged" reason: a block is flagged only above 3 x the median block
    difference + 8, so at most half the blocks can be. A reason says why this comparison did not
    confirm the pair, not that the pictures are unrelated: `match.py` adds `no_keyframe_near`
    for a video."""
    if pair is None or not pair[1].valid.any():
        return "not_aligned"
    if pair[1].safeguard_rejected:
        return "safeguard_rejected"
    return "pixels_differ"


def near_threshold(geo: Geometry, cmp: Comparison) -> bool:
    """True when the pixel class `cmp` reaches was decided near a limit (ADR-0023 section 4.3,
    B-106): its deciding PSNR (over the overlap for a whole class, over the unflagged blocks for
    `edited`) within `NEAR_PSNR_DB` of the class's floor, the PSNR of the unflagged blocks within
    `NEAR_PSNR_DB` of `FALLBACK_PSNR_DB` (the limit for laying the pictures over), or one flagged
    region within `NEAR_REGION` of `MIN_REGION` (`match.py` adds `small_residual` for an `edited`
    row that is no overlay, ADR-0030 section 5). Also true, with or without a pixel class, for
    every pair the tone-mapped fallback decided (`fallback == "tone"`) or refused or nearly
    reached (`tone_near`): that fallback rests on ORB's support and on flagged blocks, which
    differ between OpenCV builds beyond any margin (M4-06: 6 against 3 grid cells, 0 against 2
    regions; ADR-0023 section 4.3 as amended on 2026-11-12). Otherwise false without a pixel
    class. Another build can decide such a pair the other way (M3-08: up to 1.3 dB); the flag
    says the class has little margin, not that it is wrong. No class reads it; a flagged row
    gives no gate tag (`docs/EVIDENCE-RULES.md`)."""
    if cmp.fallback == "tone" or cmp.tone_near:
        return True
    cls = pixel_class(geo, cmp)
    if cls is None:
        return False
    if cls == "edited":
        psnr, floor = cmp.psnr_unflagged_db, PSNR_CROP_DB
    else:
        psnr = cmp.psnr_db
        floor = PSNR_CROP_DB if geo.relation == "similarity" else PSNR_SAME_DB
    return (
        abs(psnr - floor) <= NEAR_PSNR_DB
        or abs(cmp.psnr_unflagged_db - FALLBACK_PSNR_DB) <= NEAR_PSNR_DB
        or (cmp.regions == 1 and abs(cmp.area - MIN_REGION) <= NEAR_REGION)
    )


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


def _lays_over(pair: tuple[Geometry, Comparison] | None) -> bool:
    """The pair is laid over the subject well enough for an aligned class to be possible."""
    return pair is not None and pair[1].aligned and pair[1].psnr_unflagged_db >= FALLBACK_PSNR_DB


def align_pair(
    subject: Grey, candidate: Grey, variant: Variant = TODAY
) -> tuple[Geometry, Comparison] | None:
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
    edit (M3-12 audit). `variant` is for measurement only (`Variant`).
    """
    direct = _align_upright(subject, candidate, variant)
    if _lays_over(direct):
        return direct
    found: list[tuple[Geometry, Comparison]] = []
    for mirrored in (False, True):
        base = np.ascontiguousarray(candidate[:, ::-1]) if mirrored else candidate
        turns = _quarter_turns(subject, base)
        if turns is None and not mirrored:
            continue  # the candidate as it is was tried above
        upright = base if turns is None else np.ascontiguousarray(np.rot90(base, -turns))
        pair = _align_upright(subject, upright, variant)
        if pair is not None and _lays_over(pair):
            geo, cmp = pair
            found.append((replace(geo, quarter_turns=turns or 0, mirrored=mirrored), cmp))
    if not found:
        return direct
    best = min(
        range(len(found)), key=lambda n: (found[n][1].area, -found[n][1].psnr_unflagged_db, n)
    )
    return found[best]


def _align_upright(
    subject: Grey, candidate: Grey, variant: Variant = TODAY
) -> tuple[Geometry, Comparison] | None:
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
    first_cmp = compare(subject, candidate, first, variant)
    if first.relation == "similarity" or (
        first_cmp.aligned and first_cmp.psnr_unflagged_db >= FALLBACK_PSNR_DB
    ):
        return first, first_cmp
    second = _similarity(subject, candidate)
    if second is None:
        return first, first_cmp
    second_cmp = compare(subject, candidate, second, variant)
    if second_cmp.aligned and second_cmp.psnr_unflagged_db > first_cmp.psnr_unflagged_db:
        return second, second_cmp
    return first, first_cmp
