"""Tests for `evidence.py` (task M6-03), by acceptance criterion.

Boards come from the real scripts: the offline case `ooc-0001` (AC1), the provenance pipeline of
`tests/test_provenance_end_to_end.py` with an archived edited copy (AC2), `forensics.py` on the
M4-03 copy-move fixture (AC3), and `crop.py` crops cited by an `observed` item or a sun record
(AC4). Pixels are compared through the decoded JPEG with a tolerance, never as bytes across
platforms (AC7).
"""

import dataclasses
import json
import math
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import board
import context
import crop
import evidence
import forensics
import intake
import numpy as np
import pytest
import run_case
from irr_common import media
from irr_common.board_check import check_board
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.envelope import Envelope, InputRef, read_envelope
from irr_common.evidence_draw import MARK
from irr_common.evidence_model import HINT, NOTHING, SCHEMA, EvidenceResult, Panel, Rect
from irr_common.forensics_model import (
    COPY_MOVE_BOX_MARGIN_PX,
    CopyMoveSummary,
    ForensicPicture,
    ForensicsResult,
    MethodResult,
)
from irr_common.match_model import NEAR_DUP_CLASSES, MatchResult
from irr_common.report_inputs import VERDICT_FILE, StaleVerdictError, current_verdict
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import (
    REPO_ROOT,
    msys_spellings,
    need_tool,
    record_fetched_text,
    record_test_file,
)
from tests.context_fixtures import KYIV_NIGHT, KYIV_PLACE, make_crop
from tests.context_fixtures import make_run as make_sun_run
from tests.fixtures import forensics_fixtures as ff
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_provenance_end_to_end import Copy, candidate_index, pipeline

OOC = REPO_ROOT / "cases" / "ooc-0001"
TIME = '{"start": "2024-05-17T12:00Z", "end": "2024-05-17T13:00Z"}'
RUN_NAME = "20260101T000000Z-0000000a"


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


def ok(main: Callable[[list[str] | None], int], argv: list[str], capsys: Any) -> str:
    code, out, err = cli(main, argv, capsys)
    assert code == 0, err
    return out


def add(run: RunDir, capsys: Any, why: str = "The record shows it.", **fields: str) -> None:
    argv = ["evidence", "add", "--run", str(run.path), "--why", why]
    for key, value in fields.items():
        argv += [f"--{key.replace('_', '-')}", value]
    ok(board.main, argv, capsys)


def verdict(run: RunDir, capsys: Any) -> dict[str, Any]:
    out = ok(board.main, ["verdict", "--run", str(run.path), "--json"], capsys)
    report: dict[str, Any] = json.loads(out)["result"]
    return report


def draw(run: RunDir, capsys: Any, *extra: str) -> tuple[Envelope[EvidenceResult], str]:
    out = ok(evidence.main, ["--run", str(run.path), *extra], capsys)
    doc = read_envelope(run.path / "report" / "evidence.json", EvidenceResult)
    return doc, out


def pixels(path: Path) -> np.ndarray[Any, Any]:
    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.int16)


def canvas(run: RunDir) -> np.ndarray[Any, Any]:
    return pixels(run.path / "report" / "evidence.jpg")


def area(array: np.ndarray[Any, Any], rect: Rect) -> np.ndarray[Any, Any]:
    return array[rect.y : rect.y + rect.h, rect.x : rect.x + rect.w]


def scaled(path: Path, rect: Rect, *, stored: bool = False) -> np.ndarray[Any, Any]:
    """The source as the image draws it: oriented (or stored), scaled to the recorded box."""
    image = (media.open_image_stored if stored else media.open_image)(path).convert("RGB")
    upscale = rect.w > image.width or rect.h > image.height
    method = Image.Resampling.NEAREST if upscale else Image.Resampling.LANCZOS
    return np.asarray(image.resize((rect.w, rect.h), method), dtype=np.int16)


def panel(doc: Envelope[EvidenceResult], kind: str) -> Panel:
    return next(p for p in doc.result.panels if p.kind == kind)


def snapshot(run: RunDir) -> set[str]:
    return {p.relative_to(run.path).as_posix() for p in run.path.rglob("*") if p.is_file()}


def contains(outer: Rect, inner: tuple[int, int, int, int]) -> bool:
    x, y, w, h = inner
    return (
        outer.x <= x and outer.y <= y and outer.x + outer.w >= x + w and outer.y + outer.h >= y + h
    )


# --- AC1: the OUT_OF_CONTEXT case draws panels 1 and 3 ---------------------------------------


@pytest.fixture
def ooc_run(tmp_path: Path, no_real_network: None, monkeypatch: pytest.MonkeyPatch) -> RunDir:
    monkeypatch.setenv("IRR_OFFLINE", "1")
    outcomes = run_case.run_case(OOC, keep=tmp_path / "kept")
    assert outcomes[0].verdict is not None
    assert outcomes[0].verdict["verdict"] == "OUT_OF_CONTEXT"
    return RunDir.open(tmp_path / "kept" / "main" / RUN_NAME)


