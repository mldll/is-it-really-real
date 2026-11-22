"""Helpers for the M3-06 predicate tests: a run whose board has time, place and event claims,
and recorded `irr.match/1` / `irr.firstseen/1` envelopes evaluated as `check` does."""

import hashlib
import itertools
from typing import Any

from irr_common.board_gates import GateEvaluation, evaluate_gate_bytes
from irr_common.board_model import Board, Evidence, PlaceValue, Subject, TimeValue, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.test_gates_intake import write_plain_intake

RUN_ID = "20260304T050607Z-0123abcd"
SUBJECT_BYTES = b"synthetic subject"
SUBJECT = InputRef(path="input/subject.jpg", sha256=hashlib.sha256(SUBJECT_BYTES).hexdigest())
START = "2024-05-17T12:00:00Z"  # C1's start
_COUNTER = itertools.count()


def make_run(path: Any) -> RunDir:
    """A run at `path` (its last component the run ID) with claims C1 time (value), C2 time
    (no value), C3 place, C4 event, its subject measured by a plain intake record (every subject
    file is measured, ADR-0028 Q3 (b) 1, M6-09)."""

    path.mkdir(parents=True)
    run = RunDir.open(path)
    (path / "input").mkdir()
    (path / "input" / "subject.jpg").write_bytes(SUBJECT_BYTES)
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(files=[SUBJECT], claimed_context=UntrustedText(text="A photo")),
    )
    time = TimeValue.model_validate({"start": START, "end": "2024-05-17T13:00:00Z"})
    for kind, value in [
        ("time", time),
        ("time", None),
        ("place", PlaceValue(name="Lausanne")),
        ("event", None),
    ]:
        board, _ = add_claim(board, kind, f"A {kind} claim.", value)  # type: ignore[arg-type]
    save_board(run, board, expected_revision=0)
    write_plain_intake(run)
    return run


def evaluate(
    run: RunDir,
    schema: str,
    result: dict[str, Any],
    *,
    pointer: str | None,
    target: str = "C1",
    direction: str = "contradicts",
    family: str = "match",
) -> GateEvaluation:
    rel = f"out/t{next(_COUNTER)}.json"
    write_test_output(run, rel, result, schema=schema)
    data = (run.path / rel).read_bytes()
    item = Evidence.model_validate(
        {
            "id": "E1", "target": target, "direction": direction, "kind": "computed",
            "strength": 20.0, "file": rel, "file_sha256": hashlib.sha256(data).hexdigest(),
            "cited_schema": schema, "pointer": pointer, "origin": "domain:a-site.com",
            "family": family, "why": "A provenance record.",
        }
    )  # fmt: skip
    return evaluate_gate_bytes(data, item, load_board(run), run)
