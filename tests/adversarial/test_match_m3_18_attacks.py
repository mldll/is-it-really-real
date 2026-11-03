"""Adversarial tests for task M3-18: `compare` tries two fallbacks for a pair without a pixel
class, a much larger candidate reduced by area averaging and the candidate's tones mapped onto
the subject's (ADR-0016 section 1 as amended on 2026-11-03; `irr_common/align.py`, `match.py`).

Gate impact under attack (EVIDENCE-RULES section 7, 8.1-8.3): a pair the fallbacks lay over gets
`recompressed`, `resized` or `crop`, so `NEAR_DUP`, `EARLIER_COPY` and the earliest copy
(`ORIGIN_TRACED`, `ORIGIN_AI`) can rest on it. The amendment's own rules: today's comparison is
tried first and keeps its class; a fallback can only add a whole class, never `edited` (so it
never gives `LOCAL_EDIT`); the tone map's gain lies in [0.5, 2.0] and is positive; for a pair
laid over by size alone, ORB must support the geometry.

Each test compares the class with the class before M3-18, computed in the same process with the
fallbacks switched off (`before`), so the attacks hold on any OpenCV build. A failing test is an
attack the rules forbid but the code allows; a non-strict `xfail` is a known result kept by the
amendment, whose reason names it as an `[ARCH]` question for M4-00; every other test is an
attack that failed ("Holds.").

Known questions are not re-reported: the M3-12 strict xfails (a mirror of a symmetric facade,
a mirrored subject traced to its original, a different foggy scene mirrored) and the M3-12
non-strict xfail of the turned 1-degree crop.
"""

import itertools
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from irr_common import align
from PIL import Image

from tests.adversarial.test_match_m3_12_attacks import fog, match_one, save_jpeg
from tests.fixtures.make_fixtures import MediaFixtures, make_scene
from tests.test_irr_common_align import changed, grey, plain_compare, resampled_pair

WHOLE = ("recompressed", "resized", "crop")
Pixels = np.ndarray[Any, np.dtype[np.uint8]]


@contextmanager
def without_fallbacks() -> Iterator[None]:
    """`align.compare` as it was before M3-18 (the plain comparison only)."""
    real = align.compare
    align.compare = plain_compare
    try:
        yield
    finally:
        align.compare = real


def pixel_class(subject: Path, candidate: Path) -> tuple[str | None, align.Comparison | None]:
    """The pixel class `match.py` gives the pair (None: `near_duplicate` or `different`)."""
    pair = align.align_pair(grey(subject), grey(candidate))
    if pair is None:
        return None, None
    return align.pixel_class(*pair), pair[1]


def before(subject: Path, candidate: Path) -> str | None:
    with without_fallbacks():
        return pixel_class(subject, candidate)[0]


def describe(cmp: align.Comparison | None) -> str:
    if cmp is None:
        return "no geometry"
    return (f"{cmp.regions} regions, {cmp.area:.4f} flagged, {cmp.psnr_db:.1f} dB, "
            f"gain {cmp.tone_gain:.3f}, offset {cmp.tone_offset:.1f}")  # fmt: skip


# --- Brightened and clipped -------------------------------------------------------------------


@pytest.mark.parametrize("factor", [1 / 0.6, 1.4], ids=["times1.67", "times1.4"])
@pytest.mark.parametrize("which", ["camera", "crop"])
def test_a_brightened_and_clipped_copy_is_never_edited(
    media: MediaFixtures, tmp_path: Path, factor: float, which: str
) -> None:
    """Holds (Interface 4: the tone fallback gives a whole class or nothing). Brightening
    clips the highlights, which a linear map cannot restore: the clipped areas differ, and
    could form one region. The copy is not `edited`; a whole class is allowed (the prototype
    gave `crop` for the crop brightened 1.4 times)."""
    path = changed(getattr(media, which), tmp_path / "b.jpg", lambda x: x * factor)
    found, cmp = pixel_class(media.camera, path)
    old = before(media.camera, path)
    assert found != "edited" or old == "edited", describe(cmp)
    assert found in (old, *WHOLE), describe(cmp)


# --- Inverted and out of bounds ---------------------------------------------------------------


def test_an_inverted_copy_stays_unaligned(media: MediaFixtures, tmp_path: Path) -> None:
    """Holds (Interface 4: the gain is positive by construction, so an inverted picture is
    never mapped onto the subject)."""
    path = changed(media.camera, tmp_path / "inv.jpg", lambda x: 255 - x)
    found, cmp = pixel_class(media.camera, path)
    assert found is None, describe(cmp)
    assert cmp is None or cmp.tone_gain == 1.0


