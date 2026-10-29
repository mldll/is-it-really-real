"""Adversarial tests for M2-11 (ADR-0011): traced outputs, one group per measurement, declared
families and origins (docs/EVIDENCE-RULES.md sections 3, 4, 5, 7, 9 and I3).

Each test is an attack on the board as changed by M2-11 that succeeded when it was written: the
board produced a score, group or confidence the rules forbid. The docstring names the rule it
protects and the attack.

Gate tags come from a test predicate returning the tags listed in the cited object's `tags`
field. `irr.test/2` stands in for a schema that measures the subject (declared origin
`subject`, like `irr.intake/1` from M2-07); `irr.test/1` declares nothing.
"""

import math
import shutil
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
    register_origin,
)
from irr_common.board_model import Board
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, run_main
from irr_common.rundir import RunDir

from tests.conftest import write_test_output

TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"
NOTE = "declares trained algorithmic media"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    target = ctx.target_object
    if not hasattr(target, "get"):
        return frozenset()
    return frozenset(GateTag(t) for t in target.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    for schema in (TEST_SCHEMA, SUBJECT_SCHEMA):
        register_gate(schema, tags_from_file)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A run with claim C1 (event) made through the CLI."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        ["init", "--run", str(tmp_path / "irr-runs"), "--subject", str(subject), "--context", "X"],
        capsys,
    )
    assert code == 0, err
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    run = RunDir.open(Path(run_line.removeprefix("run: ")))
    code, _, err = cli(
        ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood in X."],
        capsys,
    )
    assert code == 0, err
    return run


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "H:ai_generated",
        "direction": "supports",
        "kind": "computed",
        "strength": 20.0,
        "file": "intake/intake.json",
        "origin": "subject",
        "family": "c2pa",
        "why": "The output shows it.",
    }
    values.update(fields)
    if values["kind"] not in ("computed", "detector") and "family" not in fields:
        values["family"] = None
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Board:
    current = load_board(run)
    updated, _ = add_evidence(current, run, spec(**fields))
    return save_board(run, updated, expected_revision=current.revision)


