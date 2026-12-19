"""Tests for task M2-11 (ADR-0011): the board accepts only traced outputs, one group per output,
families and origins declared per schema. Organised by acceptance criterion.

Gate tags come from test predicates that return the tags listed in the cited object's `tags`
field. `irr.test/1` declares nothing (any family and origin); `irr.test/2` stands in for a
schema that measures the subject (declared origin `subject`, like `irr.intake/1`).
"""

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, OriginRuleError, add_evidence
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    declared_families,
    declared_origin,
    origin_group,
    register_families,
    register_gate,
    register_origin,
)
from irr_common.board_model import Board
from irr_common.board_rules import derive_verdict, group_label, score_targets
from irr_common.board_store import BOARD_FILE, load_board, save_board
from irr_common.cli import BadInputError, ExitCode, run_main
from irr_common.envelope import InputRef
from irr_common.outputs import LEDGER_PATH
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, replace_test_output, write_test_output
from tests.test_gates_intake import write_plain_intake

TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"
SUBJECT_SCHEMA_B = "irr.test/3"
NOTE = "declares trained algorithmic media"
UNTRACED = "is not a recorded output of this run that traces to the subject; no gate tags"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    target = ctx.target_object
    return (
        frozenset(GateTag(t) for t in target.get("tags", ()))
        if hasattr(target, "get")
        else (frozenset())
    )


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    for schema in (TEST_SCHEMA, SUBJECT_SCHEMA, SUBJECT_SCHEMA_B):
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
    """A run with claim C1 (event) made through the CLI, and a page to quote."""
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
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    return run


def hand_written(run: RunDir, rel: str, result: dict[str, Any], schema: str = TEST_SCHEMA) -> None:
    """A file of valid envelope form with this run's ID that no script wrote (not in the ledger)."""
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = {
        "schema": schema,
        "tool": "test",
        "tool_version": "0.0.0",
        "created_at": "2026-03-04T05:06:07Z",
        "run_id": run.run_id,
        "inputs": [ref.model_dump() for ref in load_board(run).subject_files],
        "params": {},
        "result": result,
    }
    path.write_text(json.dumps(doc), encoding="utf-8")


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "computed",
        "strength": 20.0,
        "file": "out/a.json",
        "origin": "subject",
        "family": "match",
        "why": "The output shows it.",
    }
    values.update(fields)
    if values["kind"] not in ("computed", "detector") and "family" not in fields:
        values["family"] = None
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> tuple[Board, list[str]]:
    """Add one item and save the board; return the saved board and the add notes."""
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    return save_board(run, updated, expected_revision=current.revision), result.notes


def codes(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    by_code: dict[str, list[str | None]] = {}
    for issue in result.issues:
        by_code.setdefault(issue.code, []).append(issue.evidence_id)
    return by_code


def drop_ledger_line(run: RunDir, rel: str) -> None:
    path = run.path / LEDGER_PATH
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    path.write_text("".join(x for x in lines if json.loads(x)["path"] != rel), encoding="utf-8")


def edit_board(run: RunDir, change: Any) -> None:
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data["result"])
    path.write_text(json.dumps(data), encoding="utf-8")


# --- AC1: computed cites a recorded output that traces to the subject --------------------------


def test_computed_citing_a_hand_written_envelope_is_refused(run: RunDir) -> None:
    hand_written(run, "out/a.json", {"tags": []})
    with pytest.raises(BadInputError, match="not a recorded output"):
        add(run)
    assert load_board(run).evidence == []


def test_computed_citing_a_recorded_output_that_does_not_trace_is_refused(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []}, inputs=[])
    with pytest.raises(BadInputError, match="does not trace to the subject"):
        add(run)
    other = run.path / "pages" / "other.txt"
    other.parent.mkdir()
    other.write_text("an unrelated file", encoding="utf-8")
    unrelated = InputRef(path="pages/other.txt", sha256="b" * 64)
    write_test_output(run, "out/b.json", {"tags": []}, inputs=[unrelated])
    with pytest.raises(BadInputError, match="does not trace to the subject"):
        add(run, file="out/b.json")