@pytest.mark.slow
def test_the_ooc_case_shows_the_subject_next_to_its_earliest_copy_and_a_timeline(
    ooc_run: RunDir, capsys: Any
) -> None:
    doc, out = draw(ooc_run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "timeline"]
    copy = panel(doc, "copy")
    assert copy.evidence == ["E1"]
    match = read_envelope(ooc_run.path / "match" / "match.json", MatchResult)
    earliest = next(c for c in match.result.candidates if c.id == "M2")
    assert [(p.role, p.path) for p in copy.pictures] == [
        ("subject", "input/camera.jpg"),
        ("copy", earliest.image.path),
    ]
    drawn = canvas(ooc_run)
    for picture in copy.pictures:
        assert picture.canvas.w <= 760
        assert picture.canvas.h <= 560
        expected = scaled(ooc_run.path / picture.path, picture.canvas)
        assert np.abs(area(drawn, picture.canvas) - expected).mean() < 8, picture.role
    other = scaled(ooc_run.path / match.result.candidates[0].image.path, copy.pictures[1].canvas)
    assert np.abs(area(drawn, copy.pictures[1].canvas) - other).mean() > 20  # not any picture
    label = next(lab for lab in copy.labels if lab.startswith("M2 "))
    assert "2015-03-01" in label
    assert "example.org" in label
    assert "recompressed" in label
    timeline = panel(doc, "timeline")
    dots = [m for m in timeline.marks if m.kind == "dot"]
    assert [m.label for m in dots] == [
        "1: M2 2015-03-01 | example.org | recompressed | archived before C1"
    ]
    (interval,) = [m for m in timeline.marks if m.kind == "interval"]
    assert interval.label.startswith("C1 claimed 2024-05-17")
    assert dots[0].canvas.x < interval.canvas.x  # the copy lies before the claimed time
    assert out.splitlines()[-2] == HINT
    assert {i.path for i in doc.inputs} == {
        VERDICT_FILE, "input/camera.jpg", earliest.image.path, "match/match.json",
        "timeline/firstseen.json",
    }  # fmt: skip


# --- AC2: an edited row's mask in red ---------------------------------------------------------


@pytest.fixture
def edited_run(tmp_path: Path, capsys: Any, media: MediaFixtures) -> RunDir:
    copies = [
        Copy("https://orig-site.com/photo", "https://orig-site.com/p.jpg", media.edited,
             archived="20150301120000"),
        Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
             media.recompressed, archived="20160301120000"),
    ]  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, copies, [("time", TIME)])
    i = candidate_index(run, record, "edited")
    add(run, capsys, target="H:manipulated", direction="supports", kind="computed",
        strength="20", family="firstseen", file=record,
        pointer=f"/result/candidates/{i}")  # fmt: skip
    assert verdict(run, capsys)["verdict"] == "MANIPULATED"
    return run


@pytest.mark.slow
def test_an_edited_row_draws_its_mask_in_red_inside_the_recorded_box(
    edited_run: RunDir, capsys: Any
) -> None:
    doc, _ = draw(edited_run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "edit", "timeline"]
    edit = panel(doc, "edit")
    (mark,) = edit.marks
    assert mark.kind == "mask"
    (match_path,) = sorted((edited_run.path / "match").glob("match-*.json"))
    match = read_envelope(match_path, MatchResult)
    row = next(c for c in match.result.candidates if c.cls == "edited")
    assert row.local_difference is not None
    assert mark.source == Rect(**dict(zip("xywh", row.local_difference.bbox, strict=True)))
    subject = edit.pictures[mark.picture or 0]
    assert subject.role == "subject"
    drawn = area(canvas(edited_run), subject.canvas)
    under = scaled(edited_run.path / subject.path, subject.canvas)
    with Image.open(edited_run.path / row.local_difference.mask.path) as mask_image:
        flags = np.asarray(mask_image.convert("L").resize(
            (subject.canvas.w, subject.canvas.h), Image.Resampling.NEAREST)) > 0  # fmt: skip
    inner = np.zeros_like(flags)
    inner[3:-3, 3:-3] = flags[3:-3, 3:-3] & flags[:-6, 3:-3] & flags[6:, 3:-3]
    inner[3:-3, 3:-3] &= flags[3:-3, :-6] & flags[3:-3, 6:]  # away from the mask's edges
    assert inner.sum() > 50
    blend = (under + np.array(MARK, dtype=np.int16)) // 2
    assert np.abs(drawn[inner] - blend[inner]).mean() < 10  # red at 50 % over the subject
    assert (drawn[inner][:, 0] - drawn[inner][:, 1]).mean() > 50
    # the mask lies inside the recorded box, and nothing red is laid outside the mask
    rows, cols = (list(map(int, axis)) for axis in np.nonzero(flags))
    local = Rect(x=mark.canvas.x - subject.canvas.x, y=mark.canvas.y - subject.canvas.y,
                 w=mark.canvas.w, h=mark.canvas.h)  # fmt: skip
    assert contains(local, (min(cols), min(rows), max(cols) - min(cols) + 1,
                            max(rows) - min(rows) + 1))  # fmt: skip
    clear = ~flags
    clear[
        max(0, local.y - 4) : local.y + local.h + 4, max(0, local.x - 4) : local.x + local.w + 4
    ] = False
    assert np.abs(drawn[clear] - under[clear]).mean() < 8
    assert row.local_difference.mask in edit.records
    assert row.local_difference.mask.path in {i.path for i in doc.inputs}
    assert any("differs here" in label for label in edit.labels)
    assert any("not which one was changed" in label for label in edit.labels)


# --- AC3: forensic maps and regions, copy_move boxes grown ------------------------------------


