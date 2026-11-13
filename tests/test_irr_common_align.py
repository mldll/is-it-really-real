"""Tests for `irr_common.align` and `perceptual.is_flat` (task M3-03, ADR-0016 section 1)."""

import dataclasses
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from irr_common import align
from irr_common.perceptual import is_flat, phash
from PIL import Image, ImageFilter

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


# --- Quarter turns and mirrors (M3-12) ---------------------------------------------------------


def turned(picture: align.Grey, quarter_turns: int, *, mirrored: bool = False) -> align.Grey:
    """`picture` turned counter-clockwise by `quarter_turns`, then mirrored left to right."""
    out = np.rot90(picture, quarter_turns)
    return np.ascontiguousarray(out[:, ::-1] if mirrored else out)


@pytest.mark.parametrize("quarter_turns", [1, 2, 3])
def test_a_copy_turned_by_a_quarter_turn_is_aligned_upright(
    camera: align.Grey, quarter_turns: int
) -> None:
    pair = align.align_pair(camera, turned(camera, quarter_turns))
    assert pair is not None
    geo, cmp = pair
    assert (geo.quarter_turns, geo.mirrored) == (quarter_turns, False)
    assert geo.relation == "same_size"  # measured on the copy turned back
    assert geo.covers_subject is True
    assert cmp.regions == 0
    assert math.isinf(cmp.psnr_db)


def test_a_turned_crop_is_a_similarity_of_the_upright_crop(
    camera: align.Grey, media: MediaFixtures
) -> None:
    pair = align.align_pair(camera, turned(grey(media.crop_rotated), 1))
    assert pair is not None
    geo, cmp = pair
    assert (geo.relation, geo.quarter_turns, geo.mirrored) == ("similarity", 1, False)
    assert abs(abs(geo.rotation_deg) - 1.0) < 0.2  # the residual rotation of the crop
    assert cmp.regions == 0
    assert cmp.psnr_db >= 28


def test_a_mirrored_copy_is_aligned_mirrored_back(camera: align.Grey, media: MediaFixtures) -> None:
    pair = align.align_pair(camera, grey(media.mirrored))
    assert pair is not None
    geo, cmp = pair
    assert (geo.relation, geo.quarter_turns, geo.mirrored) == ("same_size", 0, True)
    assert cmp.regions == 0
    assert cmp.psnr_db >= 30


def test_a_mirrored_and_turned_copy_is_aligned(camera: align.Grey) -> None:
    pair = align.align_pair(camera, turned(camera, 1, mirrored=True))
    assert pair is not None
    assert (pair[0].quarter_turns, pair[0].mirrored) == (1, True)
    assert pair[1].regions == 0


def test_a_copy_that_aligns_as_it_is_is_neither_turned_nor_mirrored(
    camera: align.Grey, media: MediaFixtures
) -> None:
    for path in (media.recompressed, media.resized, media.crop_rotated, media.edited):
        pair = align.align_pair(camera, grey(path))
        assert pair is not None
        assert (pair[0].quarter_turns, pair[0].mirrored) == (0, False), path.name


def lays_over(pair: tuple[align.Geometry, align.Comparison] | None) -> bool:
    return pair is not None and pair[1].aligned and pair[1].psnr_unflagged_db >= 28


@pytest.mark.parametrize("angle", [10.0, 45.0])
def test_other_angles_are_not_aligned(
    camera: align.Grey, media: MediaFixtures, angle: float
) -> None:
    with Image.open(media.camera) as img:
        rotated = img.convert("RGB").rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    assert not lays_over(align.align_pair(camera, align.luminance(np.asarray(rotated))))


@pytest.mark.parametrize(("quarter_turns", "mirrored"), [(1, False), (2, False), (0, True)])
def test_an_unrelated_picture_turned_or_mirrored_is_not_aligned(
    camera: align.Grey, media: MediaFixtures, quarter_turns: int, mirrored: bool
) -> None:
    other = turned(grey(media.different), quarter_turns, mirrored=mirrored)
    assert not lays_over(align.align_pair(camera, other))


@pytest.mark.parametrize(("quarter_turns", "mirrored"), [(2, False), (0, True)])
def test_a_turned_or_mirrored_edit_keeps_its_local_difference(
    camera: align.Grey, media: MediaFixtures, quarter_turns: int, mirrored: bool
) -> None:
    pair = align.align_pair(camera, turned(grey(media.edited), quarter_turns, mirrored=mirrored))
    assert pair is not None
    geo, cmp = pair
    assert (geo.quarter_turns, geo.mirrored) == (quarter_turns, mirrored)
    assert cmp.local_difference
    assert cmp.psnr_unflagged_db >= 28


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


# --- Pixel class in one place (M3-18, Interface 1) --------------------------------------------


def comparison(regions: int, area: float, psnr: float, unflagged: float) -> align.Comparison:
    grid = np.zeros((2, 2), dtype=bool)
    return align.Comparison(grid, grid, regions, area, psnr, unflagged, None, 1.0, (0, 0))


def relation(name: align.Relation) -> align.Geometry:
    return align.Geometry(name, np.zeros((2, 3)), 1.0, 0.0, 1.0, True, 0)