def test_computed_citing_a_recorded_traced_output_is_accepted(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": ["NEAR_DUP"]})
    saved, _ = add(run)
    item = saved.evidence[0]
    assert (item.kind, item.cited_schema, item.gate_tags) == ("computed", TEST_SCHEMA, ["NEAR_DUP"])
    assert codes(run).keys() <= {"CLAIM_UNTESTED", "WEAK_ONLY", "NO_CONTEXT_CLAIM"}


def test_an_output_tracing_through_another_output_is_accepted(run: RunDir) -> None:
    first = write_test_output(run, "out/a.json", {"tags": []})
    write_test_output(run, "out/b.json", {"tags": []}, inputs=[first])
    saved, _ = add(run, file="out/b.json")
    assert saved.evidence[0].file == "out/b.json"


def test_the_cli_refuses_an_untraced_computed_item_with_exit_2(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    hand_written(run, "out/a.json", {"tags": []})
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1"]
    argv += ["--direction", "supports", "--kind", "computed", "--strength", "20"]
    argv += ["--file", "out/a.json", "--origin", "subject", "--family", "match", "--why", "x y"]
    code, _, err = cli(argv, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "not a recorded output" in err


# --- AC2: the board's own outputs are never computed sources (B-036) ---------------------------


def test_computed_citing_a_recorded_verdict_is_refused(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err
    with pytest.raises(BadInputError, match="board's own output"):
        add(run, file="report/verdict.json")


@pytest.mark.parametrize(
    "schema",
    ["irr.board/1", "irr.check/1", "irr.rank/1", "irr.verdict/2", "irr.evidence/1", "irr.report/1"],
)
def test_computed_citing_any_board_schema_is_refused(run: RunDir, schema: str) -> None:
    write_test_output(run, "out/a.json", {"tags": []}, schema=schema)
    with pytest.raises(BadInputError, match="board's own output"):
        add(run)


# --- AC3: families are declared by the cited schema (B-024) ------------------------------------


def test_a_family_the_schema_does_not_declare_is_refused(run: RunDir) -> None:
    register_families(SUBJECT_SCHEMA, {"c2pa", "metadata", "jpeg"})
    write_test_output(run, "intake/intake.json", {"tags": []}, schema=SUBJECT_SCHEMA)
    with pytest.raises(BadInputError, match=r"family exif is not one irr\.test/2 declares"):
        add(run, file="intake/intake.json", family="exif")
    saved, _ = add(run, file="intake/intake.json", family="metadata")
    assert saved.evidence[0].family == "metadata"


def test_a_production_schema_without_declared_families_cannot_be_cited_as_computed(
    run: RunDir,
) -> None:
    # A production-like name no script writes and no module registers (B-166: the names of
    # real schemas served here until their tasks registered them).
    write_test_output(run, "out/f.json", {}, schema="irr.unregistered/1")
    with pytest.raises(BadInputError, match="declares no families"):
        add(run, file="out/f.json", family="pixel-stats")


def test_declared_families_api() -> None:
    assert declared_families(TEST_SCHEMA) is None  # a test schema without a declaration: any
    assert declared_families("irr.forensics/1") == frozenset()
    register_families(TEST_SCHEMA, ["match", "Match".lower()])
    assert declared_families(TEST_SCHEMA) == frozenset({"match"})
    register_families(TEST_SCHEMA, ["ela"])  # a new declaration replaces the old one
    assert declared_families(TEST_SCHEMA) == frozenset({"ela"})
    with pytest.raises(ValueError, match="invalid family"):
        register_families(TEST_SCHEMA, ["Two Words"])
    with pytest.raises(ValueError, match="invalid schema"):
        register_families("intake", ["c2pa"])
    clear_gates_for_tests()
    assert declared_families(TEST_SCHEMA) is None


# --- AC4: an unrecorded envelope yields no tags ------------------------------------------------


def test_read_item_quoting_an_unrecorded_envelope_is_refused(run: RunDir) -> None:
    """ADR-0015 section 2: a `read` item quotes a fetched `.txt` or a recorded output; a
    hand-written envelope is neither (M3-09; until then it was accepted without tags)."""
    hand_written(run, "out/a.json", {"tags": ["EARLIER_COPY"], "note": NOTE})
    with pytest.raises(OriginRuleError, match="not a recorded output") as caught:
        add(run, kind="read", strength=10.0, quote=NOTE, origin="domain:example.com")
    assert caught.value.violation == "READ_NOT_FETCHED"


def test_an_inferred_item_on_an_unrecorded_envelope_gets_an_untraced_note(run: RunDir) -> None:
    hand_written(run, "out/a.json", {"tags": ["EARLIER_COPY"], "note": NOTE})
    saved, notes = add(run, kind="inferred", strength=2.0, quote=NOTE, origin="agent")
    assert saved.evidence[0].gate_tags == []
    assert f"E1: out/a.json {UNTRACED}" in notes
    found = codes(run)
    # Its tags are known to be none, not unknown: no predicate error (M2-12, ADR-0012).
    assert found.get("UNTRACED_ENVELOPE") == ["E1"]
    assert not any(
        code in found for code in ("PREDICATE_ERROR", "OUTPUT_UNTRACED", "GATES_CHANGED")
    )


def test_read_item_quoting_a_recorded_untraced_envelope_gets_no_tags(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": ["EARLIER_COPY"], "note": NOTE}, inputs=[])
    saved, notes = add(run, kind="read", strength=10.0, quote=NOTE, origin="domain:example.com")
    assert saved.evidence[0].gate_tags == []
    assert f"E1: out/a.json {UNTRACED}" in notes


def test_a_traced_envelope_yields_tags_on_a_read_item(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": ["EARLIER_COPY"], "note": NOTE})
    saved, notes = add(run, kind="read", strength=10.0, quote=NOTE, origin="domain:example.com")
    assert saved.evidence[0].gate_tags == ["EARLIER_COPY"]
    assert notes == []


# --- AC5: check reports outputs that no longer trace --------------------------------------------


def test_editing_a_cited_output_is_file_changed(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    add(run)
    path = run.path / "out" / "a.json"
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert codes(run).get("FILE_CHANGED") == ["E1"]


def test_deleting_the_ledger_line_is_output_untraced_and_verdict_refuses(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    add(run)
    drop_ledger_line(run, "out/a.json")
    assert codes(run).get("OUTPUT_UNTRACED") == ["E1"]
    code, out, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert "OUTPUT_UNTRACED" in out


def test_an_upstream_output_rewritten_without_the_subject_is_output_untraced(run: RunDir) -> None:
    first = write_test_output(run, "out/a.json", {"tags": []})
    write_test_output(run, "out/b.json", {"tags": []}, inputs=[first])
    add(run, file="out/b.json")
    # re-recorded, new bytes (write_output refuses a rewrite that drops the subject, M6-06)
    replace_test_output(run, "out/a.json", {"tags": []}, inputs=[])
    assert codes(run).get("OUTPUT_UNTRACED") == ["E1"]


def test_an_upstream_output_edited_by_hand_is_output_untraced(run: RunDir) -> None:
    first = write_test_output(run, "out/a.json", {"tags": []})
    write_test_output(run, "out/b.json", {"tags": []}, inputs=[first])
    add(run, file="out/b.json")
    path = run.path / "out" / "a.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["inputs"] = []
    path.write_text(json.dumps(doc), encoding="utf-8")
    assert codes(run).get("OUTPUT_UNTRACED") == ["E1"]


def test_an_untraced_tagging_output_loses_its_tags(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": ["NEAR_DUP"]})
    add(run)
    drop_ledger_line(run, "out/a.json")
    result, tags = check_board(load_board(run), run)
    assert tags["E1"] == frozenset()
    assert {"OUTPUT_UNTRACED", "GATES_CHANGED"} <= {i.code for i in result.violations}


def test_a_broken_ledger_makes_every_computed_item_untraced(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    add(run)
    (run.path / LEDGER_PATH).write_text("not json\n", encoding="utf-8")
    result, _ = check_board(load_board(run), run)
    untraced = [i for i in result.violations if i.code == "OUTPUT_UNTRACED"]
    assert [i.evidence_id for i in untraced] == ["E1"]
    assert "outputs.jsonl" in untraced[0].message


# --- AC6: a family removed from the declaration ------------------------------------------------


def test_a_family_removed_after_citing_is_family_undeclared(run: RunDir) -> None:
    register_families(SUBJECT_SCHEMA, {"c2pa", "metadata"})
    write_test_output(run, "intake/intake.json", {"tags": []}, schema=SUBJECT_SCHEMA)
    add(run, file="intake/intake.json", family="metadata")
    assert "FAMILY_UNDECLARED" not in codes(run)
    register_families(SUBJECT_SCHEMA, {"c2pa"})
    assert codes(run).get("FAMILY_UNDECLARED") == ["E1"]


# --- AC8: one output, one group ----------------------------------------------------------------


def ai_board(run: RunDir) -> None:
    """Prepare `intake/intake.json` (declared origin) showing C2PA_AI, quotable as `NOTE`."""
    write_test_output(
        run, "intake/intake.json", {"tags": ["C2PA_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
    )


def ai_items(**fields: Any) -> dict[str, Any]:
    return {"target": "H:ai_generated", "file": "intake/intake.json", **fields}


def assert_counts_once(run: RunDir, ln: float = math.log(20.0)) -> None:
    current = load_board(run)
    result, tags = check_board(current, run)
    assert result.violations == []
    score = score_targets(current)["H:ai_generated"]
    assert len(score.groups) == 1
    assert math.isclose(score.score, ln)
    report = derive_verdict(current, tags)
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "medium")


def test_two_computed_families_on_one_subject_output_count_once(run: RunDir) -> None:
    ai_board(run)
    add(run, **ai_items(family="c2pa"))
    add(run, **ai_items(family="metadata"))
    assert_counts_once(run)
    assert score_targets(load_board(run))["H:ai_generated"].groups[0].family_or_kind == (
        "schema:irr.test/2"
    )


def test_computed_and_read_items_on_one_subject_output_count_once(run: RunDir) -> None:
    ai_board(run)
    add(run, **ai_items(family="c2pa"))
    add(run, **ai_items(kind="read", strength=10.0, quote=NOTE))
    assert_counts_once(run)


def test_two_outputs_of_one_subject_schema_at_two_paths_count_once(run: RunDir) -> None:
    ai_board(run)
    write_test_output(
        run, "intake/again.json", {"tags": ["C2PA_AI"], "note": NOTE}, schema=SUBJECT_SCHEMA
    )
    add(run, **ai_items(family="c2pa"))
    add(run, **ai_items(family="c2pa", file="intake/again.json"))
    assert_counts_once(run)


def test_two_computed_items_on_one_output_without_declared_origin_count_once(
    run: RunDir,
) -> None:
    """Section 5 (maintainer decision on M2-11 review): one output, one family. A second
    family on the same output is refused; the same family under another pointer is the same
    group."""
    write_test_output(run, "out/a.json", {"tags": ["C2PA_AI"]})
    add(run, target="H:ai_generated", family="c2pa")
    with pytest.raises(BadInputError, match="one output, one family"):
        add(run, target="H:ai_generated", family="metadata", pointer="/result")
    with pytest.raises(BadInputError, match="one output, one family"):
        add(run, target="C1", family="metadata")  # for any target
    add(run, target="H:ai_generated", family="c2pa", pointer="/result")
    score = score_targets(load_board(run))["H:ai_generated"]
    assert [g.family_or_kind for g in score.groups] == ["c2pa"]
    assert math.isclose(score.score, math.log(20.0))


def test_a_family_split_written_by_hand_is_a_violation(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    add(run, family="match")
    add(run, family="match", target="H:manipulated")
    edit_board(run, lambda b: b["evidence"][1].update(family="match-b"))
    assert codes(run).get("FAMILY_SPLIT") == ["E2"]


def test_a_byte_copy_of_an_output_is_the_same_output(run: RunDir) -> None:
    """One family per output holds per content: a copy at another path is the same output."""
    write_test_output(run, "out/a.json", {"tags": []})
    (run.path / "out" / "copy.json").write_bytes((run.path / "out" / "a.json").read_bytes())
    write_test_output(run, "out/copy.json", {"tags": []})  # recorded: the bytes are identical
    add(run, family="match")
    with pytest.raises(BadInputError, match="one output, one family"):
        add(run, family="match-b", file="out/copy.json")


def test_two_outputs_of_one_method_from_one_origin_count_once(run: RunDir) -> None:
    """Section 5 (walkthrough Q4): one origin counts once per method, also across two output
    files (reviewer finding against a per-file key)."""
    write_test_output(run, "out/a.json", {"tags": []})
    write_test_output(run, "out/b.json", {"tags": []})
    add(run, family="match")
    add(run, family="match", file="out/b.json")
    score = score_targets(load_board(run))["C1"]
    assert [g.family_or_kind for g in score.groups] == ["match"]
    assert math.isclose(score.score, math.log(20.0))


def test_two_outputs_of_two_methods_from_one_origin_are_two_groups(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    write_test_output(run, "out/b.json", {"tags": [], "x": 1})
    add(run, family="match")
    add(run, family="wayback", file="out/b.json")
    score = score_targets(load_board(run))["C1"]
    assert [g.family_or_kind for g in score.groups] == ["match", "wayback"]
    assert math.isclose(score.score, 2 * math.log(20.0))


def test_computed_and_detector_of_one_family_are_one_group_without_declared_origin(
    run: RunDir,
) -> None:
    """Section 5: a detector item of the computed item's family and origin is in its group,
    whatever file either cites (reviewer finding: ln 20 + ln 3 under a per-file key)."""
    write_test_output(run, "out/a.json", {"tags": []})
    write_test_output(run, "out/d.json", {"tags": []})
    # M5-05 (ADR-0025 amendment A1): a detector item targets a hypothesis, never a claim.
    add(run, family="pixel-stats", target="H:manipulated")
    add(run, kind="detector", strength=3.0, family="pixel-stats", file="out/d.json",
        target="H:manipulated")  # fmt: skip
    score = score_targets(load_board(run))["H:manipulated"]
    assert [g.family_or_kind for g in score.groups] == ["pixel-stats"]
    assert math.isclose(score.score, math.log(20.0))


def test_one_method_from_merged_origins_does_not_corroborate_meta_ai(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """8.1 step 2 with section 5 merges: an origin merged into `subject` would make a second
    `exif` output the same group (reviewer finding). Since ADR-0015 section 5 `subject` is never
    merged, so the merge is refused and the board is unchanged."""
    write_test_output(run, "out/a.json", {"tags": ["META_AI"]})
    write_test_output(run, "out/b.json", {"tags": ["META_AI"]})  # ADR-0032 Q5: says "AI"
    add(run, target="H:ai_generated", family="exif")
    add(run, target="H:ai_generated", family="exif", file="out/b.json", origin="domain:a.com")
    current = load_board(run)
    _, tags = check_board(current, run)
    assert derive_verdict(current, tags).verdict == "AI_GENERATED"  # control: two origins
    code, _, err = cli(
        ["origins", "merge", "--run", str(run.path), "--into", "subject", "--from",
         "domain:a.com", "--file", "out/b.json", "--pointer", "/result", "--why",
         "copies the metadata"],
        capsys,
    )  # fmt: skip
    assert code == ExitCode.BAD_INPUT
    assert "subject cannot be merged" in err
    assert load_board(run).merges == []


def test_schemas_sharing_a_declared_group_count_once(run: RunDir) -> None:
    """`register_origin(..., group=)`: keyframes join the intake group (M2-00 review)."""
    register_origin(SUBJECT_SCHEMA_B, "subject", group=SUBJECT_SCHEMA)
    assert origin_group(SUBJECT_SCHEMA_B) == SUBJECT_SCHEMA
    ai_board(run)
    write_test_output(run, "keyframes/kf.json", {"tags": [], "note": NOTE}, schema=SUBJECT_SCHEMA_B)
    add(run, **ai_items(family="c2pa"))
    add(run, **ai_items(kind="read", strength=10.0, quote=NOTE, file="keyframes/kf.json"))
    assert_counts_once(run)


def test_group_label_of_a_non_computed_item_without_declared_origin_is_its_kind(
    run: RunDir,
) -> None:
    write_test_output(run, "out/a.json", {"tags": [], "note": NOTE})
    saved, _ = add(run, kind="read", strength=4.0, quote=NOTE, origin="domain:example.com")
    assert group_label(saved.evidence[0]) == "read"


# --- AC9: declared origins ----------------------------------------------------------------------


def test_read_item_on_a_subject_output_with_another_origin_is_refused(run: RunDir) -> None:
    ai_board(run)
    with pytest.raises(BadInputError, match="must carry origin subject"):
        add(run, **ai_items(kind="read", strength=10.0, quote=NOTE, origin="domain:example.com"))


def test_computed_item_on_a_subject_output_with_another_origin_is_refused(run: RunDir) -> None:
    ai_board(run)
    with pytest.raises(BadInputError, match="must carry origin subject"):
        add(run, **ai_items(family="c2pa", origin="service:x"))


def test_the_origin_rule_holds_for_an_unrecorded_envelope_too(run: RunDir) -> None:
    hand_written(run, "intake/intake.json", {"tags": [], "note": NOTE}, schema=SUBJECT_SCHEMA)
    with pytest.raises(BadInputError, match="must carry origin subject"):
        add(run, **ai_items(kind="detector", family="pixel-stats", strength=2.0, quote=NOTE,
                            origin="agent"))  # fmt: skip
    with pytest.raises(BadInputError, match="must carry origin agent"):  # B-088
        add(run, **ai_items(kind="inferred", strength=2.0, quote=NOTE, origin="subject"))


def test_a_hand_edited_origin_is_origin_mismatch(run: RunDir) -> None:
    ai_board(run)
    add(run, **ai_items(family="c2pa"))
    edit_board(run, lambda b: b["evidence"][0].update(origin="domain:example.com"))
    assert codes(run).get("ORIGIN_MISMATCH") == ["E1"]


def test_declared_origin_api() -> None:
    assert declared_origin(SUBJECT_SCHEMA) == "subject"
    assert origin_group(SUBJECT_SCHEMA) == SUBJECT_SCHEMA
    assert declared_origin(TEST_SCHEMA) is None
    assert origin_group(TEST_SCHEMA) is None
    with pytest.raises(ValueError, match="canonical origin"):
        register_origin(TEST_SCHEMA, "Domain:Example.COM")
    with pytest.raises(ValueError, match="invalid schema"):
        register_origin(TEST_SCHEMA, "subject", group="intake")
    clear_gates_for_tests()
    assert declared_origin(SUBJECT_SCHEMA) is None


# --- The cited schema is stored on the item and checked -----------------------------------------


def test_the_cited_schema_is_stored_and_none_for_other_files(run: RunDir) -> None:
    page = record_fetched_text(run, "https://example.org/a", f"The page says it {NOTE} here.")
    saved, _ = add(run, kind="read", strength=4.0, quote=NOTE, file=page, origin=None)
    assert saved.evidence[0].cited_schema is None
    assert saved.evidence[0].origin == "domain:example.org"


def test_a_hand_edited_cited_schema_is_a_violation(run: RunDir) -> None:
    ai_board(run)
    add(run, **ai_items(family="c2pa"))
    edit_board(run, lambda b: b["evidence"][0].update(cited_schema=TEST_SCHEMA))
    assert codes(run).get("SCHEMA_CHANGED") == ["E1"]


def test_a_board_from_before_cited_schema_is_refused_at_load(run: RunDir) -> None:
    write_test_output(run, "out/a.json", {"tags": []})
    add(run)
    edit_board(run, lambda b: b["evidence"][0].pop("cited_schema"))
    with pytest.raises(BadInputError, match="board from an older skill version; start a new run"):
        load_board(run)
