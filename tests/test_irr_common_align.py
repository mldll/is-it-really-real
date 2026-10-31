"""Tests for `irr_common.align` and `perceptual.is_flat` (task M3-03, ADR-0016 section 1)."""

import dataclasses
import math
from pathlib import Path

import numpy as np
import pytest
from irr_common import align
from irr_common.perceptual import is_flat, phash
from PIL import Image

from tests.fixtures.make_fixtures import MediaFixtures


def grey(path: Path) -> align.Grey:
    with Image.open(path) as img:
        return align.luminance(np.asarray(img.convert("RGB")))


@pytest.fixture(scope="module")
def camera(media: MediaFixtures) -> align.Grey:
    return grey(media.camera)


# --- Step 1: geometry, without looking at differences ------------------------------------------


def test_equal_sizes_are_same_size(camera: align.Grey, media: MediaFixtures) -> None:
    geo = align.geometry(camera, grey(media.different))  # unrelated, but the same size
    assert geo is not None
    assert geo.relation == "same_size"
    assert (geo.scale, geo.overlap, geo.covers_subject) == (1.0, 1.0, True)


def test_one_aspect_ratio_is_scaled(camera: align.Grey, media: MediaFixtures) -> None:
    geo = align.geometry(camera, grey(media.resized))
    assert geo is not None
    assert geo.relation == "scaled"
    assert geo.scale == pytest.approx(2.0)


def test_a_rotated_crop_is_a_similarity(camera: align.Grey, media: MediaFixtures) -> None:
    pair = align.align_pair(camera, grey(media.crop_rotated))
    assert pair is not None
    geo, cmp = pair
    assert geo.relation == "similarity"
    assert abs(abs(geo.rotation_deg) - 1.0) < 0.2
    assert geo.scale == pytest.approx(1.0, abs=0.01)
    assert 0.45 < geo.overlap < 0.55
    assert geo.covers_subject is False
    assert geo.inliers >= align.MIN_INLIERS
    assert cmp.regions == 0
    assert cmp.psnr_db >= 28


def test_a_central_crop_with_the_same_aspect_falls_back_to_similarity(
    camera: align.Grey, media: MediaFixtures
) -> None:
    """`scaled` assumes the whole frame; a crop keeps the aspect ratio, so its overlap does not
    agree and the similarity transform is used."""
    assert align.geometry(camera, grey(media.crop)) is not None  # `scaled` by aspect alone
    pair = align.align_pair(camera, grey(media.crop))
    assert pair is not None
    assert pair[0].relation == "similarity"
    assert pair[1].psnr_db >= 28


def test_unrelated_or_stretched_pictures_do_not_align(
    camera: align.Grey, media: MediaFixtures
) -> None:
    assert align.align_pair(camera, grey(media.stretched_blur)) is None


def test_rotations_above_two_degrees_are_not_similarities(
    camera: align.Grey, media: MediaFixtures
) -> None:
    with Image.open(media.camera) as img:
        rotated = img.convert("RGB").rotate(5.0, resample=Image.Resampling.BICUBIC)
    side = rotated.crop((200, 150, 800, 600))
    pair = align.align_pair(camera, align.luminance(np.asarray(side)))
    assert pair is not None  # the aspect ratio alone makes it `scaled` ...
    assert pair[0].relation == "scaled"
    assert pair[1].psnr_db < 28  # ... which does not lay it over the subject: no class


# --- Step 2: block differences ----------------------------------------------------------------


def test_a_local_paste_is_one_region(camera: align.Grey, media: MediaFixtures) -> None:
    pair = align.align_pair(camera, grey(media.edited))
    assert pair is not None
    _, cmp = pair
    assert cmp.local_difference
    assert cmp.regions == 1
    x0, y0, x1, y1 = media.edit_info.box
    assert cmp.bbox == (x0, y0, x1 - x0, y1 - y0)  # block-aligned paste
    assert cmp.psnr_unflagged_db >= 28 > cmp.psnr_db


def test_a_global_brightness_shift_flags_nothing(camera: align.Grey, media: MediaFixtures) -> None:
    pair = align.align_pair(camera, grey(media.brighter))
    assert pair is not None
    _, cmp = pair
    assert (cmp.regions, cmp.blocks) == (0, 0)
    assert 30 < cmp.psnr_db < 40