@pytest.fixture
def forensic_run(tmp_path: Path, capsys: Any) -> RunDir:
    (tmp_path / "src").mkdir()
    subject = ff.save_jpeg(ff.copied_pixels(), tmp_path / "src" / "copied.jpg", quality=95)
    target = tmp_path / "runs" / RUN_NAME
    ok(board.main, ["init", "--run", str(target), "--subject", str(subject),
                    "--context", "A picture"], capsys)  # fmt: skip
    run = RunDir.open(target)
    ok(intake.main, ["--run", str(run.path)], capsys)
    out = ok(forensics.main, ["--run", str(run.path), "--method", "ela", "--method",
                              "copy_move"], capsys)  # fmt: skip
    record = out.rstrip().rsplit("-> ", 1)[1].removeprefix(run.path.as_posix() + "/")
    for method, family in (("copy_move", "copy-move"), ("ela", "ela")):
        add(run, capsys, target="H:manipulated", direction="supports", kind="detector",
            strength="2", family=family, file=record,
            pointer=f"/result/pictures/0/methods/{method}")  # fmt: skip
    verdict(run, capsys)
    return run


@pytest.mark.slow
def test_forensic_items_draw_maps_and_grown_copy_move_boxes(
    forensic_run: RunDir, capsys: Any
) -> None:
    doc, _ = draw(forensic_run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "forensics"]  # M6-16: subject first
    found = panel(doc, "forensics")
    assert found.evidence == ["E1", "E2"]
    assert "copy_move: detector, not decisive" in found.labels
    assert "ela: detector, not decisive" in found.labels
    assert [p.role for p in found.pictures] == ["analysed", "map", "analysed", "map"]
    (record_path,) = sorted((forensic_run.path / "forensics").glob("forensics-*.json"))
    record = read_envelope(record_path, ForensicsResult)
    cm = record.result.pictures[0].methods["copy_move"]
    pairs = [m for m in found.marks if m.kind == "pair"]
    assert [m.label for m in pairs] == ["1 source", "1 target"]
    width, height = record.result.pictures[0].width, record.result.pictures[0].height
    m = COPY_MOVE_BOX_MARGIN_PX
    for mark, region in zip(pairs, cm.regions, strict=True):
        x0, y0 = max(0, region.x - m), max(0, region.y - m)
        x1 = min(width, region.x + region.width + m)
        y1 = min(height, region.y + region.height + m)
        assert mark.source == Rect(x=x0, y=y0, w=x1 - x0, h=y1 - y0)
    grown = [m.source for m in pairs]
    assert grown[0] is not None
    assert grown[1] is not None
    assert contains(grown[0], ff.CM_SOURCE)  # B-168: the grown box covers the block
    assert contains(grown[1], ff.CM_TARGET)
    drawn = canvas(forensic_run)
    analysed = found.pictures[0]
    expected = scaled(forensic_run.path / analysed.path, analysed.canvas, stored=True)
    assert np.abs(area(drawn, analysed.canvas) - expected).mean() < 12
    edge = pairs[0].canvas  # the box's left edge is drawn red
    column = drawn[edge.y + 2 : edge.y + edge.h - 2, edge.x]
    assert (column[:, 0] - column[:, 1]).mean() > 80


def forensic_entry(method: str, params: dict[str, Any], summary: Any, map_size: int) -> Any:
    """A cited forensic method as `evidence.py` holds it, on a 4000x3000 picture."""
    regions: list[dict[str, Any]] = []
    if isinstance(summary, CopyMoveSummary):
        box = {"x": 1000, "y": 800, "width": 200, "height": 150}
        for direction, x in (("source", 1000), ("target", 2000)):
            regions.append({**box, "x": x, "rank": 1, "score": 40.0, "area_fraction": 0.0025,
                            "direction": direction})  # fmt: skip
    result = MethodResult.model_validate(
        {"status": "ok", "reason": None, "params": params, "summary": summary,
         "regions": regions, "map": {"path": f"forensics/maps/m-{method}.png", "sha256": "0" * 64}}
    )  # fmt: skip
    picture = ForensicPicture.model_validate(
        {"path": "input/big.jpg", "sha256": "1" * 64, "keyframe": None, "width": 4000,
         "height": 3000, "coordinates": "stored", "methods": {method: result.model_dump()}}
    )  # fmt: skip
    ref = InputRef(path="forensics/f.json", sha256="2" * 64)
    assert result.map is not None
    return evidence.Forensic(["E1"], ref, picture, method, result, result.map), map_size


def test_a_map_of_a_reduced_picture_covers_its_blocks_at_full_size() -> None:
    """`noise` on a picture over 40 Mpx runs on an area-reduced copy (`summary.scale` < 1): its
    map has one pixel per 32 px block of the reduced copy, so it covers `blocks x 32 / scale`
    full-size pixels, not `blocks x 32`. Placed by the full-size picture, a person sees each
    region's block where the region is."""
    summary = {"scale": 0.5, "sigma_median": 1.0, "log_mad": 0.1, "defined_fraction": 1.0,
               "flagged_fraction": 0.0}  # fmt: skip
    entry, _ = forensic_entry("noise", {"block": 32}, summary, 0)
    # 2000x1500 reduced copy: 62x46 whole blocks, 1984x1472 reduced px = 3968x2944 full-size
    assert evidence.map_extent(entry, 4000, 3000, (62, 46)) == (3968, 2944)
    full = {**summary, "scale": 1.0}
    entry, _ = forensic_entry("noise", {"block": 32}, full, 0)
    assert evidence.map_extent(entry, 4000, 3000, (125, 93)) == (4000, 2976)
    entry, _ = forensic_entry("ela", {"block": 16}, {"scale": 1.0, "block_median": 1.0,
                              "block_mad": 1.0, "flagged_fraction": 0.0}, 0)  # fmt: skip
    assert evidence.map_extent(entry, 4000, 3000, (250, 187)) == (4000, 2992)


