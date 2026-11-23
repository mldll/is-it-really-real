"""Tests for `match.py`: candidate classes, masks, tracing and resolvers (task M3-03)."""

import dataclasses
import hashlib
import json
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import board
import match
import numpy as np
import pytest
from irr_common.board_gates import (
    declared_families,
    merge_links,
    origin_group,
    resolve_origin,
)
from irr_common.board_store import load_board
from irr_common.cli import RefusedError, run_main
from irr_common.fetch_model import (
    CandidateRef,
    FetchedFile,
    FetchItem,
    FetchResult,
    PageOriginBasis,
)
from irr_common.hashing import sha256_file
from irr_common.match_model import Alignment, MatchCandidate, MatchResult
from irr_common.media import open_image
from irr_common.outputs import recorded_output, traces_to_subject
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import requires_tool, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import write_plain_intake
from tests.test_irr_common_align import TONE_CHANGES, changed, resampled_pair

REV_A = "a" * 64  # sha256 of one irr.revsearch/1 envelope
REV_B = "b" * 64  # ... of another, from another engine


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def make_run(tmp_path: Path, subject: Path, capsys: Any, *, intake: bool = True) -> RunDir:
    target = tmp_path / "20260101T000000Z-0000000a"
    code, _, err = cli(
        board.main,
        ["init", "--run", str(target), "--subject", str(subject), "--context", "a picture"],
        capsys,
    )
    assert code == 0, err
    run = RunDir.open(target)
    if intake:  # match.py lists the intake record among its inputs; its content is not read
        write_plain_intake(run)
    return run


def image_item(
    run: RunDir,
    source: Path,
    *,
    name: str | None = None,
    candidate: CandidateRef | None = None,
    url: str | None = None,
    basis: PageOriginBasis | None = "engine",
) -> FetchItem:
    """Copy `source` into the run as a fetched image and describe it as fetch.py would."""
    rel = f"pages/images/{name or source.name}"
    target = run.path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    data = target.read_bytes()
    final = url or f"https://cdn.example.org/{name or source.name}"
    return FetchItem(
        requested_url=final, final_url=final, outcome="fetched", status=200,
        content_type="image/jpeg", kind="image",
        body=FetchedFile(path=rel, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)),
        text=None, text_truncated=False, sha1_base32=None, title=None, dates=[],
        attributions=[], ai_statements=[], image_urls=[], candidate=candidate,
        found_on=None, notes=[],
        requested_as=None if candidate is None else "image",
        page_origin_basis=None if candidate is None else basis,
    )  # fmt: skip


def page_item(candidate: CandidateRef, url: str) -> FetchItem:
    return FetchItem(
        requested_url=url, final_url=url, outcome="fetched", status=200,
        content_type="text/html", kind="page", body=None, text=None, text_truncated=False,
        sha1_base32=None, title=None, dates=[], attributions=[], ai_statements=[],
        image_urls=[], candidate=candidate, found_on=None, notes=[],
        requested_as="page",
    )  # fmt: skip


def fetch_output(run: RunDir, items: Sequence[FetchItem], rel: str = "pages/fetch-1.json") -> str:
    result = FetchResult(items=list(items), rules_sha256="0" * 64, user_agent="test")
    write_test_output(run, rel, result.model_dump(mode="json"), inputs=[], schema="irr.fetch/1")
    return rel


def run_match(run: RunDir, capsys: Any, *fetches: str, extra: Sequence[str] = ()) -> Path:
    argv = ["--run", str(run.path)]
    for rel in fetches:
        argv += ["--fetch", rel]
    code, out, err = cli(match.main, [*argv, *extra], capsys)
    assert code == 0, err
    return run.path / out.rstrip().rsplit("-> ", 1)[1].removeprefix(run.path.as_posix() + "/")


def result_of(path: Path) -> MatchResult:
    return MatchResult.model_validate(json.loads(path.read_text(encoding="utf-8"))["result"])


def by_name(result: MatchResult) -> dict[str, MatchCandidate]:
    return {Path(c.image.path).name: c for c in result.candidates}


@pytest.fixture
def classes(tmp_path: Path, media: MediaFixtures, capsys: Any) -> tuple[RunDir, MatchResult]:
    run = make_run(tmp_path, media.camera, capsys)
    sources = {
        "identical.jpg": media.camera,
        "recompressed.jpg": media.recompressed,
        "resized.jpg": media.resized,
        "crop_rotated.jpg": media.crop_rotated,
        "edited.jpg": media.edited,
        "different.jpg": media.different,
        "brighter.jpg": media.brighter,
        "flat.png": media.flat,
        "stretched_blur.jpg": media.stretched_blur,
        "mirrored.jpg": media.mirrored,
    }
    items = [image_item(run, path, name=name) for name, path in sources.items()]
    path = run_match(run, capsys, fetch_output(run, items))
    return run, result_of(path)


