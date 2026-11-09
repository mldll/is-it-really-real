"""Tests for `forensics.py` (task M4-01), by acceptance criterion.

Subjects are synthetic pictures from `tests/fixtures/forensics_fixtures.py`, measured by the
real `intake.py` before `forensics.py` runs, as in a run of the skill.
"""

import json
import shutil
import subprocess
import sys
from collections.abc import Callable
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
from irr_common.cli import BadInputError, run_main
from irr_common.envelope import read_envelope
from irr_common.forensics_model import ForensicsResult, JpegDqSummary, MethodResult
from irr_common.hashing import sha256_file
from irr_common.intake_model import IntakeResult
from irr_common.jpegfp import ZIGZAG
from irr_common.media import open_jpeg_luma
from irr_common.outputs import read_ledger
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import SCRIPTS_DIR, requires_tool, write_test_output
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
    second_path, _ = run_forensics(ela_run, capsys)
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
    assert doc.params == {"file": subject.path, "methods": ["ela", "noise", "jpeg_dq"]}
    result = doc.result
    assert result.subject == subject
    assert set(result.tools) == {"libjpeg", "numpy", "opencv", "pillow"}
    ledger = {record.path for record in read_ledger(ela_run)}
    assert "forensics/forensics-" + subject.sha256[:8] + ".json" in ledger
    assert method(result, "jpeg_dq").map is None  # no regions, no map (ADR-0021 as amended)
    for name in ("ela", "noise"):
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
    code, _, err = cli(
        forensics.main, ["--run", str(ela_run.path), "--method", "copy_move"], capsys
    )
    assert code == 2
    assert "invalid choice" in err
    with pytest.raises(BadInputError, match="unknown method"):
        forensics.selected(["ela", "copy_move"])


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
    assert [m.status for m in result.pictures[0].methods.values()] == ["failed"] * 3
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
        write_test_output(run, rel, doc["result"], inputs=[], schema="irr.keyframes/1")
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
        f"{sha8}-ela.png", f"{sha8}-noise.png"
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