def ai_board(run: RunDir) -> None:
    """`intake/intake.json` (declared origin `subject`) shows C2PA_AI and is quotable as NOTE;
    cited once as computed evidence (ln 20: a lone signed manifest)."""
    write_test_output(
        run, "intake/intake.json", {"tags": ["C2PA_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
    )
    add(run)


def assert_lone_manifest(run: RunDir) -> None:
    """AC8 / walkthrough Q3: ln 20 for H:ai_generated, AI_GENERATED at confidence medium."""
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    score = score_targets(current)["H:ai_generated"]
    groups = [(g.origin, g.family_or_kind, g.evidence_ids) for g in score.groups]
    assert math.isclose(score.score, math.log(20.0)), groups
    report = derive_verdict(current, tags)
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "medium")


# --- One subject measurement counts once, however and wherever it is cited ----------------------


@pytest.mark.parametrize("origin", ["subject", "domain:example.com"])
@pytest.mark.parametrize("how", ["copied", "recorded"])
def test_a_subject_output_under_a_non_json_name_does_not_count_again(
    run: RunDir, how: str, origin: str
) -> None:
    """Section 5 (`schema:<group>`: everything measured on the subject by one schema counts
    once per target and direction, however and wherever it is cited), section 3
    (`cited_schema` is the schema of the cited file when it is an `irr` envelope; an item of
    any kind citing a schema with a declared origin carries that origin) and M2-11 AC8.

    Attack: put the same `irr.test/2` envelope of this run at a `.txt` name, either as a byte
    copy of `intake.json` (`copied`) or as a second output the script recorded with
    `--out intake/again.txt` (`recorded`, a traced output: `--out` accepts any suffix), and
    quote it as `read` evidence (10). `envelope_schema` only parses `.json` names, so the
    item gets `cited_schema` None: no declared-origin check (any origin is accepted) and the
    label `read`, a second group. A lone manifest then scores ln 200 and reaches `high`.
    """
    ai_board(run)
    if how == "copied":
        copy = run.path / "notes" / "again.txt"
        copy.parent.mkdir()
        shutil.copyfile(run.path / "intake" / "intake.json", copy)
        cited = "notes/again.txt"
    else:
        write_test_output(
            run, "intake/again.txt", {"tags": ["C2PA_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
        )
        cited = "intake/again.txt"
    try:
        add(run, kind="read", strength=10.0, quote=NOTE, file=cited, origin=origin)
    except BadInputError:
        return  # refused: the measurement cannot pose as another source
    assert_lone_manifest(run)


def test_quoting_the_boards_own_verdict_does_not_raise_confidence(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 4 / ADR-0011 decision 2 (B-036): the board's own outputs (`irr.verdict/*`) are
    never evidence of a measurement; M2-11 AC8: a lone C2PA_AI stays at ln 20 and confidence
    `medium` however it is cited.

    Attack: write the verdict to `report/v1.json` (AI_GENERATED, medium), then cite that
    verdict as `read` evidence quoting its verdict string. Only `computed` citations of board
    schemas are refused, so the board's restatement of the manifest becomes a second group
    (label `read`, origin `agent`) and the next verdict is `high`: the board's output feeds
    its own confidence.
    """
    ai_board(run)
    code, out, err = cli(["verdict", "--run", str(run.path), "--out", "report/v1.json"], capsys)
    assert code == 0, err
    assert "confidence: medium" in out
    try:
        add(
            run,
            kind="read",
            strength=10.0,
            quote="AI_GENERATED",
            file="report/v1.json",
            pointer="/result/verdict",
            origin="agent",
        )
    except BadInputError:
        return
    assert_lone_manifest(run)


# --- Adding evidence never weakens the direction it is added to ---------------------------------


def test_adding_contradicting_evidence_never_removes_a_contradiction(run: RunDir) -> None:
    """`board_rules.score_targets` (adding a contradicting item never raises a score, adding
    a supporting item never lowers it; also `test_adding_a_supporting_item_never_lowers_the_
    score`) and section 8.2 / I7: a contradiction that holds is not undone by more evidence
    against the claim.

    Attack (a transitive method-key grouping tried during review): two contradicting outputs
    of one origin, `match` on `out/a.json` (EARLIER_COPY, 5) and `wayback` on `out/b.json` (5),
    are two groups: ratio 1/25, OUT_OF_CONTEXT. A third contradicting item, `match` on
    `out/b.json`, shared a key with each and joined them into one group: ratio 1/5, and the
    verdict fell to UNVERIFIED. Now groups are keyed by family (a fixed key per item) and one
    output takes one family, so the bridge is refused and further items never join groups.
    """
    write_test_output(run, "out/a.json", {"tags": ["EARLIER_COPY"]})
    write_test_output(run, "out/b.json", {"tags": [], "x": 1})
    write_test_output(run, "out/c.json", {"tags": [], "x": 2})
    common = {"target": "C1", "direction": "contradicts", "strength": 5.0}
    common["origin"] = "domain:example.com"
    add(run, **common, file="out/a.json", family="match")
    add(run, **common, file="out/b.json", family="wayback")
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    before = score_targets(current)["C1"].score
    assert derive_verdict(current, tags).verdict == "OUT_OF_CONTEXT"  # control
    with pytest.raises(BadInputError, match="one output, one family"):
        add(run, **common, file="out/b.json", family="match")
    add(run, **common, file="out/c.json", family="match")  # joins the match group only
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    score = score_targets(current)["C1"]
    groups = [(g.family_or_kind, g.evidence_ids) for g in score.groups]
    assert score.score <= before + 1e-12, groups
    assert derive_verdict(current, tags).verdict == "OUT_OF_CONTEXT", groups
