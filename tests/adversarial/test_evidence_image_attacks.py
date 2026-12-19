"""Adversarial tests for task M6-03 (`evidence.py`, `irr_common/report_inputs.py`).

Two goals: get the board to take `report/evidence.json` or `report/evidence.jpg`, or a copy of
either elsewhere in the run, as evidence or as a gate source (EVIDENCE-RULES section 4: the
board's own outputs, `irr.evidence/*` included, are never evidence of any kind; no item cites a
file under `report/`), and get `current_verdict` to accept a `report/verdict.json` that is not
what `board.py verdict` writes for the board now (ADR-0027 section 3, B-034; the module
docstring: "the stored file is what the rules derive from the board and the cited files now").

Tests marked as attacks fail until the implementation is fixed; the others record attacks that
held, so a later change cannot reopen them unnoticed.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import board
import crop
import evidence
import intake
import pytest
from irr_common import outputs
from irr_common.board_check import check_board
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.envelope import InputRef
from irr_common.hashing import sha256_file
from irr_common.report_inputs import VERDICT_FILE, StaleVerdictError, current_verdict
from irr_common.rundir import RunDir

from tests.conftest import record_test_file, write_test_output
from tests.fixtures.make_fixtures import MediaFixtures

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


@pytest.fixture
def drawn_run(tmp_path: Path, capsys: Any, media: MediaFixtures) -> RunDir:
    """A run whose board cites one crop (an `observed` item), with a verdict and an evidence
    image drawn from it (as `tests/test_evidence_image.py`'s `crop_run`, kept separate)."""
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
    ok(board.main, ["evidence", "add", "--run", str(run.path), "--target", "C1",
                    "--direction", "supports", "--kind", "observed", "--strength", "2",
                    "--file", png, "--why", "The crop shows water."], capsys)  # fmt: skip
    ok(board.main, ["verdict", "--run", str(run.path)], capsys)
    ok(evidence.main, ["--run", str(run.path)], capsys)
    return run


def evidence_inputs(path: Path) -> list[InputRef]:
    return [InputRef.model_validate(i) for i in json.loads(path.read_text("utf-8"))["inputs"]]


def add_args(run: RunDir, kind: str, file: str, *extra: str) -> list[str]:
    return ["evidence", "add", "--run", str(run.path), "--target", "H:manipulated",
            "--direction", "supports", "--kind", kind, "--strength", "3", "--file", file,
            "--why", "The image shows it.", *extra]  # fmt: skip


# --- current_verdict: a forged verdict.json ---------------------------------------------------


def test_a_verdict_whose_warnings_were_edited_is_not_current(drawn_run: RunDir) -> None:
    """Attack on B-034 / ADR-0027 section 3 and `report_inputs` ("the stored file is what the
    rules derive from the board and the cited files now"): `current_verdict` compares `result`,
    `inputs` and `params.board_revision`, never `warnings`. A hand edit that drops the board's
    warnings (here `WEAK_ONLY`: the claim rests on weak items only) or adds a reassuring one is
    accepted as current, and `evidence.py` (and later `report.py`, which renders the verdict)
    records the forged file's sha256 as its input."""
    path = drawn_run.path / VERDICT_FILE
    data = json.loads(path.read_text("utf-8"))
    derived, _ = check_board(load_board(drawn_run), drawn_run)
    assert derived.warnings, "the fixture's board must give a warning to hide"
    assert data["warnings"], "board.py verdict stores the warnings"
    data["warnings"] = ["checked by hand: nothing to report"]
    path.write_text(json.dumps(data), "utf-8")
    with pytest.raises(StaleVerdictError):
        current_verdict(drawn_run)


def test_a_verdict_board_py_did_not_record_is_not_current(drawn_run: RunDir) -> None:
    """Attack on ADR-0011 / ARCHITECTURE ("the verdict is recorded in the output ledger like
    any output") and B-034: `current_verdict` never reads the output ledger, so a
    `report/verdict.json` written by hand (another `tool`, `tool_version` and `created_at`; the
    ledger's latest line for the path names other bytes) is accepted as the board's verdict as
    long as its `result` is the derived one. Every other consumer of a run's outputs requires
    the ledger's record of the bytes (`outputs.recorded_output`)."""
    path = drawn_run.path / VERDICT_FILE
    data = json.loads(path.read_text("utf-8"))
    data["tool"] = "hand"
    data["tool_version"] = "9.9.9"
    data["created_at"] = "2030-01-01T00:00:00Z"
    path.write_text(json.dumps(data), "utf-8")
    latest = outputs.latest_records(drawn_run)[VERDICT_FILE]
    assert latest.sha256 != sha256_file(path)  # not the bytes board.py recorded
    with pytest.raises(StaleVerdictError):
        current_verdict(drawn_run)


# --- the evidence record and image are never evidence (attacks that held) -------------------


def test_a_padded_or_bom_copy_of_the_record_is_still_the_boards_output(
    drawn_run: RunDir, capsys: Any
) -> None:
    """Held, EVIDENCE-RULES section 4: a copy of `report/evidence.json` saved with a BOM or
    surrounding whitespace, under another name and suffix, is recognised as `irr.evidence/1`
    and refused for every kind."""
    data = (drawn_run.path / "report" / "evidence.json").read_bytes()
    for rel, copy in (
        ("notes/e1.json", b"\xef\xbb\xbf" + data),
        ("notes/e2.txt", b" \n\t" + data + b"\n\n"),
    ):
        record_test_file(drawn_run, rel, copy)
        for kind, extra in (("inferred", ()), ("detector", ("--family", "ela"))):
            code, _, err = cli(board.main, add_args(drawn_run, kind, rel, *extra), capsys)
            assert code == 2, (rel, kind, err)
            assert "never evidence" in err


def test_a_linked_alias_of_report_cannot_be_cited(drawn_run: RunDir, capsys: Any) -> None:
    """Held, EVIDENCE-RULES sections 3 and 4: `report/` reached through a directory link
    inside the run (`alias -> report`) is refused before the path rule is needed."""
    try:
        (drawn_run.path / "alias").symlink_to("report", target_is_directory=True)
    except OSError:
        pytest.skip("symlinks are not available")
    for kind, extra in (("observed", ()), ("detector", ("--family", "ela"))):
        code, _, err = cli(
            board.main, add_args(drawn_run, kind, "alias/evidence.jpg", *extra), capsys
        )
        assert code == 2, (kind, err)
        assert "symlink" in err


def test_an_output_resting_on_the_record_does_not_trace_to_the_subject(
    drawn_run: RunDir, capsys: Any
) -> None:
    """Held, EVIDENCE-RULES section 4 (traced outputs): the evidence record lists the subject
    among its inputs, but it is a board output, so a recorded output whose only input is
    `report/evidence.json` does not trace through it and cannot be cited as `computed`."""
    record = drawn_run.path / "report" / "evidence.json"
    ref = InputRef(path="report/evidence.json", sha256=sha256_file(record))
    subject = load_board(drawn_run).subject_files
    assert set(subject) & set(evidence_inputs(record))  # the record does list the subject
    out = write_test_output(drawn_run, "notes/derived.json", {"tags": []}, inputs=[ref])
    argv = ["evidence", "add", "--run", str(drawn_run.path), "--target", "C1", "--direction",
            "supports", "--kind", "computed", "--family", "match", "--strength", "5",
            "--file", out.path, "--why", "Measured."]  # fmt: skip
    code, _, err = cli(board.main, argv, capsys)
    assert code == 2, err


def test_drawing_the_image_changes_nothing_the_board_derives(drawn_run: RunDir) -> None:
    """Held, EVIDENCE-RULES section 4 and invariant of B-034: writing the evidence record and
    image (a ledger line for `irr.evidence/1`) adds no gate source, so the verdict stored
    before the drawing is still current after it, and the gate tags are the same."""
    current = current_verdict(drawn_run)
    result, tags = check_board(current.board, drawn_run)
    assert dict(tags) == current.tags
    assert not result.violations
