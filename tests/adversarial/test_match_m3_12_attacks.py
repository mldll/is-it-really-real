"""Adversarial tests for task M3-12: `align_pair` tries a candidate that does not lay over the
subject again, turned upright when ORB finds it turned by a quarter turn, then mirrored left
to right (ADR-0016 section 1 as amended on 2026-11-02; `irr_common/align.py`, `match.py`).

Gate impact under attack (EVIDENCE-RULES section 7, 8.1-8.3, I7): turned and mirrored copies now
get near-duplicate classes or `edited`, so `NEAR_DUP`, `EARLIER_COPY` (`OUT_OF_CONTEXT`),
`LOCAL_EDIT` (`MANIPULATED`) and the earliest copy (`ORIGIN_TRACED`, `AUTHENTIC`) can rest on
them. The amendment's own rules: an attempt is used only when it lays the pictures over each
other; the candidate is then measured turned and mirrored back, so it gets the class of its
upright copy; "an orientation change is not a local difference: it never gives `edited` by
itself"; the record says how the copy was turned (`quarter_turns` 0-3, `mirrored`).

Each docstring names the rule under attack. A failing test is an attack the rules forbid but the
code allows; a strict `xfail` (raising `AssertionError` only; a broken precondition raises
`RuntimeError` and fails the test) is one the rules as written allow but that defeats their
stated purpose, and its reason names it as an `[ARCH]` question for the maintainer; every other
test is an attack that failed ("Holds.").

Known questions are not re-reported: B-096 to B-102 (joins, groups, keyframe links, the earliest
copy's dependence on the agent's fetch outputs, ties, lookups that failed).

Pictures are synthetic (`tests/fixtures/make_fixtures.make_scene`); match records are written by
`match.py` itself, firstseen records by `firstseen.py` against a fake Wayback CDX server, boards
through `board.py` (`tests/test_provenance_end_to_end.pipeline`). No ledger line is forged.
"""

import dataclasses
import json
from pathlib import Path
from typing import Any

import intake
import numpy as np
import pytest
from irr_common import align
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import record_fetched_text, requires_tool
from tests.fixtures.make_fixtures import MediaFixtures, make_scene
from tests.test_match import by_name, fetch_output, image_item, result_of
from tests.test_match import cli as match_cli
from tests.test_match import make_run as make_match_run
from tests.test_match import run_match as run_match_cli
from tests.test_provenance_end_to_end import PLACE, TIME, Copy, pipeline, verdict
from tests.test_provenance_end_to_end import add as add_evidence

ORIENTATIONS = [(q, m) for m in (False, True) for q in range(4)]
ORIENTATION_IDS = [f"turns{q}-{'mirrored' if m else 'plain'}" for q, m in ORIENTATIONS]

Pixels = np.ndarray[Any, np.dtype[np.uint8]]


def require(condition: bool, message: str) -> None:
    """A precondition of an attack: a RuntimeError, so a strict xfail cannot hide it."""
    if not condition:
        raise RuntimeError(f"precondition broken: {message}")


def oriented(pixels: Pixels, quarter_turns: int, mirrored: bool) -> Pixels:
    """`pixels` turned counter-clockwise by `quarter_turns`, then mirrored left to right (the
    order `Alignment.quarter_turns` and `Alignment.mirrored` describe)."""
    out = np.rot90(pixels, quarter_turns)
    return np.ascontiguousarray(out[:, ::-1] if mirrored else out)


def save_jpeg(pixels: Pixels, path: Path, quality: int = 92) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.ascontiguousarray(pixels), "RGB").save(path, "JPEG", quality=quality)
    return path


def decode(path: Path) -> Pixels:
    with Image.open(path) as img:
        return np.asarray(img.convert("RGB"), dtype=np.uint8)


def grey_of(path: Path) -> align.Grey:
    return align.luminance(decode(path))


DETAIL = make_scene(999, (256, 256))[:128, :128]  # an asymmetric detail (corner-rich shapes)