def test_a_copy_move_margin_on_a_reduced_picture_is_in_full_size_pixels() -> None:
    """`copy_move` analyses a picture over 2048 px on a reduced copy: the margin (analysed
    pixels) grows by 1 / scale in the full-size pixels the boxes are given in, and the map (a
    mask at analysed scale) covers the whole picture."""
    summary = {"pairs": [{"rank": 1, "source": {"x": 1000, "y": 800, "width": 200, "height": 150},
                          "target": {"x": 2000, "y": 800, "width": 200, "height": 150},
                          "inliers": 40, "scale": 1.0, "rotation_deg": 0.0,
                          "translation": [1000.0, 0.0], "correlation": 0.95, "verified": True}],
               "keypoints": 8000, "matches": 300, "scale": 0.512}  # fmt: skip
    entry, _ = forensic_entry("copy_move", {}, CopyMoveSummary.model_validate(summary), 0)
    margin = math.ceil(COPY_MOVE_BOX_MARGIN_PX / 0.512)  # 24 full-size px
    source = evidence.region_box(entry, entry.result.regions[0], 4000, 3000)
    assert source == Rect(x=1000 - margin, y=800 - margin, w=200 + 2 * margin, h=150 + 2 * margin)
    edge = entry.result.regions[1].model_copy(update={"x": 3790, "y": 2900})
    clamped = evidence.region_box(entry, edge, 4000, 3000)
    assert (clamped.x + clamped.w, clamped.y + clamped.h) == (4000, 3000)  # within the picture
    assert evidence.map_extent(entry, 4000, 3000, (2048, 1536)) == (4000, 3000)


def test_the_margin_is_exported_from_the_forensics_module() -> None:
    from irr_common import forensics as fx

    assert fx.COPY_MOVE_BOX_MARGIN_PX == COPY_MOVE_BOX_MARGIN_PX == 12


# --- a video subject: the keyframe its match row compares ------------------------------------


@pytest.mark.slow
def test_a_video_subject_is_drawn_as_the_keyframe_its_row_compares(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    """For a video the subject picture is the keyframe the match row names (`keyframe`), read
    from the keyframes record among the match record's inputs and hashed against it."""
    ffmpeg = need_tool("ffmpeg")
    if media.video is None:
        pytest.fail("the video fixture is missing although ffmpeg is installed")
    frame = tmp_path / "frame.png"
    argv = [ffmpeg, "-v", "error", "-i", str(media.video), "-frames:v", "1", str(frame)]
    # the test's own ffmpeg (shutil.which) on the fixture video: no untrusted input
    subprocess.run(argv, check=True, capture_output=True, timeout=60)  # noqa: S603
    copy_jpg = tmp_path / "frame.jpg"
    with Image.open(frame) as image:
        image.convert("RGB").save(copy_jpg, "JPEG", quality=85)
    video_media = dataclasses.replace(media, camera=media.video)
    copies = [Copy("https://old-news.com/2015/clip", "https://img.old-news.com/still.jpg",
                   copy_jpg, archived="20150301120000")]  # fmt: skip
    run, record = pipeline(tmp_path, capsys, video_media, copies, [("time", TIME)])
    timeline = json.loads((run.path / record).read_text("utf-8"))["result"]["candidates"]
    i, row = next((n, c) for n, c in enumerate(timeline) if c["class"] in NEAR_DUP_CLASSES)
    assert row["keyframe"] is not None
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="20",
        family="firstseen", file=record, pointer=f"/result/candidates/{i}")  # fmt: skip
    verdict(run, capsys)
    doc, _ = draw(run, capsys)
    copy = panel(doc, "copy")
    subject = copy.pictures[0]
    sha8 = load_board(run).subject_files[0].sha256[:8]
    keyframes = json.loads(
        (run.path / "intake" / "keyframes" / sha8 / "keyframes.json").read_text("utf-8")
    )["result"]["frames"]
    expected = keyframes[row["keyframe"]]
    assert (subject.role, subject.path, subject.sha256) == (
        "subject", expected["path"], expected["sha256"]
    )  # fmt: skip
    assert f"subject: {expected['path']} keyframe {row['keyframe']}" in copy.labels
    drawn = area(canvas(run), subject.canvas)
    assert np.abs(drawn - scaled(run.path / subject.path, subject.canvas)).mean() < 8
    inputs = {i.path for i in doc.inputs}
    assert {expected["path"], f"intake/keyframes/{sha8}/keyframes.json"} <= inputs