# --- AC1: the classes of the synthetic copies ---------------------------------------------------


@pytest.mark.slow
def test_each_synthetic_copy_gets_its_class(classes: tuple[RunDir, MatchResult]) -> None:
    _, result = classes
    got = {name: c.cls for name, c in by_name(result).items()}
    assert got == {
        "identical.jpg": "identical",
        "recompressed.jpg": "recompressed",
        "resized.jpg": "resized",
        "crop_rotated.jpg": "crop",
        "edited.jpg": "edited",
        "different.jpg": "different",
        "brighter.jpg": "recompressed",  # the median term discounts a global shift
        "flat.png": "different",
        "stretched_blur.jpg": "near_duplicate",
        "mirrored.jpg": "recompressed",  # mirrored back, it is the camera re-encoded (M3-12)
    }
    assert [c.id for c in result.candidates] == [f"M{n}" for n in range(1, 11)]


@pytest.mark.slow
def test_the_edited_copy_has_a_mask_around_the_paste(
    classes: tuple[RunDir, MatchResult], media: MediaFixtures
) -> None:
    run, result = classes
    edited = by_name(result)["edited.jpg"]
    local = edited.local_difference
    assert local is not None
    x0, y0, x1, y1 = media.edit_info.box
    pasted = (x1 - x0) * (y1 - y0) / (1024 * 768)
    assert abs(local.area - pasted) <= 0.005
    bx, by, bw, bh = local.bbox
    assert bx <= x0
    assert by <= y0
    assert bx + bw >= x1
    assert by + bh >= y1
    assert bw <= (x1 - x0) + 64
    assert bh <= (y1 - y0) + 64
    mask = run.path / local.mask.path
    subject_sha8 = load_board(run).subject.files[0].sha256[:8]  # ADR-0028 Q3 (b)
    assert local.mask.path == f"match/diffs/{subject_sha8}-{edited.image.sha256[:8]}.png"
    assert sha256_file(mask) == local.mask.sha256
    with Image.open(mask) as img:
        assert img.size == (1024, 768)
        assert img.getpixel(((x0 + x1) // 2, (y0 + y1) // 2)) == 255
        assert img.getpixel((10, 10)) == 0
    assert edited.alignment is not None
    assert edited.alignment.psnr_db is not None
    assert edited.alignment.psnr_db >= 28
    for name, c in by_name(result).items():
        assert (c.local_difference is None) == (name != "edited.jpg")


@pytest.mark.slow
def test_alignment_numbers_of_the_copies(classes: tuple[RunDir, MatchResult]) -> None:
    _, result = classes
    found = by_name(result)
    recompressed = found["recompressed.jpg"].alignment
    assert recompressed is not None
    assert (recompressed.relation, recompressed.scale, recompressed.overlap) == (
        "same_size",
        1.0,
        1.0,
    )
    resized = found["resized.jpg"].alignment
    assert resized is not None
    assert resized.relation == "scaled"
    assert resized.scale == 2.0
    crop = found["crop_rotated.jpg"].alignment
    assert crop is not None
    assert crop.relation == "similarity"
    assert abs(abs(crop.rotation_deg) - 1.0) < 0.2
    assert 0.4 < crop.overlap < 0.6
    assert crop.covers_subject is False  # the candidate is the crop
    assert crop.inliers >= 25
    assert found["identical.jpg"].alignment is None


def test_a_crop_as_the_subject_is_covered_by_the_full_picture(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.crop_rotated, capsys)
    path = run_match(run, capsys, fetch_output(run, [image_item(run, media.camera)]))
    (candidate,) = result_of(path).candidates
    assert candidate.cls == "crop"
    assert candidate.alignment is not None
    assert candidate.alignment.covers_subject is True


# --- AC2: flat pictures (B-054) ---------------------------------------------------------------


@pytest.mark.slow
def test_a_flat_candidate_has_no_phash_distance_and_is_never_near_duplicate(
    classes: tuple[RunDir, MatchResult],
) -> None:
    _, result = classes
    flat = by_name(result)["flat.png"]
    assert (flat.flat, flat.phash_distance, flat.cls) == (True, None, "different")
    assert all(c.phash_distance is not None for n, c in by_name(result).items() if n != "flat.png")


def test_the_same_grey_re_encoded_is_recompressed(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.flat, capsys)
    path = run_match(run, capsys, fetch_output(run, [image_item(run, media.flat_recompressed)]))
    (candidate,) = result_of(path).candidates
    assert (candidate.cls, candidate.flat, candidate.phash_distance) == ("recompressed", True, None)


def test_flat_pictures_of_two_greys_are_never_near_duplicate(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """Without the flat rule, these two hash close (pHash noise bits): B-054."""
    run = make_run(tmp_path, media.flat, capsys)
    other = tmp_path / "other-grey.png"
    Image.new("RGB", (500, 500), (90, 90, 90)).save(other)
    path = run_match(run, capsys, fetch_output(run, [image_item(run, other)]))
    (candidate,) = result_of(path).candidates
    assert candidate.flat is True
    assert candidate.phash_distance is None
    assert candidate.cls == "different"


def test_several_small_separate_edits_are_not_recompressed(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """ADR-0016 section 1: two or more regions, however small, are not a local difference and
    give no aligned class (reviewer finding: dropping small regions made this `recompressed`)."""
    run = make_run(tmp_path, media.camera, capsys)
    with Image.open(media.camera) as img:
        pixels = np.asarray(img.convert("RGB")).astype(np.int16)
    for k in range(6):
        y, x = 100 + 90 * k, 100 + 130 * k
        pixels[y : y + 32, x : x + 32] += 50
    edited = tmp_path / "six-edits.jpg"
    Image.fromarray(np.clip(pixels, 0, 255).astype(np.uint8)).save(edited, quality=92)
    path = run_match(run, capsys, fetch_output(run, [image_item(run, edited)]))
    (candidate,) = result_of(path).candidates
    assert candidate.cls in ("near_duplicate", "different")


# --- AC3: hashes close, no alignment -----------------------------------------------------------


@pytest.mark.slow
def test_a_hash_close_copy_that_cannot_be_aligned_is_near_duplicate(
    classes: tuple[RunDir, MatchResult],
) -> None:
    _, result = classes
    blurred = by_name(result)["stretched_blur.jpg"]
    assert blurred.cls == "near_duplicate"
    assert blurred.alignment is None
    assert blurred.phash_distance is not None
    assert blurred.phash_distance <= 8
    assert blurred.dhash_distance is not None
    assert blurred.dhash_distance <= 10


@pytest.mark.slow
def test_a_mirrored_copy_is_found_by_alignment_not_by_hashes(
    classes: tuple[RunDir, MatchResult],
) -> None:
    """A mirror inverts most dHash bits, so the hashes do not find it; the mirrored retry of
    the alignment does (M3-12), and the record says so."""
    _, result = classes
    mirrored = by_name(result)["mirrored.jpg"]
    assert mirrored.dhash_distance is not None
    assert mirrored.dhash_distance > 10
    assert mirrored.alignment is not None
    assert (mirrored.alignment.quarter_turns, mirrored.alignment.mirrored) == (0, True)


@pytest.mark.slow
def test_copies_aligned_as_they_are_record_no_turn(classes: tuple[RunDir, MatchResult]) -> None:
    _, result = classes
    for name in ("recompressed.jpg", "resized.jpg", "crop_rotated.jpg", "edited.jpg"):
        alignment = by_name(result)[name].alignment
        assert alignment is not None
        assert (alignment.quarter_turns, alignment.mirrored) == (0, False), name


@pytest.mark.slow
def test_turned_copies_get_the_class_of_their_upright_copy(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """M3-12, ADR-0016 section 1: quarter turns of a whole copy, of a crop and of an edit."""
    run = make_run(tmp_path, media.camera, capsys)
    sources = {
        "turned90.jpg": (media.recompressed, Image.Transpose.ROTATE_90),
        "turned180.jpg": (media.recompressed, Image.Transpose.ROTATE_180),
        "turned270.jpg": (media.resized, Image.Transpose.ROTATE_270),
        "crop_turned.jpg": (media.crop_rotated, Image.Transpose.ROTATE_90),
        "edited_turned.jpg": (media.edited, Image.Transpose.ROTATE_180),
        "different_turned.jpg": (media.different, Image.Transpose.ROTATE_90),
    }
    items = []
    for name, (source, transpose) in sources.items():
        path = tmp_path / name
        with Image.open(source) as img:
            img.convert("RGB").transpose(transpose).save(path, "JPEG", quality=95)
        items.append(image_item(run, path, name=name))
    found = by_name(result_of(run_match(run, capsys, fetch_output(run, items))))
    expected = {
        "turned90.jpg": ("recompressed", 1),
        "turned180.jpg": ("recompressed", 2),
        "turned270.jpg": ("resized", 3),
        "crop_turned.jpg": ("crop", 1),
        "edited_turned.jpg": ("edited", 2),
    }
    for name, (cls, turns) in expected.items():
        alignment = found[name].alignment
        assert alignment is not None, name
        assert (found[name].cls, alignment.quarter_turns, alignment.mirrored) == (
            cls, turns, False
        ), name  # fmt: skip
    assert found["different_turned.jpg"].cls == "different"


# --- AC4: video subjects ---------------------------------------------------------------------


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_video_is_compared_keyframe_by_keyframe(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    import intake

    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys, intake=False)
    code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
    assert code == 0, err
    kf_path = next(run.path.glob("intake/keyframes/*/keyframes.json"))
    frames = json.loads(kf_path.read_text(encoding="utf-8"))["result"]["frames"]
    assert len(frames) >= 2
    last = run.path / frames[-1]["path"]
    copy = tmp_path / "last.jpg"
    Image.open(last).convert("RGB").save(copy, "JPEG", quality=60)
    with Image.open(media.different) as img:  # another shape: no keyframe lies over it
        img.convert("RGB").crop((0, 0, 700, 700)).save(tmp_path / "square.jpg", "JPEG", quality=90)
    items = [image_item(run, copy), image_item(run, media.different, name="other.jpg"),
             image_item(run, tmp_path / "square.jpg")]  # fmt: skip
    path = run_match(run, capsys, fetch_output(run, items))
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert run.relative(kf_path) in [i["path"] for i in doc["inputs"]]
    found = by_name(result_of(path))
    assert found["last.jpg"].cls == "recompressed"
    assert found["last.jpg"].keyframe == len(frames) - 1
    assert found["other.jpg"].cls == "different"
    # B-134, ADR-0023 amendment of 2026-11-11 (2B): the unrelated picture has the video's aspect
    # ratio, so keyframes lie over it by size and its pixels differ; the square one lies over
    # no keyframe
    assert found["other.jpg"].unmatched_reason == "pixels_differ"
    assert found["square.jpg"].cls == "different"
    assert found["square.jpg"].unmatched_reason == "no_keyframe_near"
    assert found["last.jpg"].unmatched_reason is None


def outcome_of(
    cls: Any, keyframe: int | None, reason: Any = None, phash: int | None = 30, dh: int = 30
) -> match.Outcome:
    return match.Outcome(cls, keyframe, phash, dh, False, None, None, None, reason)


def test_a_video_row_reports_the_keyframe_that_came_closest() -> None:
    """B-134, ADR-0023 section 4.1 as amended on 2026-11-11 (2B): for a video whose every
    keyframe is `different`, the reason latest in the order (the comparison that got furthest)
    and its keyframe are reported; `no_keyframe_near` only when no keyframe could be laid over
    the candidate."""
    mixed = [outcome_of("different", 0, "not_aligned"),
             outcome_of("different", 1, "pixels_differ"),
             outcome_of("different", 2, "safeguard_rejected")]  # fmt: skip
    picked = match.best(mixed)
    assert (picked.reason, picked.keyframe) == ("safeguard_rejected", 2)
    picked = match.best(mixed[:2])
    assert (picked.reason, picked.keyframe) == ("pixels_differ", 1)
    none = [outcome_of("different", k, "not_aligned") for k in range(3)]
    picked = match.best(none)
    assert (picked.reason, picked.keyframe) == ("no_keyframe_near", 0)
    flat = [outcome_of("different", 0, "not_aligned", phash=None, dh=0)]
    assert match.best(flat).reason == "no_keyframe_near"  # a flat keyframe has no pHash


def test_a_still_subject_never_gets_no_keyframe_near() -> None:
    picked = match.best([outcome_of("different", None, "not_aligned")])
    assert picked.reason == "not_aligned"


def test_the_best_class_over_keyframes_wins() -> None:
    def outcome(cls: Any, keyframe: int) -> match.Outcome:
        return match.Outcome(cls, keyframe, 0, 0, False, None, None)

    picked = match.best([outcome("different", 0), outcome("crop", 1), outcome("crop", 2)])
    assert (picked.cls, picked.keyframe) == ("crop", 1)


# --- AC5: tracing (B-047) ---------------------------------------------------------------------


@pytest.mark.slow
def test_the_output_traces_to_the_subject_and_names_each_fetch(
    classes: tuple[RunDir, MatchResult],
) -> None:
    run, result = classes
    path = next(run.path.glob("match/match-*.json"))
    doc = json.loads(path.read_text(encoding="utf-8"))
    inputs = [i["path"] for i in doc["inputs"]]
    assert inputs == [result.subject.path, "intake/intake.json", "pages/fetch-1.json"]
    assert recorded_output(run, run.relative(path), sha256_file(path), "irr.match/1") is not None
    assert traces_to_subject(run, run.relative(path), sha256_file(path), [result.subject])
    for candidate in result.candidates:
        assert candidate.fetch.path == "pages/fetch-1.json"
        assert sha256_file(run.path / candidate.image.path) == candidate.image.sha256
    assert declared_families("irr.match/1") == frozenset({"match"})
    assert origin_group("irr.match/1") == "irr.match/1"


def test_a_fetch_output_that_is_not_recorded_is_exit_2(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    rel = fetch_output(run, [image_item(run, media.recompressed)])
    (run.path / "pages" / "copy.json").write_bytes((run.path / rel).read_bytes())
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", "pages/copy.json"], capsys)
    assert code == 2
    assert "not a recorded irr.fetch/1 output" in err


def test_a_missing_intake_record_is_exit_2(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.camera, capsys, intake=False)
    rel = fetch_output(run, [image_item(run, media.recompressed)])
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 2
    assert "intake" in err


def test_a_changed_fetched_image_is_exit_2(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    item = image_item(run, media.recompressed)
    rel = fetch_output(run, [item])
    assert item.body is not None
    (run.path / item.body.path).write_bytes(b"changed")
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 2
    assert "changed" in err


# --- AC6: undecodable bodies ------------------------------------------------------------------


def test_a_body_that_is_not_an_image_or_too_large_is_undecodable(
    tmp_path: Path, media: MediaFixtures, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    text = tmp_path / "page.jpg"
    text.write_text("<html>not an image</html>", encoding="utf-8")
    items = [image_item(run, text), image_item(run, media.recompressed, name="huge.jpg")]
    rel = fetch_output(run, items)
    real_open = open_image

    def guarded(path: Path) -> Image.Image:
        if path.name == "huge.jpg":
            raise RefusedError("image too large: 1x1 = 1 pixels (limit 0)")
        return real_open(path)

    monkeypatch.setattr(match, "open_image", guarded)
    found = by_name(result_of(run_match(run, capsys, rel)))
    for name in ("page.jpg", "huge.jpg"):
        c = found[name]
        assert (c.cls, c.alignment, c.dhash_distance, c.phash_distance) == (
            "undecodable",
            None,
            None,
            None,
        )


# --- AC7: determinism -------------------------------------------------------------------------


@pytest.mark.slow
def test_two_runs_give_the_same_result(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    turned = tmp_path / "turned.jpg"
    with Image.open(media.recompressed) as img:
        img.convert("RGB").transpose(Image.Transpose.ROTATE_90).save(turned, "JPEG", quality=95)
    items = [
        image_item(run, path)
        for path in (
            media.crop_rotated,
            media.edited,
            media.resized,
            media.stretched_blur,
            media.mirrored,  # the mirrored retry (M3-12)
            turned,  # the quarter-turn retry (M3-12)
        )
    ]
    darker = changed(media.camera, tmp_path / "times0.6.jpg", TONE_CHANGES["times0.6"])
    items.append(image_item(run, darker))  # the tone-mapped fallback (M3-18)
    rel = fetch_output(run, items)
    first = result_of(run_match(run, capsys, rel)).model_dump()
    second = result_of(run_match(run, capsys, rel)).model_dump()
    assert first == second
    assert first["tools"]["opencv"]
    toned = next(c for c in first["candidates"] if c["image"]["path"].endswith("times0.6.jpg"))
    assert toned["cls"] == "recompressed"
    assert toned["alignment"]["tone_gain"] != 1.0


@pytest.mark.slow
def test_two_runs_on_a_resampled_pair_give_the_same_result(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """The area-reduced fallback (M3-18) repeats; the pair has its own subject."""
    small, big = resampled_pair(media.camera, tmp_path / "pics")
    run = make_run(tmp_path, small, capsys)
    rel = fetch_output(run, [image_item(run, big)])
    first = result_of(run_match(run, capsys, rel))
    second = result_of(run_match(run, capsys, rel))
    assert first.model_dump() == second.model_dump()
    (candidate,) = first.candidates
    assert candidate.cls == "crop"
    assert candidate.alignment is not None
    assert candidate.alignment.covers_subject is True


# --- M3-18: fallbacks in the record -----------------------------------------------------------


@pytest.mark.slow
def test_tone_fields_are_in_every_alignment(classes: tuple[RunDir, MatchResult]) -> None:
    run, result = classes
    path = next(run.path.glob("match/match-*.json"))
    doc = json.loads(path.read_text(encoding="utf-8"))
    for candidate in doc["result"]["candidates"]:
        if candidate["alignment"] is not None:
            assert candidate["alignment"]["tone_gain"] == 1.0, candidate["image"]["path"]
            assert candidate["alignment"]["tone_offset"] == 0.0, candidate["image"]["path"]
            assert not str(candidate["alignment"]["tone_offset"]).startswith("-")
    assert sum(c.alignment is not None for c in result.candidates) >= 8


def test_tone_mapped_copies_record_their_map(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """AC2 through `match.py`: the class, and the map rounded as `Alignment` says."""
    run = make_run(tmp_path, media.camera, capsys)
    pics = tmp_path / "pics"
    items = [image_item(run, changed(media.camera, pics / f"{name}.jpg", change))
             for name, change in TONE_CHANGES.items()]  # fmt: skip
    found = by_name(result_of(run_match(run, capsys, fetch_output(run, items))))
    for name in TONE_CHANGES:
        assert found[f"{name}.jpg"].cls == "recompressed", name
    darker = found["times0.6.jpg"].alignment
    assert darker is not None
    assert darker.tone_gain == pytest.approx(1 / 0.6, rel=0.05)
    assert darker.tone_gain == round(darker.tone_gain, 3)
    assert abs(darker.tone_offset) <= 3
    assert darker.tone_offset == round(darker.tone_offset, 1)
    lighter = found["minus20.jpg"].alignment
    assert lighter is not None
    assert abs(lighter.tone_offset - 20) <= 3


def test_a_negative_zero_tone_offset_is_recorded_as_zero(camera_geometry: Any) -> None:
    geo, cmp = camera_geometry
    outcome = match.Outcome("recompressed", None, 0, 0, False, geo,
                            dataclasses.replace(cmp, tone_gain=1.2, tone_offset=-0.04))  # fmt: skip
    alignment = match.alignment(outcome)
    assert alignment is not None
    assert alignment.tone_offset == 0.0
    assert str(alignment.tone_offset) == "0.0"  # not -0.0
    assert alignment.tone_gain == 1.2


@pytest.fixture
def camera_geometry(media: MediaFixtures) -> Any:
    from irr_common import align

    with Image.open(media.camera) as img:
        grey = align.luminance(np.asarray(img.convert("RGB")))
    geo = align.geometry(grey, grey)
    assert geo is not None
    return geo, align.compare(grey, grey, geo)


@pytest.mark.slow
def test_reasons_and_marks_of_the_synthetic_copies(classes: tuple[RunDir, MatchResult]) -> None:
    """B-134, B-106: only `different` rows have a reason, only pixel classes a mark; the
    synthetic copies lie far from every limit."""
    _, result = classes
    found = by_name(result)
    reasons = {name: c.unmatched_reason for name, c in found.items() if c.cls == "different"}
    assert reasons == {"different.jpg": "pixels_differ", "flat.png": "pixels_differ"}
    for c in result.candidates:
        if c.cls != "different":
            assert c.unmatched_reason is None, c.id
        if c.cls in ("different", "near_duplicate", "identical", "undecodable"):
            assert c.near_threshold is False, c.id
    assert not any(c.near_threshold for c in result.candidates)


def test_rows_near_a_limit_are_marked_and_summarised(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """B-106 AC3 through `match.py`: a copy at about 30.9 dB is marked, one at 32.0 dB not; the
    summary says why a row is `different` and which rows lie near a limit."""
    run = make_run(tmp_path, media.camera, capsys)
    pics = tmp_path / "pics"
    pics.mkdir()
    for quality in (5, 6):
        with Image.open(media.camera) as img:
            img.convert("RGB").save(pics / f"q{quality}.jpg", "JPEG", quality=quality)
    items = [image_item(run, pics / "q5.jpg"), image_item(run, pics / "q6.jpg"),
             image_item(run, media.different, name="other.jpg")]  # fmt: skip
    argv = ["--run", str(run.path), "--fetch", fetch_output(run, items)]
    code, out, err = cli(match.main, argv, capsys)
    assert code == 0, err
    path = run.path / out.rstrip().rsplit("-> ", 1)[1].removeprefix(run.path.as_posix() + "/")
    found = by_name(result_of(path))
    assert (found["q5.jpg"].cls, found["q5.jpg"].near_threshold) == ("recompressed", True)
    assert (found["q6.jpg"].cls, found["q6.jpg"].near_threshold) == ("recompressed", False)
    assert "M1 recompressed (near a limit): https://cdn.example.org/q5.jpg" in out
    assert "M2 recompressed: https://cdn.example.org/q6.jpg" in out
    assert (
        "M3 different: not confirmed as the same photo (pixels_differ): "
        "https://cdn.example.org/other.jpg"
    ) in out
    assert "near a limit: 1 row(s)" in out
    # B-116: the copy count per class, the rows near a limit among them.
    assert "copies: 2 (recompressed 2; 1 near a limit)" in out


def test_the_summary_says_no_copy_found(tmp_path: Path, media: MediaFixtures, capsys: Any) -> None:
    """B-116: ADR-0019 section 9's "found a copy" test is read from the summary: with only
    `different` rows the summary says "no copy found"."""
    run = make_run(tmp_path, media.camera, capsys)
    items = [image_item(run, media.different, name="other.jpg")]
    code, out, err = cli(match.main, ["--run", str(run.path), "--fetch", fetch_output(run, items)],
                         capsys)  # fmt: skip
    assert code == 0, err
    assert "copies: no copy found (no row above different)" in out


def test_records_written_before_m4_12_validate() -> None:
    old = {
        "id": "M1", "image": {"path": "pages/images/a.jpg", "sha256": "a" * 64},
        "fetch": {"path": "pages/fetch-1.json", "sha256": "b" * 64}, "candidate": None,
        "page_url": None, "image_url": "https://x.example/a.jpg", "class": "different",
        "keyframe": None, "phash_distance": 30, "dhash_distance": 30, "alignment": None,
        "local_difference": None, "flat": False,
    }  # fmt: skip
    row = MatchCandidate.model_validate(old)
    assert (row.unmatched_reason, row.near_threshold) == (None, False)


@pytest.mark.slow
def test_thresholds_list_the_near_limits(classes: tuple[RunDir, MatchResult]) -> None:
    _, result = classes
    assert (result.thresholds["near_psnr_db"], result.thresholds["near_region"]) == (1.5, 0.002)
    assert result.thresholds["fallback_psnr_db"] == 28.0


def test_records_written_before_m3_18_validate() -> None:
    old = {
        "relation": "same_size", "scale": 1.0, "rotation_deg": 0.0, "overlap": 1.0,
        "covers_subject": True, "psnr_db": 41.2, "inliers": 0, "quarter_turns": 0,
        "mirrored": False,
    }  # fmt: skip
    alignment = Alignment.model_validate(old)
    assert (alignment.tone_gain, alignment.tone_offset) == (1.0, 0.0)


@pytest.mark.slow
def test_thresholds_list_the_fallback_constants(classes: tuple[RunDir, MatchResult]) -> None:
    _, result = classes
    assert {
        key: result.thresholds[key]
        for key in ("area_scale_max", "tone_gain_min", "tone_gain_max", "support_tolerance")
    } == {"area_scale_max": 0.75, "tone_gain_min": 0.5, "tone_gain_max": 2.0,
          "support_tolerance": 0.02}  # fmt: skip
    assert (result.thresholds["psnr_same_db"], result.thresholds["psnr_crop_db"]) == (30.0, 28.0)
    # the refinement, trimmed fit, clip bounds and inlier spread added after the M3-18 audit
    assert {
        key: result.thresholds[key]
        for key in ("refine_max_share", "ecc_side", "ecc_levels", "ecc_iterations", "ecc_eps",
                    "support_cells", "support_cell_inliers", "tone_fit_rounds", "tone_trim",
                    "tone_clip_low", "tone_clip_high", "tone_trim_max", "support_inner_band",
                    "support_inner_cells")
    } == {"refine_max_share": 0.02, "ecc_side": 1024.0, "ecc_levels": 3.0,
          "ecc_iterations": 100.0, "ecc_eps": 1e-6, "support_cells": 4.0,
          "support_cell_inliers": 3.0, "tone_fit_rounds": 3.0, "tone_trim": 3.0,
          "tone_clip_low": 2.0, "tone_clip_high": 253.0, "tone_trim_max": 8.0,
          "support_inner_band": 0.15, "support_inner_cells": 2.0}  # fmt: skip


# --- AC8, AC9: help and exit codes ------------------------------------------------------------


def test_help_says_what_a_class_does_not_mean(capsys: Any) -> None:
    code, out, _ = cli(match.main, ["--help"], capsys)
    assert code == 0
    text = " ".join(out.split())
    assert "edited says the two pictures differ in one region, not which one was changed" in text
    assert "it does not prove the candidate is unrelated" in text
    # M4-12 (ADR-0023 sections 4.1, 4.3)
    assert "different: not confirmed as the same photo (reason)" in text
    assert "region_too_large" not in text  # ADR-0023 section 4.1 as amended on 2026-11-11
    for reason in ("no_keyframe_near", "not_aligned", "safeguard_rejected", "pixels_differ"):
        assert reason in text
    assert "near_threshold true" in text
    assert "does not say the class is wrong, and such a row gives no gate tag" in text  # M4-14
    assert "by the tone-mapped fallback" in text
    assert "a mirrored or heavily cropped copy can land there" not in text  # M3-12
    assert "not which one was turned or mirrored" in text
    # M3-18
    assert "does not say the copies have the same tones or the same size" in text
    assert "tone_gain and tone_offset say how the candidate's tones were mapped" in text
    assert "is not recognised as an edit" in text


def test_missing_opencv_is_exit_3(
    tmp_path: Path, media: MediaFixtures, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    rel = fetch_output(run, [image_item(run, media.recompressed)])
    monkeypatch.setitem(sys.modules, "cv2", None)
    monkeypatch.delitem(sys.modules, "irr_common.align", raising=False)
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 3
    assert "opencv-python-headless" in err


@pytest.mark.parametrize("out", ["../outside.json", "match/diffs/x.json", "input/x.json"])
def test_a_refused_out_is_exit_4(
    tmp_path: Path, media: MediaFixtures, capsys: Any, out: str
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    rel = fetch_output(run, [image_item(run, media.recompressed)])
    code, _, _ = cli(match.main, ["--run", str(run.path), "--fetch", rel, "--out", out], capsys)
    assert code == 4


# --- AC10, AC11: pages, resolver and merge links ------------------------------------------------


@pytest.mark.slow
def test_a_candidate_without_a_fetched_page_resolves_to_its_pictures_host(
    classes: tuple[RunDir, MatchResult],
) -> None:
    """ADR-0023 section 2.3 (B-112): `domain:` of the picture's final URL."""
    run, result = classes
    path = next(run.path.glob("match/match-*.json"))
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert all(c.page_url is None for c in result.candidates)
    assert (
        result.candidates[0].image_final_url
        == "https://cdn.example.org/" + (result.candidates[0].image.path.rsplit("/", 1)[1])
    )
    assert resolve_origin("irr.match/1", doc, "/result/candidates/0") == "domain:example.org"


@pytest.mark.parametrize("envelopes", [1, 2])
def test_same_candidate_ids_of_two_imports_join_their_own_pages(
    tmp_path: Path, media: MediaFixtures, capsys: Any, envelopes: int
) -> None:
    """AC11: `K1` of two engines' imports, on sites A and B, each joined with its own page."""
    run = make_run(tmp_path, media.camera, capsys)
    k1_a = CandidateRef(revsearch_sha256=REV_A, id="K1")
    k1_b = CandidateRef(revsearch_sha256=REV_B, id="K1")
    a = [
        page_item(k1_a, "https://www.site-a.com/story"),
        image_item(run, media.recompressed, name="a.jpg", candidate=k1_a),
    ]
    b = [
        page_item(k1_b, "https://news.site-b.org/item"),
        image_item(run, media.resized, name="b.jpg", candidate=k1_b),
    ]
    if envelopes == 1:
        fetches = [fetch_output(run, [*a, *b])]
    else:
        fetches = [
            fetch_output(run, a, "pages/fetch-a.json"),
            fetch_output(run, b, "pages/fetch-b.json"),
        ]
    path = run_match(run, capsys, *fetches)
    doc = json.loads(path.read_text(encoding="utf-8"))
    found = by_name(result_of(path))
    assert found["a.jpg"].page_url == "https://www.site-a.com/story"
    assert found["b.jpg"].page_url == "https://news.site-b.org/item"
    origins = [
        resolve_origin("irr.match/1", doc, f"/result/candidates/{i}")
        for i in range(len(doc["result"]["candidates"]))
    ]
    assert sorted(o for o in origins if o) == ["domain:site-a.com", "domain:site-b.org"]
    assert resolve_origin("irr.match/1", doc, "/result") is None
    assert resolve_origin("irr.match/1", doc, "/result/candidates/0/page_url") is None
    # Both are NEAR_DUP classes (recompressed, resized): the record links the two sites.
    assert merge_links("irr.match/1", doc, "/result") == {
        frozenset({"domain:site-a.com", "domain:site-b.org"})
    }
    assert merge_links("irr.match/1", doc, "/result/candidates/0") == frozenset()


def test_an_image_page_of_another_envelope_is_not_joined(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """A page is joined within the image's own fetch envelope only."""
    run = make_run(tmp_path, media.camera, capsys)
    k1 = CandidateRef(revsearch_sha256=REV_A, id="K1")
    pages = fetch_output(run, [page_item(k1, "https://site-a.com/p")], "pages/fetch-p.json")
    images = fetch_output(run, [image_item(run, media.recompressed, candidate=k1)])
    (candidate,) = result_of(run_match(run, capsys, pages, images)).candidates
    assert candidate.page_url is None


def test_edited_and_different_candidates_link_no_merge() -> None:
    doc = {
        "result": {
            "candidates": [
                {"class": "edited", "page_url": "https://a-site.com/1"},
                {"class": "different", "page_url": "https://b-site.com/1"},
                {"class": "crop", "page_url": "https://c-site.com/1"},
                {"class": "near_duplicate", "page_url": None},
            ]
        }
    }
    assert merge_links("irr.match/1", doc, "/result") == frozenset()


@pytest.mark.slow
def test_two_subject_files_keep_their_own_masks(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """ADR-0028 Q3 (b) 4 (B-068): a mask is named by subject and candidate, so the run for the
    second subject file never overwrites the first one's."""
    target = tmp_path / "20260101T000000Z-0000000a"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                                    "--subject", str(media.recompressed), "--context", "a picture"],
                       capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    write_plain_intake(run)
    rel = fetch_output(run, [image_item(run, media.edited, name="edited.jpg")])
    masks: list[str] = []
    for subject in load_board(run).subject.files:
        path = run_match(
            run,
            capsys,
            rel,
            extra=["--file", subject.path, "--out", f"match/{subject.sha256[:8]}.json"],
        )
        [edited] = [c for c in result_of(path).candidates if c.cls == "edited"]
        assert edited.local_difference is not None
        mask = edited.local_difference.mask
        assert mask.path.startswith(f"match/diffs/{subject.sha256[:8]}-")
        masks.append(mask.path)
    assert len(set(masks)) == 2
    for rel in masks:
        assert (run.path / rel).is_file()