def reflection(path: Path) -> Path:
    """A scene mirrored in calm water: symmetric top to bottom, with one asymmetric detail (a
    boat) on the waterline, rows 320-448 of 768. Not symmetric left to right."""
    top = make_scene(4321, (1024, 384))
    pixels = np.concatenate([top, top[::-1]], axis=0)
    pixels[320:448, 448:576] = DETAIL
    return save_jpeg(pixels, path)


def facade(path: Path) -> Path:
    """A building front: symmetric left to right, with one asymmetric detail (a sign) on the
    middle line, columns 448-576 of 1024."""
    left = make_scene(4321, (512, 768))
    pixels = np.concatenate([left, left[:, ::-1]], axis=1)
    pixels[320:448, 448:576] = DETAIL
    return save_jpeg(pixels, path)


def fog(seed: int, path: Path, *, sun_left: bool) -> Path:
    """A different scene for each seed, seen through fog: 10 % of its contrast over a bright
    gradient towards the sun."""
    width, height = 1024, 768
    scene = make_scene(seed, (width, height)).astype(np.float32)
    ramp = np.linspace(190, 90, width, dtype=np.float32)
    ramp = ramp if sun_left else ramp[::-1]
    pixels = ramp[None, :, None] + 0.1 * (scene - scene.mean())
    return save_jpeg(np.clip(pixels, 0, 255).astype(np.uint8), path)


def mirror_of(source: Path, path: Path, quality: int = 92) -> Path:
    return save_jpeg(decode(source)[:, ::-1], path, quality)


def only_candidate(run: RunDir, record: str) -> dict[str, Any]:
    doc = json.loads((run.path / record).read_text(encoding="utf-8"))
    (candidate,) = doc["result"]["candidates"]
    found: dict[str, Any] = candidate
    return found


def matched(run: RunDir) -> tuple[str, int, bool]:
    """Class, `quarter_turns` and `mirrored` of the only candidate of the run's match record
    (a firstseen candidate carries the class, not the alignment)."""
    (path,) = run.path.glob("match/match-*.json")
    candidate = only_candidate(run, run.relative(path))
    alignment = candidate["alignment"] or {}
    return candidate["class"], alignment.get("quarter_turns", 0), alignment.get("mirrored", False)


def match_one(tmp_path: Path, subject: Path, candidate: Path, capsys: Any) -> Any:
    """`match.py` on one candidate image; its `MatchCandidate`."""
    run = make_match_run(tmp_path, subject, capsys)
    rel = fetch_output(run, [image_item(run, candidate, name="candidate.jpg")])
    return by_name(result_of(run_match_cli(run, capsys, rel)))["candidate.jpg"]


# --- An orientation change alone gives `edited` ------------------------------------------------


def test_a_pure_mirror_of_a_reflection_is_classed_as_its_upright_copy(
    tmp_path: Path, capsys: Any
) -> None:
    """Attack (ADR-0016 section 1 as amended: the candidate is measured mirrored back and gets
    the class of its upright copy; "an orientation change is not a local difference: it never
    gives `edited` by itself"). The subject is a scene symmetric top to bottom (a reflection in
    water) with a boat on the waterline; the candidate is the same picture mirrored left to
    right, nothing else changed. As it is, it does not lay over the subject, so the retries
    run. Turned by 180 degrees it is the subject flipped top to bottom, which differs only where
    the boat is (one region, 1.8 %), and that attempt comes first and lays over: `align_pair`
    takes the first attempt that lays over, not one without a local difference, so the pure
    mirror is `edited` (quarter_turns 2, mirrored false). Mirrored back it is the subject itself
    (`recompressed`, mirrored true)."""
    subject = reflection(tmp_path / "pics" / "reflection.jpg")
    candidate = mirror_of(subject, tmp_path / "pics" / "reflection-mirrored.jpg")
    found = match_one(tmp_path, subject, candidate, capsys)
    assert found.alignment is not None
    assert (found.cls, found.alignment.mirrored) == ("recompressed", True), (
        f"a pure mirror is {found.cls} (quarter_turns {found.alignment.quarter_turns}, "
        f"mirrored {found.alignment.mirrored})"
    )