@pytest.mark.slow
@pytest.mark.parametrize(
    "value",
    [
        '{"start": "0001-01-01T00:00Z", "end": "0001-01-02T00:00Z"}',
        '{"start": "1945-05-08T00:00Z", "end": "1945-05-08T23:59Z"}',
        '{"start": "9999-12-30T00:00Z", "end": "9999-12-31T23:59Z"}',
    ],
    ids=["year-1", "before-1970", "year-9999"],
)
def test_claims_at_the_ends_of_the_calendar_are_drawn(
    tmp_path: Path, capsys: Any, media: MediaFixtures, value: str
) -> None:
    """The axis is padded by 3 % of its range: near year 1 or 9999 it is clamped to the
    calendar, and dates before 1970 are computed without `fromtimestamp` (which refuses
    negative values on Windows)."""
    copies = [Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
                   media.recompressed, archived="20150301120000")]  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, copies, [("time", value)])
    i = candidate_index(run, record, "recompressed")
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="20",
        family="firstseen", file=record, pointer=f"/result/candidates/{i}")  # fmt: skip
    verdict(run, capsys)
    doc, _ = draw(run, capsys)
    timeline = panel(doc, "timeline")
    (interval,) = [m for m in timeline.marks if m.kind == "interval"]
    assert interval.label.startswith(f"C1 claimed {value[11:21]}")
    (dot,) = [m for m in timeline.marks if m.kind == "dot"]
    assert (dot.canvas.x < interval.canvas.x) == value.startswith('{"start": "9')


# --- AC4: crops cited by an observed item or a sun record -------------------------------------


@pytest.fixture
def crop_run(tmp_path: Path, capsys: Any, media: MediaFixtures) -> RunDir:
    target = tmp_path / "runs" / RUN_NAME
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                    "--context", "A flood in X"], capsys)  # fmt: skip
    run = RunDir.open(target)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "event",
                    "--text", "The picture shows the flood in X."], capsys)  # fmt: skip
    ok(intake.main, ["--run", str(run.path)], capsys)
    out = ok(crop.main, ["--run", str(run.path), "--from", "input/camera.jpg",
                         "--box", "100,80,200,150"], capsys)  # fmt: skip
    png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
    add(run, capsys, target="C1", direction="supports", kind="observed", strength="2", file=png)
    verdict(run, capsys)
    return run


def test_an_observed_crop_is_boxed_at_its_recorded_place(crop_run: RunDir, capsys: Any) -> None:
    doc, _ = draw(crop_run, capsys)
    assert [p.kind for p in doc.result.panels] == ["copy", "crops"]  # M6-16: subject first
    crops = panel(doc, "crops")
    (mark,) = crops.marks
    assert (mark.kind, mark.label) == ("crop", "E1: looked here")
    assert mark.source == Rect(x=100, y=80, w=200, h=150)
    source, cut = crops.pictures
    assert (source.role, source.path, cut.role) == ("source", "input/camera.jpg", "crop")
    sx, sy = source.canvas.w / source.width, source.canvas.h / source.height
    assert abs(mark.canvas.x - (source.canvas.x + 100 * sx)) <= 1
    assert abs(mark.canvas.y - (source.canvas.y + 80 * sy)) <= 1
    assert abs(mark.canvas.w - 200 * sx) <= 2
    assert abs(mark.canvas.h - 150 * sy) <= 2
    drawn = canvas(crop_run)
    edge = drawn[mark.canvas.y + 2 : mark.canvas.y + mark.canvas.h - 2, mark.canvas.x]
    assert (edge[:, 0] - edge[:, 1]).mean() > 80
    expected = scaled(crop_run.path / cut.path, cut.canvas)
    assert np.abs(area(drawn, cut.canvas) - expected).mean() < 8
    assert "E1: looked here" in crops.labels


def test_crops_past_the_limit_are_counted_not_drawn(crop_run: RunDir, capsys: Any) -> None:
    for n in range(evidence.MAX_CROPS):
        out = ok(crop.main, ["--run", str(crop_run.path), "--from", "input/camera.jpg",
                             "--box", f"{10 + 20 * n},10,16,16"], capsys)  # fmt: skip
        png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
        add(crop_run, capsys, target="C1", direction="supports", kind="observed", strength="2",
            file=png)  # fmt: skip
    verdict(crop_run, capsys)
    doc, out = draw(crop_run, capsys)
    crops = panel(doc, "crops")
    assert crops.omitted == 1
    assert len(crops.marks) == evidence.MAX_CROPS
    assert crops.evidence == [f"E{n}" for n in range(1, evidence.MAX_CROPS + 1)]
    assert crops.labels[0].endswith("(+1 more cited, not drawn)")
    assert ", +1 more;" in out


def test_a_sun_record_draws_the_crop_it_names(tmp_path: Path, capsys: Any) -> None:
    run = make_sun_run(tmp_path, capsys, KYIV_NIGHT, KYIV_PLACE)
    make_crop(run)
    out = ok(crop.main, ["--run", str(run.path), "--from", "crops/street.png", "--box", "4,2,16,8"],
             capsys)  # fmt: skip
    png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
    ok(context.main, ["sun", "--run", str(run.path), "--time", "C1", "--place", "C2", "--crop",
                      png, "--shows", "direct-sunlight"], capsys)  # fmt: skip
    (record,) = sorted((run.path / "context").glob("sun-*.json"))
    add(run, capsys, target="C1", direction="contradicts", kind="computed", strength="8",
        family="sun", file=record.relative_to(run.path).as_posix(),
        pointer="/result/rules/0")  # direct sunlight at night  # fmt: skip
    verdict(run, capsys)
    doc, _ = draw(run, capsys)
    crops = panel(doc, "crops")
    assert crops.evidence == ["E1"]
    (mark,) = crops.marks
    assert mark.source == Rect(x=4, y=2, w=16, h=8)
    assert crops.pictures[0].path == "crops/street.png"


