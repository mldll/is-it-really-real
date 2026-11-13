"""Tests for `irr_common.forensics`: regions, ELA and the noise residual (task M4-01), JPEG double
compression (M4-02) and copy-move (M4-03) on arrays.

The script-level acceptance criteria are in `tests/test_forensics.py`; these tests check the
pure functions on synthetic pictures (`tests/fixtures/forensics_fixtures.py`).
"""

import io
import math
from pathlib import Path
from typing import Any, cast

import numpy as np
import pytest
from irr_common import forensics as fx
from irr_common.jpegfp import ZIGZAG
from PIL import Image

from tests.fixtures import forensics_fixtures as ff


@pytest.fixture(autouse=True)
def one_thread() -> None:
    fx.configure()


def decoded(data: bytes) -> np.ndarray:
    with Image.open(io.BytesIO(data)) as image:
        return np.asarray(image.convert("RGB"), dtype=np.uint8)


def final_jpeg(patch: bool) -> np.ndarray:
    """The AC1 picture as decoded after its final save."""
    buffer = io.BytesIO()
    Image.fromarray(ff.ela_pixels(patch=patch)).save(buffer, "JPEG", quality=ff.ELA_FINAL_QUALITY)
    return decoded(buffer.getvalue())


def box(region: fx.RegionBox) -> ff.Box:
    return (region.x, region.y, region.width, region.height)


# --- robust_z and ranked_regions ------------------------------------------------------------


def test_robust_z_uses_median_and_mad_of_the_defined_values() -> None:
    values = np.array([[1.0, 2.0, 3.0, 100.0]])
    defined = np.array([[True, True, True, False]])
    z, median, mad = fx.robust_z(values, defined, 0.5)
    assert (median, mad) == (2.0, 1.0)
    assert z[0, :3] == pytest.approx([-1 / (1.4826 + 0.5), 0.0, 1 / (1.4826 + 0.5)])
    assert math.isnan(z[0, 3])
    with pytest.raises(ValueError, match="no defined block"):
        fx.robust_z(values, np.zeros_like(defined), 0.5)


def test_regions_are_4_connected_components_with_enough_blocks() -> None:
    z = np.zeros((6, 6))
    z[0:2, 0:2] = 7.0  # 4 blocks: a region
    z[3, 3] = z[4, 4] = z[5, 5] = z[3, 4] = 9.0  # (5, 5) touches only diagonally: 3 + 1
    z[0, 5] = np.nan  # undefined blocks never count
    found = fx.ranked_regions(z, 16, 1, 6.0, 2)
    assert [(box(r), r.blocks, r.score) for r in found] == [
        ((48, 48, 32, 32), 3, 9.0),  # (3,3)-(3,4)-(4,4)
        ((0, 0, 32, 32), 4, 7.0),
    ]
    assert fx.ranked_regions(z, 16, 1, 6.0, 5) == []
    assert len(fx.ranked_regions(z, 16, 1, 6.0, 1)) == 3  # (5, 5) alone


def test_low_regions_and_ranking_ties() -> None:
    z = np.zeros((4, 8))
    z[0, 0:2] = -4.0
    z[2, 0:2] = -4.0  # same score and size: the smaller y ranks first
    z[0, 4:6] = -4.0  # same y: the smaller x ranks first
    found = fx.ranked_regions(z, 32, -1, 3.0, 2)
    assert [(r.x, r.y, r.direction) for r in found] == [(0, 0, "low"), (128, 0, "low"),
                                                       (0, 64, "low")]  # fmt: skip
    assert fx.ranked_regions(z, 32, 1, 3.0, 2) == []
    with pytest.raises(ValueError, match="sign"):
        fx.ranked_regions(z, 32, 0, 3.0, 2)


def test_top_regions_merges_directions_and_keeps_ten() -> None:
    z = np.zeros((2, 48))
    for k in range(12):
        z[0, 4 * k : 4 * k + 2] = (5.0 + k) * (1 if k % 2 else -1)
    found = fx.ranked_regions(z, 32, 1, 3.0, 2) + fx.ranked_regions(z, 32, -1, 3.0, 2)
    top = fx.top_regions(found, 10)
    assert len(top) == 10
    assert [r.score for r in top] == [16.0 - k for k in range(10)]
    assert {r.direction for r in top} == {"high", "low"}


