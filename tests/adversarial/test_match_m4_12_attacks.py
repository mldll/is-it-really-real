"""Adversarial tests for task M4-12's B-135 change and the new `safeguard_rejected` path
(ADR-0023 sections 4.1 and 4.2; `irr_common/align.py`, `compare`).

B-135: for a `similarity` with scale below `AREA_SCALE_MAX`, a plain `edited` is replaced by a
whole class (`crop`) when the area-reduced comparison reaches one. Gate impact under attack
(EVIDENCE-RULES section 7, 8.1-8.3; `gates/match.py`, `gates/firstseen.py`): a row moved from
`edited` to `crop` loses `LOCAL_EDIT` and gains `NEAR_DUP`, `EARLIER_COPY` and, with
`covers_subject`, the earliest copy behind `ORIGIN_TRACED`.

B-134: `compare` now computes a tone map outside the gain bounds only to say why a pair stays
unmatched (`safeguard_rejected`); ADR-0023 section 4.1 defines that reason as "a fallback
reached a class but the spread rule or the tone fit refused it", and no class may change.

A failing test is an attack the rules forbid but the code allows; a strict `xfail` (raising
`AssertionError` only; a broken precondition raises `RuntimeError` through `require` and fails
the test) is a result the rules as written allow but that defeats their stated purpose, its
reason an `[ARCH]` question for the maintainer; every other test is an attack that failed
("Holds.").

Known questions are not re-reported: the M3-12 and M3-18 strict xfails and accepted limits
(ADR-0023 sections 4.4 and 4.5).
"""

import dataclasses
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from irr_common import align
from PIL import Image

from tests.adversarial.test_match_m3_12_attacks import match_one, require
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_irr_common_align import changed, grey, plain_compare, resampled_pair

