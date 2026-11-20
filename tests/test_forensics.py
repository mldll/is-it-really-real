"""Tests for `forensics.py` (task M4-01), by acceptance criterion.

Subjects are synthetic pictures from `tests/fixtures/forensics_fixtures.py`, measured by the
real `intake.py` before `forensics.py` runs, as in a run of the skill.
"""

import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures.process import BrokenProcessPool
from functools import partial
from pathlib import Path
from typing import Any, cast

import board
import cv2
import forensics
import intake
import numpy as np
import pytest
from irr_common import forensics as fx
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    add_evidence,
)
from irr_common.board_gates import declared_detector_families, declared_origin, detector_only
from irr_common.board_model import Evidence
from irr_common.board_rules import score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, ExitCode, IrrError, UnavailableError, run_main
from irr_common.envelope import InputRef, read_envelope
from irr_common.forensics_model import (
    CopyMoveSummary,
    ForensicsResult,
    JpegDqSummary,
    MethodResult,
)
from irr_common.hashing import sha256_file
from irr_common.intake_model import IntakeResult
from irr_common.jpegfp import ZIGZAG
from irr_common.media import open_jpeg_luma
from irr_common.outputs import read_ledger
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import SCRIPTS_DIR, replace_test_output, requires_tool, write_test_output
from tests.fixtures import forensics_fixtures as ff
from tests.fixtures.make_fixtures import MediaFixtures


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


def make_run(tmp_path: Path, subject: Path, capsys: Any, *, run_intake: bool = True) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject", str(subject),
                                    "--context", "A picture"], capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    if run_intake:
        code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
        assert code == 0, err
    return run


def run_forensics(run: RunDir, capsys: Any, *extra: str) -> tuple[Path, str]:
    code, out, err = cli(forensics.main, ["--run", str(run.path), *extra], capsys)
    assert code == 0, err
    rel = out.rstrip().rsplit("-> ", 1)[1].removeprefix(run.path.as_posix() + "/")
    return run.path / rel, out


def result_of(path: Path) -> ForensicsResult:
    return ForensicsResult.model_validate(json.loads(path.read_text("utf-8"))["result"])


def method(result: ForensicsResult, name: str, picture: int = 0) -> MethodResult:
    return result.pictures[picture].methods[name]  # type: ignore[index]


def box(region: Any) -> ff.Box:
    return (region.x, region.y, region.width, region.height)