def test_a_copy_needing_a_gain_above_the_bound_is_unmapped(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """Holds (Interface 4: a gain outside [0.5, 2.0] skips the fallback). Contrast 0.3 about
    128 would need a gain of about 3.3."""
    path = changed(media.camera, tmp_path / "c03.jpg", lambda x: (x - 128) * 0.3 + 128)
    found, cmp = pixel_class(media.camera, path)
    assert found is None, describe(cmp)
    assert cmp is not None
    assert (cmp.tone_gain, cmp.tone_offset) == (1.0, 0.0)


# --- Low-contrast scenes ----------------------------------------------------------------------


def fog_ramp(seed: int, ramp: tuple[float, float], path: Path) -> Path:
    """The M3-12 `fog()` recipe with another ramp (left to right, `ramp[0]` to `ramp[1]`)."""
    width, height = 1024, 768
    scene = make_scene(seed, (width, height)).astype(np.float32)
    gradient = np.linspace(ramp[0], ramp[1], width, dtype=np.float32)
    pixels = gradient[None, :, None] + 0.1 * (scene - scene.mean())
    return save_jpeg(np.clip(pixels, 0, 255).astype(np.uint8), path)


@pytest.mark.parametrize("ramp", [(170.0, 110.0), (220.0, 60.0)], ids=["170-110", "220-60"])
def test_a_different_foggy_scene_with_another_ramp_is_not_tone_mapped_over(
    tmp_path: Path, ramp: tuple[float, float]
) -> None:
    """Holds (Interface 4: for a pair laid over by size alone, ORB must support the
    geometry). Two different scenes in fog over gradients of the same direction but another
    contrast: a tone map would lay the gradients over each other (fog, dusk, smoke), and the
    pair would be `recompressed` without one shared feature."""
    subject = fog(11, tmp_path / "fog-a.jpg", sun_left=True)  # ramp 190 to 90
    other = fog_ramp(22, ramp, tmp_path / "fog-b.jpg")
    found, cmp = pixel_class(subject, other)
    assert found is None, describe(cmp)


def test_the_tone_map_alone_would_lay_the_foggy_scenes_over(tmp_path: Path) -> None:
    """Holds: the precondition of the attack above. Without the ORB check, the tone-mapped
    comparison of the 170-110 pair reaches `recompressed`, so the check is what keeps it out."""
    subject = fog(11, tmp_path / "fog-a.jpg", sun_left=True)
    other = fog_ramp(22, (170.0, 110.0), tmp_path / "fog-b.jpg")
    s, c = grey(subject), grey(other)
    geo = align.geometry(s, c)
    assert geo is not None
    assert geo.relation == "same_size"
    overlap = align._overlap(s, c, geo, geo.matrix)
    assert isinstance(overlap, align._Overlap)
    tone = align._tone_map(overlap)
    assert tone is not None
    gain, offset = tone
    mapped = np.clip(gain * overlap.b.astype(np.float64) + offset, 0.0, 255.0)
    toned = align._blocks(overlap, mapped, gain, offset)
    if align.pixel_class(geo, toned) not in WHOLE:
        pytest.skip(f"this build does not reach a whole class here ({describe(toned)})")
    assert not align._orb_supports(s, c, geo)


# --- Pastes on a tone-changed copy ------------------------------------------------------------


def pasted(camera: Path, path: Path, share: float, tone: float) -> Path:
    """The camera picture times `tone`, with `make_scene(778)` pixels pasted at (128, 96) over
    `share` of the frame (width and height scaled by the square root of the share)."""
    with Image.open(camera) as img:
        pixels = np.asarray(img.convert("RGB")).astype(np.float64) * tone
    out = np.clip(np.rint(pixels), 0, 255).astype(np.uint8)
    k = share**0.5
    width, height = round(1024 * k), round(768 * k)
    out[96 : 96 + height, 128 : 128 + width] = make_scene(778, (width, height))
    return save_jpeg(out, path)


@pytest.mark.parametrize("share", [0.05, 0.30], ids=["5pc", "30pc"])
def test_a_paste_on_a_tone_changed_copy_gets_no_pixel_class(
    media: MediaFixtures, tmp_path: Path, share: float, capsys: Any
) -> None:
    """Holds (Interface 4: the tone fallback gives a whole class or nothing; accepted flip side:
    an edited copy whose tones also changed is not recognised as an edit, so it gives no
    `LOCAL_EDIT`, and it is no whole copy either)."""
    path = pasted(media.camera, tmp_path / "p.jpg", share, 0.7)
    found = match_one(tmp_path, media.camera, path, capsys)
    assert found.cls in ("near_duplicate", "different"), found.cls
    assert before(media.camera, path) is None


@pytest.mark.parametrize("share", [0.05, 0.30], ids=["5pc", "30pc"])
def test_the_same_paste_without_a_tone_change_is_edited_unmapped(
    media: MediaFixtures, tmp_path: Path, share: float, capsys: Any
) -> None:
    """Holds (Interface 2: today's comparison first): the paste on the unchanged copy is
    `edited` as before, with no tone map."""
    path = pasted(media.camera, tmp_path / "p.jpg", share, 1.0)
    found = match_one(tmp_path, media.camera, path, capsys)
    assert found.cls == "edited"
    assert found.alignment is not None
    assert (found.alignment.tone_gain, found.alignment.tone_offset) == (1.0, 0.0)


# --- Pure reductions --------------------------------------------------------------------------

REDUCTIONS = list(itertools.product((2.0, 3.0, 5.0, 5.2), (0.0, 3.0), (75, 90)))


@pytest.mark.parametrize(("factor", "blur", "quality"), REDUCTIONS,
                         ids=[f"f{f}-blur{b}-q{q}" for f, b, q in REDUCTIONS])  # fmt: skip
def test_a_pure_reduction_is_never_edited_where_it_was_not(
    media: MediaFixtures, tmp_path: Path, factor: float, blur: float, quality: int
) -> None:
    """Holds (Interface 3: the area-reduced comparison's `edited` is never used; a pure
    resampled copy can show one small aliasing region). The AC1 recipe with other factors,
    blurs and qualities: never `edited` where the pair was not before, and nothing but a whole
    class added."""
    small, big = resampled_pair(media.camera, tmp_path, factor=factor, blur=blur, quality=quality)
    found, cmp = pixel_class(small, big)
    old = before(small, big)
    assert found != "edited" or old == "edited", describe(cmp)
    assert found in (old, *WHOLE), describe(cmp)


@pytest.mark.xfail(
    strict=False,
    reason="[ARCH] question for M4-00: a pure resampled copy can show one aliasing region and "
    "is `edited` (margin 0.04 points above `MIN_REGION`, so another OpenCV build may not flag "
    "it); option: prefer a whole class from the area-reduced comparison over a plain `edited`",
)
@pytest.mark.parametrize("quality", [75, 90])
def test_a_pure_reduction_blurred_and_reduced_three_times_is_not_edited(
    media: MediaFixtures, tmp_path: Path, quality: int
) -> None:
    """Accepted flip side of M3-18 (Interface 2: every pair that gets a pixel class today
    keeps it): blur 3, factor 3, both files at the same quality. In review it was `edited` on
    `main` (one region of 0.54 % against `MIN_REGION` 0.5 %) at quality 75 and at 90; the plain
    comparison is tried first, so it stays `edited`."""
    small, big = resampled_pair(media.camera, tmp_path, factor=3.0, blur=3.0, quality=quality)
    found, cmp = pixel_class(small, big)
    assert found != "edited", describe(cmp)


# --- The fallbacks change pixels, not the geometry --------------------------------------------


def test_a_fallback_keeps_the_geometry(media: MediaFixtures, tmp_path: Path) -> None:
    """Holds (Interface 3: `geometry`, `_similarity` and the recorded geometry do not change;
    only the pixels compared do). The resampled pair's recorded scale, rotation, overlap,
    `covers_subject` and inliers are those step 1 finds, so `firstseen.py` reads the same
    `covers_subject` as before."""
    small, big = resampled_pair(media.camera, tmp_path)
    s, c = grey(small), grey(big)
    with without_fallbacks():
        old = align.align_pair(s, c)
    new = align.align_pair(s, c)
    assert old is not None
    assert new is not None

    def keys(g: align.Geometry) -> tuple[Any, ...]:
        return (g.relation, g.scale, g.rotation_deg, g.overlap, g.covers_subject, g.inliers,
                g.quarter_turns, g.mirrored)  # fmt: skip

    assert keys(old[0]) == keys(new[0])
    assert np.array_equal(old[0].matrix, new[0].matrix)
