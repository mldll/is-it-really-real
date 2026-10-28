"""Adversarial tests for M2-10, the output ledger (`irr_common.outputs`, `RunDir.write_output`).

Each test is an attack on `recorded_output`, `traces_to_subject` or `write_output` that
succeeded against the first M2-10 draft. The docstring names the rule it protects: ADR-0011
decisions 1-3 (docs/decisions/0011-output-ledger.md) or a decision of task M2-10.
"""

import hashlib
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common import envelope
from irr_common.cli import ExitCode, RefusedError, run_main
from irr_common.envelope import Envelope, InputRef
from irr_common.outputs import LEDGER_DIR, recorded_output, traces_to_subject
from irr_common.rundir import RunDir

FIXED_NOW = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
TEST_SCHEMA = "irr.test/1"


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    run = RunDir.create(tmp_path / "irr-runs", subject)
    run.copy_input(subject)
    return run


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def subject_refs(run: RunDir) -> list[InputRef]:
    return [InputRef(path="input/subject.jpg", sha256=sha(run.path / "input" / "subject.jpg"))]


def make_env(
    run: RunDir,
    inputs: list[InputRef] | None = None,
    schema: str = TEST_SCHEMA,
    result: dict[str, Any] | None = None,
) -> Envelope[Any]:
    return Envelope[Any](
        schema_=schema,
        tool="test",
        tool_version="1.2.3",
        created_at=envelope.utc_now(),
        run_id=run.run_id,
        inputs=inputs or [],
        params={},
        result=result or {},
    )


def symlink_or_skip(link: Path, target: Path, *, directory: bool = False) -> None:
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError:
        pytest.skip("cannot create symlinks here")


# --- traces_to_subject follows symlinks it documents as refused --------------------------------


def test_a_symlinked_intermediate_output_does_not_trace(run: RunDir) -> None:
    """M2-10 decision "Tracing": a file that "is a symlink" gives False. `_read_envelope_bytes`
    tests `is_symlink()` on the path returned by `resolve_inside`, which has already followed
    every link, so the check never fires: a recorded intermediate replaced by a link to a copy
    of its bytes elsewhere in the run still carries the trace."""
    mid = run.write_output("mid/mid.json", make_env(run, subject_refs(run)))
    top = run.write_output("top.json", make_env(run, [mid]))
    elsewhere = run.path / "elsewhere"
    elsewhere.mkdir()
    (run.path / "mid" / "mid.json").rename(elsewhere / "mid.json")
    symlink_or_skip(run.path / "mid" / "mid.json", elsewhere / "mid.json")
    assert not traces_to_subject(run, top.path, top.sha256, subject_refs(run))


def test_a_symlinked_start_file_does_not_trace(run: RunDir) -> None:
    """M2-10 decision "Tracing": the file at `path` (level 1) that is a symlink gives False; the
    board refuses any cited path reached through a link (`resolve_cited_file`), so tracing
    should not answer True for one either."""
    ref = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    symlink_or_skip(run.path / "alias.json", run.path / "intake" / "intake.json")
    assert not traces_to_subject(run, "alias.json", ref.sha256, subject_refs(run))


def test_an_intermediate_under_a_symlinked_directory_does_not_trace(run: RunDir) -> None:
    """M2-10 decision "Tracing" with the board's rule for cited files (`resolve_cited_file`:
    reached "without any symlink or junction"): the recorded path `mid/mid.json` now names a
    file in another directory through a linked `mid/`, and the trace still holds."""
    mid = run.write_output("mid/mid.json", make_env(run, subject_refs(run)))
    top = run.write_output("top.json", make_env(run, [mid]))
    (run.path / "mid").rename(run.path / "real")
    symlink_or_skip(run.path / "mid", run.path / "real", directory=True)
    assert not traces_to_subject(run, top.path, top.sha256, subject_refs(run))


# --- A refused write leaves the output behind ---------------------------------------------------


def test_a_write_refused_for_a_linked_ledger_leaves_no_output(run: RunDir) -> None:
    """`RunDir.output_path`: "a refused command leaves nothing behind". `write_output` writes
    the envelope first and only then finds the linked `.irr/` (RefusedError, exit 4), so the
    refused call leaves a new, unrecorded file in the run."""
    (run.path / "match").mkdir()
    symlink_or_skip(run.path / LEDGER_DIR, run.path / "match", directory=True)
    with pytest.raises(RefusedError):
        run.write_output("report/x.json", make_env(run))
    assert not (run.path / "report" / "x.json").exists()


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> int:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code


def test_a_verdict_refused_for_a_linked_ledger_keeps_the_earlier_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """docs/ARCHITECTURE.md: "a refused `verdict` leaves an earlier file in place, whose
    `inputs` hashes name the board and files it came from". Before M2-10 nothing could refuse
    after the write; now `verdict` exits 4 (refused) for a linked ledger but has already
    replaced `report/verdict.json` with a verdict on the newer board."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    root = tmp_path / "irr-runs"
    init = ["init", "--run", str(root), "--subject", str(subject), "--context", "Flood in X"]
    assert cli(init, capsys) == ExitCode.OK
    [run_path] = list(root.iterdir())
    claim = ["claim", "add", "--run", str(run_path), "--kind", "event", "--text", "A claim."]
    assert cli(claim, capsys) == ExitCode.OK
    assert cli(["verdict", "--run", str(run_path)], capsys) == ExitCode.OK
    verdict = run_path / "report" / "verdict.json"
    before = verdict.read_bytes()
    assert cli([*claim[:-1], "Another claim."], capsys) == ExitCode.OK
    ledger = run_path / LEDGER_DIR / "outputs.jsonl"
    os.link(ledger, run_path / "ledger-copy.jsonl")  # the ledger now has two hard links
    assert cli(["verdict", "--run", str(run_path)], capsys) == ExitCode.REFUSED
    assert verdict.read_bytes() == before


# --- traces_to_subject answers only for recorded outputs -----------------------------------------


@pytest.mark.parametrize("start", ["verdict", "hand-written"])
def test_only_recorded_outputs_trace(run: RunDir, start: str) -> None:
    """ADR-0011 decisions 2-3: a traced output is a recorded output; `irr.verdict/1` is never
    one, nor is a hand-written envelope, although the verdict's `inputs` name the cited
    `intake.json` and the forged file lists the subject itself."""
    intake = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    if start == "verdict":
        ref = run.write_output("report/verdict.json", make_env(run, [intake], "irr.verdict/1"))
        assert recorded_output(run, ref.path, ref.sha256, "irr.verdict/1") is None
    else:
        forged = run.path / "intake" / "forged.json"
        envelope.write_envelope(forged, make_env(run, subject_refs(run)))
        ref = InputRef(path="intake/forged.json", sha256=sha(forged))
        assert recorded_output(run, ref.path, ref.sha256, TEST_SCHEMA) is None
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))