@pytest.mark.parametrize(
    ("name", "whole", "floor"),
    [
        ("same_size", "recompressed", 30.0),
        ("scaled", "resized", 30.0),
        ("similarity", "crop", 28.0),
    ],
)
def test_pixel_class_rows_of_the_class_table(
    name: align.Relation, whole: str, floor: float
) -> None:
    geo = relation(name)
    assert align.pixel_class(geo, comparison(0, 0.0, floor, floor)) == whole
    assert align.pixel_class(geo, comparison(0, 0.0, floor - 0.01, floor)) is None
    assert align.pixel_class(geo, comparison(1, 0.0049, floor, floor)) == whole  # below MIN_REGION
    assert align.pixel_class(geo, comparison(1, 0.02, 10.0, 28.0)) == "edited"
    assert align.pixel_class(geo, comparison(1, 0.02, 10.0, 27.99)) is None
    assert align.pixel_class(geo, comparison(2, 0.002, 50.0, 50.0)) is None  # two regions
    assert align.pixel_class(geo, comparison(1, 0.6, 50.0, 50.0)) is None  # not aligned


def test_the_psnr_floors_live_in_align() -> None:
    assert (align.PSNR_SAME_DB, align.PSNR_CROP_DB) == (30.0, 28.0)
    assert (align.AREA_SCALE_MAX, align.TONE_GAIN_MIN, align.TONE_GAIN_MAX) == (0.75, 0.5, 2.0)
    assert align.SUPPORT_TOLERANCE == 0.02


# --- Area-reduced comparison (M3-18, Interface 3, AC1) ----------------------------------------

# The AC1 recipe of the M3-18 spec. Without the ECC refinement of the area-reduced comparison,
# ORB lays it over a few pixels off on the Linux OpenCV build (M3-18 decisions, archived).
RESAMPLE_FACTOR = 5.0
RESAMPLE_BLUR = 3.0
RESAMPLE_QUALITY = 90


