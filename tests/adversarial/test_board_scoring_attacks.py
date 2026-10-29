"""Adversarial tests for M1-04 origins and scoring.

Each test is an attack on `board_rules.score_targets` (with intake by
`board_evidence.add_evidence`). The docstring names the rule of docs/EVIDENCE-RULES.md it
breaks. Attacks whose fix belongs to a later task are strict `xfail` naming that owner.
"""

import json
import math
from collections.abc import Iterator
from pathlib import Path

import board
import pytest
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import clear_gates_for_tests, register_families, register_origin
from irr_common.board_model import Board, Claim, Evidence, Subject
from irr_common.board_rules import DETECTOR_AGGREGATE_CAP, T, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, ExitCode, run_main
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

from tests.conftest import record_test_file

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
TEST_SCHEMA = "irr.test/1"
# A schema with a declared origin: computed and detector items citing it share one group, the
# setting in which a group holds items of several kinds (ADR-0011 decision 5).
SUBJECT_SCHEMA = "irr.test/2"


@pytest.fixture(autouse=True)
def declared_origins() -> Iterator[None]:
    clear_gates_for_tests()
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A saved board with claim C1 and one `irr.test/1` output envelope of this run."""
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    record_test_file(
        run,
        "out/match.json",
        json.dumps(
            {
                "schema": TEST_SCHEMA,
                "tool": "test",
                "tool_version": "0.0.0",
                "created_at": "2026-03-04T05:06:07Z",
                "run_id": RUN_ID,
                "inputs": [{"path": "input/subject.jpg", "sha256": SHA}],
                "params": {},
                "result": {"candidates": [{"class": "near_duplicate"}]},
            }
        ).encode(),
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


def _add_families(run: RunDir, families: tuple[str, ...]) -> Board:
    board = load_board(run)
    for family in families:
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
    return board


def test_invented_families_do_not_multiply_one_computed_output(run: RunDir) -> None:
    """Section 5 grouping and I3: one measurement from one origin counts once (B-024).

    The family of a `computed` item is chosen by the agent. Citing one `match.json` three times
    from origin `subject` as families `match`, `match-a` and `match-b` made three groups:
    3 x ln 20 = 8.99 instead of ln 20 = 3.00, far beyond T from a single output. Now the
    family must be one the cited schema declares, and `computed` items citing one output must
    name one family (section 5): the second family is refused (exit 2) either way.
    """
    register_families(TEST_SCHEMA, {"match", "match-a"})
    with pytest.raises(BadInputError, match=r"family match-b is not one irr\.test/1 declares"):
        _add_families(run, ("match-b",))
    with pytest.raises(BadInputError, match="one output, one family"):
        _add_families(run, ("match", "match-a"))
    clear_gates_for_tests()  # irr.test/1 without a declaration accepts any family
    with pytest.raises(BadInputError, match="one output, one family"):
        _add_families(run, ("match", "match-b"))
    board = _add_families(run, ("match", "match"))
    assert math.isclose(score_targets(board)["C1"].score, math.log(20.0))


# --- Regression tests: attacks on the first M1-04 versions ---------------------------------


def _item(number: int, **fields: object) -> Evidence:
    """An evidence item as intake stores it; the scorer never reads the cited file."""
    data: dict[str, object] = {
        "id": f"E{number}",
        "target": "C1",
        "direction": "supports",
        "file": "out/match.json",
        "file_sha256": SHA,
        "cited_schema": TEST_SCHEMA if fields.get("kind") == "computed" else None,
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
    detector = _item(
        2,
        kind="detector",
        strength=3.0,
        origin="subject",
        family="ela",
    )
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


# --- Regression tests: attacks on the float version of the split design ---------------------

_HANG_CHILD = """
import math, sys
sys.path.insert(0, sys.argv[1])
from irr_common.board_gates import register_origin
from irr_common.board_model import Board, Claim, Evidence, Subject
from irr_common.board_rules import score_targets
from irr_common.envelope import InputRef, UntrustedText

register_origin("irr.test/2", "subject")  # group zzz: a detector and a computed item

def item(n, kind, strength, family):
    return Evidence.model_validate({
        "id": f"E{n}", "target": "C1", "direction": "supports", "kind": kind,
        "strength": strength, "file": "out/match.json", "file_sha256": "a" * 64,
        "cited_schema": "irr.test/2" if family == "zzz" else None,
        "origin": "subject", "family": family, "why": "attack item"})

