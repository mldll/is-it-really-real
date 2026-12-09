"""Video frames and alignment stability (task M6-19; ADR-0030 sections 4 and 5, EVIDENCE-RULES
section 7, the `EARLIER_COPY` row and "Rows near a limit").

R-4: a candidate that matches no keyframe of a video is compared with frames sampled every
0.25 s within 2 s of the keyframe nearest to it by perceptual hash; a match to such a frame
counts as a keyframe match does (`EARLIER_COPY`; a video row, so no `ORIGIN_TRACED`). The video
is synthetic: scene A, a cut to scene D at 2 s, a 2 s cross-fade from D to scene B, a cut to
scene C at 6.5 s, so a frame in the fade lies between two keyframes and differs from both. Every
keyframe is a `first` or `scene` frame (no gap exceeds 5 s), so their times do not depend on
how `keyframes.py` places fill frames (M7-08 moved the fill frame of the earlier fixture).

R-5: RANSAC's transform is refined by least squares on its inliers until the inlier set is
stable, so the transform no longer depends on which samples RANSAC drew; an `edited` row that
is no border overlay, whose difference covers at most 1.5 % of the overlap while the rest meets
its copy class's limit, is near a limit (the Linux replay of M6-05 R1).
"""

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import firstseen
import intake
import match
import numpy as np
import pytest
from irr_common import align, video_frames
from irr_common.board_gates import GateTag
from irr_common.firstseen_model import TimelineCandidate
from irr_common.gates.match import copy_links
from irr_common.hashing import sha256_file
from irr_common.match_model import MatchCandidate
from irr_common.perceptual import dhash, is_flat, phash
from irr_common.rundir import RunDir
from irr_common.video_frames import decode_frame
from PIL import Image

from tests.conftest import need_tool, requires_tool
from tests.fixtures.make_fixtures import MediaFixtures, make_scene
from tests.test_board_timeline import CREDIT, cand, earliest_tags, rec, tags
from tests.test_m6_18_overlay import camera_pixels, logo
from tests.test_match import (
    by_name,
    cli,
    fetch_output,
    image_item,
    make_run,
    result_of,
    run_match,
)

C = GateTag
FPS = 25
SIZE = (320, 240)
D_AT_S, FADE_START_S, FADE_S, CUT_S, DURATION_S = 2.0, 2.5, 2.0, 6.5, 8.0
COPY_AT_S = 3.75  # in the fade (62.5 % B), 1.75 s after the cut to D, before the cut to C


# --- The synthetic video ----------------------------------------------------------------------