@pytest.fixture
def ela_subject(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    return ff.ela_jpeg(tmp_path / "src" / "pasted.jpg")


@pytest.fixture
def ela_run(tmp_path: Path, ela_subject: Path, capsys: Any) -> RunDir:
    return make_run(tmp_path, ela_subject, capsys)


def png_subject(tmp_path: Path, patch: ff.NoisePatch) -> Path:
    (tmp_path / "src").mkdir(exist_ok=True)
    return ff.save_png(ff.noise_pixels(patch=patch), tmp_path / "src" / f"noise-{patch}.png")


# --- AC1: ELA ranks the once-compressed patch first ------------------------------------------


def test_ela_ranks_the_pasted_patch_first(ela_run: RunDir, capsys: Any) -> None:
    path, _ = run_forensics(ela_run, capsys)
    ela = method(result_of(path), "ela")
    assert ela.status == "ok"
    assert ela.regions
    assert ff.iou(box(ela.regions[0]), ff.ELA_BOX) >= 0.5
    assert ela.regions[0].direction == "high"
    assert ela.params == {"quality": 90, "subsampling": "4:2:0", "block": 16, "z_min": 6.0,
                          "min_blocks": 4, "mad_floor": 0.5, "max_pixels": 40_000_000}  # fmt: skip


def test_ela_of_the_same_picture_without_the_patch_has_no_region(
    tmp_path: Path, capsys: Any
) -> None:
    (tmp_path / "src").mkdir()
    run = make_run(tmp_path, ff.ela_jpeg(tmp_path / "src" / "plain.jpg", patch=False), capsys)
    ela = method(result_of(run_forensics(run, capsys)[0]), "ela")
    assert (ela.status, ela.regions) == ("ok", [])


# --- AC2: noise ranks a noisier or smoother patch first --------------------------------------


@pytest.mark.parametrize("patch", ["high", "low"])
def test_noise_ranks_the_patch_first(tmp_path: Path, capsys: Any, patch: ff.NoisePatch) -> None:
    run = make_run(tmp_path, png_subject(tmp_path, patch), capsys)
    noise = method(result_of(run_forensics(run, capsys)[0]), "noise")
    assert noise.status == "ok"
    assert noise.regions[0].direction == patch
    assert ff.overlaps(box(noise.regions[0]), ff.NOISE_BOX)
    assert ff.iou(box(noise.regions[0]), ff.NOISE_BOX) >= 0.5


def test_noise_of_the_unpatched_picture_has_no_region(tmp_path: Path, capsys: Any) -> None:
    run = make_run(tmp_path, png_subject(tmp_path, "none"), capsys)
    noise = method(result_of(run_forensics(run, capsys)[0]), "noise")
    assert (noise.status, noise.regions) == ("ok", [])


# --- AC3: a PNG subject ----------------------------------------------------------------------


def test_a_png_subject_has_no_ela_and_a_noise_result(tmp_path: Path, capsys: Any) -> None:
    run = make_run(tmp_path, png_subject(tmp_path, "none"), capsys)
    result = result_of(run_forensics(run, capsys)[0])
    ela = method(result, "ela")
    assert (ela.status, ela.reason, ela.summary, ela.map, ela.regions) == (
        "not_applicable", "not a JPEG", None, None, []
    )  # fmt: skip
    assert method(result, "noise").status == "ok"


# --- AC4: a video subject --------------------------------------------------------------------


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_video_is_measured_on_every_keyframe(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys)
    path, _ = run_forensics(run, capsys)
    doc = json.loads(path.read_text("utf-8"))
    result = ForensicsResult.model_validate(doc["result"])
    intake_doc = json.loads((run.path / "intake/intake.json").read_text("utf-8"))
    record = IntakeResult.model_validate(intake_doc["result"]).files[0]
    assert record.keyframes is not None
    frames = json.loads((run.path / record.keyframes).read_text("utf-8"))["result"]["frames"]
    assert len(result.pictures) == len(frames) >= 2
    for index, (picture, frame) in enumerate(zip(result.pictures, frames, strict=True)):
        assert (picture.keyframe, picture.path, picture.sha256) == (
            index, frame["path"], frame["sha256"]
        )  # fmt: skip
        assert picture.methods["ela"].status == "not_applicable"
        assert picture.methods["ela"].reason == "not a JPEG"
        assert picture.methods["noise"].status == "ok"
        assert picture.methods["jpeg_dq"].status == "not_applicable"
        assert picture.methods["jpeg_dq"].reason == "not a JPEG"
        copy_move = picture.methods["copy_move"]  # M4-03 AC7: copy-move per keyframe
        assert copy_move.status == "ok"
        assert isinstance(copy_move.summary, CopyMoveSummary)
        assert copy_move.map is not None
        assert copy_move.map.path.endswith(f"{picture.sha256[:8]}-copy_move.png")
    assert doc["inputs"][2] == {"path": record.keyframes, "sha256": sha256_file(
        run.path / record.keyframes)}  # fmt: skip

    (run.path / frames[1]["path"]).write_bytes(b"changed")
    code, _, err = cli(forensics.main, ["--run", str(run.path)], capsys)
    assert code == 2
    assert "is missing or changed" in err


@requires_tool("ffmpeg", "ffprobe")
def test_a_video_without_keyframes_is_exit_2(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys, run_intake=False)
    code, _, err = cli(intake.main, ["--run", str(run.path), "--no-keyframes"], capsys)
    assert code == 0, err
    code, _, err = cli(forensics.main, ["--run", str(run.path)], capsys)
    assert code == 2
    assert "lists no keyframes" in err


# --- AC5: a picture over the pixel limit -----------------------------------------------------


def test_a_picture_over_the_limit_has_no_ela_and_noise_on_a_reduced_copy(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "src").mkdir()
    subject = ff.save_jpeg(ff.noise_pixels(patch="high"), tmp_path / "src" / "big.jpg", 98)
    run = make_run(tmp_path, subject, capsys)
    monkeypatch.setattr(fx, "MAX_PIXELS", 300_000)  # the 40 Mpx limit, patched down
    result = result_of(run_forensics(run, capsys)[0])
    ela = method(result, "ela")
    assert (ela.status, ela.reason) == ("not_applicable", "over 40 Mpx")
    noise = method(result, "noise")
    assert isinstance(noise.summary, dict)
    assert noise.summary["scale"] < 1
    assert noise.params["max_pixels"] == 300_000
    first = noise.regions[0]
    assert ff.iou(box(first), ff.NOISE_BOX) >= 0.5  # full-size pixels
    assert (result.pictures[0].width, result.pictures[0].height) == (1024, 768)


# --- AC6: EXIF orientation -------------------------------------------------------------------


@pytest.mark.slow
def test_regions_are_in_stored_pixels_under_exif_orientation_6(
    tmp_path: Path, ela_run: RunDir, capsys: Any
) -> None:
    upright = result_of(run_forensics(ela_run, capsys)[0])
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    rotated_subject = ff.ela_jpeg(other / "src" / "turned.jpg", orientation=6)
    run = make_run(other, rotated_subject, capsys)
    intake_doc = json.loads((run.path / "intake/intake.json").read_text("utf-8"))
    image = IntakeResult.model_validate(intake_doc["result"]).files[0].image
    assert image is not None
    assert (image.orientation, image.width, image.height) == (6, 768, 1024)  # as displayed
    turned = result_of(run_forensics(run, capsys)[0])
    picture = turned.pictures[0]
    assert (picture.width, picture.height, picture.coordinates) == (1024, 768, "stored")
    assert [box(r) for r in method(turned, "ela").regions] == [
        box(r) for r in method(upright, "ela").regions
    ]
    assert ff.iou(box(method(turned, "ela").regions[0]), ff.ELA_BOX) >= 0.5


# --- AC7: determinism ------------------------------------------------------------------------


def test_two_runs_give_the_same_result(ela_run: RunDir, capsys: Any) -> None:
    first_path, _ = run_forensics(ela_run, capsys)
    first = json.loads(first_path.read_text("utf-8"))["result"]
    second_path, _ = run_forensics(ela_run, capsys, "--no-reuse")  # measured again
    assert first_path == second_path
    assert json.loads(second_path.read_text("utf-8"))["result"] == first


def test_numbers_are_rounded_to_4_significant_digits(ela_run: RunDir, capsys: Any) -> None:
    result = result_of(run_forensics(ela_run, capsys)[0])
    for picture in result.pictures:
        for m in picture.methods.values():
            summary = m.summary
            if isinstance(summary, JpegDqSummary):
                numbers = [
                    summary.periodicity or 0.0,
                    *(f.score for f in summary.frequencies if f.score is not None),
                ]
                assert all(
                    f.period is None or round(f.period, 1) == f.period for f in summary.frequencies
                )
            elif isinstance(summary, CopyMoveSummary):
                numbers = [summary.scale]
                for pair in summary.pairs:
                    numbers += [pair.scale, pair.rotation_deg, *pair.translation]
                    numbers.append(pair.correlation)
            else:
                numbers = list((summary or {}).values())
            values = [*numbers, *(v for r in m.regions for v in (r.score, r.area_fraction))]
            assert all(float(f"{v:.4g}") == v for v in values)  # fmt: skip


# --- AC8: envelope, maps, --out --------------------------------------------------------------


def test_envelope_inputs_and_maps(ela_run: RunDir, capsys: Any) -> None:
    path, _ = run_forensics(ela_run, capsys)
    doc = read_envelope(path, ForensicsResult)
    subject = load_board(ela_run).subject.files[0]
    assert doc.schema_ == "irr.forensics/1"
    assert path == ela_run.path / f"forensics/forensics-{subject.sha256[:8]}.json"
    assert [ref.path for ref in doc.inputs] == [subject.path, "intake/intake.json"]
    assert doc.inputs[1].sha256 == sha256_file(ela_run.path / "intake/intake.json")
    assert doc.params == {"file": subject.path, "methods": ["ela", "noise", "jpeg_dq", "copy_move"]}
    result = doc.result
    assert result.subject == subject
    assert set(result.tools) == {"forensics_code", "libjpeg", "numpy", "opencv", "pillow",
                                 "platform", "python"}  # fmt: skip
    assert result.tools["forensics_code"] == forensics.code_hash()
    ledger = {record.path for record in read_ledger(ela_run)}
    assert "forensics/forensics-" + subject.sha256[:8] + ".json" in ledger
    assert method(result, "jpeg_dq").map is None  # no regions, no map (ADR-0021 as amended)
    for name in ("ela", "noise", "copy_move"):
        map_ref = method(result, name).map
        assert map_ref is not None
        sha8 = subject.sha256[:8]
        assert map_ref.path == f"forensics/maps/{sha8}/{sha8}-{name}.png"
        assert sha256_file(ela_run.path / map_ref.path) == map_ref.sha256
        assert map_ref.path not in ledger


def test_one_method_can_be_asked_for(ela_run: RunDir, capsys: Any) -> None:
    path, _ = run_forensics(ela_run, capsys, "--method", "noise")
    result = result_of(path)
    assert list(result.pictures[0].methods) == ["noise"]
    assert json.loads(path.read_text("utf-8"))["params"]["methods"] == ["noise"]


@pytest.mark.parametrize("out", ["forensics/maps/x.json", "FORENSICS/MAPS/y.json",
                                 "../outside.json", "input/x.json"])  # fmt: skip
def test_a_refused_out_is_exit_4(ela_run: RunDir, capsys: Any, out: str) -> None:
    code, _, _ = cli(forensics.main, ["--run", str(ela_run.path), "--out", out], capsys)
    assert code == 4


def test_another_out_is_used(ela_run: RunDir, capsys: Any) -> None:
    path, _ = run_forensics(ela_run, capsys, "--out", "notes/f.json")
    assert path == ela_run.path / "notes/f.json"


# --- AC9: refused inputs and a missing OpenCV ------------------------------------------------


def test_a_missing_intake_record_is_exit_2(tmp_path: Path, ela_subject: Path, capsys: Any) -> None:
    run = make_run(tmp_path, ela_subject, capsys, run_intake=False)
    code, _, err = cli(forensics.main, ["--run", str(run.path)], capsys)
    assert code == 2
    assert "intake/intake.json is missing" in err


def test_an_unrecorded_intake_record_is_exit_2(ela_run: RunDir, capsys: Any) -> None:
    path = ela_run.path / "intake/intake.json"
    path.write_bytes(path.read_bytes() + b"\n")
    code, _, err = cli(forensics.main, ["--run", str(ela_run.path)], capsys)
    assert code == 2
    assert "not a recorded irr.intake/1 output" in err


def test_an_intake_record_of_another_subject_is_exit_2(
    tmp_path: Path, ela_run: RunDir, capsys: Any
) -> None:
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    other_run = make_run(other, png_subject(other, "none"), capsys)
    foreign = json.loads((other_run.path / "intake/intake.json").read_text("utf-8"))
    write_test_output(ela_run, "intake/intake.json", foreign["result"], schema="irr.intake/1")
    code, _, err = cli(forensics.main, ["--run", str(ela_run.path)], capsys)
    assert code == 2
    assert "does not list input/pasted.jpg" in err


def test_an_intake_record_of_another_run_is_exit_2(ela_run: RunDir, capsys: Any) -> None:
    doc = json.loads((ela_run.path / "intake/intake.json").read_text("utf-8"))
    write_test_output(ela_run, "intake/intake.json", doc["result"], schema="irr.intake/1",
                      run_id="20250101T000000Z-0000000b")  # fmt: skip
    code, _, err = cli(forensics.main, ["--run", str(ela_run.path)], capsys)
    assert code == 2
    assert "output of another run" in err


def test_a_changed_subject_is_exit_2(ela_run: RunDir, capsys: Any) -> None:
    (ela_run.path / "input/pasted.jpg").chmod(0o644)
    (ela_run.path / "input/pasted.jpg").write_bytes(b"\xff\xd8\xff changed")
    code, _, _ = cli(forensics.main, ["--run", str(ela_run.path)], capsys)
    assert code == 2


def test_an_unknown_method_is_exit_2(ela_run: RunDir, capsys: Any) -> None:
    code, _, err = cli(forensics.main, ["--run", str(ela_run.path), "--method", "ghosts"], capsys)
    assert code == 2
    assert "invalid choice" in err
    with pytest.raises(BadInputError, match="unknown method"):
        forensics.selected(["ela", "ghosts"])


def test_missing_opencv_is_exit_3(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "cv2", None)
    code, _, err = cli(forensics.main, ["--run", str(ela_run.path)], capsys)
    assert code == 3
    assert "opencv-python-headless" in err


# --- AC10: board rules for the record --------------------------------------------------------


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "H:manipulated", "direction": "supports", "kind": "detector",
        "strength": 3.0, "pointer": "/result/pictures/0/methods/ela", "family": "ela",
        "why": "The record ranks a region there.",
    }  # fmt: skip
    values.update(fields)
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    before = load_board(run).evidence
    with pytest.raises(BadInputError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert load_board(run).evidence == before
    return caught.value


@pytest.fixture
def recorded(ela_run: RunDir, capsys: Any) -> tuple[RunDir, str]:
    path, _ = run_forensics(ela_run, capsys)
    return ela_run, ela_run.relative(path)


def test_the_schema_declares_subject_and_the_detector_families() -> None:
    assert declared_origin("irr.forensics/1") == "subject"
    assert declared_detector_families("irr.forensics/1") == frozenset(
        {"ela", "noise", "jpeg-dq", "copy-move"}
    )
    assert detector_only("irr.forensics/1")


def test_a_detector_item_on_the_record_is_accepted_with_origin_subject(
    recorded: tuple[RunDir, str],
) -> None:
    run, rel = recorded
    item = add(run, file=rel)
    assert (item.kind, item.family, item.origin, item.gate_tags) == (
        "detector", "ela", "subject", []
    )  # fmt: skip
    result, _ = check_board(load_board(run), run)
    assert result.violations == []
    assert [i for i in result.issues if i.evidence_id is not None] == []  # no warning on E1


@pytest.mark.parametrize("kind", ["computed", "observed"])
def test_other_kinds_citing_the_record_are_refused(recorded: tuple[RunDir, str], kind: str) -> None:
    run, rel = recorded
    fields: dict[str, Any] = {"file": rel, "kind": kind, "family": "pixel-stats"}
    if kind == "observed":
        fields.update(origin="agent", family=None)
    err = refused(run, **fields)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_ONLY"


@pytest.mark.parametrize("quote", ["not_applicable", "not a JPEG", "4:2:0"])
def test_a_read_item_quoting_the_record_is_refused(tmp_path: Path, capsys: Any, quote: str) -> None:
    run = make_run(tmp_path, png_subject(tmp_path, "none"), capsys)
    path, _ = run_forensics(run, capsys)
    assert f'"{quote}"' in path.read_text("utf-8")  # a status, a reason, a parameter
    err = refused(run, file=run.relative(path), kind="read", family=None, quote=quote,
                  pointer=None, strength=2.0)  # fmt: skip
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_ONLY"


@pytest.mark.parametrize(
    ("target", "direction"),
    [("H:manipulated", "contradicts"), ("H:authentic", "contradicts"),
     ("H:ai_generated", "supports"), ("H:authentic", "supports")],
)  # fmt: skip
def test_a_detector_item_for_another_target_or_direction_is_refused(
    recorded: tuple[RunDir, str], target: str, direction: str
) -> None:
    run, rel = recorded
    err = refused(run, file=rel, target=target, direction=direction)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"


def test_ela_and_noise_items_count_as_one_group(recorded: tuple[RunDir, str]) -> None:
    run, rel = recorded
    add(run, file=rel)
    add(run, file=rel, family="noise", pointer="/result/pictures/0/methods/noise")
    groups = score_targets(load_board(run))["H:manipulated"].groups
    assert [(g.origin, g.family_or_kind, g.evidence_ids) for g in groups] == [
        ("subject", "schema:irr.forensics/1", ["E1", "E2"])
    ]


def test_a_map_counts_in_the_records_group(recorded: tuple[RunDir, str]) -> None:
    run, rel = recorded
    result = result_of(run.path / rel)
    map_ref = method(result, "ela").map
    assert map_ref is not None
    add(run, file=rel)
    add(run, file=map_ref.path, pointer=None, family="ela")
    groups = score_targets(load_board(run))["H:manipulated"].groups
    assert [g.family_or_kind for g in groups] == ["schema:irr.forensics/1"]


# --- AC11: board.py does not load OpenCV, numpy or Pillow ------------------------------------


def test_board_loads_the_forensics_declarations_without_pixel_libraries() -> None:
    code = (
        "import sys; import board; import irr_common.gates; "
        "from irr_common.board_gates import registered_schemas; registered_schemas(); "
        "assert 'irr_common.gates.forensics' in sys.modules; "
        "print(sorted(m for m in ('cv2', 'numpy', 'PIL', 'irr_common.forensics') "
        "if m in sys.modules))"
    )
    out = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-c", code], cwd=SCRIPTS_DIR, capture_output=True, text=True,
        check=True, timeout=60,
    )  # fmt: skip
    assert out.stdout.strip() == "[]"