board = Board(
    mode="media", run_id="20260304T050607Z-0123abcd", revision=1,
    subject=Subject(files=[InputRef(path="input/subject.jpg", sha256="a" * 64)],
                    claimed_context=UntrustedText(text="Flood in X")),
    claims=[Claim(id="C1", kind="event", text="A flood in X.")],
    evidence=[
        item(1, "detector", 3.0, "ela"),
        item(2, "detector", 2.7, "noise"),
        item(3, "detector", 3.0, "zzz"),
        item(4, "computed", math.nextafter(3.0, 0.0), "zzz"),
    ])
print(score_targets(board)["C1"].score)
"""


def test_detector_clamp_loop_terminates() -> None:
    """Section 6 (a score exists for every valid board) and SCRIPT-CONTRACT (deterministic,
    defined exit): scoring must terminate.

    `_scale_detectors` lowers only the last non-zero scaled part, one `nextafter` step at a
    time, until the scaled sum is at most ln 5. When the last part (in sort order) is smaller
    than the rounding overshoot, it is stepped through every float down to 0.0 (about 2^60
    steps), and at 0.0 `nextafter(0.0, 0.0)` stays 0.0 while the sum is still above ln 5: an
    endless loop. Here detector groups `ela` 3 and `noise` 2.7 overshoot by one ulp, and group
    `zzz` (sorted last: detector 3 over computed 2.9999999999999996, all accepted by intake)
    has a detector excess of 2.2e-16, scaled to 1.7e-16. `score_targets` never returns, so any
    command that scores this board hangs.
    """
    import subprocess
    import sys

    scripts = str(Path(board.__file__).parent)
    try:
        done = subprocess.run(  # noqa: S603 (constant child code, no untrusted input)
            [sys.executable, "-I", "-c", _HANG_CHILD, scripts],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except subprocess.TimeoutExpired:
        pytest.fail("score_targets did not return within 20 s (endless clamp loop)")
    assert done.returncode == 0, done.stderr[-500:]


def test_adding_a_supporting_item_never_lowers_the_score() -> None:
    """Monotonicity (task Decision 2 / `_split` docstring: "adding an item never shrinks its
    direction's total") and the threshold of section 6.

    `read` 4 from `domain:a.com` and `detector` 2.5 (`subject`, family `ela`) score
    fsum(ln 4, ln 2.5) = T exactly in float (ln 10 exactly in real arithmetic). Adding a
    supporting `computed` item of strength 1.1 to the `subject`/`ela` group leaves the group
    maximum at 2.5, so the exact score is unchanged; but the group is now split into ln 1.1 and
    fl(ln 2.5 - ln 1.1), and the rounded parts sum one ulp lower: the score drops below T.
    """
    read = _item(
        1,
        kind="read",
        strength=4.0,
        origin="domain:a.com",
        file="pages/a.txt",
        quote="the photo was taken on 1 March 2026",
    )
    detector = _item(
        2,
        kind="detector",
        strength=2.5,
        origin="subject",
        family="ela",
    )
    before = score_targets(_board([read, detector]))["C1"].score
    computed = _item(3, kind="computed", strength=1.1, origin="subject", family="ela")
    after = score_targets(_board([read, detector, computed]))["C1"].score
    assert before >= T
    assert after >= before, f"supporting item lowered the score: {before!r} -> {after!r}"


def test_weaker_item_in_a_group_never_raises_the_score() -> None:
    """I3: adding items to an origin's existing group never raises the score beyond the
    group's maximum.

    A lone `detector` 2 group scores ln 2. Adding a weaker `computed` 1.1 of the same origin
    and family splits the group into ln 1.1 + fl(ln 2 - ln 1.1); the rounded parts sum to
    ln 2 + 1.1e-16, one ulp above the group maximum.
    """
    detector = _item(
        1,
        kind="detector",
        strength=2.0,
        origin="subject",
        family="ela",
    )
    computed = _item(2, kind="computed", strength=1.1, origin="subject", family="ela")
    after = score_targets(_board([detector, computed]))["C1"].score
    assert after <= math.log(2.0), f"score {after!r} > ln 2 = {math.log(2.0)!r}"
