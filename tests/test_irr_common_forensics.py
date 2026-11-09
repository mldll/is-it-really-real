"""Tests for `irr_common.forensics`: regions, ELA and the noise residual on arrays (task M4-01).

The script-level acceptance criteria are in `tests/test_forensics.py`; these tests check the
pure functions on synthetic pictures (`tests/fixtures/forensics_fixtures.py`).
"""

import io
import math

import numpy as np
import pytest
from irr_common import forensics as fx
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
    assert tuple(pixels[10, 20]) == (128, 255)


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