# --- ELA -------------------------------------------------------------------------------------


def test_jpeg_roundtrip_keeps_the_shape() -> None:
    rgb = ff.texture(1, (64, 48))
    again = fx.jpeg_roundtrip(rgb)
    assert again.shape == rgb.shape
    assert again.dtype == np.uint8
    assert not np.array_equal(again, rgb)


def test_ela_finds_the_once_compressed_patch() -> None:
    measure = fx.ela(final_jpeg(patch=True), 10)
    assert measure.regions
    first = measure.regions[0]
    assert ff.iou(box(first), ff.ELA_BOX) >= 0.5
    assert first.direction == "high"
    assert first.score >= fx.ELA_Z_MIN
    assert measure.fractions[0] == pytest.approx(first.blocks / (64 * 48))
    assert set(measure.summary) == {"block_median", "block_mad", "flagged_fraction", "scale"}


def test_ela_without_the_patch_has_no_region() -> None:
    measure = fx.ela(final_jpeg(patch=False), 10)
    assert measure.regions == []
    assert measure.summary["flagged_fraction"] == 0.0


def test_ela_map_has_one_grey_pixel_per_block() -> None:
    measure = fx.ela(final_jpeg(patch=True), 10)
    with Image.open(io.BytesIO(measure.map_png)) as image:
        assert (image.mode, image.size) == ("L", (64, 48))
        x, y, _, _ = ff.ELA_BOX
        pixels = np.asarray(image)
    assert pixels[y // 16 + 1, x // 16 + 1] > 128  # z above 6 of 12
    assert pixels[1, 1] == 0


def test_ela_partial_edge_blocks_are_left_out() -> None:
    rgb = ff.texture(2, (100, 40))
    assert fx.ela_blocks(rgb, fx.jpeg_roundtrip(rgb)).shape == (2, 6)
    with pytest.raises(fx.TooSmallError):
        fx.ela(ff.texture(2, (15, 40)), 10)


# --- Noise residual --------------------------------------------------------------------------


def test_noise_finds_a_noisier_patch() -> None:
    measure = fx.noise(ff.noise_pixels(patch="high"), 10)
    first = measure.regions[0]
    assert first.direction == "high"
    assert ff.iou(box(first), ff.NOISE_BOX) >= 0.5
    assert all(r.direction == "high" for r in measure.regions)


def test_noise_finds_a_smoother_patch() -> None:
    measure = fx.noise(ff.noise_pixels(patch="low"), 10)
    first = measure.regions[0]
    assert first.direction == "low"
    assert ff.iou(box(first), ff.NOISE_BOX) >= 0.5


def test_noise_of_the_plain_picture_has_no_region() -> None:
    measure = fx.noise(ff.noise_pixels(patch="none"), 10)
    assert measure.regions == []
    assert measure.summary["defined_fraction"] == 1.0
    assert measure.summary["sigma_median"] == pytest.approx(1.4826, abs=0.8)


def test_noise_on_a_reduced_copy_reports_full_size_pixels() -> None:
    rgb = ff.noise_pixels(patch="high")
    measure = fx.noise(rgb, 10, max_pixels=300_000)
    assert measure.summary["scale"] < 1
    first = measure.regions[0]
    assert ff.iou(box(first), ff.NOISE_BOX) >= 0.5
    assert first.x + first.width <= 1024
    assert first.y + first.height <= 768


def test_reduce_to_stays_within_the_limit() -> None:
    rgb = np.zeros((768, 1024, 3), dtype=np.uint8)
    reduced, scale = fx.reduce_to(rgb, 300_000)
    assert reduced.shape[0] * reduced.shape[1] <= 300_000
    assert scale == pytest.approx(math.sqrt(300_000 / (768 * 1024)))
    same, one = fx.reduce_to(rgb, 768 * 1024)
    assert same is rgb
    assert one == 1.0


def test_clipped_blocks_are_undefined_and_transparent() -> None:
    rgb = ff.noise_pixels(patch="none")
    rgb[:, :256] = 255  # the left quarter is clipped: its blocks are undefined
    measure = fx.noise(rgb, 10)
    assert measure.summary["defined_fraction"] == pytest.approx(0.75)
    assert measure.regions == []
    with Image.open(io.BytesIO(measure.map_png)) as image:
        assert (image.mode, image.size) == ("LA", (32, 24))
        pixels = np.asarray(image)
    assert pixels[0, 0, 1] == 0
    # A defined block of uniform noise: opaque and about neutral. Since M4-15 the sigma is
    # continuous, so its z is near 0 rather than exactly 0 (one z unit is 127 / NOISE_MAP_Z).
    grey, alpha = (int(v) for v in pixels[10, 20])
    assert alpha == 255
    assert abs(grey - 128) <= 127 / fx.NOISE_MAP_Z


def test_a_fully_clipped_picture_has_no_defined_block() -> None:
    measure = fx.noise(np.full((64, 64, 3), 255, dtype=np.uint8), 10)
    assert measure.summary == {"defined_fraction": 0.0, "flagged_fraction": 0.0, "scale": 1.0}
    assert measure.regions == []
    with pytest.raises(fx.TooSmallError):
        fx.noise(np.zeros((31, 64, 3), dtype=np.uint8), 10)


def test_bands_give_the_same_sigmas_as_one_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    grey = fx.luminance(ff.noise_pixels(patch="high"))
    banded = fx.noise_sigmas(grey)
    monkeypatch.setattr(fx, "_BAND_BLOCKS", 1000)
    whole = fx.noise_sigmas(grey)
    assert np.array_equal(banded[0], whole[0])
    assert np.array_equal(banded[1], whole[1])


def test_results_are_deterministic() -> None:
    rgb = final_jpeg(patch=True)
    assert fx.ela(rgb, 10) == fx.ela(rgb, 10)
    noisy = ff.noise_pixels(patch="low")
    assert fx.noise(noisy, 10) == fx.noise(noisy, 10)


# --- M4-02: jpeg_dq --------------------------------------------------------------------------


def saved(pixels: np.ndarray, *qualities: int, progressive: bool = False) -> bytes:
    """`pixels` saved at each quality in turn (decoded between saves)."""
    data = b""
    for n, quality in enumerate(qualities):
        buffer = io.BytesIO()
        last = n == len(qualities) - 1
        Image.fromarray(pixels).save(buffer, "JPEG", quality=quality,
                                     progressive=progressive and last)  # fmt: skip
        data = buffer.getvalue()
        pixels = decoded(data)
    return data


def luma_and_table(data: bytes) -> tuple[np.ndarray, tuple[int, ...]]:
    with Image.open(io.BytesIO(data)) as image:
        tables: dict[int, Any] = cast(Any, image).quantization  # Pillow: natural order
        table = tuple(int(v) for v in tables[0])
        image.draft("YCbCr", image.size)
        image.load()
        return np.asarray(image.getchannel(0), dtype=np.uint8), table


def test_dct8_is_orthonormal() -> None:
    matrix = fx.dct8()
    assert np.allclose(matrix @ matrix.T, np.eye(8))


def test_mask_regions_scores_by_the_given_array() -> None:
    mask = np.zeros((4, 8), dtype=bool)
    mask[0:2, 0:2] = True
    mask[2:4, 5:8] = True
    scores = np.zeros((4, 8))
    scores[0:2, 0:2] = 0.4
    scores[2:4, 5:8] = 1.0
    found = fx.mask_regions(mask, scores, 16, 4, "high")
    assert [(box(r), r.score, r.blocks, r.direction) for r in found] == [
        ((80, 32, 48, 32), 1.0, 6, "high"),
        ((0, 0, 32, 32), 0.4, 4, "high"),
    ]


def test_a_periodic_histogram_has_its_period() -> None:
    v = np.arange(33)
    smooth = np.rint(5000 * np.exp(-v / 6.0)).astype(np.int64)
    period, score = fx.histogram_period(smooth)
    assert score < fx.DQ_PERIODIC
    comb = np.rint(5000 * np.exp(-v / 6.0) * np.where(v % 3 == 0, 1.0, 0.2)).astype(np.int64)
    period, score = fx.histogram_period(comb)
    assert abs(period - 3.0) <= 0.3
    assert score >= fx.DQ_PERIODIC


def test_one_compression_is_not_periodic_and_two_are() -> None:
    """AC1 on the luminance plane: the period is the ratio first step / second step."""
    source = ff.texture(ff.DQ_SEED, ff.DQ_SIZE)
    once = fx.dct_histogram_periodicity(*luma_and_table(saved(source, 85)))
    assert not once.periodic
    twice_data = saved(source, 60, 85)
    twice = fx.dct_histogram_periodicity(*luma_and_table(twice_data))
    assert twice.periodic
    assert twice.blocks == 128 * 96
    _, first = luma_and_table(saved(source, 60))
    defined = [f for f in twice.frequencies if f.period is not None]
    assert len(defined) >= 8
    close = [
        f for f in defined
        if f.period is not None and abs(f.period - first[ZIGZAG[f.zigzag]] / f.step) <= 0.5
    ]  # fmt: skip
    assert len(close) * 2 >= len(defined)


def test_positions_with_few_non_zero_values_are_undefined() -> None:
    flat = np.full((64, 64, 3), 128, dtype=np.uint8)
    reading = fx.dct_histogram_periodicity(*luma_and_table(saved(flat, 85)))
    assert [f.score for f in reading.frequencies] == [None] * 15
    assert (reading.periodicity, reading.periodic) == (None, False)


def test_jpeg_dq_gives_only_the_global_reading(tmp_path: Path) -> None:
    """JPEG ghosts are switched off (ADR-0021 as amended on 2026-11-09): a spliced picture,
    the case ghosts were meant for, gets the periodicity reading and nothing local."""
    data = ff.ghost_jpeg(tmp_path / "g.jpg").read_bytes()
    reading = fx.jpeg_dq(*luma_and_table(data))
    assert isinstance(reading, fx.Periodicity)
    assert reading.periodic
    assert not hasattr(fx, "jpeg_ghosts")
    assert not hasattr(fx, "GHOST_QUALITIES")


def test_jpeg_dq_of_a_flat_or_tiny_plane(tmp_path: Path) -> None:
    luma, table = luma_and_table(ff.flat_jpeg(tmp_path / "flat.jpg").read_bytes())
    reading = fx.jpeg_dq(luma, table)
    assert (reading.periodicity, reading.periodic) == (None, False)
    with pytest.raises(fx.TooSmallError):
        fx.jpeg_dq(luma[:7, :64], table)


def test_jpeg_dq_is_deterministic(tmp_path: Path) -> None:
    luma, table = luma_and_table(ff.ghost_jpeg(tmp_path / "g.jpg").read_bytes())
    assert fx.jpeg_dq(luma, table) == fx.jpeg_dq(luma, table)


# --- copy_move (M4-03) -----------------------------------------------------------------------


def grey(pixels: np.ndarray) -> np.ndarray:
    return fx.luminance(pixels)


def cm_box(found: Any) -> ff.Box:
    return (found.x, found.y, found.width, found.height)


@pytest.fixture(scope="module")
def copied_reading() -> fx.CopyMoveReading:
    fx.configure()
    return fx.copy_move_pairs(grey(ff.copied_pixels()))


@pytest.mark.slow
def test_copy_move_finds_the_moved_block_in_canonical_orientation(
    copied_reading: fx.CopyMoveReading,
) -> None:
    reading = copied_reading
    assert len(reading.pairs) == 1
    pair = reading.pairs[0]
    assert pair.verified
    assert pair.correlation >= 0.99  # an exact copy
    assert pair.inliers >= fx.CM_MIN_INLIERS
    assert pair.scale == pytest.approx(1.0, abs=0.01)
    assert pair.rotation_deg == pytest.approx(0.0, abs=0.5)
    assert pair.translation[0] == pytest.approx(200.0, abs=1.0)  # target right of source
    assert pair.translation[1] == pytest.approx(0.0, abs=1.0)
    assert ff.iou(cm_box(pair.source), ff.CM_SOURCE) >= 0.5
    assert ff.iou(cm_box(pair.target), ff.CM_TARGET) >= 0.5
    assert reading.scale == 1.0


@pytest.mark.slow
def test_copy_move_orientation_does_not_depend_on_which_copy_is_left() -> None:
    """A block copied to the left gives the same pair as one copied to the right of it: the
    method cannot tell the original, so the left area is always the source (translation x
    positive)."""
    left = fx.copy_move_pairs(grey(ff.copied_pixels(source=ff.CM_TARGET, target=ff.CM_SOURCE)))
    assert len(left.pairs) == 1
    pair = left.pairs[0]
    assert pair.translation[0] == pytest.approx(200.0, abs=1.0)
    assert ff.iou(cm_box(pair.source), ff.CM_SOURCE) >= 0.5
    assert ff.iou(cm_box(pair.target), ff.CM_TARGET) >= 0.5


@pytest.mark.slow
def test_copy_move_finds_a_scaled_and_turned_copy() -> None:
    """Rotation is counter-clockwise positive as displayed (y down), the sign of
    `cv2.getRotationMatrix2D`; the scale is never reported as its inverse."""
    pixels, pasted = ff.turned_pixels()
    reading = fx.copy_move_pairs(grey(pixels))
    assert reading.pairs
    pair = reading.pairs[0]
    assert pair.scale == pytest.approx(ff.CM_SCALE, abs=0.05)
    assert pair.rotation_deg == pytest.approx(ff.CM_ROTATION, abs=2.0)
    assert pair.verified
    assert ff.overlaps(cm_box(pair.target), pasted)
    assert ff.iou(cm_box(pair.target), pasted) >= 0.3
    assert ff.overlaps(cm_box(pair.source), ff.CM_TURNED_SOURCE)
    assert not ff.overlaps(cm_box(pair.source), pasted)


@pytest.mark.slow
def test_copy_move_of_the_picture_without_the_copy_has_no_pair() -> None:
    reading = fx.copy_move_pairs(grey(ff.copied_pixels(target=None)))
    assert reading.pairs == []
    assert reading.keypoints > 1000


def test_copy_move_of_a_flat_picture_has_no_pair() -> None:
    reading = fx.copy_move_pairs(np.full((192, 256), 130, dtype=np.uint8))
    assert (reading.pairs, reading.keypoints, reading.matches) == ([], 0, 0)
    mask = decoded(reading.mask_png)
    assert mask.shape[:2] == (192, 256)
    assert int(mask.max()) == 0


def test_copy_move_of_tiny_pictures_has_no_pair() -> None:
    for shape in [(1, 1), (3, 40), (40, 3)]:
        assert fx.copy_move_pairs(np.full(shape, 9, dtype=np.uint8)).pairs == []


def test_copy_move_mask_is_255_inside_the_hulls_of_the_inliers(
    copied_reading: fx.CopyMoveReading,
) -> None:
    reading = copied_reading
    with Image.open(io.BytesIO(reading.mask_png)) as image:
        assert image.mode == "L"
        mask = np.asarray(image)
    assert mask.shape == (768, 1024)
    assert set(np.unique(mask).tolist()) == {0, 255}
    for area in (ff.CM_SOURCE, ff.CM_TARGET):
        x, y, w, h = area
        assert mask[y : y + h, x : x + w].mean() > 255 * 0.3
    assert mask[:, :350].max() == 0  # nothing left of the source block
    pair = reading.pairs[0]
    for found in (pair.source, pair.target):
        inside = mask[found.y : found.y + found.height, found.x : found.x + found.width]
        assert inside.max() == 255


@pytest.mark.slow
def test_copy_move_on_a_large_picture_reports_full_size_pixels() -> None:
    pixels, source, target = ff.large_copied_pixels()
    reading = fx.copy_move_pairs(grey(pixels))
    assert reading.scale == pytest.approx(2048 / 4000)
    assert reading.pairs
    pair = reading.pairs[0]
    assert ff.iou(cm_box(pair.source), source) >= 0.5
    assert ff.iou(cm_box(pair.target), target) >= 0.5
    assert pair.translation[0] == pytest.approx(480.0, abs=6.0)  # full-size pixels
    with Image.open(io.BytesIO(reading.mask_png)) as image:
        assert image.size == (2048, 1536)  # the analysed scale


@pytest.mark.slow
def test_copy_move_of_a_tiled_picture_is_deterministic() -> None:
    """The known false positive: a repeated tile gives pairs that are not edits. Measured on
    this fixture (OpenCV 4.14.0, Linux): 5 pairs, every one verified, translations of whole
    tiles. The test asserts only that the result repeats."""
    pixels = grey(ff.tiled_pixels())
    first = fx.copy_move_pairs(pixels)
    assert fx.copy_move_pairs(pixels) == first


@pytest.mark.slow
def test_copy_move_is_deterministic(copied_reading: fx.CopyMoveReading) -> None:
    assert fx.copy_move_pairs(grey(ff.copied_pixels())) == copied_reading


def test_g2nn_keeps_distances_while_the_ratio_is_below_the_threshold() -> None:
    assert fx.g2nn([(0.0, 7), (10.0, 3), (15.0, 4)]) == [7]  # 0/10 < 0.5, 10/15 is not
    assert fx.g2nn([(1.0, 7), (3.0, 3), (7.0, 4), (8.0, 5)]) == [7, 3]
    assert fx.g2nn([(5.0, 7), (6.0, 3)]) == []
    assert fx.g2nn([(0.0, 7), (0.0, 3), (9.0, 4)]) == []  # 0 / 0 is not below 0.5
    assert fx.g2nn([(1.0, 7)]) == []  # no next distance to compare with


def test_canonical_orientation_inverts_a_reduction_and_orders_a_move() -> None:
    src = np.array([[0.0, 0.0], [10.0, 0.0], [0.0, 10.0]])
    shrink = np.array([[0.5, 0.0, 100.0], [0.0, 0.5, 0.0]])
    a, b, matrix = fx._canonical(src, src * 0.5 + np.array([100.0, 0.0]), shrink)
    assert fx._scale_of(matrix) == pytest.approx(2.0)
    assert np.array_equal(b, src)  # the ends swap with the inversion
    left = np.array([[0.0, 0.0, -50.0], [0.0, 0.0, 0.0]]) + np.eye(2, 3)
    a, b, matrix = fx._canonical(src, src + np.array([-50.0, 0.0]), left)
    assert np.array_equal(a, src + np.array([-50.0, 0.0]))
    assert matrix[0, 2] == pytest.approx(50.0)
    up = np.eye(2, 3) + np.array([[0.0, 0.0, 10.0], [0.0, 0.0, -40.0]])
    a, b, _ = fx._canonical(src, src + np.array([10.0, -40.0]), up)  # y is the main direction
    assert float((b - a).mean(axis=0)[1]) == pytest.approx(40.0)


def test_correlation_is_zero_when_undefined() -> None:
    flat = np.full((64, 64), 77, dtype=np.uint8)
    shift = np.array([[1.0, 0.0, 20.0], [0.0, 1.0, 0.0]])
    target = np.array([[30.0, 10.0], [50.0, 10.0], [40.0, 40.0]])
    assert fx._correlation(flat, shift, target) == 0.0  # no variance
    assert fx._correlation(flat, shift, np.array([[5.0, 5.0]])) == 0.0  # fewer than 2 pixels


# --- M4-15: a continuous noise estimator (M4-06: the quantised sigma flagged 84 % of originals) --


def _faint_noise(sigma_patch: float | None) -> np.ndarray:
    """A smooth field with Gaussian noise of sigma 0.8, where `median |r|` of the old estimator
    falls between its steps; optionally a patch of `sigma_patch` in the fixture's noise box."""
    base = ff.smooth_field(21, ff.NOISE_SIZE)
    rng = np.random.default_rng(22)
    noisy = base + rng.normal(0, 0.8, base.shape)
    if sigma_patch is not None:
        x, y, w, h = ff.NOISE_BOX
        noisy[y : y + h, x : x + w] = base[y : y + h, x : x + w] + rng.normal(
            0, sigma_patch, (h, w, 3)
        )
    return np.clip(np.round(noisy), 0, 255).astype(np.uint8)


def test_uniform_faint_noise_gives_no_region_and_a_real_spread() -> None:
    measure = fx.noise(_faint_noise(None), 10)
    assert measure.regions == []
    assert measure.summary["log_mad"] > 0


def test_a_patch_with_three_times_the_faint_noise_is_still_a_region() -> None:
    """At z_min 6 (M4-15) a patch with 2.5 times the noise scores about 6.9 and 3 times about
    8.3; twice the noise (about 5) is no longer flagged, the cost of 4 of 43 originals."""
    measure = fx.noise(_faint_noise(2.4), 10)
    assert measure.regions
    x, y, w, h = ff.NOISE_BOX
    top = measure.regions[0]
    assert top.direction == "high"
    assert top.x < x + w
    assert x < top.x + top.width
    assert top.y < y + h
    assert y < top.y + top.height