# --- AC12: the summary -----------------------------------------------------------------------


def test_the_summary_is_short_and_says_what_a_region_means(ela_run: RunDir, capsys: Any) -> None:
    path, out = run_forensics(ela_run, capsys)
    lines = out.rstrip("\n").splitlines()
    assert len(lines) <= 25
    assert "regions are places to look at, not evidence of manipulation on their own" in out
    assert lines[-1] == f"-> {path.as_posix()}"
    assert any(line.startswith("image: ela ok, 1 region(s), top high z") for line in lines)


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_long_video_summary_stays_within_25_lines(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys)
    path, _ = run_forensics(run, capsys)
    doc = read_envelope(path, ForensicsResult)
    many = doc.model_copy(
        update={"result": doc.result.model_copy(
            update={"pictures": [doc.result.pictures[0]] * 40})}
    )  # fmt: skip
    lines = forensics.summary_lines(many)
    assert len(lines) <= 24
    assert any("30 more pictures" in line for line in lines)


def test_help_says_what_a_region_does_not_mean(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        forensics.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "not evidence of manipulation on their own" in text
    assert "no region does not say the picture is unedited" in text
    assert "never a gate" in text


def test_copying_the_record_elsewhere_keeps_its_rules(recorded: tuple[RunDir, str]) -> None:
    """A copy of the record is still `irr.forensics/1` (a side file, not a recorded output:
    a detector item citing it keeps the forensic target rule)."""
    run, rel = recorded
    copy = run.path / "crops" / "copy.json"
    copy.parent.mkdir()
    shutil.copyfile(run.path / rel, copy)
    err = refused(run, file="crops/copy.json", target="H:authentic", direction="contradicts",
                  origin="agent")  # fmt: skip
    assert isinstance(err, DetectorRuleError)


# --- Review follow-ups: failed methods and keyframe records ---------------------------------


def test_a_method_error_is_failed_on_one_line_and_the_others_still_run(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(rgb: Any, limit: int) -> Any:
        raise cv2.error("OpenCV(4.14.0) error:\n  line two\n  line three")

    monkeypatch.setattr(fx, "ela", broken)
    path, out = run_forensics(ela_run, capsys)
    ela = method(result_of(path), "ela")
    assert ela.status == "failed"
    assert ela.reason is not None
    assert "\n" not in ela.reason
    assert ela.reason.startswith("error: OpenCV(4.14.0) error: line two line three")
    assert method(result_of(path), "noise").status == "ok"
    assert len(out.rstrip("\n").splitlines()) <= 25
    assert "ela failed (error: OpenCV" in out


def test_no_memory_for_the_pixels_fails_every_method(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_memory(*args: Any, **kwargs: Any) -> Any:
        raise MemoryError("unable to allocate")

    monkeypatch.setattr(np, "ascontiguousarray", no_memory)
    path, _ = run_forensics(ela_run, capsys)
    monkeypatch.undo()
    result = result_of(path)
    assert [m.status for m in result.pictures[0].methods.values()] == ["failed"] * 4
    assert method(result, "noise").reason == "MemoryError: unable to allocate"


@requires_tool("ffmpeg", "ffprobe")
@pytest.mark.parametrize("change", ["untraced", "no_frames"])
def test_a_keyframes_record_that_does_not_fit_the_subject_is_exit_2(
    tmp_path: Path, media: MediaFixtures, capsys: Any, change: str
) -> None:
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys)
    intake_doc = json.loads((run.path / "intake/intake.json").read_text("utf-8"))
    rel = IntakeResult.model_validate(intake_doc["result"]).files[0].keyframes
    assert rel is not None
    doc = json.loads((run.path / rel).read_text("utf-8"))
    if change == "untraced":  # recorded, but its inputs do not list the subject
        replace_test_output(run, rel, doc["result"], inputs=[], schema="irr.keyframes/1")
        expected = "does not trace to input/video.mp4"
    else:
        write_test_output(run, rel, {**doc["result"], "frames": []}, schema="irr.keyframes/1")
        expected = "lists no keyframes"
    code, _, err = cli(forensics.main, ["--run", str(run.path)], capsys)
    assert code == 2
    assert expected in err


# --- M4-02: jpeg_dq --------------------------------------------------------------------------


def jpeg_run(tmp_path: Path, capsys: Any, name: str, build: Callable[[Path], Path]) -> RunDir:
    (tmp_path / "src").mkdir(exist_ok=True)
    return make_run(tmp_path, build(tmp_path / "src" / name), capsys)


def dq_of(run: RunDir, capsys: Any) -> MethodResult:
    return method(result_of(run_forensics(run, capsys, "--method", "jpeg_dq")[0]), "jpeg_dq")


def natural_table(path: Path) -> tuple[int, ...]:
    """Pillow's table 0 of the JPEG at `path` (natural order)."""
    with Image.open(path) as image:
        tables: dict[int, Any] = cast(Any, image).quantization  # Pillow: natural order
        return tuple(int(v) for v in tables[0])


def dq_summary(result: MethodResult) -> JpegDqSummary:
    assert result.status == "ok", result.reason
    assert isinstance(result.summary, JpegDqSummary)
    return result.summary


@pytest.mark.parametrize(("qualities", "periodic"), [((85,), False), ((60, 85), True)])
def test_periodic_says_whether_the_file_was_compressed_twice(
    tmp_path: Path, capsys: Any, qualities: tuple[int, ...], periodic: bool
) -> None:
    """AC1 through the script (the period check is in `test_irr_common_forensics.py`)."""
    run = jpeg_run(tmp_path, capsys, "dq.jpg", lambda p: ff.dq_jpeg(p, qualities))
    summary = dq_summary(dq_of(run, capsys))
    assert summary.periodic is periodic
    assert [f.zigzag for f in summary.frequencies] == list(range(1, 16))
    assert summary.blocks == 128 * 96


def test_the_period_matches_the_ratio_of_the_two_steps(tmp_path: Path, capsys: Any) -> None:
    run = jpeg_run(tmp_path, capsys, "dq.jpg", lambda p: ff.dq_jpeg(p, (60, 85)))
    summary = dq_summary(dq_of(run, capsys))
    steps = natural_table(ff.dq_jpeg(tmp_path / "first.jpg", (60,)))
    defined = [f for f in summary.frequencies if f.period is not None]
    close = [
        f for f in defined
        if f.period is not None and abs(f.period - steps[ZIGZAG[f.zigzag]] / f.step) <= 0.5
    ]  # fmt: skip
    assert len(close) * 2 >= len(defined) >= 8


def test_the_luminance_table_is_read_in_natural_order(tmp_path: Path, capsys: Any) -> None:
    """Intake stores the table in zigzag order; `luminance_table` must give Pillow's order."""
    run = jpeg_run(tmp_path, capsys, "dq.jpg", lambda p: ff.dq_jpeg(p, (85,)))
    doc = json.loads((run.path / "intake/intake.json").read_text("utf-8"))
    record = IntakeResult.model_validate(doc["result"]).files[0]
    pillow = natural_table(run.path / record.path)
    assert forensics.luminance_table(record) == pillow
    summary = dq_summary(dq_of(run, capsys))
    assert summary.frequencies[1].step == pillow[8]  # zigzag 2 is natural 8


def test_a_spliced_picture_gets_no_jpeg_dq_region_or_map(tmp_path: Path, capsys: Any) -> None:
    """JPEG ghosts are switched off (ADR-0021 as amended on 2026-11-09). The picture of the
    former AC2 (a patch pasted between a save at 60 and one at 90) is read as periodic only;
    ELA and noise still give their regions and maps."""
    run = jpeg_run(tmp_path, capsys, "ghost.jpg", ff.ghost_jpeg)
    path, _ = run_forensics(run, capsys)
    result = result_of(path)
    dq = method(result, "jpeg_dq")
    summary = dq_summary(dq)
    assert summary.periodic
    assert (dq.regions, dq.map) == ([], None)
    assert set(summary.model_dump()) == {"frequencies", "periodicity", "periodic", "blocks"}
    assert dq.params == {"positions": 15, "max_value": 32, "min_nonzero": 1000,
                         "periodic_min": 0.15, "max_pixels": 40_000_000}  # fmt: skip
    sha8 = load_board(run).subject.files[0].sha256[:8]
    assert sorted(p.name for p in (run.path / "forensics/maps" / sha8).iterdir()) == [
        f"{sha8}-copy_move.png", f"{sha8}-ela.png", f"{sha8}-noise.png"
    ]  # fmt: skip


def test_a_record_with_jpeg_dq_regions_or_a_map_does_not_validate(
    ela_run: RunDir, capsys: Any
) -> None:
    path, _ = run_forensics(ela_run, capsys)
    doc = json.loads(path.read_text("utf-8"))
    ela_map = doc["result"]["pictures"][0]["methods"]["ela"]["map"]
    doc["result"]["pictures"][0]["methods"]["jpeg_dq"]["map"] = ela_map
    with pytest.raises(ValueError, match="jpeg_dq gives no regions and no map"):
        ForensicsResult.model_validate(doc["result"])


@pytest.mark.parametrize("change", ["dq_regions", "ela_without_map", "differs"])
def test_records_outside_the_amended_shape_do_not_validate(
    ela_run: RunDir, capsys: Any, change: str
) -> None:
    """A record of the M4-02 shape (ghost regions) and an ok region method without a map are
    refused (ADR-0021 amendment of 2026-11-09)."""
    path, _ = run_forensics(ela_run, capsys)
    doc = json.loads(path.read_text("utf-8"))
    methods = doc["result"]["pictures"][0]["methods"]
    region = {"rank": 1, "x": 0, "y": 0, "width": 16, "height": 16, "score": 1.0,
              "area_fraction": 0.001, "direction": "high"}  # fmt: skip
    if change == "dq_regions":
        methods["jpeg_dq"]["regions"] = [region]
        expected = "jpeg_dq gives no regions and no map"
    elif change == "ela_without_map":
        methods["ela"]["map"] = None
        expected = "ela: an ok method of this kind has a map"
    else:
        methods["ela"]["regions"] = [{**region, "direction": "differs"}]
        expected = "direction"
    with pytest.raises(ValueError, match=expected):
        ForensicsResult.model_validate(doc["result"])


def test_a_flat_jpeg_is_not_periodic(tmp_path: Path, capsys: Any) -> None:
    run = jpeg_run(tmp_path, capsys, "flat.jpg", ff.flat_jpeg)
    result = dq_of(run, capsys)
    summary = dq_summary(result)
    assert (summary.periodicity, summary.periodic, result.regions, result.map) == (
        None, False, [], None
    )  # fmt: skip


def test_a_png_and_a_jpeg_without_table_0_are_not_applicable(tmp_path: Path, capsys: Any) -> None:
    """AC5 (keyframes: `test_a_video_is_measured_on_every_keyframe`)."""
    run = make_run(tmp_path, png_subject(tmp_path, "none"), capsys)
    result = dq_of(run, capsys)
    assert (result.status, result.reason) == ("not_applicable", "not a JPEG")

    def renumbered(path: Path) -> Path:
        ff.dq_jpeg(path, (85,))
        path.write_bytes(ff.renumber_luma_table(path.read_bytes()))
        return path

    other = tmp_path / "other"
    other.mkdir()
    run = jpeg_run(other, capsys, "t2.jpg", renumbered)
    doc = json.loads((run.path / "intake/intake.json").read_text("utf-8"))
    jpeg = IntakeResult.model_validate(doc["result"]).files[0].jpeg
    assert jpeg is not None
    assert sorted(t.id for t in jpeg.quant_tables) == [1, 2]
    result = dq_of(run, capsys)
    assert (result.status, result.reason) == ("not_applicable", "no luminance table")
    ela = method(result_of(run_forensics(run, capsys, "--method", "ela")[0]), "ela")
    assert ela.status == "ok"  # the picture itself decodes


@pytest.mark.parametrize("qualities", [(85,), (60, 85)])
def test_a_progressive_twin_gives_the_same_reading(
    tmp_path: Path, capsys: Any, qualities: tuple[int, ...]
) -> None:
    """AC6."""
    readings = []
    for progressive in (False, True):
        target = tmp_path / ("p" if progressive else "b")
        target.mkdir()
        run = jpeg_run(target, capsys, "t.jpg", partial(ff.dq_jpeg, qualities=qualities,
                                                        progressive=progressive))  # fmt: skip
        doc = json.loads((run.path / "intake/intake.json").read_text("utf-8"))
        jpeg = IntakeResult.model_validate(doc["result"]).files[0].jpeg
        assert jpeg is not None
        assert jpeg.sof == ("SOF2" if progressive else "SOF0")
        readings.append(dq_summary(dq_of(run, capsys)))
    assert readings[0].periodic == readings[1].periodic == (len(qualities) == 2)
    assert readings[0].frequencies == readings[1].frequencies


def test_jpeg_dq_items_are_accepted_and_grouped_with_the_other_methods(
    recorded: tuple[RunDir, str],
) -> None:
    """AC8."""
    run, rel = recorded
    add(run, file=rel)
    item = add(run, file=rel, family="jpeg-dq", pointer="/result/pictures/0/methods/jpeg_dq")
    assert (item.kind, item.family, item.origin, item.gate_tags) == (
        "detector", "jpeg-dq", "subject", []
    )  # fmt: skip
    groups = score_targets(load_board(run))["H:manipulated"].groups
    assert [(g.family_or_kind, g.evidence_ids) for g in groups] == [
        ("schema:irr.forensics/1", ["E1", "E2"])
    ]


def test_help_and_summary_say_what_periodic_means(ela_run: RunDir, capsys: Any) -> None:
    """AC9."""
    with pytest.raises(SystemExit):
        forensics.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "periodic means compressed at least twice, which nearly every shared photo is" in text
    assert "not periodic does not mean saved once" in text
    assert "JPEG ghosts, is switched off" in text
    _, out = run_forensics(ela_run, capsys)
    assert (
        "note: jpeg_dq periodic means compressed at least twice, which nearly every shared "
        "photo is; not periodic does not mean saved once"
    ) in out
    assert any(line.startswith("image: ") and "jpeg_dq ok, " in line for line in out.splitlines())
    assert len(out.rstrip("\n").splitlines()) <= 25


def test_an_rgb_coded_jpeg_has_no_luminance_table_and_the_other_methods_run(
    tmp_path: Path, capsys: Any
) -> None:
    """Review finding: an Adobe transform 0 JPEG (R, G, B planes) has no luminance plane."""

    def rgb_coded(path: Path) -> Path:
        Image.fromarray(ff.texture(ff.DQ_SEED, (256, 192))).save(
            path, "JPEG", quality=80, keep_rgb=True
        )
        return path

    run = jpeg_run(tmp_path, capsys, "rgb.jpg", rgb_coded)
    result = result_of(run_forensics(run, capsys)[0])
    dq = method(result, "jpeg_dq")
    assert (dq.status, dq.reason) == ("not_applicable", "no luminance table")
    assert method(result, "ela").status == "ok"
    assert method(result, "noise").status == "ok"


def test_a_luminance_plane_that_does_not_decode_is_failed(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = jpeg_run(tmp_path, capsys, "dq.jpg", lambda p: ff.dq_jpeg(p, (85,)))

    def broken(path: Path) -> Any:
        raise BadInputError("cannot decode JPEG dq.jpg: OSError: broken data stream")

    monkeypatch.setattr(forensics, "open_jpeg_luma", broken)
    result = dq_of(run, capsys)
    assert (result.status, result.reason) == (
        "failed", "cannot decode JPEG dq.jpg: OSError: broken data stream"
    )  # fmt: skip


def test_a_table_that_differs_from_intakes_record_is_failed(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = jpeg_run(tmp_path, capsys, "dq.jpg", lambda p: ff.dq_jpeg(p, (85,)))
    real = open_jpeg_luma

    def other_table(path: Path) -> Any:
        plane = real(path)
        assert plane is not None
        changed = (plane.tables[0][0] + 1, *plane.tables[0][1:])
        return plane._replace(tables={**plane.tables, 0: changed})

    monkeypatch.setattr(forensics, "open_jpeg_luma", other_table)
    result = dq_of(run, capsys)
    assert (result.status, result.reason) == (
        "failed", "the file's luminance table differs from intake's record"
    )  # fmt: skip


# --- M4-03: copy_move ------------------------------------------------------------------------


def copy_run(tmp_path: Path, capsys: Any, pixels: Any, name: str = "copied.png") -> RunDir:
    (tmp_path / "src").mkdir(exist_ok=True)
    return make_run(tmp_path, ff.save_png(pixels, tmp_path / "src" / name), capsys)


def cm_summary(result: MethodResult) -> CopyMoveSummary:
    assert isinstance(result.summary, CopyMoveSummary)
    return result.summary


def pair_box(found: Any) -> ff.Box:
    return (found.x, found.y, found.width, found.height)


@pytest.fixture
def copied_run(tmp_path: Path, capsys: Any) -> RunDir:
    return copy_run(tmp_path, capsys, ff.copied_pixels())


@pytest.mark.slow
def test_copy_move_reports_the_moved_block_as_one_verified_pair(
    copied_run: RunDir, capsys: Any
) -> None:
    """AC1: a 120 px block copied 200 px to the right: one verified pair, source on the
    original, target on the copy (translation x about +200 by the canonical orientation)."""
    path, out = run_forensics(copied_run, capsys, "--method", "copy_move")
    result = result_of(path)
    cm = method(result, "copy_move")
    assert cm.status == "ok"
    summary = cm_summary(cm)
    assert len(summary.pairs) == 1
    pair = summary.pairs[0]
    assert (pair.rank, pair.verified) == (1, True)
    assert pair.translation[0] == pytest.approx(200, abs=1)
    assert pair.translation[1] == pytest.approx(0, abs=1)
    assert pair.scale == pytest.approx(1, abs=0.01)
    assert ff.iou(pair_box(pair.source), ff.CM_SOURCE) >= 0.5
    assert ff.iou(pair_box(pair.target), ff.CM_TARGET) >= 0.5
    assert [(r.rank, r.direction, box(r), r.score) for r in cm.regions] == [
        (1, "source", pair_box(pair.source), float(pair.inliers)),
        (1, "target", pair_box(pair.target), float(pair.inliers)),
    ]
    assert cm.regions[0].area_fraction == pytest.approx(
        pair.source.width * pair.source.height / (1024 * 768), rel=1e-3
    )
    assert cm.params == {
        "features": 8000, "neighbours": 10, "ratio": 0.5, "min_distance": 32.0,
        "reprojection_px": 3.0, "iterations": 2000, "confidence": 0.995, "min_inliers": 8,
        "scale_min": 0.5, "scale_max": 2.0, "min_translation": 32.0, "max_transforms": 5,
        "correlation_min": 0.8, "max_side": 2048, "rng_seed": 0,
    }  # fmt: skip
    assert cm.map is not None
    assert sha256_file(copied_run.path / cm.map.path) == cm.map.sha256
    with Image.open(copied_run.path / cm.map.path) as mask:
        assert (mask.mode, mask.size) == ("L", (1024, 768))
    assert "image: copy_move ok, 1 pair(s), top verified" in out
    assert "a copy_move pair says two areas match, not which is the original" in out


@pytest.mark.slow
def test_copy_move_without_the_copy_has_no_pair(tmp_path: Path, capsys: Any) -> None:
    """AC3."""
    run = copy_run(tmp_path, capsys, ff.copied_pixels(target=None), "plain.png")
    path, out = run_forensics(run, capsys, "--method", "copy_move")
    cm = method(result_of(path), "copy_move")
    assert (cm.status, cm_summary(cm).pairs, cm.regions) == ("ok", [], [])
    assert "copy_move ok, no pair" in out
    assert "a copy_move pair says" not in out


def test_copy_move_of_a_flat_picture_is_ok_without_a_pair(tmp_path: Path, capsys: Any) -> None:
    """AC5: SIFT finds too few keypoints on a flat picture; the status is still ok."""
    (tmp_path / "src").mkdir()
    run = make_run(tmp_path, ff.flat_jpeg(tmp_path / "src" / "flat.jpg"), capsys)
    cm = method(result_of(run_forensics(run, capsys)[0]), "copy_move")
    summary = cm_summary(cm)
    assert (cm.status, summary.pairs, summary.matches, cm.regions) == ("ok", [], 0, [])
    assert summary.keypoints < 8
    assert cm.map is not None


@pytest.mark.slow
def test_copy_move_on_a_large_picture_gives_full_size_boxes(tmp_path: Path, capsys: Any) -> None:
    """AC6: a 4000x3000 picture is analysed at a scale below 1; boxes and the translation are
    full-size pixels, the mask is at analysed scale."""
    pixels, source, target = ff.large_copied_pixels()
    (tmp_path / "src").mkdir()
    run = make_run(tmp_path, ff.save_jpeg(pixels, tmp_path / "src" / "large.jpg", 95), capsys)
    result = result_of(run_forensics(run, capsys, "--method", "copy_move")[0])
    assert (result.pictures[0].width, result.pictures[0].height) == (4000, 3000)
    cm = method(result, "copy_move")
    summary = cm_summary(cm)
    assert summary.scale == pytest.approx(0.512)
    assert summary.pairs
    pair = summary.pairs[0]
    assert ff.iou(pair_box(pair.source), source) >= 0.5
    assert ff.iou(pair_box(pair.target), target) >= 0.5
    assert pair.translation[0] == pytest.approx(480, abs=6)
    assert cm.map is not None
    with Image.open(run.path / cm.map.path) as mask:
        assert mask.size == (2048, 1536)


@pytest.mark.slow
def test_copy_move_results_repeat(copied_run: RunDir, capsys: Any) -> None:
    """AC8: byte-identical `result` on one machine (other builds: B-106; tests compare boxes
    with IoU and rounded numbers only)."""
    first_path, _ = run_forensics(copied_run, capsys, "--method", "copy_move")
    first = json.loads(first_path.read_text("utf-8"))["result"]
    second_path, _ = run_forensics(copied_run, capsys, "--method", "copy_move", "--no-reuse")
    assert json.loads(second_path.read_text("utf-8"))["result"] == first


@pytest.mark.slow
def test_copy_move_items_are_accepted_without_tags_in_the_records_group(
    copied_run: RunDir, capsys: Any
) -> None:
    """AC9: a `detector` item of family `copy-move` citing the method is accepted with origin
    `subject` and no gate tag, and counts in the record's one group."""
    path, _ = run_forensics(copied_run, capsys)
    rel = copied_run.relative(path)
    item = add(copied_run, file=rel, family="copy-move",
               pointer="/result/pictures/0/methods/copy_move")  # fmt: skip
    assert (item.kind, item.family, item.origin, item.gate_tags) == (
        "detector", "copy-move", "subject", []
    )  # fmt: skip
    # ADR-0028 Q4: the item cites an ok result (ela is not applicable to this PNG)
    add(copied_run, file=rel, family="noise", pointer="/result/pictures/0/methods/noise")
    cm = method(result_of(path), "copy_move")
    assert cm.map is not None
    add(copied_run, file=cm.map.path, pointer=None, family="copy-move")
    result, _ = check_board(load_board(copied_run), copied_run)
    assert result.violations == []
    groups = score_targets(load_board(copied_run))["H:manipulated"].groups
    assert [(g.origin, g.family_or_kind, g.evidence_ids) for g in groups] == [
        ("subject", "schema:irr.forensics/1", ["E1", "E2", "E3"])
    ]
    pointer = "/result/pictures/0/methods/copy_move"
    err = refused(copied_run, file=rel, family="copy-move", target="H:authentic",
                  direction="contradicts", pointer=pointer)  # fmt: skip
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"


@pytest.mark.slow
@pytest.mark.parametrize(
    "change", ["swap_rows", "drop_target", "other_score", "pair_rank", "inverse_scale",
               "pair_direction_on_noise", "copy_move_without_map"],
)  # fmt: skip
def test_copy_move_records_outside_their_shape_do_not_validate(
    copied_run: RunDir, capsys: Any, change: str
) -> None:
    path, _ = run_forensics(copied_run, capsys, "--method", "copy_move", "--method", "noise")
    doc = json.loads(path.read_text("utf-8"))
    methods = doc["result"]["pictures"][0]["methods"]
    cm = methods["copy_move"]
    expected = "copy_move: regions are each pair's source and target boxes"
    if change == "swap_rows":
        cm["regions"].reverse()
    elif change == "drop_target":
        cm["regions"].pop()
    elif change == "other_score":
        cm["regions"][1]["score"] += 1
    elif change == "pair_rank":
        cm["summary"]["pairs"][0]["rank"] = 2
        expected = "pairs are ranked 1, 2"
    elif change == "inverse_scale":
        cm["summary"]["pairs"][0]["scale"] = 0.8333
        expected = "greater than or equal to 0.99"
    elif change == "pair_direction_on_noise":
        methods["noise"]["regions"] = [{**cm["regions"][0], "rank": 1}]
        expected = "noise: regions are ranked 1, 2, ... high or low"
    else:
        cm["map"] = None
        expected = "copy_move: an ok method of this kind has a map"
    with pytest.raises(ValueError, match=expected):
        ForensicsResult.model_validate(doc["result"])
    ForensicsResult.model_validate(json.loads(path.read_text("utf-8"))["result"])


def test_help_states_the_limits_of_copy_move(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        forensics.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "copy_move (every picture" in text
    assert "repeated objects and textures (windows, tiles, crowds, text)" in text
    assert "areas without texture (sky, walls) are copied without being seen" in text
    assert "families ela, noise, jpeg-dq, copy-move" in text


# --- Worker processes and reuse of earlier results (fix after M4-03) --------------------------


def counting(monkeypatch: pytest.MonkeyPatch, name: str) -> list[int]:
    """Counts the calls of `irr_common.forensics.<name>` in this process."""
    calls: list[int] = []
    real = getattr(fx, name)

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(fx, name, counted)
    return calls


def result_json(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))["result"]


def test_a_second_run_reuses_every_result_and_writes_the_same_result(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, out = run_forensics(ela_run, capsys)
    assert "reused" not in out
    expected = result_json(first)
    calls = {name: counting(monkeypatch, name) for name in ("ela", "noise", "copy_move_pairs")}
    second, out = run_forensics(ela_run, capsys)
    assert result_json(second) == expected
    assert {name: len(c) for name, c in calls.items()} == {"ela": 0, "noise": 0,
                                                            "copy_move_pairs": 0}  # fmt: skip
    assert "reused 4 of 4 method results from earlier records of this run" in out
    third, out = run_forensics(ela_run, capsys, "--no-reuse")
    assert result_json(third) == expected
    assert [len(c) for c in calls.values()] == [1, 1, 1]
    assert "reused" not in out


@pytest.mark.slow
def test_results_of_another_record_and_method_set_are_reused(
    copied_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A record written with `--method copy_move --out` elsewhere gives its result to a later
    run of every method; the others are measured. The result equals a fresh measurement."""
    run_forensics(copied_run, capsys, "--method", "copy_move", "--out", "notes/cm.json")
    calls = counting(monkeypatch, "copy_move_pairs")
    path, out = run_forensics(copied_run, capsys)
    assert calls == []
    assert "reused 1 of 4 method results" in out
    fresh, _ = run_forensics(copied_run, capsys, "--no-reuse", "--out", "notes/fresh.json")
    assert result_json(path) == result_json(fresh)


def test_a_failed_result_is_measured_again(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(rgb: Any, limit: int) -> Any:
        raise cv2.error("OpenCV(4.14.0) error: broken")

    with monkeypatch.context() as patch:
        patch.setattr(fx, "ela", broken)
        first, _ = run_forensics(ela_run, capsys)
    assert method(result_of(first), "ela").status == "failed"
    second, out = run_forensics(ela_run, capsys)
    assert method(result_of(second), "ela").status == "ok"
    assert "reused 3 of 4 method results" in out


@pytest.mark.slow
def test_other_parameters_code_libraries_or_a_changed_map_are_not_reused(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, _ = run_forensics(ela_run, capsys)
    result = result_of(first)
    noise_map = method(result, "noise").map
    assert noise_map is not None
    (ela_run.path / noise_map.path).write_bytes(b"changed")
    with monkeypatch.context() as patch:
        patch.setattr(fx, "ELA_Z_MIN", 7.0)  # other params for ela
        _, out = run_forensics(ela_run, capsys)
    assert "reused 2 of 4 method results" in out  # jpeg_dq and copy_move only
    with monkeypatch.context() as patch:
        patch.setattr(forensics, "code_hash", lambda: "0" * 16)
        _, out = run_forensics(ela_run, capsys)
    assert "reused" not in out
    with monkeypatch.context() as patch:
        real = forensics.tools
        patch.setattr(forensics, "tools", lambda f: {**real(f), "opencv": "4.99.0"})
        _, out = run_forensics(ela_run, capsys)
    assert "reused" not in out


def test_a_changed_or_unrecorded_record_is_not_reused(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, _ = run_forensics(ela_run, capsys)
    doc = json.loads(first.read_text("utf-8"))
    doc["result"]["pictures"][0]["methods"]["noise"]["summary"]["sigma_median"] = 99.0
    first.write_text(json.dumps(doc), "utf-8")  # no longer the recorded bytes
    copy = ela_run.path / "notes" / "copy.json"
    copy.parent.mkdir()
    shutil.copyfile(first, copy)  # never recorded
    calls = counting(monkeypatch, "noise")
    second, out = run_forensics(ela_run, capsys, "--out", "notes/second.json")
    assert calls == [1]
    assert "reused" not in out
    assert method(result_of(second), "noise").summary != {"sigma_median": 99.0}


@pytest.mark.parametrize("jobs", ["0", "33", "x"])
def test_jobs_out_of_range_is_exit_2(ela_run: RunDir, capsys: Any, jobs: str) -> None:
    code, _, _ = cli(forensics.main, ["--run", str(ela_run.path), "--jobs", jobs], capsys)
    assert code == 2


def test_the_default_number_of_workers_is_the_cpus_up_to_four(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert 1 <= forensics.default_jobs() <= 4
    monkeypatch.setattr(forensics, "available_cpus", lambda: 64)
    assert forensics.default_jobs() == 4
    monkeypatch.setattr(forensics, "available_cpus", lambda: 1)
    assert forensics.default_jobs() == 1


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_keyframes_in_worker_processes_give_the_same_result(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys)
    one, _ = run_forensics(run, capsys, "--jobs", "1", "--out", "notes/one.json")
    two, out = run_forensics(run, capsys, "--jobs", "2", "--no-reuse", "--out", "notes/two.json")
    assert len(result_of(one).pictures) >= 2
    assert result_json(two) == result_json(one)
    assert "reused" not in out


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_the_script_runs_keyframes_in_workers_from_the_command_line(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    """The workers are spawned processes that import the script as `__mp_main__`: run it as a
    script, as `uv run scripts/forensics.py` does."""
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys)
    one, _ = run_forensics(run, capsys, "--jobs", "1", "--out", "notes/one.json")
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, str(SCRIPTS_DIR / "forensics.py"), "--run", str(run.path), "--jobs",
         "2", "--no-reuse", "--out", "notes/cli.json"],
        capture_output=True, text=True, check=False, timeout=300, cwd=tmp_path,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert result_json(run.path / "notes/cli.json") == result_json(one)


def _two_sources(run: RunDir, names: tuple[str, str], data: bytes | None = None) -> list[Any]:
    notes = run.path / "notes"
    notes.mkdir(exist_ok=True)
    sources = []
    for i, name in enumerate(names):
        path = notes / name
        if data is None:
            ff.save_png(ff.noise_pixels(seed=i), path)
        else:
            path.write_bytes(data + name.encode())
        ref = InputRef(path=f"notes/{name}", sha256=sha256_file(path))
        sources.append(forensics.Source(ref, i, False))
    return sources


@pytest.mark.parametrize("workers", [1, 2])
def test_a_script_error_in_a_worker_keeps_its_exit_code_and_hint(
    ela_run: RunDir, workers: int
) -> None:
    """The exit code, message and hint of a script error do not depend on `--jobs` (review
    finding: a subclass such as PathOutsideRunError, exit 4, was rebuilt as exit 70)."""
    subject = load_board(ela_run).subject.files[0]
    fxm = forensics._load_forensics()
    sources = _two_sources(ela_run, ("a.png", "b.png"), b"not a picture ")
    with pytest.raises(BadInputError if workers == 1 else IrrError) as caught:
        forensics.analyse_all(ela_run, fxm, subject, sources, ["noise"], {}, workers)
    assert caught.value.code == ExitCode.BAD_INPUT
    # Pillow names the file by its OS path (backslashes, escaped in its repr, on Windows)
    assert "notes/a.png" in re.sub(r"\\+", "/", caught.value.message)


@pytest.mark.slow
@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_a_refusal_in_a_worker_is_exit_4_like_in_one_process(
    ela_run: RunDir, tmp_path: Path
) -> None:
    subject = load_board(ela_run).subject.files[0]
    fxm = forensics._load_forensics()
    sources = _two_sources(ela_run, ("a.png", "b.png"))
    outside = tmp_path / "outside"
    outside.mkdir()
    maps = ela_run.path / "forensics" / "maps"
    maps.mkdir(parents=True)
    (maps / subject.sha256[:8]).symlink_to(outside, target_is_directory=True)
    found = []
    for workers in (1, 2):
        with pytest.raises(IrrError) as caught:
            forensics.analyse_all(ela_run, fxm, subject, sources, ["noise"], {}, workers)
        found.append((caught.value.code, caught.value.message, caught.value.hint))
    assert found[0] == found[1]
    assert found[0][0] == ExitCode.REFUSED


def test_the_same_picture_twice_is_measured_once(
    ela_run: RunDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    subject = load_board(ela_run).subject.files[0]
    source = _two_sources(ela_run, ("a.png", "b.png"))[0]
    calls = counting(monkeypatch, "noise")
    pictures, _ = forensics.analyse_all(
        ela_run, forensics._load_forensics(), subject, [source, source], ["noise"], {}, 1
    )
    assert calls == [1]
    assert pictures[0] == pictures[1]


def test_a_not_applicable_result_is_reused(tmp_path: Path, capsys: Any) -> None:
    run = make_run(tmp_path, png_subject(tmp_path, "none"), capsys)
    first, _ = run_forensics(run, capsys, "--method", "ela")
    assert method(result_of(first), "ela").status == "not_applicable"
    second, out = run_forensics(run, capsys, "--method", "ela")
    assert "reused 1 of 1 method results" in out
    assert result_json(second) == result_json(first)


@pytest.mark.parametrize("field", ["run_id", "tool_version", "subject"])
def test_a_record_of_another_run_version_or_subject_is_not_reused(
    ela_run: RunDir, capsys: Any, field: str
) -> None:
    first, _ = run_forensics(ela_run, capsys, "--out", "notes/first.json")
    doc = read_envelope(first, ForensicsResult)
    if field == "run_id":
        doc = doc.model_copy(update={"run_id": "20250101T000000Z-0000000b"})
    elif field == "tool_version":
        doc = doc.model_copy(update={"tool_version": "0.0.0"})
    else:
        other = InputRef(path="input/other.jpg", sha256="0" * 64)
        doc = doc.model_copy(update={"result": doc.result.model_copy(update={"subject": other})})
    ela_run.write_output(first, doc)  # recorded, but not reusable
    _, out = run_forensics(ela_run, capsys, "--out", "notes/second.json")
    assert "reused" not in out


@pytest.mark.slow
@requires_tool("ffmpeg", "ffprobe")
def test_a_second_video_run_with_workers_reuses_every_keyframe(
    tmp_path: Path, media: MediaFixtures, capsys: Any
) -> None:
    assert media.video is not None
    run = make_run(tmp_path, media.video, capsys)
    first, _ = run_forensics(run, capsys, "--jobs", "2")
    count = len(result_of(first).pictures)
    second, out = run_forensics(run, capsys, "--jobs", "2")
    assert f"reused {4 * count} of {4 * count} method results" in out
    assert result_json(second) == result_json(first)


def test_a_stopped_worker_is_exit_3(
    ela_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Stopped:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> "Stopped":
            raise BrokenProcessPool("a child process terminated abruptly")

        def __exit__(self, *args: Any) -> None:
            return None

    monkeypatch.setattr(forensics, "ProcessPoolExecutor", Stopped)
    subject = load_board(ela_run).subject.files[0]
    sources = _two_sources(ela_run, ("a.png", "b.png"))
    with pytest.raises(UnavailableError, match="worker process stopped") as caught:
        forensics.analyse_all(ela_run, forensics._load_forensics(), subject, sources,
                              ["noise"], {}, 2)  # fmt: skip
    assert caught.value.hint is not None
    assert "--jobs 1" in caught.value.hint