# --- AC5: a stale or missing verdict, nothing to draw -----------------------------------------


def test_a_missing_verdict_is_exit_1_and_writes_nothing(crop_run: RunDir, capsys: Any) -> None:
    (crop_run.path / VERDICT_FILE).unlink()
    before = snapshot(crop_run)
    code, _, err = cli(evidence.main, ["--run", str(crop_run.path)], capsys)
    assert code == 1
    assert "run board.py verdict first" in err
    assert snapshot(crop_run) == before


@pytest.mark.parametrize("change", ["claim", "verdict_result", "cited_file", "revision"])
def test_a_stale_verdict_is_exit_1_and_writes_nothing(
    crop_run: RunDir, capsys: Any, change: str
) -> None:
    path = crop_run.path / VERDICT_FILE
    if change == "claim":  # the board moved on after the verdict
        ok(board.main, ["claim", "add", "--run", str(crop_run.path), "--kind", "other",
                        "--text", "Another claim."], capsys)  # fmt: skip
    elif change == "verdict_result":  # a hand edit of the stored verdict
        data = json.loads(path.read_text("utf-8"))
        data["result"]["verdict"] = "AUTHENTIC"
        path.write_text(json.dumps(data), "utf-8")
    elif change == "cited_file":  # a cited crop replaced: check finds a violation
        crop_png = load_board(crop_run).evidence[0].file
        Image.new("RGB", (200, 150), (1, 2, 3)).save(crop_run.path / crop_png)
    else:
        data = json.loads(path.read_text("utf-8"))
        data["params"]["board_revision"] = 1
        path.write_text(json.dumps(data), "utf-8")
    before = snapshot(crop_run)
    code, _, err = cli(evidence.main, ["--run", str(crop_run.path)], capsys)
    assert code == 1
    assert "run board.py verdict first" in err
    assert snapshot(crop_run) == before


def test_a_verdict_reached_through_a_link_is_exit_1(
    crop_run: RunDir, capsys: Any, tmp_path: Path
) -> None:
    outside = tmp_path / "elsewhere"
    shutil.move(crop_run.path / "report", outside)
    try:
        (crop_run.path / "report").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    code, _, err = cli(evidence.main, ["--run", str(crop_run.path)], capsys)
    assert code == 4  # the default --out would lead out of the run: refused first
    assert "outside the run" in err
    assert not (outside / "evidence.json").exists()
    with pytest.raises(StaleVerdictError, match="through a link"):
        current_verdict(crop_run)


def test_a_board_without_drawable_citations_is_exit_1(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    target = tmp_path / "runs" / RUN_NAME
    ok(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                    "--context", "A flood in X"], capsys)  # fmt: skip
    run = RunDir.open(target)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "event", "--text",
                    "The picture shows the flood in X."], capsys)  # fmt: skip
    ok(intake.main, ["--run", str(run.path)], capsys)
    page = record_fetched_text(run, "https://news-site.com/a", "The flood in X was on Monday.\n")
    add(run, capsys, target="C1", direction="supports", kind="read", strength="2", file=page,
        quote="The flood in X was on Monday")  # fmt: skip
    add(run, capsys, target="C1", direction="supports", kind="observed", strength="2",
        file="input/camera.jpg")  # the whole subject: no crop  # fmt: skip
    verdict(run, capsys)
    before = snapshot(run)
    code, _, err = cli(evidence.main, ["--run", str(run.path)], capsys)
    assert code == 1
    assert NOTHING in err
    assert snapshot(run) == before


# --- AC6: no agent text reaches the image -----------------------------------------------------

MARKER = "ZQXJ-MARKER-1234"


def agent_texts_run(tmp_path: Path, capsys: Any, media: MediaFixtures, marked: bool) -> RunDir:
    text = f"The picture was taken on 17 May 2024 {MARKER if marked else 'as stated'}."
    copies = [Copy("https://old-news.com/2015/flood", "https://img.old-news.com/f.jpg",
                   media.recompressed, archived="20150301120000")]  # fmt: skip
    run, record = pipeline(tmp_path, capsys, media, copies)
    ok(board.main, ["claim", "add", "--run", str(run.path), "--kind", "time", "--text", text,
                    "--value", TIME], capsys)  # fmt: skip
    why = f"The archive dates it {MARKER if marked else 'earlier'}."
    i = candidate_index(run, record, "recompressed")
    add(run, capsys, why, target="C1", direction="contradicts", kind="computed", strength="20",
        family="firstseen", file=record, pointer=f"/result/candidates/{i}")  # fmt: skip
    quote = f"the flood photo {MARKER if marked else 'shows the river'}"
    page = record_fetched_text(run, "https://news-site.com/a", f"Text: {quote} today.\n")
    add(run, capsys, why, target="C1", direction="supports", kind="read", strength="2",
        file=page, quote=quote)  # fmt: skip
    out = ok(crop.main, ["--run", str(run.path), "--from", "input/camera.jpg",
                         "--box", "10,10,64,48"], capsys)  # fmt: skip
    png = next(line.split()[1] for line in out.splitlines() if line.startswith("crop: "))
    add(run, capsys, why, target="C1", direction="supports", kind="observed", strength="2",
        file=png)  # fmt: skip
    verdict(run, capsys)
    return run


