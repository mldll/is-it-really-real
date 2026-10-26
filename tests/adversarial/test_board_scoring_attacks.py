"""Adversarial tests for M1-04 origins and scoring.

Each test is an attack on `board_rules.score_targets` (with intake by
`board_evidence.add_evidence`). The docstring names the rule of docs/EVIDENCE-RULES.md it
breaks. Attacks whose fix belongs to a later task are strict `xfail` naming that owner.
"""

import json
import math
from pathlib import Path

import pytest
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_model import Board, Claim, Subject
from irr_common.board_rules import score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A saved board with claim C1 and one `irr.test/1` output envelope of this run."""
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    (path / "out").mkdir()
    (path / "out" / "match.json").write_text(
        json.dumps(
            {
                "schema": "irr.test/1",
                "tool": "test",
                "tool_version": "0.0.0",
                "created_at": "2026-03-04T05:06:07Z",
                "run_id": RUN_ID,
                "inputs": [],
                "params": {},
                "result": {"candidates": [{"class": "near_duplicate"}]},
            }
        ),
        encoding="utf-8",
    )
    board = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[Claim(id="C1", kind="event", text="A flood in X.")],
    )
    save_board(run, board, expected_revision=0)
    return run


@pytest.mark.xfail(
    strict=True,
    reason="owned by M2-00 (follow-up of M1-04): families are spelled canonically but not "
    "checked against the cited output; the first producing script must declare the families "
    "its schema measures (or derive the family from the envelope), so one output cannot be "
    "split into invented families",
)
def test_invented_families_do_not_multiply_one_computed_output(run: RunDir) -> None:
    """Section 5 grouping and I3: one measurement from one origin counts once.

    The grouping key of a `computed` item includes its family, and the family is chosen by the
    agent. Citing one `match.json` three times from origin `subject` as families `match`,
    `match-a` and `match-b` makes three groups: 3 x ln 20 = 8.99 instead of ln 20 = 3.00,
    far beyond T from a single output.
    """
    board = load_board(run)
    try:
        for family in ("match", "match-a", "match-b"):
            board, _ = add_evidence(
                board,
                run,
                EvidenceSpec(
                    target="C1",
                    direction="supports",
                    kind="computed",
                    strength=20.0,
                    file="out/match.json",
                    origin="subject",
                    family=family,
                    why="The match output shows a near duplicate.",
                ),
            )
    except BadInputError:
        return  # an undeclared family was refused
    assert score_targets(board)["C1"].score <= math.log(20.0) + 1e-9