def resampled_pair(
    camera_path: Path,
    tmp: Path,
    *,
    factor: float = RESAMPLE_FACTOR,
    blur: float = RESAMPLE_BLUR,
    quality: int = RESAMPLE_QUALITY,
) -> tuple[Path, Path]:
    """A 4096 px copy of the camera picture (the candidate) and a crop of it reduced `factor`
    times (the subject): a small subject against its much larger original."""
    tmp.mkdir(parents=True, exist_ok=True)
    cam = Image.open(camera_path).convert("RGB")  # 1024x768
    big = cam.resize((4096, 3072), Image.Resampling.BICUBIC)
    if blur:
        big = big.filter(ImageFilter.GaussianBlur(blur))
    big.save(tmp / "big.jpg", "JPEG", quality=quality)
    big = Image.open(tmp / "big.jpg").convert("RGB")  # decoded
    w, h = big.size
    crop = big.crop((w // 10, h // 10, w - w // 10, h - h // 8))
    size = (round(crop.width / factor), round(crop.height / factor))
    crop.resize(size, Image.Resampling.LANCZOS).save(tmp / "small.jpg", "JPEG", quality=quality)
    return tmp / "small.jpg", tmp / "big.jpg"


def plain_compare(
    subject: align.Grey,
    candidate: align.Grey,
    geo: align.Geometry,
    variant: align.Variant = align.TODAY,
) -> align.Comparison:
    """The comparison without the M3-18 fallbacks, as `compare` was before M3-18."""
    overlap = align._overlap(subject, candidate, geo, geo.matrix)
    if isinstance(overlap, align.Comparison):
        return overlap
    return align._blocks(overlap, overlap.b)


@pytest.mark.slow
def test_a_much_larger_candidate_is_compared_after_area_reduction(
    media: MediaFixtures, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    small, big = resampled_pair(media.camera, tmp_path)
    subject, candidate = grey(small), grey(big)
    pair = align.align_pair(subject, candidate)
    assert pair is not None
    geo, cmp = pair
    assert geo.relation == "similarity"
    assert geo.scale < align.AREA_SCALE_MAX
    assert geo.covers_subject is True
    assert (cmp.regions, align.pixel_class(geo, cmp)) == (0, "crop"), (cmp.regions, cmp.psnr_db)
    assert cmp.psnr_db >= 40
    assert (cmp.tone_gain, cmp.tone_offset) == (1.0, 0.0)
    # The geometry is the one step 1 found; only the pixels compared changed.
    step1 = align.geometry(subject, candidate)
    assert step1 is not None
    assert np.array_equal(geo.matrix, step1.matrix)
    assert (geo.scale, geo.overlap, geo.inliers) == (step1.scale, step1.overlap, step1.inliers)
    monkeypatch.setattr(align, "compare", plain_compare)  # as before M3-18
    before = align.align_pair(subject, candidate)
    assert before is None or align.pixel_class(*before) is None


@pytest.mark.slow
def test_the_area_reduced_comparison_gives_no_edited(media: MediaFixtures, tmp_path: Path) -> None:
    """Interface 3: only a whole class of the area-reduced comparison is used. A paste on the
    large candidate, which the area-reduced comparison would flag as one region, stays
    unclassed (as before M3-18)."""
    small, big = resampled_pair(media.camera, tmp_path)
    pixels = np.asarray(Image.open(big).convert("RGB")).copy()
    pixels[1200:1800, 1600:2400] = 255 - pixels[1200:1800, 1600:2400]
    Image.fromarray(pixels).save(big, "JPEG", quality=RESAMPLE_QUALITY)
    subject, candidate = grey(small), grey(big)
    geo = align.geometry(subject, candidate)
    assert geo is not None
    assert geo.scale < align.AREA_SCALE_MAX
    reduced = align._area_reduced(subject, candidate, geo)
    assert isinstance(reduced, align._Overlap)
    assert align.pixel_class(geo, align._blocks(reduced, reduced.b)) == "edited"  # precondition
    assert align.pixel_class(geo, align.compare(subject, candidate, geo)) is None


@pytest.mark.slow
def test_only_a_much_larger_candidate_is_area_reduced(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interface 3: the area-reduced comparison runs for a similarity with a scale below
    `AREA_SCALE_MAX` only. A darker crop of about the subject's scale reaches the fallbacks
    (through the tone map) without it; the resampled pair goes through it."""
    calls: list[float] = []
    real = align._area_reduced

    def spy(subject: align.Grey, candidate: align.Grey, geo: align.Geometry) -> object:
        calls.append(geo.scale)
        return real(subject, candidate, geo)

    monkeypatch.setattr(align, "_area_reduced", spy)
    darker = changed(media.crop, tmp_path / "crop-times0.6.jpg", TONE_CHANGES["times0.6"])
    pair = align.align_pair(camera, grey(darker))
    assert pair is not None
    assert (pair[0].relation, align.pixel_class(*pair)) == ("similarity", "crop")
    assert pair[1].tone_gain != 1.0  # it reached the fallbacks
    assert calls == []
    small, big = resampled_pair(media.camera, tmp_path / "pair")
    align.align_pair(grey(small), grey(big))
    assert calls
    assert all(scale < align.AREA_SCALE_MAX for scale in calls)


# --- Tone-mapped comparison (M3-18, Interface 4, AC2) -----------------------------------------


def changed(source: Path, path: Path, change: Callable[[np.ndarray[Any, Any]], Any]) -> Path:
    """`source` changed in RGB (float), clipped to 0-255, saved as JPEG at quality 92."""
    with Image.open(source) as img:
        pixels = np.asarray(img.convert("RGB")).astype(np.float64)
    out = np.clip(np.rint(change(pixels)), 0, 255).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out, "RGB").save(path, "JPEG", quality=92)
    return path


TONE_CHANGES: dict[str, Callable[[np.ndarray[Any, Any]], Any]] = {
    "times0.6": lambda x: x * 0.6,
    "minus20": lambda x: x - 20,
    "contrast1.3": lambda x: (x - 128) * 1.3 + 128,
}


@pytest.mark.parametrize("name", list(TONE_CHANGES))
def test_a_tone_changed_copy_is_recompressed_through_the_tone_map(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path, name: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    path = changed(media.camera, tmp_path / f"{name}.jpg", TONE_CHANGES[name])
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    geo, cmp = pair
    assert (geo.relation, align.pixel_class(geo, cmp)) == ("same_size", "recompressed")
    assert cmp.tone_gain != 1.0 or cmp.tone_offset != 0.0  # through the tone map
    if name == "times0.6":
        assert cmp.tone_gain == pytest.approx(1 / 0.6, rel=0.05)
        assert abs(cmp.tone_offset) <= 3
    elif name == "minus20":
        assert cmp.tone_gain == pytest.approx(1.0, rel=0.05)
        assert abs(cmp.tone_offset - 20) <= 3
    else:
        assert 0.70 <= cmp.tone_gain <= 0.85  # clipping bends the fit away from 1 / 1.3
    monkeypatch.setattr(align, "compare", plain_compare)
    before = align.align_pair(camera, grey(path))
    assert before is None or align.pixel_class(*before) is None  # not a pixel class before M3-18


def test_contrast_1_2_is_already_recompressed_plain(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    path = changed(media.camera, tmp_path / "c12.jpg", lambda x: (x - 128) * 1.2 + 128)
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    assert align.pixel_class(*pair) == "recompressed"
    assert (pair[1].tone_gain, pair[1].tone_offset) == (1.0, 0.0)


def test_a_crop_of_a_tone_changed_copy_is_a_crop(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    darker = changed(media.camera, tmp_path / "times0.6.jpg", TONE_CHANGES["times0.6"])
    x0, y0, x1, y1 = media.crop_box
    with Image.open(darker) as img:
        img.convert("RGB").crop((x0, y0, x1, y1)).save(tmp_path / "crop.jpg", "JPEG", quality=92)
    pair = align.align_pair(camera, grey(tmp_path / "crop.jpg"))
    assert pair is not None
    geo, cmp = pair
    assert (geo.relation, align.pixel_class(geo, cmp)) == ("similarity", "crop")
    assert cmp.tone_gain == pytest.approx(1 / 0.6, rel=0.05)


@pytest.mark.slow
def test_a_much_larger_darker_copy_with_clustered_inliers_stays_unmatched(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """Accepted limit (maintainer, 2026-11-03, M3-18 audit): the tone map works on the
    area-reduced pixels and lays this pair over (Interface 4), but ORB's inliers lie in fewer
    than `SUPPORT_CELLS` cells of the overlap, so the inlier spread rule, which keeps a shared
    watermark from laying different scenes over, withholds the class. A missed copy leaves the
    claim unverified; a false one could decide `OUT_OF_CONTEXT`."""
    small, big = resampled_pair(media.camera, tmp_path / "pair")
    darker = changed(big, tmp_path / "big-times0.6.jpg", TONE_CHANGES["times0.6"])
    s, c = grey(small), grey(darker)
    geo = align.geometry(s, c)
    assert geo is not None
    assert geo.relation == "similarity"
    assert geo.scale < align.AREA_SCALE_MAX
    overlap = align._area_reduced(s, c, geo)
    assert isinstance(overlap, align._Overlap)
    tone = align._tone_map(overlap)
    assert tone is not None
    assert tone[0] == pytest.approx(1 / 0.6, rel=0.05)  # the map is right ...
    toned = align._blocks(overlap, align._mapped(overlap, *tone), *tone)
    assert align.pixel_class(geo, toned) == "crop"  # ... and lays the pair over ...
    assert not align._orb_supports(s, c, geo)  # ... but the inliers cluster
    assert align.pixel_class(geo, align.compare(s, c, geo)) is None


def test_a_half_size_darker_copy_is_resized_through_the_tone_map(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """Interface 4 for `scaled`: ORB's scale is checked relative to `geo.scale` (2.0 here)."""
    darker = changed(media.resized, tmp_path / "resized-times0.6.jpg", TONE_CHANGES["times0.6"])
    pair = align.align_pair(camera, grey(darker))
    assert pair is not None
    geo, cmp = pair
    assert (geo.relation, align.pixel_class(geo, cmp)) == ("scaled", "resized")
    assert geo.scale == pytest.approx(2.0)
    assert cmp.tone_gain == pytest.approx(1 / 0.6, rel=0.05)


def test_orb_support_is_checked_only_after_a_whole_class(
    camera: align.Grey, media: MediaFixtures, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interface 4: ORB runs only when the tone-mapped comparison reaches a whole class, which
    keeps its cost off unrelated pairs."""
    calls: list[str] = []

    def spy(*args: object) -> bool:
        calls.append("orb")
        return True

    monkeypatch.setattr(align, "_orb_supports", spy)
    other = grey(media.different)
    geo = align.geometry(camera, other)
    assert geo is not None
    assert align.pixel_class(geo, align.compare(camera, other, geo)) is None
    assert calls == []


def test_the_tone_map_needs_orb_support_for_a_pair_laid_over_by_size(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Interface 4: a `same_size` or `scaled` pair is used through the tone map only when ORB
    finds the same transform; without it, the plain comparison is returned."""
    path = changed(media.camera, tmp_path / "times0.6.jpg", TONE_CHANGES["times0.6"])
    candidate = grey(path)
    geo = align.geometry(camera, candidate)
    assert geo is not None
    assert geo.relation == "same_size"
    assert align._orb_supports(camera, candidate, geo)
    monkeypatch.setattr(align, "_estimate_points", lambda subject, candidate: None)
    cmp = align.compare(camera, candidate, geo)
    assert (cmp.tone_gain, cmp.tone_offset) == (1.0, 0.0)
    assert align.pixel_class(geo, cmp) is None


@pytest.mark.parametrize(
    ("scale", "found", "supported"),
    [(2.0, 2.039, True), (2.0, 2.041, False)],  # relative: 2 % of 2.0 is 0.04
)
def test_orb_support_scale_is_relative_to_the_geometry(
    camera: align.Grey, monkeypatch: pytest.MonkeyPatch, scale: float, found: float,
    supported: bool,
) -> None:  # fmt: skip
    geo = align.Geometry("scaled", np.array([[scale, 0.0, 0.0], [0.0, scale, 0.0]]), scale, 0.0,
                         1.0, True, 0)  # fmt: skip
    matrix = np.array([[found, 0.0, 0.0], [0.0, found, 0.0]])
    small = np.ascontiguousarray(camera[::2, ::2])
    monkeypatch.setattr(align, "_estimate_points", lambda s, c: (matrix, SPREAD_POINTS))
    assert align._orb_supports(camera, small, geo) is supported


@pytest.mark.parametrize(
    ("matrix", "supported"),
    [
        ([[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]], True),
        ([[1.019, 0.0, 0.0], [0.0, 1.019, 0.0]], True),
        ([[1.021, 0.0, 0.0], [0.0, 1.021, 0.0]], False),  # scale off by 2.1 %
        ([[1.0, 0.0, 21.0], [0.0, 1.0, 0.0]], False),  # 21 px of 1024 (2.05 %)
        ([[1.0, 0.0, 0.0], [0.0, 1.0, 16.0]], False),  # 16 px of 768 (2.08 %)
        ([[1.0, 0.0, 20.0], [0.0, 1.0, 15.0]], True),
        ([[0.999, -0.0436, 0.0], [0.0436, 0.999, 0.0]], False),  # 2.5 degrees
    ],
)
def test_orb_support_bounds(camera: align.Grey, monkeypatch: pytest.MonkeyPatch,
                            matrix: list[list[float]], supported: bool) -> None:  # fmt: skip
    geo = align.geometry(camera, camera)
    assert geo is not None
    found = (np.array(matrix), SPREAD_POINTS)
    monkeypatch.setattr(align, "_estimate_points", lambda subject, candidate: found)
    assert align._orb_supports(camera, camera, geo) is supported


# Inliers in every cell of a 3x3 grid over the 1024x768 frame, 3 per cell.
SPREAD_POINTS = np.array(
    [[x + dx, y] for x in (170.0, 512.0, 850.0) for y in (128.0, 384.0, 640.0) for dx in (0, 4, 8)]
)


@pytest.mark.parametrize(("cells", "supported"), [(9, True), (4, True), (3, False), (1, False)])
def test_orb_support_needs_inliers_spread_over_the_overlap(
    camera: align.Grey, monkeypatch: pytest.MonkeyPatch, cells: int, supported: bool
) -> None:
    """M3-18 audit: one shared patch (a watermark) gives hundreds of inliers on itself; the
    inliers must cover at least `SUPPORT_CELLS` cells of a 3x3 grid of the overlap."""
    geo = align.geometry(camera, camera)
    assert geo is not None
    points = SPREAD_POINTS[: 3 * cells]
    points = np.vstack([points, np.repeat(points[:1], 200, axis=0)])  # many on one patch
    found = (np.eye(2, 3), points)
    monkeypatch.setattr(align, "_estimate_points", lambda subject, candidate: found)
    assert align._orb_supports(camera, camera, geo) is supported


def test_a_flat_candidate_is_not_tone_mapped(camera: align.Grey) -> None:
    flat = np.full(camera.shape, 128.0, dtype=np.float32)
    geo = align.geometry(camera, flat)
    assert geo is not None
    cmp = align.compare(camera, flat, geo)
    assert (cmp.tone_gain, cmp.tone_offset) == (1.0, 0.0)


# --- Today's comparison first (M3-18, Interface 2, AC3) ---------------------------------------


@pytest.mark.slow
def test_pairs_with_a_plain_class_are_not_tone_mapped(
    camera: align.Grey, media: MediaFixtures
) -> None:
    for path in (media.recompressed, media.resized, media.crop_rotated, media.edited,
                 media.brighter, media.mirrored, media.crop):  # fmt: skip
        pair = align.align_pair(camera, grey(path))
        assert pair is not None
        geo, cmp = pair
        assert align.pixel_class(geo, cmp) is not None, path.name
        assert (cmp.tone_gain, cmp.tone_offset) == (1.0, 0.0), path.name
        assert same(cmp, plain_compare(camera, *_upright(grey(path), geo))), path.name


def same(one: align.Comparison, other: align.Comparison) -> bool:
    """Every field equal (arrays element by element)."""
    return all(
        np.array_equal(a, b) if isinstance(a, np.ndarray) else a == b
        for a, b in zip(dataclasses.astuple(one), dataclasses.astuple(other), strict=True)
    )


def _upright(candidate: align.Grey, geo: align.Geometry) -> tuple[align.Grey, align.Geometry]:
    base = np.ascontiguousarray(candidate[:, ::-1]) if geo.mirrored else candidate
    if geo.quarter_turns:
        base = np.ascontiguousarray(np.rot90(base, -geo.quarter_turns))
    return base, geo


def test_the_brighter_copy_still_lays_over_plain(camera: align.Grey, media: MediaFixtures) -> None:
    pair = align.align_pair(camera, grey(media.brighter))
    assert pair is not None
    assert pair[1].tone_gain == 1.0
    assert 33 < pair[1].psnr_db < 36


# --- M4-12: why a pair has no pixel class (B-134), near a limit (B-106), B-135 ----------------


def with_blocks(
    regions: int, area: float, psnr: float, unflagged: float, *, rejected: bool = False
) -> align.Comparison:
    """A comparison whose overlap has valid blocks (unlike `comparison`, whose grid is empty)."""
    valid = np.ones((4, 4), dtype=bool)
    return align.Comparison(
        np.zeros((4, 4), dtype=bool), valid, regions, area, psnr, unflagged, None, 1.0, (0, 0),
        safeguard_rejected=rejected,
    )  # fmt: skip


def reason_of(subject: align.Grey, candidate: align.Grey) -> str | None:
    """The reason `match.py` gives a pair without a pixel class (None: it has one)."""
    pair = align.align_pair(subject, candidate)
    if pair is not None and align.pixel_class(*pair) is not None:
        return None
    return align.unmatched_reason(pair)


def test_unrelated_pictures_of_another_shape_are_not_aligned(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """B-134 AC2: no allowed transform."""
    with Image.open(media.different) as img:
        img.convert("RGB").crop((0, 0, 700, 700)).save(tmp_path / "sq.jpg", "JPEG", quality=90)
    assert align.align_pair(camera, grey(tmp_path / "sq.jpg")) is None
    assert reason_of(camera, grey(tmp_path / "sq.jpg")) == "not_aligned"


def test_an_overlap_without_a_whole_block_is_not_aligned() -> None:
    empty = np.zeros((0, 0), dtype=bool)
    nothing = align.Comparison(empty, empty, 0, 1.0, 0.0, 0.0, None, 1.0, (0, 0))
    assert align.unmatched_reason((relation("similarity"), nothing)) == "not_aligned"


def test_a_heavy_recolour_is_pixels_differ(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """B-134 AC2: aligned, the PSNR under the floors (the red and blue channels swapped)."""
    path = changed(media.camera, tmp_path / "swap.jpg", lambda x: x[..., ::-1])
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    assert align.pixel_class(*pair) is None
    assert pair[1].psnr_db < align.PSNR_CROP_DB
    assert reason_of(camera, grey(path)) == "pixels_differ"


def test_several_regions_are_pixels_differ(camera: align.Grey) -> None:
    """Two separate pastes: aligned, at most half flagged, but no single local difference."""
    edited = camera.copy()
    edited[40:120, 40:160] = 255.0 - edited[40:120, 40:160]
    edited[600:700, 800:960] = 255.0 - edited[600:700, 800:960]
    assert reason_of(camera, edited) == "pixels_differ"


def test_more_than_half_flagged_is_pixels_differ() -> None:
    """ADR-0023 section 4.1 as amended on 2026-11-11: there is no "region too large" reason
    (the bound below); a comparison flagged over more than half, were one possible, would read
    `pixels_differ`."""
    geo = relation("same_size")
    assert align.unmatched_reason((geo, with_blocks(1, 0.6, 12.0, 30.0))) == "pixels_differ"
    assert align.unmatched_reason((geo, with_blocks(3, 0.5, 12.0, 20.0))) == "pixels_differ"


@pytest.mark.parametrize("seed", range(20))
def test_the_block_threshold_never_flags_more_than_half(seed: int) -> None:
    """Why there is no "region too large" reason (ADR-0023 section 4.1 as amended): a block is
    flagged only
    above 3 x the median block difference + 8, so it lies above the median, and at most half
    the blocks do. Random overlaps, uniform and heavy-tailed differences, and a large patch."""
    rng = np.random.default_rng(seed)
    rows, cols = int(rng.integers(2, 24)), int(rng.integers(2, 32))
    a = rng.uniform(0, 255, (rows * align.BLOCK_PX, cols * align.BLOCK_PX)).astype(np.float32)
    b = a + rng.standard_cauchy(a.shape).astype(np.float32) * float(rng.uniform(0, 40))
    b[: a.shape[0] * 3 // 4, : a.shape[1] * 3 // 4] = 255.0 - a[: a.shape[0] * 3 // 4,
                                                               : a.shape[1] * 3 // 4]  # fmt: skip
    valid = np.ones((rows, cols), dtype=bool)
    ov = align._Overlap(a, np.clip(b, 0, 255), valid, (0, 0), 1.0, (a.shape[1], a.shape[0]))
    cmp = align._blocks(ov, ov.b)
    assert cmp.area <= align.MAX_REGION
    assert cmp.aligned


@pytest.mark.slow
def test_a_large_watermark_has_several_regions_not_one_too_large(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """A watermark over 60 % of the frame (inverted): the median block lies inside it, so only
    its strongest parts are flagged, in several regions, and the pair is `pixels_differ`."""

    def mark(x: np.ndarray[Any, Any]) -> np.ndarray[Any, Any]:
        y = x.copy()
        h, w = y.shape[:2]
        y[: int(h * 0.6**0.5), : int(w * 0.6**0.5)] = 255 - y[: int(h * 0.6**0.5),
                                                              : int(w * 0.6**0.5)]  # fmt: skip
        return y

    path = changed(media.camera, tmp_path / "wm.jpg", mark)
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    assert pair[1].regions > 1
    assert reason_of(camera, grey(path)) == "pixels_differ"


@pytest.mark.slow
def test_a_tone_changed_copy_with_clustered_inliers_is_safeguard_rejected(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """B-134 AC2: the tone map lays the much larger, darker copy over, the spread rule refuses
    it (`test_a_much_larger_darker_copy_with_clustered_inliers_stays_unmatched`)."""
    small, big = resampled_pair(media.camera, tmp_path / "pair")
    darker = changed(big, tmp_path / "big-times0.6.jpg", TONE_CHANGES["times0.6"])
    pair = align.align_pair(grey(small), grey(darker))
    assert pair is not None
    assert align.pixel_class(*pair) is None
    assert pair[1].safeguard_rejected
    assert (pair[1].tone_gain, pair[1].tone_offset) == (1.0, 0.0)  # the plain comparison
    assert reason_of(grey(small), grey(darker)) == "safeguard_rejected"


@pytest.mark.slow
def test_a_copy_needing_a_gain_above_the_bound_is_safeguard_rejected(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """The tone fit's gain bound refuses a map (gain about 3.3) that would lay the pair over."""
    path = changed(media.camera, tmp_path / "times0.3.jpg", lambda x: x * 0.3)
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    assert align.pixel_class(*pair) is None
    assert reason_of(camera, grey(path)) == "safeguard_rejected"


def test_an_unrelated_picture_of_the_same_size_is_not_safeguard_rejected(
    camera: align.Grey, media: MediaFixtures
) -> None:
    assert reason_of(camera, grey(media.different)) == "pixels_differ"


@pytest.mark.slow
def test_only_a_refused_whole_class_marks_a_safeguard(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With ORB's support granted, the same pair is laid over: the mark is the spread rule's."""
    small, big = resampled_pair(media.camera, tmp_path / "pair")
    darker = changed(big, tmp_path / "big-times0.6.jpg", TONE_CHANGES["times0.6"])
    monkeypatch.setattr(align, "_orb_supports", lambda *args: True)
    pair = align.align_pair(grey(small), grey(darker))
    assert pair is not None
    assert align.pixel_class(*pair) == "crop"
    assert not pair[1].safeguard_rejected


@pytest.mark.parametrize(
    ("name", "psnr", "near"),
    [("same_size", 30.8, True), ("same_size", 32.0, False), ("scaled", 31.5, True),
     ("scaled", 31.51, False), ("similarity", 29.4, True), ("similarity", 30.0, False)],
)  # fmt: skip
def test_a_whole_class_near_its_psnr_floor_is_marked(
    name: align.Relation, psnr: float, near: bool
) -> None:
    """B-106 AC3: within 1.5 dB of the class's floor (30 dB recompressed and resized, 28 dB
    crop). The unflagged PSNR is kept well above the 28 dB limit for laying over."""
    cmp = with_blocks(0, 0.0, psnr, max(psnr, 35.0))
    assert align.pixel_class(relation(name), cmp) is not None
    assert align.near_threshold(relation(name), cmp) is near


@pytest.mark.parametrize(
    ("area", "near"), [(0.0062, True), (0.008, False), (0.0039, True), (0.0029, False)]
)
def test_a_region_near_the_minimum_is_marked(area: float, near: bool) -> None:
    """B-106 AC3: one region within 0.2 points of 0.5 %: 0.62 % (`edited`) and 0.39 % (a whole
    class) are marked, 0.8 % and 0.29 % not."""
    cmp = with_blocks(1, area, 40.0, 45.0)
    assert align.pixel_class(relation("same_size"), cmp) is not None
    assert align.near_threshold(relation("same_size"), cmp) is near


def test_an_edit_near_its_unflagged_floor_is_marked() -> None:
    geo = relation("same_size")
    assert align.near_threshold(geo, with_blocks(1, 0.02, 15.0, 29.0))
    assert not align.near_threshold(geo, with_blocks(1, 0.02, 15.0, 29.6))


def test_no_pixel_class_is_never_near_a_limit() -> None:
    geo = relation("same_size")
    assert not align.near_threshold(geo, with_blocks(0, 0.0, 29.9, 29.9))
    assert not align.near_threshold(geo, with_blocks(1, 0.0062, 27.9, 27.9))


def test_identical_pixels_are_not_near_a_limit(camera: align.Grey) -> None:
    pair = align.align_pair(camera, camera)
    assert pair is not None
    assert not align.near_threshold(*pair)


@pytest.mark.parametrize(("quality", "near"), [(5, True), (6, False)])
def test_a_recompressed_copy_near_30_db_is_marked_on_real_pixels(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path, quality: int, near: bool
) -> None:
    """B-106 AC3 on pixels: the camera picture saved at JPEG quality 5 is `recompressed` at
    about 30.9 dB (marked), at quality 6 at about 32.0 dB (not marked)."""
    with Image.open(media.camera) as img:
        img.convert("RGB").save(tmp_path / "q.jpg", "JPEG", quality=quality)
    pair = align.align_pair(camera, grey(tmp_path / "q.jpg"))
    assert pair is not None
    assert align.pixel_class(*pair) == "recompressed", pair[1].psnr_db
    assert align.near_threshold(*pair) is near, pair[1].psnr_db


@pytest.mark.slow
@pytest.mark.parametrize("quality", [75, 90])
def test_a_pure_reduction_prefers_the_area_reduced_whole_class(
    media: MediaFixtures, tmp_path: Path, quality: int
) -> None:
    """B-135 (ADR-0023 section 4.2): blur 3, factor 3; the plain comparison can show one
    aliasing region (`edited`), the area-reduced comparison reaches `crop`, which is preferred
    for a candidate below scale 0.75."""
    small, big = resampled_pair(media.camera, tmp_path, factor=3.0, blur=3.0, quality=quality)
    s, c = grey(small), grey(big)
    pair = align.align_pair(s, c)
    assert pair is not None
    geo, cmp = pair
    assert geo.scale < align.AREA_SCALE_MAX
    assert align.pixel_class(geo, cmp) == "crop"


@pytest.mark.slow
@pytest.mark.parametrize(("area", "swapped"), [(0.0054, True), (0.007, True), (0.0071, False)])
def test_only_an_aliasing_sized_region_is_replaced_by_the_area_reduced_class(
    media: MediaFixtures, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, area: float,
    swapped: bool,
) -> None:  # fmt: skip
    """ADR-0023 section 4.2 as amended on 2026-11-11 (1B): a plain `edited` of a much larger
    copy is replaced by the area-reduced whole class only when its one region is at most
    `MIN_REGION + NEAR_REGION` (0.7 %), the size of an aliasing region; a larger region stays
    `edited`. The plain comparison is replaced by one with the given region."""
    small, big = resampled_pair(media.camera, tmp_path, factor=3.0, blur=3.0, quality=90)
    s, c = grey(small), grey(big)
    geo = align.geometry(s, c)
    assert geo is not None
    assert geo.scale < align.AREA_SCALE_MAX
    real_blocks, real_area = align._blocks, align._area_reduced
    calls: list[str] = []

    def blocks(*args: Any) -> align.Comparison:
        found = real_blocks(*args)
        if not calls:  # the first call is the plain comparison: make it one region of `area`
            calls.append("plain")
            return dataclasses.replace(found, regions=1, area=area, psnr_unflagged_db=40.0)
        return found

    def area_reduced(*args: Any) -> Any:
        calls.append("area")
        return real_area(*args)

    monkeypatch.setattr(align, "_blocks", blocks)
    monkeypatch.setattr(align, "_area_reduced", area_reduced)
    cmp = align.compare(s, c, geo)
    assert align.pixel_class(geo, cmp) == ("crop" if swapped else "edited")
    assert ("area" in calls) is swapped


def test_a_plain_edited_above_the_area_scale_is_kept(
    camera: align.Grey, media: MediaFixtures
) -> None:
    """B-135 applies below scale 0.75 only: the synthetic edited copy (same size) stays
    `edited`, and the area-reduced comparison is never computed for it."""
    pair = align.align_pair(camera, grey(media.edited))
    assert pair is not None
    assert align.pixel_class(*pair) == "edited"


@pytest.mark.slow
def test_an_edit_on_a_much_larger_copy_stays_edited(media: MediaFixtures, tmp_path: Path) -> None:
    """B-135 prefers only a whole class: an edit pasted into the much larger copy is still
    flagged after area reduction, so the plain `edited` stays (or no class)."""
    small, big = resampled_pair(media.camera, tmp_path)
    with Image.open(big) as img:
        px = np.asarray(img.convert("RGB")).copy()
    px[1200:1800, 1500:2300] = 255 - px[1200:1800, 1500:2300]
    Image.fromarray(px).save(tmp_path / "big-edited.jpg", "JPEG", quality=90)
    pair = align.align_pair(grey(small), grey(tmp_path / "big-edited.jpg"))
    assert pair is not None
    assert align.pixel_class(*pair) in ("edited", None)


def test_variants_default_to_the_rules() -> None:
    assert align.TODAY == align.Variant() == align.Variant(False, False)


def textured_strip(tmp_path: Path) -> tuple[Path, Path]:
    """A subject whose left 30 % is a seeded scene and the rest flat grey (no detail), and the
    same picture darkened (times 0.6): the tone map lays it over, ORB's inliers lie in the 3
    cells of the left column only."""
    from tests.fixtures.make_fixtures import make_scene

    pixels = np.full((768, 1024, 3), 128, dtype=np.uint8)
    pixels[:, :307] = make_scene(7, (307, 768))
    Image.fromarray(pixels).save(tmp_path / "strip.jpg", "JPEG", quality=92)
    return tmp_path / "strip.jpg", changed(tmp_path / "strip.jpg", tmp_path / "dark.jpg",
                                           lambda x: x * 0.6)  # fmt: skip


def test_variant_a_counts_only_cells_with_detail(tmp_path: Path) -> None:
    """ADR-0023 section 4.1 (a), measurement only: today's spread rule refuses the strip (3
    cells, 4 required); counting only cells where the subject has detail, it is laid over."""
    subject, candidate = textured_strip(tmp_path)
    s, c = grey(subject), grey(candidate)
    today = align.align_pair(s, c)
    assert today is not None
    assert align.pixel_class(*today) is None
    assert today[1].safeguard_rejected
    loose = align.align_pair(s, c, align.Variant(spread_detail=True))
    assert loose is not None
    assert align.pixel_class(*loose) == "recompressed"


def test_variant_a_still_refuses_a_box_without_detail(camera: align.Grey) -> None:
    """The variant asks for at least one cell: a box where neither inliers nor detail lie fails."""
    nowhere = np.zeros((0, 2), dtype=np.float64)
    box = (0.0, 0.0, 100.0, 100.0)
    loose = align.Variant(spread_detail=True)
    assert not align._spread_ok(nowhere, nowhere, box, align.SUPPORT_CELLS, loose)
    assert not align._spread_ok(nowhere, nowhere, box, align.SUPPORT_CELLS, align.TODAY)


def test_variant_b_lays_a_gamma_rendering_over(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """ADR-0023 section 4.1 (b), measurement only: a gamma-1.8 rendering is not laid over by
    one gain and offset; a monotone curve lays it over."""
    path = changed(media.camera, tmp_path / "g18.jpg", lambda x: 255 * (x / 255) ** 1.8)
    today = align.align_pair(camera, grey(path))
    assert today is not None
    assert align.pixel_class(*today) is None
    curve = align.align_pair(camera, grey(path), align.Variant(tone_curve=True))
    assert curve is not None
    assert align.pixel_class(*curve) == "recompressed"


def test_variant_b_curve_is_monotone_and_never_inverts(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    path = changed(media.camera, tmp_path / "inv.jpg", lambda x: 255 - x)
    geo = align.geometry(camera, grey(path))
    assert geo is not None
    ov = align._overlap(camera, grey(path), geo, geo.matrix)
    assert isinstance(ov, align._Overlap)
    curve = align._tone_curve(ov)
    assert curve is not None
    assert curve.shape == (256,)
    assert bool(np.all(np.diff(curve) >= 0))
    pair = align.align_pair(camera, grey(path), align.Variant(tone_curve=True))
    assert pair is None or align.pixel_class(*pair) is None


# --- M4-14: every pair the tone-mapped fallback decides or refuses is near a limit (B-106) ----


@pytest.mark.parametrize("name", list(TONE_CHANGES))
def test_a_class_through_the_tone_map_is_near_a_limit(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path, name: str
) -> None:
    """M4-06: the same pair had ORB support over 6 grid cells on Windows and 3 on Linux, and 0
    flagged regions against 2: a class the tone map gives can be decided otherwise by another
    OpenCV build, however wide its PSNR margin."""
    path = changed(media.camera, tmp_path / f"{name}.jpg", TONE_CHANGES[name])
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    geo, cmp = pair
    assert cmp.fallback == "tone"
    assert align.pixel_class(geo, cmp) == "recompressed"
    assert align.near_threshold(geo, cmp)


def test_a_copy_refused_by_a_safeguard_is_near_a_limit(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    path = changed(media.camera, tmp_path / "times0.3.jpg", lambda x: x * 0.3)
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    geo, cmp = pair
    assert cmp.safeguard_rejected
    assert cmp.tone_near
    assert align.pixel_class(geo, cmp) is None
    assert align.near_threshold(geo, cmp)


def test_a_toned_comparison_with_two_small_regions_is_near() -> None:
    """The Linux side of M4-06's BBC copy: the toned comparison reached 30.4 dB but flagged two
    regions over 0.521 % of the overlap, so it gave no class; on Windows it gave `crop`."""
    geo = align.Geometry("similarity", np.eye(2, 3), 1.04, 0.0, 0.79, False, 1085)
    grid = np.zeros((10, 10), dtype=bool)
    toned = align.Comparison(grid, ~grid, 2, 0.00521, 30.38, 30.6, (0, 0, 8, 8), 1.0, (0, 0))
    assert align.pixel_class(geo, toned) is None
    assert align._toned_near(geo, toned)
    far = dataclasses.replace(toned, area=0.02)
    assert not align._toned_near(geo, far)


def test_a_plain_class_far_from_its_limits_is_not_near(
    camera: align.Grey, media: MediaFixtures
) -> None:
    pair = align.align_pair(camera, grey(media.resized))
    assert pair is not None
    geo, cmp = pair
    assert cmp.fallback is None
    assert not cmp.tone_near
    assert not align.near_threshold(geo, cmp)


def test_a_pair_the_tone_map_nearly_reaches_is_near_a_limit(
    camera: align.Grey, media: MediaFixtures, tmp_path: Path
) -> None:
    """The Linux side of M4-06's BBC copy through `compare`: a darker copy with two small pasted
    patches. The plain comparison gives no class; the tone-mapped one comes close to a whole
    class but flags the patches, so `compare` returns the plain comparison marked `tone_near`,
    and the row is near a limit although it has no class."""
    with Image.open(media.camera) as img:
        pixels = np.asarray(img.convert("RGB")).astype(np.float64) * 0.75
    rng = np.random.default_rng(3)
    for y, x in ((150, 200), (500, 700)):
        pixels[y : y + 36, x : x + 36] = rng.uniform(0, 255, (36, 36, 3))
    path = tmp_path / "darker-two-patches.jpg"
    Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8)).save(path, quality=92)
    pair = align.align_pair(camera, grey(path))
    assert pair is not None
    geo, cmp = pair
    assert align.pixel_class(geo, cmp) is None
    assert cmp.fallback is None
    assert not cmp.safeguard_rejected
    assert cmp.tone_near
    assert align.near_threshold(geo, cmp)