@pytest.mark.slow
def test_agent_text_never_reaches_the_image(
    tmp_path: Path, capsys: Any, media: MediaFixtures
) -> None:
    plain = agent_texts_run(tmp_path / "plain", capsys, media, marked=False)
    marked = agent_texts_run(tmp_path / "marked", capsys, media, marked=True)
    assert MARKER in (marked.path / "board.json").read_text("utf-8")
    plain_doc, _ = draw(plain, capsys)
    marked_doc, _ = draw(marked, capsys)
    assert [p.kind for p in marked_doc.result.panels] == ["copy", "timeline", "crops"]
    assert np.array_equal(canvas(plain), canvas(marked))

    def drawn(doc: Envelope[EvidenceResult]) -> list[Any]:
        # record hashes differ: every envelope carries its own created_at
        return [(p.kind, p.evidence, p.pictures, p.marks, p.labels) for p in doc.result.panels]

    assert drawn(plain_doc) == drawn(marked_doc)
    assert MARKER not in json.dumps(marked_doc.model_dump(mode="json"))


# --- AC7: deterministic -----------------------------------------------------------------------


def test_two_runs_give_the_same_result_and_jpeg_bytes(crop_run: RunDir, capsys: Any) -> None:
    first, _ = draw(crop_run, capsys)
    first_bytes = (crop_run.path / "report" / "evidence.jpg").read_bytes()
    second, _ = draw(crop_run, capsys)
    assert second.result == first.result
    assert (crop_run.path / "report" / "evidence.jpg").read_bytes() == first_bytes
    assert first.result.image.path == "report/evidence.jpg"
    with Image.open(crop_run.path / "report" / "evidence.jpg") as image:
        assert (image.format, image.width) == ("JPEG", 1600)
        assert image.height == first.result.height
        assert not image.getexif()
        assert "icc_profile" not in image.info


# --- AC8: never cited -------------------------------------------------------------------------


def test_the_evidence_record_cannot_be_cited(crop_run: RunDir, capsys: Any) -> None:
    draw(crop_run, capsys)
    data = (crop_run.path / "report" / "evidence.json").read_bytes()
    copied = record_test_file(crop_run, "notes/evidence.json", data)  # recorded under its schema
    base = ["evidence", "add", "--run", str(crop_run.path), "--target", "C1", "--direction",
            "supports", "--strength", "2", "--why", "The image shows it."]  # fmt: skip
    for kind, extra in (("computed", ["--family", "match"]), ("inferred", [])):
        for file in ("report/evidence.json", copied.path):
            code, _, err = cli(board.main, [*base, "--kind", kind, *extra, "--file", file], capsys)
            assert code == 2, (kind, file)
            assert "never evidence" in err
    code, _, err = cli(board.main, [*base, "--kind", "observed", "--file",
                                    "report/evidence.jpg"], capsys)  # fmt: skip
    assert code == 2
    assert "never evidence" in err
    stored = load_board(crop_run)
    item = stored.evidence[0].model_copy(
        update={"id": "E2", "kind": "inferred", "file": copied.path,
                "file_sha256": copied.sha256, "cited_schema": SCHEMA}
    )  # fmt: skip
    result, _ = check_board(stored.model_copy(update={"evidence": [*stored.evidence, item]}),
                            crop_run)  # fmt: skip
    assert "BOARD_OUTPUT_CITED" in [i.code for i in result.violations if i.evidence_id == "E2"]


# --- AC9: script contract ---------------------------------------------------------------------


def test_the_envelope_and_the_summary(crop_run: RunDir, capsys: Any) -> None:
    doc, out = draw(crop_run, capsys)
    assert (doc.schema_, doc.tool, doc.params) == (SCHEMA, "evidence", {})
    assert not doc.network.used
    lines = out.splitlines()
    assert len(lines) <= 25
    assert lines[0].startswith("copy: no item;")  # the subject, shown for orientation
    assert lines[1].startswith("crops: E1;")
    assert lines[-2] == HINT
    assert lines[-1] == f"-> {(crop_run.path / 'report' / 'evidence.json').as_posix()}"
    assert [i.path for i in doc.inputs] == sorted(i.path for i in doc.inputs)
    assert VERDICT_FILE in [i.path for i in doc.inputs]
    raw = json.loads((crop_run.path / "report" / "evidence.json").read_text("utf-8"))
    assert raw["schema"] == SCHEMA


