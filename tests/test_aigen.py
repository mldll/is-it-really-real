"""Tests for `aigen.py` (task M4-04), by acceptance criterion.

Subjects are seeded pictures watermarked by the test-only port of the `dwtDct` encoder
(`tests/watermark_encoder.py`), measured by the real `intake.py` before `aigen.py` runs, as in a
run of the skill. The decoder itself is tested in `tests/test_irr_common_watermark.py`.
"""

import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import aigen
import board
import intake
import numpy as np
import pytest
from irr_common import aigen_model
from irr_common.aigen_model import NOTE, AigenResult
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
)
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.cli import run_main
from irr_common.rundir import RunDir
from PIL import Image

from tests.conftest import record_fetched_text, write_test_output
from tests.watermark_encoder import PAYLOADS, encode, seeded_picture

PAGE = "Residents said the flood photo was made by an image generator last week."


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


def save_png(rgb: np.ndarray, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(rgb, "RGB").save(path, "PNG")
    return path


def watermarked(path: Path, rule: str = "sdxl-diffusers", *, order: str = "bgr") -> Path:
    """A 384 px seeded picture with `rule`'s payload, embedded as the reference encoder does on
    a BGR array (`order` "bgr") or, as Diffusers 0.19-0.27 did, on the RGB array ("rgb")."""
    rgb = seeded_picture(1, 384, 384)
    if order == "bgr":
        stored = encode(np.ascontiguousarray(rgb[:, :, ::-1]), PAYLOADS[rule])[:, :, ::-1]
    else:
        stored = encode(np.ascontiguousarray(rgb), PAYLOADS[rule])
    return save_png(np.ascontiguousarray(stored), path)


def make_run(tmp_path: Path, subject: Path, capsys: Any, *, run_intake: bool = True) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    code, _, err = cli(board.main, ["init", "--run", str(target), "--subject", str(subject),
                                    "--context", "A flood photo"], capsys)  # fmt: skip
    assert code == 0, err
    run = RunDir.open(target)
    code, _, err = cli(board.main, ["claim", "add", "--run", str(run.path), "--kind", "event",
                                    "--text", "A flood in X."], capsys)  # fmt: skip
    assert code == 0, err
    if run_intake:
        code, _, err = cli(intake.main, ["--run", str(run.path)], capsys)
        assert code == 0, err
    return run


def run_aigen(run: RunDir, capsys: Any, *extra: str) -> tuple[Path, str]:
    code, out, err = cli(aigen.main, ["--run", str(run.path), *extra], capsys)
    assert code == 0, err
    rel = out.rstrip().rsplit("-> ", 1)[1].removeprefix(run.path.as_posix() + "/")
    return run.path / rel, out


def result_of(path: Path) -> AigenResult:
    return AigenResult.model_validate(json.loads(path.read_text("utf-8"))["result"])


@pytest.fixture
def marked_run(tmp_path: Path, capsys: Any) -> RunDir:
    return make_run(tmp_path, watermarked(tmp_path / "src" / "flood.png"), capsys)


# --- the record ------------------------------------------------------------------------------


def test_a_watermarked_png_matches_its_rule_only(marked_run: RunDir, capsys: Any) -> None:
    path, _ = run_aigen(marked_run, capsys)
    assert path.parent == marked_run.path / "aigen"
    result = result_of(path)
    [picture] = result.pictures
    assert (picture.path, picture.keyframe, picture.width, picture.height) == (
        "input/flood.png", None, 384, 384)  # fmt: skip
    checks = {c.rule: c for c in picture.watermarks}
    assert [c.rule for c in picture.watermarks] == ["flux", "sd-v1", "sdxl-diffusers"]
    sdxl = checks["sdxl-diffusers"]
    assert (sdxl.status, sdxl.decoded, sdxl.bit_errors, sdxl.order, sdxl.matched) == (
        "ok", "b3ec907bb19e", 0, "bgr", True)  # fmt: skip
    assert not checks["flux"].matched
    assert checks["flux"].bits == 46
    assert (checks["sd-v1"].status, checks["sd-v1"].matched) == ("ok", False)
    assert result.tools.watermark_rules_sha256 == aigen_model.rules_sha256()


def test_a_payload_embedded_in_rgb_order_matches_with_order_rgb(
    tmp_path: Path, capsys: Any
) -> None:
    subject = watermarked(tmp_path / "src" / "old.png", order="rgb")
    run = make_run(tmp_path, subject, capsys)
    sdxl = result_of(run_aigen(run, capsys)[0]).pictures[0].watermarks[2]
    assert (sdxl.rule, sdxl.bit_errors, sdxl.order, sdxl.matched) == (
        "sdxl-diffusers", 0, "rgb", True)  # fmt: skip


def test_an_unwatermarked_picture_matches_nothing(tmp_path: Path, capsys: Any) -> None:
    subject = save_png(seeded_picture(2, 512, 512), tmp_path / "src" / "plain.png")
    run = make_run(tmp_path, subject, capsys)
    path, out = run_aigen(run, capsys)
    checks = result_of(path).pictures[0].watermarks
    assert [c.status for c in checks] == ["ok", "ok", "ok"]
    assert not any(c.matched for c in checks)
    assert "MATCH" not in out


# --- AC5: too small --------------------------------------------------------------------------


def test_a_64px_picture_is_not_applicable_for_every_rule(tmp_path: Path, capsys: Any) -> None:
    subject = save_png(seeded_picture(1, 64, 64), tmp_path / "src" / "tiny.png")
    run = make_run(tmp_path, subject, capsys)
    path, out = run_aigen(run, capsys)
    checks = result_of(path).pictures[0].watermarks
    assert {(c.status, c.reason, c.decoded, c.bit_errors, c.order, c.matched) for c in checks} == {
        ("not_applicable", "too small", None, None, None, False)
    }
    assert "not applicable (too small)" in out


# --- AC9: determinism ------------------------------------------------------------------------


def test_two_runs_give_the_same_result(marked_run: RunDir, capsys: Any) -> None:
    path, _ = run_aigen(marked_run, capsys)
    first = json.loads(path.read_text("utf-8"))
    path, _ = run_aigen(marked_run, capsys)
    second = json.loads(path.read_text("utf-8"))
    assert first["result"] == second["result"]
    assert first["inputs"] == second["inputs"]


def test_envelope_inputs_and_params(marked_run: RunDir, capsys: Any) -> None:
    doc = json.loads(run_aigen(marked_run, capsys)[0].read_text("utf-8"))
    assert doc["schema"] == "irr.aigen/1"
    assert [ref["path"] for ref in doc["inputs"]] == ["input/flood.png", "intake/intake.json"]
    assert doc["params"] == {"file": "input/flood.png"}


# --- exit codes ------------------------------------------------------------------------------


def test_a_missing_intake_record_is_exit_2(tmp_path: Path, capsys: Any) -> None:
    run = make_run(tmp_path, watermarked(tmp_path / "src" / "f.png"), capsys, run_intake=False)
    code, _, err = cli(aigen.main, ["--run", str(run.path)], capsys)
    assert code == 2
    assert "intake/intake.json is missing" in err


@pytest.mark.parametrize("out", ["aigen/plugin-input/x.json", "AIGEN/Plugin-Input/y.json",
                                 "../outside.json", "input/x.json"])  # fmt: skip
def test_a_refused_out_is_exit_4(marked_run: RunDir, capsys: Any, out: str) -> None:
    code, _, _ = cli(aigen.main, ["--run", str(marked_run.path), "--out", out], capsys)
    assert code == 4


def test_another_out_is_used(marked_run: RunDir, capsys: Any) -> None:
    path, _ = run_aigen(marked_run, capsys, "--out", "notes/w.json")
    assert path == marked_run.path / "notes/w.json"


def test_missing_opencv_is_exit_3(
    marked_run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sys.modules, "cv2", None)
    code, _, err = cli(aigen.main, ["--run", str(marked_run.path)], capsys)
    assert code == 3
    assert "opencv-python-headless" in err


# --- AC10: help and summary ------------------------------------------------------------------


def flat(text: str) -> str:
    return " ".join(text.split()).casefold()


def test_help_says_what_no_watermark_means(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        aigen.main(["--help"])
    assert flat(NOTE) in flat(capsys.readouterr().out)
    assert NOTE == (
        "no watermark found says nothing about whether the picture is real: recompression, "
        "resizing and most generators leave none"
    )


def test_the_summary_is_short_and_carries_the_note(marked_run: RunDir, capsys: Any) -> None:
    _, out = run_aigen(marked_run, capsys)
    lines = out.rstrip().splitlines()
    assert len(lines) <= 25
    assert any("sdxl-diffusers MATCH (0/48 bit errors)" in line for line in lines)
    assert f"note: {NOTE}" in out
    assert "outside corroboration" in out


# --- AC7 and AC8: on the board ---------------------------------------------------------------


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    target = ctx.target_object
    return frozenset(GateTag(t) for t in target.get("tags", ())) if hasattr(target, "get") else (
        frozenset())  # fmt: skip


@pytest.fixture
def test_gates() -> Iterator[None]:
    clear_gates_for_tests()  # removes irr.test/* only; irr.aigen/1 stays registered
    register_gate("irr.test/1", tags_from_file)
    yield
    clear_gates_for_tests()


def add(run: RunDir, **fields: Any) -> Evidence:
    values: dict[str, Any] = {
        "target": "H:ai_generated", "direction": "supports", "kind": "computed",
        "strength": 20.0, "why": "The record shows it.",
    }  # fmt: skip
    values.update(fields)
    current = load_board(run)
    updated, result = add_evidence(current, run, EvidenceSpec(**values))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def add_watermark(run: RunDir, capsys: Any) -> Evidence:
    path, _ = run_aigen(run, capsys)
    return add(run, file=run.relative(path), pointer="/result/pictures/0/watermarks/2",
               family="watermark")  # fmt: skip


def verdict(run: RunDir) -> Any:
    result, tags = check_board(load_board(run), run)
    assert not [i for i in result.issues if i.level == "violation"], result.issues
    return derive_verdict(load_board(run), tags)


def test_a_watermark_alone_is_unverified(marked_run: RunDir, capsys: Any) -> None:
    item = add_watermark(marked_run, capsys)
    assert item.gate_tags == [GateTag.WATERMARK_AI]
    assert item.origin == "subject"
    assert verdict(marked_run).verdict == "UNVERIFIED"


def test_an_outside_page_makes_it_ai_generated(marked_run: RunDir, capsys: Any) -> None:
    add_watermark(marked_run, capsys)
    page = record_fetched_text(marked_run, "https://news.example.org/p", PAGE)
    add(marked_run, kind="read", quote="made by an image generator", strength=5.0, file=page,
        origin="domain:example.org")  # fmt: skip
    report = verdict(marked_run)
    assert report.verdict == "AI_GENERATED"
    assert [g.tag for g in report.deciding_gates] == ["WATERMARK_AI"]


@pytest.mark.usefixtures("test_gates")
def test_a_traced_origin_conflicts(marked_run: RunDir, capsys: Any) -> None:
    add_watermark(marked_run, capsys)
    page = record_fetched_text(marked_run, "https://news.example.org/p", PAGE)
    add(marked_run, kind="read", quote="made by an image generator", strength=5.0, file=page,
        origin="domain:example.org")  # fmt: skip
    write_test_output(marked_run, "out/o.json", {"tags": ["ORIGIN_TRACED"]})
    add(marked_run, target="H:authentic", file="out/o.json", family="match",
        origin="domain:archive.example.com")  # fmt: skip
    report = verdict(marked_run)
    assert report.integrity == "CONFLICT"
    note = next(n for n in report.notes if n.startswith("conflict: "))
    assert "WATERMARK_AI (E1)" in note
    assert "ORIGIN_TRACED (E3)" in note


def test_changing_the_rule_table_gives_gates_changed(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    table = tmp_path / "ai-watermarks.json"
    table.write_bytes(aigen_model.RULES_PATH.read_bytes())
    monkeypatch.setattr(aigen_model, "RULES_PATH", table)
    run = make_run(tmp_path, watermarked(tmp_path / "src" / "flood.png"), capsys)
    assert add_watermark(run, capsys).gate_tags == [GateTag.WATERMARK_AI]
    table.write_bytes(table.read_bytes() + b"\n")
    code, out, _ = cli(board.main, ["check", "--run", str(run.path), "--json"], capsys)
    assert code == 1
    issues = json.loads(out)["result"]["issues"]
    assert "GATES_CHANGED" in {i["code"] for i in issues}
