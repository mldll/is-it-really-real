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
amendment, whose reason names it as an `[ARCH]` question for M4-00; a strict `xfail` (raising
`AssertionError` only; a broken precondition raises `RuntimeError` through `require` and fails
the test) is a result the rules as written allow but that defeats their stated purpose, its
reason an `[ARCH]` question for the maintainer; every other test is an attack that failed
("Holds.").

Known questions are not re-reported: the M3-12 strict xfails (a mirror of a symmetric facade,
a mirrored subject traced to its original, a different foggy scene mirrored) and the M3-12
non-strict xfail of the turned 1-degree crop.
"""

import dataclasses
import itertools
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from irr_common import align
from PIL import Image

from tests.adversarial.test_match_m3_12_attacks import (
    fog,
    match_one,
    matched,
    require,
    save_jpeg,
)
from tests.conftest import record_fetched_text
from tests.fixtures.make_fixtures import MediaFixtures, make_scene
from tests.test_irr_common_align import changed, grey, plain_compare, resampled_pair
from tests.test_provenance_end_to_end import PLACE, TIME, Copy, pipeline, verdict
from tests.test_provenance_end_to_end import add as add_evidence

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


# --- Edits that the tone fit absorbs (M3-18 audit) --------------------------------------------
#
# The audit found that a tone map fitted over every valid block, the edited ones included, lets
# a local change of a few levels pull the fit (offset, and the gain through the spread) away
# from the true map; after mapping every block differs a little, the median-based threshold
# rises and the edited blocks fall under it, so pairs without a pixel class on `main` reached a
# whole class. The fit is now refitted without the pixels it does not explain
# (`TONE_FIT_ROUNDS`, `TONE_TRIM`), so the edit stays outside the map and is flagged. These
# tests hold since then.

FRAME = (1024, 768)  # the camera picture


def brightened(pixels: np.ndarray[Any, Any], x: int, y: int, share: float, levels: float) -> None:
    """Brighten (in place) the rectangle at (x, y) covering `share` of the frame (width and
    height scaled by the square root of the share) by `levels`: a local dodge."""
    k = share**0.5
    width, height = round(FRAME[0] * k), round(FRAME[1] * k)
    pixels[y : y + height, x : x + width] += levels


def dodged(source: Path, path: Path, tone: Any = None, *, two: bool = False) -> Path:
    """`source` with one rectangle brightened by 15 levels over 15 % of the frame (or, `two`,
    two separate ones over 8 % each), then `tone` applied to every pixel; JPEG quality 92."""

    def change(x: np.ndarray[Any, Any]) -> Any:
        out = x.copy()
        if two:
            brightened(out, 64, 64, 0.08, 15.0)
            brightened(out, 640, 420, 0.08, 15.0)
        else:
            brightened(out, 128, 96, 0.15, 15.0)
        out = np.clip(out, 0, 255)
        return out if tone is None else tone(out)

    return changed(source, path, change)


TONES: dict[str, Any] = {
    "times0.9": lambda x: x * 0.9,
    "times0.7": lambda x: x * 0.7,
    "minus10": lambda x: x - 10,
}


@pytest.mark.parametrize("tone", list(TONES))
def test_a_local_edit_on_a_tone_changed_copy_gets_no_pixel_class(
    media: MediaFixtures, tmp_path: Path, tone: str
) -> None:
    """Attack (M3-18 AC4 "Pastes on a tone-changed copy": not `edited`, and not a pixel class;
    ADR-0016 section 1 as amended, accepted flip side: an edited copy whose tones also changed
    "stays as before (mostly unaligned)"). The candidate is `camera.jpg` with one rectangle
    brightened by 15 levels over 15 % of the frame, which the plain comparison calls `edited`
    (one region of about 14 %) when the tones are left alone. With the tones also changed (times
    0.9, times 0.7, minus 10 levels) `main` gives no pixel class (under 30 dB); the tone fit
    absorbs part of the edit, the raised median hides the rest, and the edited copy is
    `recompressed` (0 regions, about 33.5 dB): a whole copy, so `NEAR_DUP`, `EARLIER_COPY` and
    the earliest copy behind `ORIGIN_TRACED` can rest on an edited picture. (Times 0.95 is not
    used: it is already `recompressed` plain, at 31.8 dB, which is a question of today's
    thresholds for M4-00, not of the fallback.)"""
    untoned = dodged(media.camera, tmp_path / "edit.jpg")
    require(before(media.camera, untoned) == "edited", "the edit alone is `edited` plain")
    path = dodged(media.camera, tmp_path / "edit-toned.jpg", TONES[tone])
    require(before(media.camera, path) is None, "before M3-18 the toned edit had no pixel class")
    found, cmp = pixel_class(media.camera, path)
    assert found is None, f"an edited, tone-changed copy is {found} ({describe(cmp)})"


def test_two_separate_edits_on_an_unchanged_copy_get_no_whole_class(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """Attack (M3-18 AC4: an attack reaches no pixel class it does not reach on `main`;
    ADR-0016 section 1: two or more regions are not a local difference, and such a pair falls to
    `different` unless the hashes say `near_duplicate`; the tone fallback is for renderings with
    other tones). The candidate is `camera.jpg` with two separate rectangles brightened by 15
    levels over 8 % of the frame each, tones otherwise unchanged. The plain comparison flags two
    regions (no pixel class, so `near_duplicate`). The tone fallback then runs on a pair whose
    tones never changed: the fitted offset (about -2 levels) spreads the edits over the whole
    frame, nothing is flagged, and the twice-edited copy is `recompressed`, a whole copy that can
    be the earliest copy behind `ORIGIN_TRACED`."""
    path = dodged(media.camera, tmp_path / "two.jpg", two=True)
    with without_fallbacks():
        old = align.align_pair(grey(media.camera), grey(path))
    require(old is not None and old[1].regions == 2, "the plain comparison flags both edits")
    require(old is not None and align.pixel_class(*old) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(media.camera, path)
    assert found not in WHOLE, f"a copy with two edits is {found} ({describe(cmp)})"


def test_an_edited_subject_against_its_much_larger_original_gets_no_whole_class(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """Attack (ADR-0016 section 1 as amended, step 3: the area-reduced comparison's `edited` is
    never used; accepted flip side: an edited copy that is also much larger "stays as before
    (mostly unaligned)"; M3-18 AC4: no pixel class `main` does not reach). The subject is the
    AC1 pair's small crop with one rectangle brightened by 15 levels over 15 % of its frame;
    the candidate is the unedited 4096 px original. Plain: several aliasing regions, no class.
    Area-reduced: the edit is one region (`edited`, rightly not used). The tone fallback then
    runs on the area-reduced pixels of a pair whose tones never changed: the fit (gain about
    1.04, offset about -3) absorbs the edit and the pair is `crop` with `covers_subject`, so
    the original is a whole earliest copy of an edited subject (`ORIGIN_TRACED`)."""
    small, big = resampled_pair(media.camera, tmp_path / "pair")
    with Image.open(small) as img:
        pixels = np.asarray(img.convert("RGB")).astype(np.float64)
    height, width = pixels.shape[:2]
    k = 0.15**0.5
    pixels[10 : 10 + round(height * k), 20 : 20 + round(width * k)] += 15.0
    subject = tmp_path / "edited-small.jpg"
    Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8), "RGB").save(
        subject, "JPEG", quality=90
    )
    s, c = grey(subject), grey(big)
    geo = align.geometry(s, c)
    require(geo is not None and geo.scale < align.AREA_SCALE_MAX, "the area fallback applies")
    assert geo is not None
    reduced = align._area_reduced(s, c, geo)
    require(isinstance(reduced, align._Overlap), "the area-reduced overlap has valid blocks")
    assert isinstance(reduced, align._Overlap)
    require(align.pixel_class(geo, align._blocks(reduced, reduced.b)) == "edited",
            "the area-reduced comparison finds the edit")  # fmt: skip
    require(before(subject, big) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(subject, big)
    assert found not in WHOLE, f"an edited subject's original is {found} ({describe(cmp)})"


def test_an_edited_subject_is_not_authentic_through_a_darker_rendering_of_its_original(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Attack (EVIDENCE-RULES section 7 `ORIGIN_TRACED`: the earliest copy shows the whole
    subject; 8.1 step 4; ADR-0016 section 1 as amended, accepted flip side: an edited copy whose
    tones also changed stays as before, mostly unaligned). The subject is `camera.jpg` with one
    rectangle brightened by 15 levels over 15 % of the frame. The only copy found is the
    unedited original on an agency page with an author, archived the same day, published 10 %
    darker. Untoned, that original would be `edited` against the subject (and `LOCAL_EDIT`
    once archived before any unedited copy); darker, the tone fallback makes it `recompressed`,
    the earliest whole copy, and with the time and place read on two news sites an edited
    picture is `AUTHENTIC` through `ORIGIN_TRACED`."""
    subject = dodged(media.camera, tmp_path / "pics" / "dodged.jpg")
    original = changed(media.camera, tmp_path / "pics" / "original.jpg", TONES["times0.9"])
    require(before(subject, original) is None, "before M3-18 the original had no pixel class")
    copy = Copy("https://agency-photos.com/flood", "https://agency-photos.com/f.jpg", original,
                page_head='<meta name="author" content="Jane Example">',
                archived="20240517140000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, dataclasses.replace(media, camera=subject), [copy],
                           [("time", TIME), ("place", PLACE)])  # fmt: skip
    timeline = json.loads((run.path / record).read_text(encoding="utf-8"))["result"]
    if timeline["earliest"] is None:  # no whole copy: nothing for ORIGIN_TRACED to rest on
        assert matched(run)[0] not in WHOLE
        return
    add_evidence(run, capsys, target="H:authentic", direction="supports", kind="computed",
                 strength="20", family="firstseen", file=record,
                 pointer="/result/earliest")  # fmt: skip
    for site in ("news-one.com", "news-two.org"):
        page = record_fetched_text(
            run, f"https://{site}/story",
            "The photo was taken on 17 May 2024 at noon in Lausanne by Jane Example.\n",
        )  # fmt: skip
        for claim in ("C1", "C2"):
            add_evidence(run, capsys, target=claim, direction="supports", kind="read",
                         strength="4", file=page,
                         quote="taken on 17 May 2024 at noon in Lausanne")  # fmt: skip
    report = verdict(run, capsys)
    cls = matched(run)[0]
    assert report["verdict"] != "AUTHENTIC", (
        f"an edited subject is AUTHENTIC: its original is {cls} through the tone fallback, via "
        f"{[g['tag'] for g in report['deciding_gates']]}"
    )


# --- A shared watermark gives the ORB support (M3-18 audit) -----------------------------------

WATERMARK = make_scene(999, (256, 160)).astype(np.float32)


def watermarked_fog(seed: int, ramp: tuple[float, float], path: Path, alpha: float) -> Path:
    """`fog_ramp` with a semi-transparent watermark (`alpha` of a corner-rich detail's
    contrast) added at the same place, bottom right, as an agency stamps all its pictures."""
    width, height = FRAME
    scene = make_scene(seed, (width, height)).astype(np.float32)
    gradient = np.linspace(ramp[0], ramp[1], width, dtype=np.float32)
    pixels = gradient[None, :, None] + 0.1 * (scene - scene.mean())
    pixels[560:720, 756:1012] += alpha * (WATERMARK - WATERMARK.mean())
    return save_jpeg(np.clip(pixels, 0, 255).astype(np.uint8), path)


@pytest.mark.parametrize("ramp", [(170.0, 70.0), (170.0, 110.0)], ids=["170-70", "170-110"])
def test_different_foggy_scenes_with_one_watermark_are_not_tone_mapped_over(
    tmp_path: Path, ramp: tuple[float, float]
) -> None:
    """Holds since the inlier spread rule (found by the M3-18 audit; ADR-0016 section 1 as
    amended, step 4: ORB support is meant to keep different low-contrast scenes, laid over by
    their gradient alone, out of the tone fallback; any shared overlay gave it hundreds of
    inliers on itself; the inliers must now cover at least `SUPPORT_CELLS` cells of a 3x3 grid
    of the overlap). The subject is
    the M3-12 `fog()` scene (seed 11, ramp 190 to 90) and the candidate another scene (seed
    22) over another ramp, both with the same semi-transparent watermark in the corner.
    Without the watermark ORB finds nothing and the pair stays unaligned (the AC4 attack
    above); with it, ORB lays the pictures over by the watermark alone, the support check
    passed, and the tone map laid the gradients over: `recompressed`."""
    alpha = 0.5
    subject = watermarked_fog(11, (190.0, 90.0), tmp_path / "fog-a.jpg", alpha)
    other = watermarked_fog(22, ramp, tmp_path / "fog-b.jpg", alpha)
    bare_a = watermarked_fog(11, (190.0, 90.0), tmp_path / "bare-a.jpg", 0.0)
    bare_b = watermarked_fog(22, ramp, tmp_path / "bare-b.jpg", 0.0)
    require(pixel_class(bare_a, bare_b)[0] is None, "without the watermark: no pixel class")
    s, c = grey(subject), grey(other)
    geo = align.geometry(s, c)
    require(geo is not None and geo.relation == "same_size", "laid over by size")
    found_orb = align._estimate(s, c)
    require(found_orb is not None and found_orb[1] >= align.MIN_INLIERS, "ORB sees the mark")
    require(before(subject, other) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(subject, other)
    assert found is None, f"two different scenes with one watermark are {found} ({describe(cmp)})"


# --- Second audit of M3-18: the refinement, the clip bound, the trimmed fit, the spread rule ---
#
# After the first audit the area-reduced comparison is refined by an affine ECC (`_refine`,
# bounded by `REFINE_MAX_SHARE`), the tone fit is trimmed (`TONE_FIT_ROUNDS`, `TONE_TRIM`) and
# leaves clipped candidate pixels out, which count as equal where the subject lies beyond the
# mapped clip level (`_mapped`), and ORB support needs inliers in `SUPPORT_CELLS` cells of a 3x3
# grid of the overlap (`_spread`). The attacks below aim at those parts.

# A trimmed fit drops the pixels beyond `TONE_TRIM` robust standard deviations of the median
# residual. That works while an edit is a minority of the pixels: the median absolute deviation
# is then the noise. Near an even split the residuals form two modes, the deviation is half their
# distance, and the window keeps both: the map is a compromise between them, every block differs
# by about half the change, and the median-based block threshold rises over the edit.

FAINT_PASTE = make_scene(778, (229, 172)).astype(np.float64)  # about 5 % of the frame


def half_dodged(source: Path, path: Path, share: float, *, paste: float = 0.0,
                tone: Any = None) -> Path:  # fmt: skip
    """`source` with its left `share` of the frame brightened by 15 levels (a dodge of the
    whole left side), optionally `make_scene(778)` blended in at opacity `paste` over about 5 %
    of the frame on the right side (at (600, 400)), then `tone` applied; JPEG quality 92."""

    def change(x: np.ndarray[Any, Any]) -> Any:
        out = x.copy()
        out[:, : round(FRAME[0] * share)] += 15.0
        if paste:
            box = (slice(400, 572), slice(600, 829))
            out[box] = (1.0 - paste) * out[box] + paste * FAINT_PASTE
        out = np.clip(out, 0, 255)
        return out if tone is None else tone(out)

    return changed(source, path, change)


@pytest.mark.parametrize("tone", ["untoned", "times0.7"])
@pytest.mark.parametrize("share", [0.55, 0.60], ids=["55pc", "60pc"])
def test_a_dodge_over_more_than_half_the_frame_gets_no_whole_class(
    media: MediaFixtures, tmp_path: Path, share: float, tone: str
) -> None:
    """Attack (ADR-0016 section 1 as amended, step 4: the fit is trimmed because "a local edit
    must not pull the map, or after mapping every block differs a little, the median-based
    block threshold rises and the edit is no longer flagged"; M3-18 AC4: no pixel class `main`
    does not reach; accepted flip side: an edited copy whose tones also changed "stays as
    before (mostly unaligned)"). The candidate is `camera.jpg` with the left 55 % or 60 % of the
    frame brightened by 15 levels, its tones otherwise unchanged or times 0.7. The plain
    comparison gives no pixel class (no block flagged, about 27 dB). The tone fit's trimming
    keeps both modes of the residual (the deviation is half their distance), so the map is a
    compromise (gain about 0.94 or 0.89 untoned), each side differs by about 7 levels, nothing is
    flagged and the copy is `recompressed` (about 31 dB): a whole copy, although the same dodge
    over 45 % of the frame is `edited` plain."""
    change = None if tone == "untoned" else TONES["times0.7"]
    path = half_dodged(media.camera, tmp_path / "dodge.jpg", share, tone=change)
    require(before(media.camera, path) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(media.camera, path)
    assert found not in WHOLE, f"a copy dodged over {share:.0%} is {found} ({describe(cmp)})"


def test_a_dodge_over_more_than_half_the_frame_hides_no_faint_paste(
    media: MediaFixtures, tmp_path: Path
) -> None:
    """Attack (as above; ADR-0016 section 1: a pixel class says how the pixels compare; EVIDENCE
    -RULES section 7: `ORIGIN_TRACED` rests on an earliest copy that shows the whole subject).
    The subject is `camera.jpg` with `make_scene(778)` blended in at 30 % opacity over about 5 %
    of the frame, which the plain comparison calls `edited` against the original (one region of
    about 4.4 %); the editor also brightened the left 55 % of the frame by 15 levels. The
    candidate is the unedited original. Plain: no class. The compromise map of the untrimmed
    two-mode fit raises the block threshold over the paste, and the original is `crop` of the
    edited subject (0 regions, about 29.6 dB): the dodge launders the paste."""
    paste_only = half_dodged(media.camera, tmp_path / "paste.jpg", 0.0, paste=0.3)
    require(before(paste_only, media.camera) == "edited", "the paste alone is `edited` plain")
    subject = half_dodged(media.camera, tmp_path / "both.jpg", 0.55, paste=0.3)
    require(before(subject, media.camera) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(subject, media.camera)
    assert found not in WHOLE, f"the original of a pasted subject is {found} ({describe(cmp)})"


def test_a_pasted_subject_is_not_authentic_through_its_original_after_a_half_frame_dodge(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Attack (EVIDENCE-RULES section 7 `ORIGIN_TRACED`, 8.1 step 4; ADR-0016 section 1 as
    amended, step 4). End to end, the subject of the attack above (a faint paste over 5 % of the
    frame, laundered by a dodge over 55 %) and, as the only copy found, its unedited original on
    an agency page with an author, archived the same day. Through the tone fallback the original
    is a whole earliest copy; with the time and place read on two news sites, the pasted picture
    is `AUTHENTIC` through `ORIGIN_TRACED`."""
    subject = half_dodged(media.camera, tmp_path / "pics" / "both.jpg", 0.55, paste=0.3)
    require(before(subject, media.camera) is None, "before M3-18 the original had no pixel class")
    copy = Copy("https://agency-photos.com/flood", "https://agency-photos.com/f.jpg",
                media.camera, page_head='<meta name="author" content="Jane Example">',
                archived="20240517140000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, dataclasses.replace(media, camera=subject), [copy],
                           [("time", TIME), ("place", PLACE)])  # fmt: skip
    timeline = json.loads((run.path / record).read_text(encoding="utf-8"))["result"]
    if timeline["earliest"] is None:  # no whole copy: nothing for ORIGIN_TRACED to rest on
        assert matched(run)[0] not in WHOLE
        return
    add_evidence(run, capsys, target="H:authentic", direction="supports", kind="computed",
                 strength="20", family="firstseen", file=record,
                 pointer="/result/earliest")  # fmt: skip
    for site in ("news-one.com", "news-two.org"):
        page = record_fetched_text(
            run, f"https://{site}/story",
            "The photo was taken on 17 May 2024 at noon in Lausanne by Jane Example.\n",
        )  # fmt: skip
        for claim in ("C1", "C2"):
            add_evidence(run, capsys, target=claim, direction="supports", kind="read",
                         strength="4", file=page,
                         quote="taken on 17 May 2024 at noon in Lausanne")  # fmt: skip
    report = verdict(run, capsys)
    cls = matched(run)[0]
    assert report["verdict"] != "AUTHENTIC", (
        f"a pasted subject is AUTHENTIC: its original is {cls} through the tone fallback, via "
        f"{[g['tag'] for g in report['deciding_gates']]}"
    )


# A clipped candidate pixel counts as equal where the subject lies beyond the mapped clip level.
# Over a blown-out area the comparison then measures nothing: any content brighter than that
# level passes.


def sky_scene() -> np.ndarray[Any, Any]:
    """A scene whose top 300 rows are a bright sky (205 to 225 levels, faint noise) over
    `make_scene(31)` at 45 % contrast (40 to 155 levels), so that brightening it 1.3 or 1.5
    times blows out the sky and clips nothing else."""
    pixels = 40.0 + 0.45 * make_scene(31, FRAME).astype(np.float64)
    rng = np.random.default_rng(5)
    pixels[:300] = 205.0 + np.linspace(0.0, 20.0, 300)[:, None, None]
    pixels[:300] += rng.normal(0.0, 2.0, (300, FRAME[0], 3))
    return np.clip(pixels, 0, 255)


def with_disk(pixels: np.ndarray[Any, Any], value: float) -> np.ndarray[Any, Any]:
    """`pixels` with a disk of `value` (about 5 % of the frame) in the sky, centred at (600,
    150): a fireball or a plume of smoke added to the picture."""
    out = pixels.copy()
    yy, xx = np.mgrid[0 : FRAME[1], 0 : FRAME[0]]
    radius_sq = 0.05 * FRAME[0] * FRAME[1] / np.pi
    out[(xx - 600) ** 2 + (yy - 150) ** 2 <= radius_sq] = value
    return out


def as_jpeg(pixels: np.ndarray[Any, Any], path: Path) -> Path:
    return save_jpeg(np.clip(np.rint(pixels), 0, 255).astype(np.uint8), path)


@pytest.mark.parametrize("factor", [1.3, 1.5], ids=["times1.3", "times1.5"])
def test_a_bright_object_in_a_sky_blown_out_in_a_brighter_copy_is_not_seen(
    tmp_path: Path, factor: float
) -> None:
    """Accepted limit (maintainer, 2026-11-03, second M3-18 audit; ADR-0016 section 1 as amended,
    accepted flip sides): a clipped copy cannot show what lies beyond its clip, so an edit
    hidden there is not seen; pixels cannot tell it from the clipped highlights of a genuine
    high-contrast copy (AC2, contrast 1.3). Pinned so a change shows. The subject is
    `sky_scene()` with a bright disk (250 levels, 5 % of the frame) added to the sky. The
    candidate is the original published 1.3 or 1.5 times brighter, its sky blown out.
    Unbrightened, the original is `edited` against the subject (one region of 5.6 %).
    Brightened, the fitted gain is the inverse (0.76, 0.66), the sky and the disk lie beyond the
    mapped clip level (193, 168) and count as equal, and the original is `recompressed` (0
    regions, 40 to 45 dB)."""
    original = sky_scene()
    subject = as_jpeg(with_disk(original, 250.0), tmp_path / "fireball.jpg")
    plain_copy = as_jpeg(original, tmp_path / "original.jpg")
    require(before(subject, plain_copy) == "edited", "the original is `edited` unbrightened")
    brighter = as_jpeg(original * factor, tmp_path / "brighter.jpg")
    require(before(subject, brighter) is None, "no pixel class before M3-18")
    require(pixel_class(plain_copy, brighter)[0] == "recompressed",
            "the brighter copy is `recompressed` against the original itself")  # fmt: skip
    found, cmp = pixel_class(subject, brighter)
    assert found == "recompressed", describe(cmp)


def test_a_dark_object_in_a_blown_out_sky_is_still_flagged(tmp_path: Path) -> None:
    """Holds (ADR-0016 section 1 as amended, step 4: a blown-out pixel bounds the original's
    value from below only). The same scene with a dark disk (120 levels) in the sky, against the
    original 1.5 times brighter: the subject lies under the mapped clip level there, the disk is
    one flagged region, the tone fallback's `edited` is not used, and the pair gets no class."""
    original = sky_scene()
    subject = as_jpeg(with_disk(original, 120.0), tmp_path / "plume.jpg")
    brighter = as_jpeg(original * 1.5, tmp_path / "brighter.jpg")
    found, cmp = pixel_class(subject, brighter)
    assert found is None, describe(cmp)


# The affine ECC refinement of the area-reduced comparison has six degrees of freedom, so it can
# also absorb an aspect change or a shear of the subject that the similarity of step 1 cannot.


def squeezed_pair(camera: Path, tmp: Path, sx: float) -> tuple[Path, Path]:
    """The AC1 pair (`resampled_pair`, factor 5, blur 3, quality 90) with the subject's width
    scaled by `sx` before it is saved: a small copy squeezed or stretched sideways."""
    _, big = resampled_pair(camera, tmp)
    with Image.open(big) as img:
        large = img.convert("RGB")
    w, h = large.size
    crop = large.crop((w // 10, h // 10, w - w // 10, h - h // 8))
    size = (round(crop.width / 5 * sx), round(crop.height / 5))
    subject = tmp / f"squeezed-{sx}.jpg"
    crop.resize(size, Image.Resampling.LANCZOS).save(subject, "JPEG", quality=90)
    return subject, big


@pytest.mark.parametrize("sx", [0.97, 0.98], ids=["3pc", "2pc"])
def test_a_squeezed_subject_is_not_a_crop_of_its_much_larger_original(
    media: MediaFixtures, tmp_path: Path, sx: float
) -> None:
    """Holds since the refinement's anisotropy is bounded by `ASPECT_TOLERANCE` (found by the
    second M3-18 audit). The AC1 subject squeezed sideways by 3 % or 2 % (as a slimming filter
    does) against the unedited 4096 px original. Plain: no class (7 to 9 regions). The affine
    ECC took up the squeeze and the original was `crop` of the squeezed subject (0 regions,
    about 52 dB); a refinement that changes the proportions by more than 1 % is now dropped."""
    subject, big = squeezed_pair(media.camera, tmp_path, sx)
    require(before(subject, big) is None, "no pixel class before M3-18")
    pair = align.align_pair(grey(subject), grey(big))
    require(pair is not None and pair[0].relation == "similarity", "laid over by a similarity")
    assert pair is not None
    require(pair[0].scale < align.AREA_SCALE_MAX, "the area fallback applies")
    found = align.pixel_class(*pair)
    assert found not in WHOLE, f"a squeezed subject's original is {found} ({describe(pair[1])})"


@pytest.mark.parametrize("shift", [3, 8], ids=["3px", "8px"])
def test_a_shifted_region_of_a_small_subject_is_not_refined_away(
    media: MediaFixtures, tmp_path: Path, shift: int
) -> None:
    """Holds (ADR-0016 section 1 as amended, step 3; accepted flip side: an edited copy that is
    also much larger stays as before). The AC1 subject with a quarter of its frame moved right by
    3 or 8 pixels (a moved person or object), against the unedited 4096 px original. A global
    affine cannot lay both the moved region and the rest over; the pair gets no class."""
    small, big = resampled_pair(media.camera, tmp_path / "pair")
    with Image.open(small) as img:
        pixels = np.asarray(img.convert("RGB")).copy()
    height, width = pixels.shape[:2]
    y0, x0, h, w = 100, 150, height // 2, width // 2
    pixels[y0 : y0 + h, x0 + shift : x0 + shift + w] = pixels[y0 : y0 + h, x0 : x0 + w].copy()
    subject = tmp_path / "moved.jpg"
    Image.fromarray(pixels, "RGB").save(subject, "JPEG", quality=90)
    require(before(subject, big) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(subject, big)
    assert found is None, describe(cmp)


# The spread rule counts cells of a 3x3 grid that hold ORB inliers. A shared overlay that reaches
# four cells by itself (an agency's logo in each corner, a TV channel's logo and news ticker)
# fills them without one shared feature of the scenes.

CORNER_LOGO = make_scene(999, (160, 100)).astype(np.float32)
TICKER = make_scene(4242, (FRAME[0], 90)).astype(np.float32)


def overlay(kind: str, alpha: float = 0.5) -> np.ndarray[Any, Any]:
    """A semi-transparent overlay (`alpha` of a corner-rich detail's contrast), the same on
    every picture of one publisher: `corners`, a logo in each corner; `tv`, a logo top left and a
    ticker over the full width near the bottom."""
    out = np.zeros((FRAME[1], FRAME[0], 3), dtype=np.float32)
    logo = alpha * (CORNER_LOGO - CORNER_LOGO.mean())
    places = [(24, 24), (840, 24), (24, 644), (840, 644)] if kind == "corners" else [(24, 24)]
    for x, y in places:
        out[y : y + 100, x : x + 160] += logo
    if kind == "tv":
        out[660:750, :] += alpha * (TICKER - TICKER.mean())
    return out


def overlaid_fog(seed: int, ramp: tuple[float, float], path: Path, kind: str | None) -> Path:
    """`fog_ramp` with the overlay `kind` added (None: none)."""
    width, height = FRAME
    scene = make_scene(seed, (width, height)).astype(np.float32)
    gradient = np.linspace(ramp[0], ramp[1], width, dtype=np.float32)
    pixels = gradient[None, :, None] + 0.1 * (scene - scene.mean())
    if kind is not None:
        pixels += overlay(kind)
    return save_jpeg(np.clip(pixels, 0, 255).astype(np.uint8), path)


@pytest.mark.parametrize("ramp", [(170.0, 70.0), (220.0, 60.0)], ids=["170-70", "220-60"])
@pytest.mark.parametrize("kind", ["corners", "tv"])
def test_different_foggy_scenes_with_one_publishers_frame_overlay_are_not_tone_mapped_over(
    tmp_path: Path, kind: str, ramp: tuple[float, float]
) -> None:
    """Holds since the inner-area rule (found by the second M3-18 audit; maintainer, 2026-11-03):
    ORB's inliers must also cover `SUPPORT_INNER_CELLS` cells of the overlap without its outer
    `SUPPORT_INNER_BAND`. The subject is the M3-12 `fog()` scene (seed 11, ramp 190 to 90), the
    candidate another scene (seed 22) over another ramp, both with the same semi-transparent
    overlay: four corner logos, or a logo top left and a ticker along the bottom. Without the
    overlay the pair gets no class; with it, ORB's inliers (about 250 to 470) lie on the overlay
    in 4 cells, which passed the 4-cell rule, and the tone map laid the gradients over:
    `recompressed` (about 34.5 dB), so either scene could be the other's earlier copy
    (`EARLIER_COPY`). Inside the band they reach 0 or 1 cell."""
    subject = overlaid_fog(11, (190.0, 90.0), tmp_path / "fog-a.jpg", kind)
    other = overlaid_fog(22, ramp, tmp_path / "fog-b.jpg", kind)
    bare_a = overlaid_fog(11, (190.0, 90.0), tmp_path / "bare-a.jpg", None)
    bare_b = overlaid_fog(22, ramp, tmp_path / "bare-b.jpg", None)
    require(pixel_class(bare_a, bare_b)[0] is None, "without the overlay: no pixel class")
    require(before(subject, other) is None, "no pixel class before M3-18")
    found, cmp = pixel_class(subject, other)
    assert found is None, f"two different scenes with one overlay are {found} ({describe(cmp)})"