def test_a_pure_mirror_archived_first_does_not_make_the_subject_manipulated(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Attack (EVIDENCE-RULES 8.1 step 3 and the `LOCAL_EDIT` row: an edited variant archived
    before any unedited copy says the subject is the later, edited one; ADR-0016 section 1 as
    amended: an orientation change never gives `edited` by itself). The only copy found is the
    unedited subject mirrored left to right, archived in 2015 (the reflection of the test
    above). `match.py` classes it `edited`, `firstseen.py` dates it and its candidate gets
    `LOCAL_EDIT`, so one `computed` item makes the untouched subject `MANIPULATED`."""
    subject = reflection(tmp_path / "pics" / "reflection.jpg")
    mirror = mirror_of(subject, tmp_path / "pics" / "reflection-mirrored.jpg")
    copy = Copy("https://lake-photos.com/2015/boat", "https://lake-photos.com/boat.jpg", mirror,
                archived="20150301120000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, dataclasses.replace(media, camera=subject), [copy])
    add_evidence(run, capsys, target="H:manipulated", direction="supports", kind="computed",
                 strength="20", family="firstseen", file=record,
                 pointer="/result/candidates/0")  # fmt: skip
    report = verdict(run, capsys)
    cls, turns, mirrored = matched(run)
    assert report["verdict"] != "MANIPULATED", (
        f"a pure mirror ({cls}, quarter_turns {turns}, mirrored {mirrored}) made the subject "
        f"{report['verdict']} through {[g['tag'] for g in report['deciding_gates']]}"
    )


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] B-137: "
    "question for the maintainer (ADR-0016 section 1 as amended, M3-12 "
    "decisions): the amendment says an orientation change never gives `edited` by itself, but "
    "M3-12 keeps every pair that lays over as it is unchanged, so the retries never run for "
    "it; a picture symmetric left to right with one detail on the middle line (a sign on a "
    "facade) and its pure mirror differ in that detail only, which lays over as one local "
    "difference: `edited`, and LOCAL_EDIT once that copy is archived first. Pixels cannot tell "
    "'mirrored' from 'that region edited' here; decide which reading wins (e.g. when a "
    "direct attempt has a local difference, also try the retries and prefer an attempt "
    "without one, or give no aligned class when two readings disagree)",
)
def test_a_pure_mirror_of_a_symmetric_facade_is_not_edited(tmp_path: Path, capsys: Any) -> None:
    """Attack (ADR-0016 section 1 as amended: an orientation change never gives `edited` by
    itself): the candidate is the facade mirrored left to right, nothing else changed. As it is
    it lays over the subject with one flagged region (the sign), so `align_pair` keeps the
    direct attempt and the pure mirror is `edited`."""
    subject = facade(tmp_path / "pics" / "facade.jpg")
    candidate = mirror_of(subject, tmp_path / "pics" / "facade-mirrored.jpg")
    pair = align.align_pair(grey_of(subject), grey_of(candidate))
    require(pair is not None and pair[0].quarter_turns == 0, "the direct attempt lays over")
    found = match_one(tmp_path, subject, candidate, capsys)
    assert found.cls != "edited", "a pure mirror of a symmetric picture is edited"


# --- A mirrored copy as the earliest copy ------------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] B-137: "
    "question for the maintainer (ADR-0016 sections 1-2 as amended, EVIDENCE-RULES "
    "section 7 ORIGIN_TRACED, 8.1 step 4): a mirrored copy is classed as its upright copy "
    "(`recompressed`), so it is a whole-subject earliest copy; a subject that is a credited "
    "photo flipped left to right (text and handedness reversed, a common way to dodge reverse "
    "search) then gets ORIGIN_TRACED from the unflipped original and AUTHENTIC, and the verdict "
    "never says the subject is a mirror image (the predicates do not read `mirrored`). "
    "Options: a mirrored candidate is NEAR_DUP (EARLIER_COPY, withholding LOCAL_EDIT) but never "
    "the earliest copy that ORIGIN_TRACED speaks about, or the verdict notes the orientation",
)
def test_a_mirrored_subject_is_not_authentic_through_its_credited_original(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Attack (EVIDENCE-RULES section 7 `ORIGIN_TRACED`: the earliest copy shows the whole
    subject and names a creator; 8.1 step 4, 8.3 step 5): the subject is the camera picture
    mirrored left to right; the earliest copy is the unmirrored picture on an agency page with
    an author. Its match class is `recompressed` (mirrored true), it is the earliest copy, and
    with the time and place claims read on two news sites the verdict is `AUTHENTIC`."""
    copy = Copy("https://agency-photos.com/flood", "https://agency-photos.com/f.jpg",
                media.recompressed, page_head='<meta name="author" content="Jane Example">',
                archived="20240517140000")  # fmt: skip
    subject_media = dataclasses.replace(media, camera=media.mirrored)
    run, record = pipeline(tmp_path, capsys, subject_media, [copy],
                           [("time", TIME), ("place", PLACE)])  # fmt: skip
    require(matched(run) == ("recompressed", 0, True), f"match {matched(run)}")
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
    assert report["verdict"] != "AUTHENTIC", "a mirror image is AUTHENTIC through its original"


# --- A different picture laid over once mirrored -----------------------------------------------


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="[ARCH] B-137: "
    "question for the maintainer (ADR-0016 section 1 thresholds, measured in "
    "M3-08): PSNR >= 30 dB does not prove one picture in low-contrast pictures (fog, smoke, "
    "dusk); two different scenes at 10 % contrast over the same bright gradient are already "
    "`recompressed` upright (about 33 dB), and the M3-12 mirrored retry runs for every "
    "same-size or same-aspect candidate without any feature evidence, so the same scenes with "
    "the sun on opposite sides become `recompressed` (mirrored) too, NEAR_DUP and EARLIER_COPY: "
    "OUT_OF_CONTEXT from a different photo. Options: a contrast or texture floor for pixel "
    "classes, or require ORB inliers before a mirrored (or any) attempt is used",
)
def test_a_different_foggy_scene_with_the_sun_on_the_other_side_is_no_earlier_copy(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """Attack (EVIDENCE-RULES section 7 `NEAR_DUP`/`EARLIER_COPY`, I7; ADR-0016 section 1: an
    attempt is used only when it lays the pictures over each other): the subject is a foggy
    scene with the sun on the left, claimed in May 2024; the candidate is another scene (another
    seed) in the same fog with the sun on the right, archived in 2015. As it is it does not lay
    over (about 17 dB); mirrored, only the gradient lines up, and it is `recompressed`."""
    subject = fog(11, tmp_path / "pics" / "fog-a.jpg", sun_left=True)
    other = fog(22, tmp_path / "pics" / "fog-b.jpg", sun_left=False)
    direct = align._align_upright(grey_of(subject), grey_of(other))
    require(direct is None or direct[1].psnr_unflagged_db < 28, "unmirrored, it does not lay over")
    copy = Copy("https://old-news.com/2015/fog", "https://img.old-news.com/fog.jpg", other,
                archived="20150301120000")  # fmt: skip
    run, record = pipeline(tmp_path, capsys, dataclasses.replace(media, camera=subject), [copy],
                           [("time", TIME)])  # fmt: skip
    cls, _, mirrored = matched(run)
    require(cls == "different" or mirrored, f"the class {cls} comes from the mirrored retry")
    add_evidence(run, capsys, target="C1", direction="contradicts", kind="computed",
                 strength="20", family="firstseen", file=record,
                 pointer="/result/candidates/0")  # fmt: skip
    report = verdict(run, capsys)
    assert report["verdict"] != "OUT_OF_CONTEXT", (
        f"a different scene is {cls} (mirrored {mirrored}) and an earlier copy"
    )


# --- Holds -------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def camera_pixels(media: MediaFixtures) -> Pixels:
    return decode(media.camera)


@pytest.mark.parametrize(("quarter_turns", "mirrored"), ORIENTATIONS, ids=ORIENTATION_IDS)
def test_every_orientation_of_a_whole_copy_is_recorded_as_it_was_made(
    tmp_path: Path, camera_pixels: Pixels, quarter_turns: int, mirrored: bool
) -> None:
    """Holds (ADR-0016 section 1 as amended; `Alignment` docstring: the candidate is the subject
    turned by `quarter_turns` counter-clockwise, then mirrored): each of the eight turned and
    mirrored re-encodings of the camera picture is laid over whole, with no flagged block, and
    records the orientation it was made with (the unit tests check four)."""
    path = save_jpeg(oriented(camera_pixels, quarter_turns, mirrored), tmp_path / "c.jpg", 60)
    pair = align.align_pair(align.luminance(camera_pixels), grey_of(path))
    assert pair is not None
    geo, cmp = pair
    assert (geo.quarter_turns, geo.mirrored) == (quarter_turns, mirrored)
    assert (geo.relation, geo.covers_subject, cmp.regions) == ("same_size", True, 0)
    assert cmp.psnr_db >= 30


@pytest.mark.parametrize(("quarter_turns", "mirrored"), ORIENTATIONS, ids=ORIENTATION_IDS)
def test_an_unrelated_picture_in_any_orientation_is_not_laid_over(
    tmp_path: Path, media: MediaFixtures, quarter_turns: int, mirrored: bool
) -> None:
    """Holds (ADR-0016 section 1 as amended: an attempt is used only when it lays the pictures
    over each other; AC4): the unrelated scene, in each of the eight orientations, does not lay
    over the camera picture (the unit tests check three)."""
    path = save_jpeg(oriented(decode(media.different), quarter_turns, mirrored),
                     tmp_path / "d.jpg")  # fmt: skip
    pair = align.align_pair(grey_of(media.camera), grey_of(path))
    assert pair is None or not (pair[1].aligned and pair[1].psnr_unflagged_db >= 28)


@pytest.fixture(scope="module")
def off_centre_edit(
    tmp_path_factory: pytest.TempPathFactory, camera_pixels: Pixels
) -> tuple[Path, tuple[int, int, int, int]]:
    """The camera picture with a 128 px patch pasted off-centre (x 128-256, y 96-224), so a
    mask left in the candidate's orientation would land elsewhere."""
    pixels = camera_pixels.copy()
    pixels[96:224, 128:256] = camera_pixels[560:688, 768:896]
    path = save_jpeg(pixels, tmp_path_factory.mktemp("edit") / "edited.jpg")
    return path, (128, 96, 256, 224)


@pytest.mark.parametrize(("quarter_turns", "mirrored"), ORIENTATIONS, ids=ORIENTATION_IDS)
def test_an_edited_copy_in_any_orientation_stays_edited_where_the_subject_differs(
    tmp_path: Path,
    camera_pixels: Pixels,
    off_centre_edit: tuple[Path, tuple[int, int, int, int]],
    quarter_turns: int,
    mirrored: bool,
) -> None:
    """Holds (ADR-0016 section 1 as amended: steps 2 and 3 measure the candidate turned and
    mirrored back; AC5): an edited copy turned or mirrored keeps one local difference, never
    passes as a whole copy, and its bounding box (the mask `match.py` writes) is on the
    subject's region, not where the turned candidate carries the patch."""
    edited, (x0, y0, x1, y1) = off_centre_edit
    path = save_jpeg(oriented(decode(edited), quarter_turns, mirrored), tmp_path / "e.jpg")
    pair = align.align_pair(align.luminance(camera_pixels), grey_of(path))
    assert pair is not None
    geo, cmp = pair
    assert (geo.quarter_turns, geo.mirrored) == (quarter_turns, mirrored)
    assert cmp.local_difference
    assert cmp.psnr_unflagged_db >= 28
    assert cmp.bbox is not None
    bx, by, bw, bh = cmp.bbox
    assert x0 - 32 <= bx <= x0 + 32
    assert y0 - 32 <= by <= y0 + 32
    assert x1 - 32 <= bx + bw <= x1 + 32
    assert y1 - 32 <= by + bh <= y1 + 32


@pytest.mark.parametrize(("quarter_turns", "mirrored"), [(1, False), (2, False), (3, False),
                                                          (0, True), (1, True)])  # fmt: skip
@pytest.mark.parametrize("which", ["crop", "crop_rotated"])
def test_a_turned_or_mirrored_crop_never_covers_the_subject(
    tmp_path: Path, media: MediaFixtures, quarter_turns: int, mirrored: bool, which: str
) -> None:
    """Holds (ADR-0016 section 2: only a crop with `covers_subject` can be the earliest copy;
    `firstseen.py` reads `covers_subject` from the match alignment): a central crop (same aspect
    ratio, which alone would be `scaled`) and the 1-degree crop, turned or mirrored, are
    similarities that do not cover the subject, also when turning makes their aspect ratio
    look like the subject's."""
    source = getattr(media, which)
    path = save_jpeg(oriented(decode(source), quarter_turns, mirrored), tmp_path / "k.jpg")
    pair = align.align_pair(grey_of(media.camera), grey_of(path))
    assert pair is not None
    geo, cmp = pair
    assert (geo.quarter_turns, geo.mirrored) == (quarter_turns, mirrored)
    assert (geo.relation, geo.covers_subject) == ("similarity", False)
    assert cmp.psnr_db >= 28


@pytest.mark.xfail(
    strict=False,
    reason="B-106 (M3-12, for M4-00 with the M3-08 margins): on Linux CI (OpenCV 4.14.0.94 "
    "manylinux build) the 1-degree crop turned 180 degrees and re-encoded at quality 92 flags "
    "one region of 0.59 % of the overlap, just above MIN_REGION (0.5 %), so this pure turn "
    "would be `edited`; on native Windows it flags none. Not strict: it passes where the "
    "margin holds",
)
@pytest.mark.parametrize(("quarter_turns", "mirrored"), [(1, False), (2, False), (3, False),
                                                          (0, True), (1, True)])  # fmt: skip
@pytest.mark.parametrize("which", ["crop", "crop_rotated"])
def test_a_turned_or_mirrored_crop_has_no_local_difference(
    tmp_path: Path, media: MediaFixtures, quarter_turns: int, mirrored: bool, which: str
) -> None:
    """ADR-0016 section 1 as amended: an orientation change is not a local difference. As
    `match.py` reads it, one region below MIN_REGION is not one either."""
    source = getattr(media, which)
    path = save_jpeg(oriented(decode(source), quarter_turns, mirrored), tmp_path / "k.jpg")
    pair = align.align_pair(grey_of(media.camera), grey_of(path))
    assert pair is not None
    _, cmp = pair
    assert cmp.regions == 0 or (cmp.regions == 1 and cmp.area < align.MIN_REGION)


def test_a_portrait_crop_turned_to_the_subjects_aspect_does_not_cover_it(
    tmp_path: Path, camera_pixels: Pixels
) -> None:
    """Holds (ADR-0016 sections 1-2: `scaled` assumes the whole frame; a crop never covers the
    subject): a 3:4 portrait crop of the 4:3 subject, turned a quarter turn, has the subject's
    aspect ratio as it is (`scaled`, covers by definition); it does not lay over that way, and
    turned upright it is a similarity that does not cover the subject."""
    crop = camera_pixels[:, 224:800]  # 576 x 768, aspect 3:4
    path = save_jpeg(oriented(crop, 1, False), tmp_path / "p.jpg")  # 768 x 576, aspect 4:3
    pair = align.align_pair(align.luminance(camera_pixels), grey_of(path))
    assert pair is not None
    geo, _ = pair
    assert (geo.relation, geo.covers_subject, geo.quarter_turns) == ("similarity", False, 1)


def test_records_with_turned_and_mirrored_copies_are_deterministic(
    tmp_path: Path, media: MediaFixtures, camera_pixels: Pixels, capsys: Any
) -> None:
    """Holds (M3-12 AC6, `docs/SCRIPT-CONTRACT.md` determinism): two `match.py` runs on turned,
    mirrored, turned-and-mirrored, and unrelated mirrored candidates give the same result,
    including `quarter_turns` and `mirrored` (the AC7 test of `test_match.py` has no turned
    candidate)."""
    run = make_match_run(tmp_path, media.camera, capsys)
    pics = tmp_path / "pics"
    sources = {
        "t90.jpg": oriented(camera_pixels, 1, False),
        "t270m.jpg": oriented(camera_pixels, 3, True),
        "m.jpg": oriented(camera_pixels, 0, True),
        "crop-t180.jpg": oriented(decode(media.crop_rotated), 2, False),
        "other-m.jpg": oriented(decode(media.different), 0, True),
    }
    items = [image_item(run, save_jpeg(px, pics / name, 70), name=name)
             for name, px in sources.items()]  # fmt: skip
    rel = fetch_output(run, items)
    first = result_of(run_match_cli(run, capsys, rel))
    second = result_of(run_match_cli(run, capsys, rel))
    assert first.model_dump() == second.model_dump()
    orientation = {
        name: (c.cls, c.alignment.quarter_turns, c.alignment.mirrored) if c.alignment else c.cls
        for name, c in by_name(first).items()
    }
    assert orientation["t90.jpg"] == ("recompressed", 1, False)
    assert orientation["t270m.jpg"] == ("recompressed", 3, True)
    assert orientation["m.jpg"] == ("recompressed", 0, True)
    assert orientation["crop-t180.jpg"] == ("crop", 2, False)
    assert by_name(first)["other-m.jpg"].cls == "different"


@requires_tool("ffmpeg", "ffprobe")
def test_turned_and_mirrored_keyframes_match_their_own_keyframe(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """Holds (ADR-0016 section 1: for a video subject each candidate keeps the first class any
    keyframe reaches; as amended, a turned or mirrored copy gets its upright copy's class):
    a mirrored copy of the last keyframe and a turned copy of the first are `recompressed`
    against their own keyframe, with their orientation; another keyframe's scene, mirrored, is
    not laid over a keyframe it is not."""
    assert media.video is not None
    run = make_match_run(tmp_path, media.video, capsys, intake=False)
    code, _, err = match_cli(intake.main, ["--run", str(run.path)], capsys)
    assert code == 0, err
    kf_path = next(run.path.glob("intake/keyframes/*/keyframes.json"))
    frames = json.loads(kf_path.read_text(encoding="utf-8"))["result"]["frames"]
    assert len(frames) >= 2
    first, last = decode(run.path / frames[0]["path"]), decode(run.path / frames[-1]["path"])
    pics = tmp_path / "pics"
    items = [
        image_item(run, save_jpeg(oriented(last, 0, True), pics / "last-m.jpg", 60),
                   name="last-m.jpg"),
        image_item(run, save_jpeg(oriented(first, 1, False), pics / "first-t90.jpg", 60),
                   name="first-t90.jpg"),
        image_item(run, save_jpeg(oriented(decode(media.different), 2, True), pics / "o.jpg"),
                   name="o.jpg"),
    ]  # fmt: skip
    found = by_name(result_of(run_match_cli(run, capsys, fetch_output(run, items))))
    mirrored, turned = found["last-m.jpg"], found["first-t90.jpg"]
    assert mirrored.alignment is not None
    assert turned.alignment is not None
    assert (mirrored.cls, mirrored.keyframe, mirrored.alignment.mirrored) == (
        "recompressed", len(frames) - 1, True
    )  # fmt: skip
    assert (turned.cls, turned.keyframe, turned.alignment.quarter_turns) == ("recompressed", 0, 1)
    assert found["o.jpg"].cls == "different"
