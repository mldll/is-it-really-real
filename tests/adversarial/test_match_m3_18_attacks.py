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