def fade_video(path: Path) -> Path:
    """Scene A, a cut to D at 2 s, a cross-fade D -> B from 2.5 s to 4.5 s, B, a cut to scene
    C at 6.5 s; 8 s at 25 fps."""
    a = make_scene(11, SIZE)
    d = make_scene(83, SIZE).astype(np.float32)
    b = make_scene(29, SIZE).astype(np.float32)
    c = make_scene(47, SIZE)
    frames = bytearray()
    for i in range(round(DURATION_S * FPS)):
        t = i / FPS
        if t < D_AT_S or t >= CUT_S:
            frames += (a if t < D_AT_S else c).tobytes()
            continue
        w = min(max((t - FADE_START_S) / FADE_S, 0.0), 1.0)
        frames += np.clip(np.rint((1 - w) * d + w * b), 0, 255).astype(np.uint8).tobytes()
    width, height = SIZE
    subprocess.run(  # noqa: S603
        [need_tool("ffmpeg"), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{width}x{height}", "-r", str(FPS), "-i", "-", "-c:v", "libx264",
         "-preset", "veryfast", "-threads", "1", "-pix_fmt", "yuv420p", "-g", str(FPS),
         "-bitexact", "-map_metadata", "-1", str(path)],
        input=bytes(frames), check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    return path


def video_run(tmp_path: Path, capsys: Any) -> tuple[RunDir, list[dict[str, Any]], Path]:
    """A run whose subject is the fade video, with intake (keyframes) done; its keyframes and
    the video's path."""
    video = fade_video(tmp_path / "fade.mp4")
    run = make_run(tmp_path, video, capsys, intake=False)
    code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
    assert code == 0, err
    kf_path = next(run.path.glob("intake/keyframes/*/keyframes.json"))
    frames = json.loads(kf_path.read_text(encoding="utf-8"))["result"]["frames"]
    return run, frames, video


def frame_copy(video: Path, time_s: float, out: Path) -> Path:
    """The video's frame at `time_s` as a JPEG (quality 85): a copy a page shows."""
    png = out.with_suffix(".png")
    assert decode_frame(need_tool("ffmpeg"), video, "video/mp4", time_s, png)
    Image.open(png).convert("RGB").save(out, "JPEG", quality=85)
    png.unlink()
    return out


@pytest.fixture
def faded(tmp_path: Path, capsys: Any) -> tuple[RunDir, list[dict[str, Any]], Path]:
    need_tool("ffmpeg")
    need_tool("ffprobe")
    return video_run(tmp_path, capsys)


# --- AC1 (R7): a frame between keyframes -----------------------------------------------------


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_frame_between_keyframes_is_matched(
    faded: tuple[RunDir, list[dict[str, Any]], Path], tmp_path: Path, capsys: Any
) -> None:
    run, frames, video = faded
    times = [f["pts_s"] for f in frames]
    before = [t for t in times if t < COPY_AT_S]
    after = [t for t in times if t > COPY_AT_S]
    assert before, times  # the copy's frame lies between two keyframes
    assert after, times
    assert {f["reason"] for f in frames} <= {"first", "scene"}  # no fill frame (module docstring)
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    path = run_match(run, capsys, fetch_output(run, [image_item(run, copy)]))
    row = by_name(result_of(path))["news-2015.jpg"]
    assert row.cls in ("identical", "recompressed", "resized", "crop", "near_duplicate")
    assert row.keyframe is None
    assert row.sampled_from is not None
    assert row.frame_time_s is not None
    assert abs(row.frame_time_s - COPY_AT_S) <= 0.25
    assert abs(row.frame_time_s - frames[row.sampled_from]["pts_s"]) <= 2.0
    assert row.near_threshold is False
    assert row.sampled_frame is not None
    assert row.sampled_frame.path.startswith("match/frames/")
    assert sha256_file(run.path / row.sampled_frame.path) == row.sampled_frame.sha256
    # The summary names the frame.
    from irr_common.envelope import read_envelope
    from irr_common.match_model import MatchResult

    summary = "\n".join(match.summary_lines(read_envelope(path, MatchResult)))
    assert f"frame at {row.frame_time_s:.3f} s, sampled near keyframe {row.sampled_from}" in summary


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_without_sampling_the_frame_matches_no_keyframe(
    faded: tuple[RunDir, list[dict[str, Any]], Path],
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The precondition of AC1: the keyframes alone do not find the copy (the R7 shape)."""
    run, _, video = faded
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    monkeypatch.setattr(match, "SAMPLE_OFFSETS_S", ())
    path = run_match(run, capsys, fetch_output(run, [image_item(run, copy)]))
    row = by_name(result_of(path))["news-2015.jpg"]
    assert row.cls == "different"
    assert (row.sampled_from, row.frame_time_s, row.sampled_frame) == (None, None, None)


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_the_sampled_row_gives_earlier_copy_from_its_firstseen_row(
    faded: tuple[RunDir, list[dict[str, Any]], Path], tmp_path: Path, capsys: Any
) -> None:
    """EVIDENCE-RULES `EARLIER_COPY`: "a candidate matching one frame of a video counts (a
    keyframe, or a frame `match.py` sampled near one)". The 2015 page's copy, dated by the
    archive, is an earlier copy against C1 (2024); a credit on it is no `ORIGIN_TRACED` (B-127)."""
    run, _, video = faded
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    item = image_item(run, copy)
    (row,) = result_of(run_match(run, capsys, fetch_output(run, [item]))).candidates
    fields = firstseen._row_fields(firstseen.Joined(candidate=row, image=item, page=None))
    assert fields["sampled_from"] == row.sampled_from
    assert fields["frame_time_s"] == row.frame_time_s
    assert fields["keyframe"] is None
    dated = TimelineCandidate.model_validate(
        {**fields, "archived_at": "2015-06-01T00:00:00Z", "archive_status": "found",
         "page_first_archived_at": None}
    )  # fmt: skip
    record = rec(dated.model_dump(mode="json", by_alias=True))
    assert record["earliest"]["sampled_from"] == row.sampled_from
    gate_run = _gate_run(tmp_path)
    assert tags(gate_run, record, "/result/candidates/0", "C1") == {C.NEAR_DUP, C.EARLIER_COPY}
    credited = rec({**dated.model_dump(mode="json", by_alias=True), "attributions": [CREDIT]})
    assert earliest_tags(gate_run, credited) == frozenset()


def _gate_run(tmp_path: Path) -> RunDir:
    from tests.gate_records import RUN_ID
    from tests.gate_records import make_run as make_gate_run

    return make_gate_run(tmp_path / "gates" / RUN_ID)


# --- AC2: a candidate unlike every frame -------------------------------------------------------


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_an_unlike_candidate_gets_no_sampled_match_within_17_comparisons(
    faded: tuple[RunDir, list[dict[str, Any]], Path],
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, frames, _ = faded
    Image.fromarray(make_scene(99, SIZE)).save(tmp_path / "other.png")
    calls: list[int | None] = []
    real = match.classify

    def spy(align_: Any, picture: match.Picture, *args: Any) -> match.Outcome:
        calls.append(picture.sampled_from)
        return real(align_, picture, *args)

    monkeypatch.setattr(match, "classify", spy)
    path = run_match(run, capsys, fetch_output(run, [image_item(run, tmp_path / "other.png")]))
    row = by_name(result_of(path))["other.png"]
    assert row.cls == "different"
    assert (row.sampled_from, row.frame_time_s, row.sampled_frame) == (None, None, None)
    assert row.keyframe is not None  # the keyframes' outcome is kept, with its reason
    extra = [c for c in calls if c is not None]
    assert len(calls) - len(extra) == len(frames)
    assert 0 < len(extra) <= 17
    assert match.MAX_SAMPLED_FRAMES == 17
    assert len(match.SAMPLE_OFFSETS_S) == 16  # the keyframe's own time was compared already


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_keyframe_match_samples_nothing_and_frames_are_decoded_once(
    faded: tuple[RunDir, list[dict[str, Any]], Path],
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sampling is only for a candidate that matches no keyframe; two candidates near one
    keyframe share its decoded frames (the cost bound of one call)."""
    run, frames, video = faded
    keyframe_copy = tmp_path / "kf.jpg"
    Image.open(run.path / frames[0]["path"]).convert("RGB").save(keyframe_copy, "JPEG", quality=85)
    one = frame_copy(video, COPY_AT_S, tmp_path / "one.jpg")
    two = frame_copy(video, COPY_AT_S + 0.08, tmp_path / "two.jpg")
    decoded: list[float] = []
    real = video_frames.decode_frame

    def spy(ffmpeg: str, path: Path, media_type: str, time_s: float, *rest: Any) -> bool:
        decoded.append(time_s)
        return bool(real(ffmpeg, path, media_type, time_s, *rest))

    monkeypatch.setattr(match, "decode_frame", spy)
    items = [image_item(run, keyframe_copy), image_item(run, one), image_item(run, two)]
    rows = by_name(result_of(run_match(run, capsys, fetch_output(run, items))))
    assert rows["kf.jpg"].keyframe == 0
    assert rows["kf.jpg"].sampled_from is None
    assert rows["one.jpg"].sampled_from == rows["two.jpg"].sampled_from is not None
    assert len(decoded) == len(set(decoded)) <= 16


def test_the_sampled_times_are_every_quarter_second_within_two_seconds() -> None:
    offsets = match.SAMPLE_OFFSETS_S
    assert offsets == tuple(k * 0.25 for k in range(-8, 9) if k != 0)
    assert max(abs(o) for o in offsets) == 2.0
    assert match.thresholds(align)["sample_step_s"] == 0.25
    assert match.thresholds(align)["sample_span_s"] == 2.0
    assert match.thresholds(align)["sample_max_frames"] == 17


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_missing_ffmpeg_is_exit_3_only_when_a_frame_is_needed(
    faded: tuple[RunDir, list[dict[str, Any]], Path],
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, frames, video = faded
    keyframe_copy = tmp_path / "kf.jpg"
    Image.open(run.path / frames[0]["path"]).convert("RGB").save(keyframe_copy, "JPEG", quality=85)
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    monkeypatch.setattr(shutil, "which", lambda name: None)
    rel = fetch_output(run, [image_item(run, keyframe_copy)])
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 0, err  # every candidate matched a keyframe: no frame needed
    rel = fetch_output(run, [image_item(run, copy)], rel="pages/fetch-2.json")
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 3
    assert "ffmpeg" in err


def test_out_may_not_point_into_the_frames_folder(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    run = make_run(tmp_path, media.camera, capsys)
    rel = fetch_output(run, [image_item(run, media.resized)])
    argv = ["--run", str(run.path), "--fetch", rel, "--out", "match/frames/x.json"]
    code, _, err = cli(match.main, argv, capsys)
    assert code == 4
    assert "match/frames/" in err


def test_the_model_ties_the_sampled_fields_together() -> None:
    base = {
        "id": "M1", "image": {"path": "pages/images/a.jpg", "sha256": "a" * 64},
        "fetch": {"path": "pages/fetch.json", "sha256": "b" * 64}, "candidate": None,
        "page_url": None, "image_url": "https://x.example/a.jpg", "class": "recompressed",
        "keyframe": None, "phash_distance": 2, "dhash_distance": 3, "alignment": None,
        "local_difference": None, "flat": False,
    }  # fmt: skip
    frame = {"path": "match/frames/0123abcd/f-00005000.png", "sha256": "c" * 64}
    plain = MatchCandidate.model_validate(base)  # records before M6-19
    assert (plain.sampled_from, plain.frame_time_s, plain.sampled_frame) == (None, None, None)
    MatchCandidate.model_validate(
        {**base, "sampled_from": 1, "frame_time_s": 5.0, "sampled_frame": frame}
    )
    every = {"sampled_from": 1, "frame_time_s": 5.0, "sampled_frame": frame}
    for bad in ({"sampled_from": 1}, {"frame_time_s": 5.0, "sampled_frame": frame},
                {**every, "keyframe": 1}):  # fmt: skip
        with pytest.raises(ValueError, match=r"sampled|keyframe"):
            MatchCandidate.model_validate({**base, **bad})


# --- Board: a sampled row is a video row --------------------------------------------------------


def _link_row(site: str, **fields: Any) -> dict[str, Any]:
    return {"class": "recompressed", "keyframe": None, "page_url": f"https://{site}/1",
            "page_origin_basis": "engine", "image_url": f"https://{site}/a.jpg",
            "alignment": None, **fields}  # fmt: skip


def _links(*rows: dict[str, Any]) -> frozenset[frozenset[str]]:
    result = {"candidates": list(rows)}
    return copy_links({"result": result}, result, "/result")


def test_copies_of_one_sampled_frame_link_and_of_other_frames_do_not() -> None:
    """B-098: two rows show one picture only for the same frame."""
    pair = frozenset({frozenset({"domain:a-site.com", "domain:b-site.org"})})
    frame = {"sampled_from": 1, "frame_time_s": 5.0}
    assert _links(_link_row("a-site.com", **frame), _link_row("b-site.org", **frame)) == pair
    later = {"sampled_from": 1, "frame_time_s": 5.25}
    assert _links(_link_row("a-site.com", **frame), _link_row("b-site.org", **later)) == frozenset()
    keyframe = _link_row("b-site.org", keyframe=1)
    assert _links(_link_row("a-site.com", **frame), keyframe) == frozenset()


def test_a_sampled_row_withholds_origin_traced_as_a_keyframe_row_does(tmp_path: Path) -> None:
    """B-127 (ADR-0023 section 3.9) as amended by ADR-0030 section 4: the record of a video."""
    gate_run = _gate_run(tmp_path)
    still = rec(cand("M1", "recompressed", "2011-01-01T00:00:00Z", attributions=[CREDIT]))
    assert earliest_tags(gate_run, still) == {C.ORIGIN_TRACED}
    other = cand("M2", "different", None, sampled_from=0, frame_time_s=1.25)
    video = rec(cand("M1", "recompressed", "2011-01-01T00:00:00Z", attributions=[CREDIT]), other)
    assert earliest_tags(gate_run, video) == frozenset()


def test_an_earliest_copy_that_drops_the_sampled_fields_is_a_predicate_error(
    tmp_path: Path,
) -> None:
    from tests.gate_records import evaluate

    gate_run = _gate_run(tmp_path)
    row = cand("M1", "recompressed", "2011-01-01T00:00:00Z", sampled_from=0, frame_time_s=1.25)
    good = rec(row)
    bad = {**good, "earliest": {**good["earliest"], "sampled_from": None, "frame_time_s": None}}
    found = evaluate(gate_run, "irr.firstseen/1", bad, pointer="/result/earliest",
                     target="H:authentic", family="firstseen")  # fmt: skip
    assert found.tags == frozenset()
    assert found.warnings


# --- AC3: alignment stability ---------------------------------------------------------------


def _pair(subject: Any, candidate: Any) -> tuple[align.Geometry, align.Comparison]:
    pair = align.align_pair(subject, candidate)
    assert pair is not None
    return pair


def _grey(path: Path) -> Any:
    with Image.open(path) as img:
        return align.luminance(np.asarray(img.convert("RGB")))


def test_least_squares_recovers_a_similarity_exactly() -> None:
    rng = np.random.default_rng(3)
    src = rng.uniform(0, 500, (40, 2))
    angle, scale = np.radians(1.3), 0.71
    rot = scale * np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
    dst = src @ rot.T + np.array([12.5, -7.25])
    found = align.least_squares_similarity(src, dst)
    assert np.allclose(found, np.hstack([rot, [[12.5], [-7.25]]]), atol=1e-9)


def test_the_refined_transform_is_the_same_for_two_ransac_seeds(media: MediaFixtures) -> None:
    """OpenCV's RANSAC draws its samples with an RNG of its own (`setRNGSeed` does not reach
    it), so a seed is simulated by the order of the matched points: two orders give RANSAC
    transforms that differ by half a pixel, and the same refined transform (to 1e-6)."""
    subject, candidate = _grey(media.camera), _grey(media.crop_rotated)
    found = align._matches(subject, candidate)
    assert found is not None
    src, dst = found
    raw, refined = [], []
    for seed in (0, 1):
        order = np.random.default_rng(seed).permutation(len(src))
        matrix = align._ransac(src[order], dst[order])
        assert matrix is not None
        raw.append(matrix)
        result = align.refine_similarity(src, dst, matrix)
        assert result is not None
        refined.append(result[0])
    assert float(np.abs(raw[0] - raw[1]).max()) > 1e-3  # the seeds disagree before refining
    assert float(np.abs(refined[0] - refined[1]).max()) <= 1e-6


def test_the_geometry_does_not_depend_on_the_ransac_order(
    media: MediaFixtures, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The same through `align_pair`: the classes are decided on the refined transform."""
    subject, candidate = _grey(media.camera), _grey(media.crop_rotated)
    results = []
    real = align._ransac
    for seed in (0, 1):

        def shuffled(src: Any, dst: Any, seed: int = seed) -> Any:
            order = np.random.default_rng(seed).permutation(len(src))
            return real(src[order], dst[order])

        monkeypatch.setattr(align, "_ransac", shuffled)
        pair = align.align_pair(subject, candidate)
        assert pair is not None
        results.append(pair)
    (geo_a, cmp_a), (geo_b, cmp_b) = results
    assert float(np.abs(geo_a.matrix - geo_b.matrix).max()) <= 1e-6
    assert align.pixel_class(geo_a, cmp_a) == align.pixel_class(geo_b, cmp_b) == "crop"
    assert cmp_a.psnr_db == pytest.approx(cmp_b.psnr_db, abs=1e-6)


def test_the_refinement_keeps_at_least_the_minimum_of_inliers() -> None:
    src = np.array([[0.0, 0.0], [10.0, 0.0], [0.0, 10.0]])
    assert align.refine_similarity(src, src, np.eye(2, 3)) is None  # 3 < MIN_INLIERS


# --- AC4 (Linux replay of R1): a small residual away from the border -------------------------


def _crop_with_patch(media: MediaFixtures, path: Path, size: tuple[int, int]) -> Path:
    """The central crop of the camera fixture with a striped patch of `size` at its centre."""
    x0, y0, x1, y1 = media.crop_box
    pixels = camera_pixels(media)[y0:y1, x0:x1]
    h, w = pixels.shape[:2]
    box = (w // 2 - size[0] // 2, h // 2 - size[1] // 2, *size)
    Image.fromarray(logo(pixels, box)).save(path)
    return path


def test_a_one_percent_residual_on_a_crop_is_edited_near_a_limit(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    path = _crop_with_patch(media, tmp_path / "r1.png", (48, 40))
    geo, cmp = _pair(_grey(media.camera), _grey(path))
    assert geo.relation == "similarity"
    assert align.pixel_class(geo, cmp) == "edited"
    assert 0.009 < cmp.area < 0.011  # 8 of 768 blocks
    assert cmp.psnr_unflagged_db > align.PSNR_CROP_DB + align.NEAR_PSNR_DB  # the rest: a crop
    assert not align.touches_border(cmp)
    assert not align.near_threshold(geo, cmp)  # none of the flags before ADR-0030 section 5
    assert align.small_residual(geo, cmp)
    run = make_run(tmp_path, media.camera, capsys)
    item = image_item(run, path, name="r1.png")
    (row,) = result_of(run_match(run, capsys, fetch_output(run, [item]))).candidates
    assert (row.cls, row.near_threshold, row.overlay) == ("edited", True, False)
    assert row.local_difference is not None  # still an edited row, with its mask
    fields = firstseen._row_fields(firstseen.Joined(candidate=row, image=item, page=None))
    dated = TimelineCandidate.model_validate(
        {**fields, "archived_at": "2015-06-01T00:00:00Z", "archive_status": "found",
         "page_first_archived_at": None}
    )  # fmt: skip
    record = rec(dated.model_dump(mode="json", by_alias=True))
    gate_run = _gate_run(tmp_path)
    found = tags(gate_run, record, "/result/candidates/0", "H:manipulated")
    assert C.LOCAL_EDIT not in found
    assert C.EARLIER_COPY not in tags(gate_run, record, "/result/candidates/0", "C1")


def test_a_one_percent_residual_of_a_same_size_copy_is_near_a_limit(media: MediaFixtures) -> None:
    pixels = logo(camera_pixels(media), (448, 320, 96, 96))  # 3 x 3 blocks: 1.17 %
    geo, cmp = _pair(_grey(media.camera), align.luminance(pixels))
    assert geo.relation == "same_size"
    assert align.pixel_class(geo, cmp) == "edited"
    assert cmp.area == pytest.approx(9 / 768)
    assert not align.near_threshold(geo, cmp)
    assert align.small_residual(geo, cmp)


def test_a_larger_or_a_low_psnr_edit_is_not_flagged(media: MediaFixtures) -> None:
    """At most 1.5 %, and only while the rest meets the copy class's limit."""
    pixels = logo(camera_pixels(media), (448, 320, 160, 128))  # 20 blocks: 2.6 %
    geo, cmp = _pair(_grey(media.camera), align.luminance(pixels))
    assert align.pixel_class(geo, cmp) == "edited"
    assert not align.small_residual(geo, cmp)
    assert not align.small_residual(geo, _with(cmp, area=0.01, psnr_unflagged_db=29.0))
    assert align.small_residual(geo, _with(cmp, area=0.015, psnr_unflagged_db=30.0))
    crop = align.Geometry("similarity", geo.matrix, 1.0, 0.0, 0.5, False, 100)
    assert align.small_residual(crop, _with(cmp, area=0.01, psnr_unflagged_db=29.0))
    assert match.thresholds(align)["near_edit_area"] == align.NEAR_EDIT_AREA == 0.015


def _with(cmp: align.Comparison, **fields: Any) -> align.Comparison:
    import dataclasses

    return dataclasses.replace(cmp, **fields)


def test_the_synthetic_edit_keeps_its_unflagged_class(classes: Any) -> None:
    """The M3 fixture's pasted patch (2 % of the overlap) stays `edited` without the flag."""
    _, result = classes
    row = by_name(result)["edited.jpg"]
    assert (row.cls, row.near_threshold) == ("edited", False)


@pytest.fixture
def classes(tmp_path: Path, media: MediaFixtures, capsys: Any) -> Any:
    run = make_run(tmp_path, media.camera, capsys)
    items = [image_item(run, media.edited, name="edited.jpg")]
    return run, result_of(run_match(run, capsys, fetch_output(run, items)))


# --- AC5: a border logo of 1.5 % or less is an overlay row ----------------------------------


def test_a_small_border_logo_is_an_unflagged_overlay_row(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    corner = (928, 0, 96, 96)  # 3 x 3 blocks in the top-right corner: 1.17 %
    pixels = logo(camera_pixels(media), corner)
    geo, cmp = _pair(_grey(media.camera), align.luminance(pixels))
    assert align.is_overlay(geo, cmp)
    assert align.small_residual(geo, cmp)  # would be flagged, were it not an overlay
    Image.fromarray(pixels).save(tmp_path / "logo.png")
    run = make_run(tmp_path, media.camera, capsys)
    (row,) = result_of(
        run_match(run, capsys, fetch_output(run, [image_item(run, tmp_path / "logo.png")]))
    ).candidates
    assert (row.cls, row.overlay, row.near_threshold) == ("near_duplicate", True, False)
    assert row.overlay_box == corner


def test_ffmpeg_reads_only_the_subject_file(tmp_path: Path) -> None:
    """The frame decoder's arguments: list form, the protocol and demuxer guards, a file URL."""
    from irr_common import video_frames

    args = video_frames.frame_args("ffmpeg", tmp_path / "-a:b.mp4", "video/mp4", 1.25,
                                   tmp_path / "f.png")  # fmt: skip
    assert args[args.index("-protocol_whitelist") + 1] == "file"
    assert args[args.index("-f") + 1] == "mov"
    assert args[args.index("-enable_drefs") + 1] == "0"
    assert args[args.index("-i") + 1].startswith("file:")
    assert args[args.index("-ss") + 1] == "1.250000"
    assert all(isinstance(a, str) for a in args)  # list form: no shell is involved


# --- Review follow-ups: the nearest keyframe, the budget, the pixel limit, determinism ----------


def _keyframe(index: int, pixels: Any, *, sha: str) -> match.Picture:
    image = Image.fromarray(pixels)
    return match.Picture(index, sha, image, align.luminance(pixels), phash(image),
                         dhash(image), is_flat(image))  # fmt: skip


def test_a_flat_first_keyframe_is_never_nearer_than_a_real_one() -> None:
    """A black frame 0 has no pHash; it must not win over the keyframe the copy shows."""
    black = np.zeros((SIZE[1], SIZE[0], 3), dtype=np.uint8)
    scene = make_scene(29, SIZE)
    frames = [_keyframe(0, black, sha="0" * 64), _keyframe(1, scene, sha="1" * 64)]
    sampler = match.FrameSampler.__new__(match.FrameSampler)
    sampler.keyframes = frames
    copy = Image.fromarray(scene).crop((8, 6, 312, 234)).resize(SIZE)
    assert sampler.nearest(copy, is_flat(copy)) == 1
    flat_copy = Image.fromarray(black)
    assert sampler.nearest(flat_copy, True) == 0  # a flat copy: dHash alone


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_the_decode_budget_is_exit_3(
    faded: tuple[RunDir, list[dict[str, Any]], Path],
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, _, video = faded
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    ticks = iter([0.0] + [match.FRAMES_BUDGET_S + 1.0] * 100)
    monkeypatch.setattr(match, "_clock", lambda: next(ticks))
    rel = fetch_output(run, [image_item(run, copy)])
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 3
    assert "longer than" in err


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_frame_over_the_pixel_limit_is_exit_4(
    faded: tuple[RunDir, list[dict[str, Any]], Path],
    tmp_path: Path,
    capsys: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run, _, video = faded
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    monkeypatch.setattr(video_frames, "MAX_FRAME_PIXELS", SIZE[0] * SIZE[1] - 1)
    rel = fetch_output(run, [image_item(run, copy)])
    code, _, err = cli(match.main, ["--run", str(run.path), "--fetch", rel], capsys)
    assert code == 4
    assert "pixels" in err
    assert not list((run.path / "match" / "frames").rglob("*.png"))


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_two_runs_on_a_video_give_the_same_rows(
    faded: tuple[RunDir, list[dict[str, Any]], Path], tmp_path: Path, capsys: Any
) -> None:
    run, _, video = faded
    copy = frame_copy(video, COPY_AT_S, tmp_path / "news-2015.jpg")
    rel = fetch_output(run, [image_item(run, copy)])
    first = result_of(run_match(run, capsys, rel)).model_dump(mode="json")
    second = result_of(run_match(run, capsys, rel)).model_dump(mode="json")
    assert first == second


def test_firstseen_rows_tie_the_sampled_fields_together() -> None:
    """As `MatchCandidate` does (audit hardening): a hand-written timeline row or earliest copy
    with half the fields, or with a keyframe as well, is refused."""
    from irr_common.firstseen_model import Earliest

    row = cand("M1", "recompressed", "2011-01-01T00:00:00Z")
    TimelineCandidate.model_validate({**row, "sampled_from": 0, "frame_time_s": 1.25})
    top: dict[str, Any] = {
        "candidate": "M1", "archived_at": "2011-01-01T00:00:00Z", "page_url": None,
        "image_url": "https://a.example/a.jpg", "attributions": [], "ai_statements": [],
    }  # fmt: skip
    for bad in ({"frame_time_s": 1.25}, {"sampled_from": 0},
                {"sampled_from": 0, "frame_time_s": 1.25, "keyframe": 0},
                {"sampled_from": -1, "frame_time_s": 1.25}):  # fmt: skip
        with pytest.raises(ValueError, match=r"sampled|keyframe|greater"):
            TimelineCandidate.model_validate({**row, **bad})
        with pytest.raises(ValueError, match=r"sampled|keyframe|greater"):
            Earliest.model_validate({**top, **bad})


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_real_local_edit_of_a_video_frame_stays_edited(
    faded: tuple[RunDir, list[dict[str, Any]], Path], tmp_path: Path, capsys: Any
) -> None:
    """ADR-0032 Q9: an `edited` keyframe row is also compared with the frames sampled near the
    keyframe, and keeps the better class. A real local edit (an object inserted into the first
    keyframe's frame) differs from every sampled frame in the same place, so the row stays
    `edited` (from the keyframe, or a sampled frame equal to it)."""
    run, frames, _ = faded
    edited = tmp_path / "inserted.jpg"
    pixels = np.asarray(Image.open(run.path / frames[0]["path"]).convert("RGB")).copy()
    pixels[90:150, 130:200] = (250, 20, 20)  # a red object, about 5 % of the frame
    Image.fromarray(pixels).save(edited, "JPEG", quality=92)
    row = by_name(result_of(run_match(run, capsys, fetch_output(run, [image_item(run, edited)]))))[
        "inserted.jpg"
    ]
    assert row.cls == "edited", row