def test_help_says_what_the_image_does_not_mean(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        evidence.build_parser().parse_args(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "it is not evidence itself" in text
    assert "not which one was changed" in text
    assert "a place to look, not a finding" in text


@pytest.mark.parametrize(
    "out",
    ["board.json", "intake/intake.json", "evidence.json", "report/evidence.jpg",
     "report/verdict.json", "REPORT/Verdict.json", "REPORT/e.json", "report/report.json",
     "report/Report.JSON", "../outside.json", "input/e.json"],
)  # fmt: skip
def test_a_refused_out_is_exit_4_and_writes_nothing(
    crop_run: RunDir, capsys: Any, out: str
) -> None:
    before = snapshot(crop_run)
    verdict_bytes = (crop_run.path / VERDICT_FILE).read_bytes()
    code, _, _ = cli(evidence.main, ["--run", str(crop_run.path), "--out", out], capsys)
    assert code == 4
    assert snapshot(crop_run) == before
    assert (crop_run.path / VERDICT_FILE).read_bytes() == verdict_bytes


def test_an_absolute_out_spelled_other_than_report_is_exit_4(crop_run: RunDir, capsys: Any) -> None:
    """`report/` must be spelled exactly so, also where the file system ignores case (Windows,
    where resolving the path would give the existing folder's spelling)."""
    before = snapshot(crop_run)
    out = str(crop_run.path / "REPORT" / "e.json")
    code, _, _ = cli(evidence.main, ["--run", str(crop_run.path), "--out", out], capsys)
    assert code == 4
    assert snapshot(crop_run) == before


def test_b227_git_bash_forms_are_exit_4_on_every_platform(crop_run: RunDir, capsys: Any) -> None:
    """`/c/...` and `/tmp/...` that reach the script unconverted are not mapped (B-227): the
    same exit code on Linux and on Windows, through the helper `report.py` shares."""
    before = snapshot(crop_run)
    for out in msys_spellings(crop_run.path / "report" / "e.json"):
        code, _, _ = cli(evidence.main, ["--run", str(crop_run.path), "--out", out], capsys)
        assert code == 4, out
    assert snapshot(crop_run) == before


def test_an_out_that_climbs_back_into_the_run_is_accepted(crop_run: RunDir, capsys: Any) -> None:
    """Only the in-run tail of `--out` must spell `report`; a prefix that resolves into the run
    is not read for its spelling."""
    out = f"../{crop_run.path.name}/report/back.json"
    ok(evidence.main, ["--run", str(crop_run.path), "--out", out], capsys)
    assert (crop_run.path / "report" / "back.json").is_file()


def test_an_absolute_out_through_a_linked_prefix_is_accepted(
    crop_run: RunDir, capsys: Any, tmp_path: Path
) -> None:
    """The run's prefix may be spelled through a link (a symlink, `/tmp` on macOS): the
    spelling check reads only the part inside the run."""
    link = tmp_path / "linked-runs"
    try:
        link.symlink_to(crop_run.path.parent, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    out = str(link / crop_run.path.name / "report" / "linked.json")
    ok(evidence.main, ["--run", str(crop_run.path), "--out", out], capsys)
    assert (crop_run.path / "report" / "linked.json").is_file()


@pytest.mark.parametrize(
    ("given", "spelled"),
    [("report/e.json", "report"), ("./report/e.json", "report"), ("report/x/../e.json", "report"),
     ("REPORT/e.json", "REPORT"), ("../{run}/report/e.json", "report"),
     ("../{run}/REPORT/e.json", "REPORT"), ("{abs}/report/e.json", "report"),
     ("{abs}/Report/e.json", "Report"), ("e.json", "e.json")],
)  # fmt: skip
def test_spelled_first_reads_the_callers_spelling_inside_the_run(
    crop_run: RunDir, given: str, spelled: str
) -> None:
    """Checked on every platform, also where the file system keeps case (Linux)."""
    text = given.format(run=crop_run.path.name, abs=crop_run.path.as_posix())
    assert crop_run.spelled_first(text) == spelled


def test_a_link_under_report_that_changes_depth_is_read_by_its_name(
    crop_run: RunDir, capsys: Any
) -> None:
    """`report/lnk` leading to `report/a/b`: the caller spelled `report`, so it is accepted."""
    deep = crop_run.path / "report" / "a" / "b"
    deep.mkdir(parents=True)
    try:
        (crop_run.path / "report" / "lnk").symlink_to(deep, target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    assert crop_run.spelled_first("report/lnk/e.json") == "report"
    ok(evidence.main, ["--run", str(crop_run.path), "--out", "report/lnk/e.json"], capsys)
    assert (deep / "e.json").is_file()


def test_another_out_under_report_writes_the_picture_next_to_it(
    crop_run: RunDir, capsys: Any
) -> None:
    ok(evidence.main, ["--run", str(crop_run.path), "--out", "report/second.json"], capsys)
    doc = read_envelope(crop_run.path / "report" / "second.json", EvidenceResult)
    assert doc.result.image.path == "report/second.jpg"
    assert (crop_run.path / "report" / "second.jpg").is_file()


@pytest.mark.slow
def test_a_drawn_side_file_changed_since_its_record_is_exit_2(ooc_run: RunDir, capsys: Any) -> None:
    """The copy's picture is no cited file (`check` does not hash it); the match record names
    its sha256, and the image draws only those bytes."""
    match = read_envelope(ooc_run.path / "match" / "match.json", MatchResult)
    picture = ooc_run.path / match.result.candidates[1].image.path
    picture.write_bytes(picture.read_bytes() + b"\0")
    before = snapshot(ooc_run)
    code, _, err = cli(evidence.main, ["--run", str(ooc_run.path)], capsys)
    assert code == 2
    assert f"{match.result.candidates[1].image.path} is missing or has changed since" in err
    assert snapshot(ooc_run) == before


def test_a_missing_run_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    code, _, _ = cli(evidence.main, ["--run", str(tmp_path / "nope")], capsys)
    assert code == 2


def test_labels_are_ascii_only() -> None:
    from irr_common.evidence_draw import ascii_text

    assert ascii_text("caf\u00e9 \u202eevil\n") == "caf? ?evil?"