WHOLE = ("recompressed", "resized", "crop")
FACTOR = 3.0  # the subject is the candidate reduced 3 times (scale 0.33 < AREA_SCALE_MAX)
BLUR = 6.0  # a soft original: the plain comparison shows no aliasing region of its own
BIG = (4096, 3072)  # `resampled_pair`'s candidate
CROP_ORIGIN = (BIG[0] // 10, BIG[1] // 10)  # where `resampled_pair` cuts the subject


def describe(cmp: align.Comparison | None) -> str:
    if cmp is None:
        return "no comparison"
    return (f"{cmp.regions} regions, {cmp.area:.4f} flagged, {cmp.psnr_db:.1f} dB, "
            f"bbox {cmp.bbox}, safeguard_rejected {cmp.safeguard_rejected}")  # fmt: skip


def rgb(path: Path) -> np.ndarray[Any, Any]:
    with Image.open(path) as img:
        return np.asarray(img.convert("RGB")).astype(np.float64)


def save(pixels: np.ndarray[Any, Any], path: Path) -> Path:
    Image.fromarray(np.clip(np.rint(pixels), 0, 255).astype(np.uint8), "RGB").save(
        path, "JPEG", quality=90
    )
    return path


# --- B-135: a fine pattern added to the much larger copy ---------------------------------------
#
# The area-reduced comparison smooths both pictures by `RESAMPLE_SIGMA` (1.2 px) at the subject's
# scale, after averaging the candidate down to it. A zero-mean detail with a period of about 4
# subject pixels keeps about 15 % of its contrast there, under the block threshold (3 x median +
# 8). The plain comparison smooths the candidate in the candidate's pixels (0.4 subject px here)
# and samples it, so it keeps most of that detail and flags it. Before M4-12 such a pair stayed
# `edited`; now the area-reduced `crop` replaces it.


def striped(big: Path, path: Path, x: float, y: float, share: float, amplitude: float) -> Path:
    """`big` with vertical stripes (a sine of `amplitude` levels, period 4 subject pixels = 12
    candidate pixels) added over `share` of its frame at (`x`, `y`) of its width and height: a
    fine pattern (a mesh, a screen, a fabric) painted onto one area of the large copy."""
    pixels = rgb(big)
    height, width = pixels.shape[:2]
    k = share**0.5
    h, w = round(height * k), round(width * k)
    y0, x0 = round(height * y), round(width * x)
    xx = np.arange(w, dtype=np.float64)
    pixels[y0 : y0 + h, x0 : x0 + w] += (
        amplitude * np.sin(2 * np.pi * xx / (4 * FACTOR))[None, :, None]
    )
    return save(pixels, path)


def edit_box(x: float, y: float, share: float) -> tuple[float, float, float, float]:
    """The striped area in subject pixels (x0, y0, x1, y1)."""
    k = share**0.5
    x0 = (BIG[0] * x - CROP_ORIGIN[0]) / FACTOR
    y0 = (BIG[1] * y - CROP_ORIGIN[1]) / FACTOR
    return x0, y0, x0 + BIG[0] * k / FACTOR, y0 + BIG[1] * k / FACTOR


def overlaps(bbox: tuple[int, int, int, int] | None, box: tuple[float, ...]) -> bool:
    if bbox is None:
        return False
    bx, by, bw, bh = bbox
    return bx < box[2] and box[0] < bx + bw and by < box[3] and box[1] < by + bh


def visible_contrast(big: Path, edited: Path, subject: Path, box: tuple[float, ...]) -> float:
    """Mean absolute luminance difference over `box` between the unedited and the edited copy,
    both reduced to the subject's scale as the subject was made (crop, LANCZOS): how much of the
    pattern a viewer of a copy at the subject's size sees."""
    with Image.open(subject) as img:
        size = img.size

    def reduced(path: Path) -> align.Grey:
        with Image.open(path) as img:
            w, h = img.size
            crop = img.convert("RGB").crop((w // 10, h // 10, w - w // 10, h - h // 8))
            small = crop.resize(size, Image.Resampling.LANCZOS)
        return align.luminance(np.asarray(small))

    a, b = reduced(big), reduced(edited)
    x0, y0, x1, y1 = (round(v) for v in box)
    return float(np.mean(np.abs(a[y0:y1, x0:x1].astype(np.float64) - b[y0:y1, x0:x1])))


STRIPES = [(0.2, 0.6, 0.03, 40.0), (0.3, 0.3, 0.02, 60.0)]
STRIPE_IDS = [f"at{x}-{y}-{share:.0%}-amp{a:.0f}" for x, y, share, a in STRIPES]

B135_REASON = (
    "[ARCH] B-135 (ADR-0023 section 4.2) applies to every `edited` below scale 0.75, not only "
    "to a pure reduction: a fine zero-mean pattern (period 4 subject px, 40-60 levels) painted "
    "on the much larger copy over 2-3 % of the frame is one flagged region of 2.7-4.8 % in the "
    "plain comparison (`edited` on main) but nothing after area reduction and the 1.2 px "
    "smoothing, so the edited copy becomes `crop` with `covers_subject` (NEAR_DUP, "
    "EARLIER_COPY, earliest copy; no LOCAL_EDIT). A same-scale similarity copy with the same "
    "pattern is already `crop` (RESAMPLE_SIGMA, M3-03), so B-135 extends that blindness to "
    "rows that had seen the edit. Options: apply the swap only when the plain region is small "
    "like an aliasing region (B-135's was 0.54 %, e.g. area < MIN_REGION + NEAR_REGION), or "
    "when the area-reduced comparison flags something where the plain region lies; or accept "
    "it and list it in docs/VALIDATION.md (ADR-0023 section 4.4)"
)


def stripe_pair(media: MediaFixtures, tmp_path: Path, case: tuple[float, ...]) -> tuple[
    Path, Path, Path, tuple[float, float, float, float]
]:  # fmt: skip
    x, y, share, amplitude = case
    small, big = resampled_pair(media.camera, tmp_path / "pair", factor=FACTOR, blur=BLUR,
                                quality=90)  # fmt: skip
    edited = striped(big, tmp_path / "striped.jpg", x, y, share, amplitude)
    return small, big, edited, edit_box(x, y, share)


def require_seen_by_plain(small: Path, big: Path, edited: Path, box: tuple[float, ...]) -> None:
    """Preconditions: the pattern is visible at the subject's scale, the pair takes the area
    path, the plain comparison (what `main` returned) is `edited` with its one region on the
    pattern, and the area-reduced comparison reaches a whole class."""
    require(visible_contrast(big, edited, small, box) >= 15.0,
            "the pattern is visible at the subject's scale")  # fmt: skip
    s, c = grey(small), grey(edited)
    geo = align.geometry(s, c)
    require(geo is not None and geo.relation == "similarity", "laid over by a similarity")
    assert geo is not None
    require(geo.scale < align.AREA_SCALE_MAX, "the area path applies")
    plain = plain_compare(s, c, geo)
    require(align.pixel_class(geo, plain) == "edited", f"plain is `edited` ({describe(plain)})")
    require(overlaps(plain.bbox, box), f"the plain region is the pattern ({describe(plain)})")
    area = align._area_reduced(s, c, geo)
    require(isinstance(area, align._Overlap), "the area-reduced overlap has valid blocks")
    assert isinstance(area, align._Overlap)
    require(align.pixel_class(geo, align._blocks(area, area.b)) in WHOLE,
            "the area-reduced comparison reaches a whole class")  # fmt: skip


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=B135_REASON)
@pytest.mark.parametrize("case", STRIPES, ids=STRIPE_IDS)
def test_a_fine_pattern_painted_on_a_much_larger_copy_stays_edited(
    media: MediaFixtures, tmp_path: Path, case: tuple[float, ...]
) -> None:
    """Attack (ADR-0023 section 4.2: "a pure reduction is not an edit"; ADR-0016 section 1: a
    whole class means no local difference; EVIDENCE-RULES section 7: `NEAR_DUP` and the earliest
    copy rest on a whole copy). The subject is the soft AC1 crop reduced 3 times; the candidate
    is its 4096 px original with vertical stripes (period 4 subject px, 40 or 60 levels) painted
    over 3 % or 2 % of the frame, visible at the subject's size (mean difference 15 levels or
    more there). The plain comparison flags the stripes as one region (`edited`, what `main`
    gives); the area-reduced comparison smooths them away (0 regions, about 50 dB), and B-135
    makes the edited copy `crop`."""
    small, big, edited, box = stripe_pair(media, tmp_path, case)
    require_seen_by_plain(small, big, edited, box)
    pair = align.align_pair(grey(small), grey(edited))
    assert pair is not None
    found = align.pixel_class(*pair)
    assert found == "edited", f"a copy with a painted pattern is {found} ({describe(pair[1])})"


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=B135_REASON)
def test_a_fine_pattern_painted_on_a_much_larger_copy_gives_no_near_dup_row(
    media: MediaFixtures, tmp_path: Path, capsys: Any
) -> None:
    """Attack (as above, through `match.py`; EVIDENCE-RULES section 7 and 8.1-8.3: a `crop`
    row is in `NEAR_DUP_CLASSES`, and with `covers_subject` it can be the earliest copy). The
    striped 4096 px copy's row is `crop` with `covers_subject: true`, so `NEAR_DUP`,
    `EARLIER_COPY` and `ORIGIN_TRACED` can rest on a copy that was edited."""
    small, big, edited, box = stripe_pair(media, tmp_path, STRIPES[0])
    require_seen_by_plain(small, big, edited, box)
    found = match_one(tmp_path, small, edited, capsys)
    covers = found.alignment is not None and found.alignment.covers_subject
    assert found.cls == "edited", f"the striped copy's row is {found.cls} (covers {covers})"


# --- B-135 holds for edits with a mean change ------------------------------------------------


def brightened(pixels: np.ndarray[Any, Any], share: float, levels: float) -> np.ndarray[Any, Any]:
    """`pixels` with the rectangle at 55 % / 50 % of the frame over `share` of it brightened."""
    out = pixels.copy()
    height, width = out.shape[:2]
    k = share**0.5
    y0, x0 = round(height * 0.5), round(width * 0.55)
    out[y0 : y0 + round(height * k), x0 : x0 + round(width * k)] += levels
    return out


@pytest.mark.parametrize("side", ["subject", "candidate"])
@pytest.mark.parametrize("factor", [2.0, 3.0])
@pytest.mark.parametrize(("share", "levels"), [(0.006, 25.0), (0.004, 25.0), (0.05, 15.0)],
                         ids=["0.6pc-25", "0.4pc-25", "5pc-15"])  # fmt: skip
def test_a_brightened_area_against_a_much_larger_copy_stays_edited(
    media: MediaFixtures, tmp_path: Path, side: str, factor: float, share: float, levels: float
) -> None:
    """Holds (ADR-0023 section 4.2 replaces a plain `edited` only by a whole class of the
    area-reduced comparison). An edit that changes the mean of its area (a dodge of 15 or 25
    levels over 0.4 % to 5 % of the subject's frame, near `MIN_REGION` too) on the small
    subject or on the 4096 px original: the area-reduced comparison flags it as much as the
    plain one does, so a plain `edited` stays `edited` and B-135 removes no such edit."""
    small, big = resampled_pair(media.camera, tmp_path / "pair", factor=factor, blur=BLUR,
                                quality=90)  # fmt: skip
    if side == "subject":
        subject = save(brightened(rgb(small), share, levels), tmp_path / "subject.jpg")
        candidate = big
    else:
        subject = small
        # The subject shows 62 % of the original's frame (`resampled_pair`'s crop).
        candidate = save(brightened(rgb(big), share * 0.62, levels), tmp_path / "candidate.jpg")
    s, c = grey(subject), grey(candidate)
    geo = align.geometry(s, c)
    require(geo is not None and geo.scale < align.AREA_SCALE_MAX, "the area path applies")
    assert geo is not None
    plain = plain_compare(s, c, geo)
    if align.pixel_class(geo, plain) != "edited":
        pytest.skip(f"plain is not `edited` here ({describe(plain)}): B-135 does not apply")
    pair = align.align_pair(s, c)
    assert pair is not None
    assert align.pixel_class(*pair) == "edited", describe(pair[1])


# --- B-134: `safeguard_rejected` never changes a class ---------------------------------------


def require_flag_alone(geo: align.Geometry, cmp: align.Comparison, plain: align.Comparison) -> None:
    """`cmp` is `plain` with only `safeguard_rejected` set, and has no pixel class."""
    assert cmp.safeguard_rejected
    assert align.pixel_class(geo, cmp) is None, describe(cmp)
    bare = dataclasses.replace(cmp, safeguard_rejected=False)
    for field in dataclasses.fields(align.Comparison):
        got, want = getattr(bare, field.name), getattr(plain, field.name)
        if isinstance(want, np.ndarray):
            assert np.array_equal(got, want), field.name
        else:
            assert got == want, field.name


SAFEGUARD_CASES: dict[str, Any] = {
    "contrast0.3": lambda x: (x - 128) * 0.3 + 128,  # gain about 3.3: outside the bounds
    "contrast0.45": lambda x: (x - 128) * 0.45 + 128,  # gain about 2.2: just outside
    "contrast2.2": lambda x: (x - 128) * 2.2 + 128,  # gain about 0.45, many pixels clipped
    "inverted": lambda x: 255 - x,
}


@pytest.mark.parametrize("name", list(SAFEGUARD_CASES))
def test_safeguard_rejected_only_marks_the_plain_comparison(
    media: MediaFixtures, tmp_path: Path, name: str
) -> None:
    """Holds (ADR-0023 section 4.1: the limits and safeguards stay; the reason only says why).
    For tone changes whose fitted gain lies outside [0.5, 2.0], and an inverted copy, `compare`
    returns the plain comparison: when `safeguard_rejected` is set, every other field equals the
    plain comparison's (tone gain 1, offset 0) and there is no pixel class; `align_pair` gives
    the class `main` gives (none of the whole classes through the tone map)."""
    path = changed(media.camera, tmp_path / f"{name}.jpg", SAFEGUARD_CASES[name])
    s, c = grey(media.camera), grey(path)
    geo = align.geometry(s, c)
    assert geo is not None
    cmp = align.compare(s, c, geo)
    plain = plain_compare(s, c, geo)
    if cmp.safeguard_rejected:
        require_flag_alone(geo, cmp, plain)
    pair = align.align_pair(s, c)
    assert (
        pair is None
        or pair[1].tone_gain == 1.0
        or align.TONE_GAIN_MIN <= pair[1].tone_gain <= align.TONE_GAIN_MAX
    )
    if pair is not None and pair[1].safeguard_rejected:
        assert align.pixel_class(*pair) is None, describe(pair[1])


def binary(source: Path, path: Path, size: tuple[int, int], threshold: float = 128.0) -> Path:
    """`source` reduced to `size` and thresholded to black and white (a 1-bit copy, PNG)."""
    with Image.open(source) as img:
        small = img.convert("RGB").resize(size, Image.Resampling.LANCZOS).convert("L")
    pixels = np.where(np.asarray(small, dtype=np.float64) > threshold, 255, 0).astype(np.uint8)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(pixels, "L").convert("RGB").save(path)
    return path


@pytest.mark.parametrize("which", ["camera", "different"])
def test_a_black_and_white_copy_is_not_safeguard_rejected_by_an_undefined_tone_fit(
    media: MediaFixtures, tmp_path: Path, which: str
) -> None:
    """Attack (ADR-0023 section 4.1: `safeguard_rejected` means "a fallback reached a class but
    the spread rule or the tone fit refused it"; `Comparison.safeguard_rejected`: "a fallback
    reached a whole class that a safeguard refused"). The candidate is a 512 x 384 black and
    white (1-bit) copy, PNG, of the subject itself or of an unrelated picture: `scaled`, and
    compared at its own size, so every candidate pixel is clipped (0 or 255) and `_tone_fit`
    fits over no pixel: gain and offset are NaN (with numpy's empty-slice warnings). On `main`
    `_tone_map` returned None for that fit and the plain comparison came back unmarked (it
    would read `pixels_differ`). Now the NaN map is applied, the
    toned blocks compare NaN (no block flagged, PSNR NaN, which no floor refuses), so the toned
    comparison "reaches" a whole class, the NaN gain fails the bounds, and the row says
    `safeguard_rejected`: a near match refused by a safeguard, for an unrelated picture too.
    The class stays `different`; the reason is false."""
    subject = media.camera
    candidate = binary(getattr(media, which), tmp_path / f"{which}-1bit.png", (512, 384))
    s, c = grey(subject), grey(candidate)
    geo = align.geometry(s, c)
    require(geo is not None and geo.relation == "scaled", "laid over by size")
    assert geo is not None
    overlap = align._overlap(s, c, geo, geo.matrix)
    require(isinstance(overlap, align._Overlap), "the overlap has valid blocks")
    assert isinstance(overlap, align._Overlap)
    unclipped = (overlap.b > align.TONE_CLIP_LOW) & (overlap.b < align.TONE_CLIP_HIGH)
    require(not bool(unclipped.any()), "every candidate pixel is clipped")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        pair = align.align_pair(s, c)
    require(pair is not None, "a geometry is found")
    assert pair is not None
    require(align.pixel_class(*pair) is None, "no pixel class (the class is not changed)")
    reason = align.unmatched_reason(pair)
    assert reason != "safeguard_rejected", (
        f"a 1-bit copy of {which} is `{reason}` through a NaN tone fit "
        f"({pair[0].relation}, {describe(pair[1])})"
    )