def test_two_separate_pastes_are_not_a_local_difference(camera: align.Grey) -> None:
    edited = camera.copy()
    edited[64:192, 64:192] = 255 - edited[64:192, 64:192]
    edited[544:672, 768:896] = 255 - edited[544:672, 768:896]
    geo = align.geometry(camera, edited)
    assert geo is not None
    cmp = align.compare(camera, edited, geo)
    assert cmp.regions == 2
    assert not cmp.local_difference


def test_a_pair_changed_over_most_of_its_area_gets_no_aligned_class(camera: align.Grey) -> None:
    """The median term rises with the change, so few blocks are flagged, but the PSNR shows the
    layers disagree."""
    edited = camera.copy()
    edited[:, :700] = 255 - edited[:, :700]
    geo = align.geometry(camera, edited)
    assert geo is not None
    cmp = align.compare(camera, edited, geo)
    assert cmp.psnr_db < 28
    assert cmp.psnr_unflagged_db < 28


def test_a_pair_flagged_over_half_is_not_aligned(camera: align.Grey) -> None:
    geo = align.geometry(camera, camera)
    assert geo is not None
    cmp = align.compare(camera, camera, geo)
    half = dataclasses.replace(cmp, area=0.6, regions=1)
    assert not half.aligned
    assert not half.local_difference


def test_a_tiny_region_counts_but_is_not_a_local_difference(camera: align.Grey) -> None:
    edited = camera.copy()
    edited[96:128, 96:128] = 255 - edited[96:128, 96:128]  # one block at 512 px: 0.13 %
    geo = align.geometry(camera, edited)
    assert geo is not None
    cmp = align.compare(camera, edited, geo)
    assert cmp.regions == 1
    assert cmp.area < align.MIN_REGION
    assert not cmp.local_difference


def test_identical_pixels_have_infinite_psnr(camera: align.Grey) -> None:
    geo = align.geometry(camera, camera)
    assert geo is not None
    cmp = align.compare(camera, camera, geo)
    assert math.isinf(cmp.psnr_db)
    assert cmp.regions == 0


def test_the_mask_marks_the_flagged_blocks(camera: align.Grey, media: MediaFixtures) -> None:
    pair = align.align_pair(camera, grey(media.edited))
    assert pair is not None
    data = align.mask_png(pair[1], (1024, 768))
    import io

    with Image.open(io.BytesIO(data)) as mask:
        pixels = np.asarray(mask)
    x0, y0, x1, y1 = media.edit_info.box
    assert pixels.shape == (768, 1024)
    assert (pixels[y0:y1, x0:x1] == 255).all()
    assert pixels.sum() == 255 * (x1 - x0) * (y1 - y0)


def test_clip_of_a_polygon_to_a_rectangle() -> None:
    square = np.array([[-5, -5], [5, -5], [5, 5], [-5, 5]], dtype=np.float64)
    clipped = align._clip(square, 10, 10)
    assert align._polygon_area(clipped) == pytest.approx(25.0)
    outside = square + 100
    assert len(align._clip(outside, 10, 10)) == 0


def test_results_repeat_in_one_process(camera: align.Grey, media: MediaFixtures) -> None:
    other = grey(media.crop_rotated)
    first, second = align.align_pair(camera, other), align.align_pair(camera, other)
    assert first is not None
    assert second is not None
    assert np.array_equal(first[0].matrix, second[0].matrix)
    assert first[0].inliers == second[0].inliers


# --- is_flat (B-054) ---------------------------------------------------------------------------


@pytest.mark.parametrize("colour", [(0, 0, 0), (128, 128, 128), (255, 255, 255), (10, 200, 30)])
def test_single_colour_pictures_are_flat(colour: tuple[int, int, int]) -> None:
    assert is_flat(Image.new("RGB", (64, 48), colour))


def test_pictures_with_structure_are_not_flat(media: MediaFixtures) -> None:
    for path in (media.camera, media.different, media.stretched_blur):
        with Image.open(path) as img:
            assert not is_flat(img)
    gradient = np.tile(np.arange(64, dtype=np.uint8), (48, 1))
    assert not is_flat(Image.fromarray(gradient, "L"))


def test_a_re_encoded_flat_picture_is_still_flat(media: MediaFixtures) -> None:
    with Image.open(media.flat_recompressed) as img:
        assert is_flat(img)


def test_phash_is_unchanged_for_flat_pictures() -> None:
    """phash keeps hashing flat pictures (keyframe deduplication relies on it)."""
    black = Image.new("RGB", (64, 48), (0, 0, 0))
    assert len(phash(black)) == 16
    assert phash(black) == phash(black.copy())
