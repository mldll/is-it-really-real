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
    subject: align.Grey, candidate: align.Grey, geo: align.Geometry
) -> align.Comparison:
    """The comparison without the M3-18 fallbacks, as `compare` was before M3-18."""
    overlap = align._overlap(subject, candidate, geo, geo.matrix)
    if isinstance(overlap, align.Comparison):
        return overlap
    return align._blocks(overlap, overlap.b)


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
