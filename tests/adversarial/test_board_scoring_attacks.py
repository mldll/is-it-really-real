"""Adversarial tests for M1-04 origins and scoring.

Each test is an attack on `board_rules.score_targets` (with intake by
`board_evidence.add_evidence`). The docstring names the rule of docs/EVIDENCE-RULES.md it
breaks. Attacks whose fix belongs to a later task are strict `xfail` naming that owner.
"""

import json
import math
from pathlib import Path

import board
import pytest
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_model import Board, Claim, Evidence, Subject
from irr_common.board_rules import DETECTOR_AGGREGATE_CAP, T, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, ExitCode, run_main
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


# --- Regression tests: attacks on the first M1-04 versions ---------------------------------


def _item(number: int, **fields: object) -> Evidence:
    """An evidence item as intake stores it; the scorer never reads the cited file."""
    data: dict[str, object] = {
        "id": f"E{number}",
        "target": "C1",
        "direction": "supports",
        "file": "out/match.json",
        "file_sha256": SHA,
        "why": "attack item",
    }
    data.update(fields)
    return Evidence.model_validate(data)


def _board(evidence: list[Evidence]) -> Board:
    return Board(
        mode="media",
        run_id=RUN_ID,
        revision=1,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[Claim(id="C1", kind="event", text="A flood in X.")],
        evidence=evidence,
    )


def test_one_origin_and_family_counts_once_across_computed_and_detector() -> None:
    """Section 5 grouping and I3: items with the same (target, direction, canonical origin,
    family-or-kind) form one group and only its maximum counts; adding an item from an origin
    that already has a group for the same target, direction and family never raises the score
    beyond that group's maximum.

    A version with the kind in the group key made origin `subject`'s group (C1, supports,
    family `ela`, maximum 20) and a `detector` item of the same family two groups, and the
    score rose from ln 20 to ln 20 + ln 3 (one origin counted twice).
    """
    computed = _item(1, kind="computed", strength=20.0, origin="subject", family="ela")
    before = score_targets(_board([computed]))["C1"].score
    detector = _item(2, kind="detector", strength=3.0, origin="subject", family="ela")
    after = score_targets(_board([computed, detector]))["C1"].score
    assert math.isclose(before, math.log(20.0))
    assert after <= math.log(20.0) + 1e-12, f"score {after:.4f} > group maximum ln 20"


def _detectors() -> list[Evidence]:
    # Two detector groups, ln 3 + ln 2 = ln 6 > ln 5, so the aggregate cap applies.
    return [
        _item(1, kind="detector", strength=3.0, origin="subject", family="ela"),
        _item(2, kind="detector", strength=2.0, origin="subject", family="noise"),
    ]


def test_detector_aggregate_never_exceeds_ln5() -> None:
    """Section 4: the sum of contributions of all `detector` items to one target is *at most*
    ln(5) in each direction.

    Scaling each detector part by ln5/total gives rounded products that can sum to ln5 plus
    one ulp (about 20% of random capped configurations; here strengths 3 and 2).
    """
    groups = score_targets(_board(_detectors()))["C1"].groups
    total = math.fsum(g.detector_contribution for g in groups)
    assert total <= DETECTOR_AGGREGATE_CAP, (
        f"detector total exceeds ln 5 by {total - DETECTOR_AGGREGATE_CAP:.3g}"
    )


def test_capped_detector_output_cannot_lift_a_score_to_t() -> None:
    """Sections 4 and 6 (threshold T): detector output contributes at most ln 5, so detectors
    plus a `read` group of strength s < 2 score ln s + ln 5 < ln 10 = T.

    With s = 1.9999999999999998 (the largest float below 2) the exact score is below T, and
    with the detector total at exactly ln 5 the computed score is below T too
    (`fsum([ln s, ln 5]) < T`). The one-ulp cap overshoot lifts the score to `>= T`, so a
    status threshold (section 8) can flip on detector output alone.
    """
    strength = math.nextafter(2.0, 0.0)
    read = _item(
        3,
        kind="read",
        strength=strength,
        origin="domain:a.com",
        file="pages/a.txt",
        quote="the photo was taken on 1 March 2026",
    )
    assert math.fsum([math.log(strength), DETECTOR_AGGREGATE_CAP]) < T  # the capped reference
    score = score_targets(_board([*_detectors(), read]))["C1"].score
    assert score < T, f"score {score!r} >= T {T!r} although ln s + ln 5 < ln 10"


def test_origins_merge_with_overlong_file_name_exits_2_not_70(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """SCRIPT-CONTRACT section 6 and task AC7: invalid merge input exits 2 with nothing
    written; 70 is reserved for bugs.

    `--file` with a path component over the file system's name limit (here 300 characters)
    makes `resolve_cited_file` call `Path.is_symlink`, which raises `OSError` (ENAMETOOLONG)
    uncaught: `board.py origins merge` exited 70 with a traceback (`evidence add` shares the
    path).
    """
    before = (run.path / "board.json").read_bytes()
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(
            board.main,
            [
                "origins",
                "merge",
                "--run",
                str(run.path),
                "--into",
                "domain:a.com",
                "--from",
                "domain:b.com",
                "--file",
                "x" * 300,
                "--why",
                "b.com copies a.com verbatim",
            ],
        )
    assert exc.value.code == ExitCode.BAD_INPUT, capsys.readouterr().err[-300:]
    assert (run.path / "board.json").read_bytes() == before
