"""Tests for irr_common.outputs and RunDir.write_output (task M2-10), by acceptance criterion."""

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from irr_common import envelope, outputs
from irr_common.cli import BadInputError, ExitCode, RefusedError
from irr_common.envelope import Envelope, InputRef
from irr_common.outputs import (
    LEDGER_PATH,
    OutputRecord,
    append_record,
    latest_records,
    read_ledger,
    recorded_output,
    traces_to_subject,
)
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


def subject_refs(run: RunDir) -> list[InputRef]:
    path = run.path / "input" / "subject.jpg"
    return [InputRef(path="input/subject.jpg", sha256=sha(path))]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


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


def ledger_bytes(run: RunDir) -> bytes:
    return (run.path / LEDGER_PATH).read_bytes()


# 1. write_output writes the envelope and appends one record; the latest line counts.


def test_write_output_writes_the_envelope_and_appends_one_record(run: RunDir) -> None:
    ref = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    path = run.path / "intake" / "intake.json"
    assert ref == InputRef(path="intake/intake.json", sha256=sha(path))
    assert json.loads(path.read_text(encoding="utf-8"))["schema"] == TEST_SCHEMA
    assert read_ledger(run) == [
        OutputRecord.model_validate(
            {
                "path": "intake/intake.json",
                "sha256": sha(path),
                "schema": TEST_SCHEMA,
                "tool": "test",
                "tool_version": "1.2.3",
            }
        )
    ]
    assert ledger_bytes(run).count(b"\n") == 1


def test_writing_the_same_path_twice_gives_two_lines_and_the_second_counts(run: RunDir) -> None:
    first = run.write_output("match/m.json", make_env(run, result={"n": 1}))
    second = run.write_output("match/m.json", make_env(run, result={"n": 2}))
    assert first.sha256 != second.sha256
    ledger = read_ledger(run)
    assert [r.sha256 for r in ledger] == [first.sha256, second.sha256]
    assert latest_records(run) == {"match/m.json": ledger[1]}


def test_ledger_lines_are_compact_canonical_json(run: RunDir) -> None:
    run.write_output("match/m.json", make_env(run))
    line = ledger_bytes(run).decode("utf-8")
    record = json.loads(line)
    assert line == json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n"
    assert sorted(record) == ["path", "schema", "sha256", "tool", "tool_version"]


def test_write_output_accepts_an_absolute_path_and_records_it_relative(run: RunDir) -> None:
    ref = run.write_output(run.path / "out" / "x.json", make_env(run))
    assert ref.path == "out/x.json"
    assert read_ledger(run)[0].path == "out/x.json"


def test_write_output_reports_a_parent_that_is_a_file(run: RunDir) -> None:
    (run.path / "blocker").write_text("x", encoding="utf-8")
    with pytest.raises(BadInputError, match=r"cannot write blocker/out\.json"):
        run.write_output("blocker/out.json", make_env(run))
    assert not (run.path / LEDGER_PATH).exists()


# 2. .irr/ is refused as an output location, in any case.


@pytest.mark.parametrize("target", [".irr/outputs.jsonl", ".IRR/x.json", ".Irr/sub/y.json"])
def test_output_path_and_write_output_refuse_the_ledger_directory(run: RunDir, target: str) -> None:
    with pytest.raises(RefusedError) as exc:
        run.output_path(target)
    assert exc.value.code == ExitCode.REFUSED
    with pytest.raises(RefusedError):
        run.write_output(target, make_env(run))
    assert not (run.path / ".irr").exists()
    assert not (run.path / ".IRR").exists()


def test_a_name_that_only_starts_with_irr_is_allowed(run: RunDir) -> None:
    assert run.output_path(".irrx/out.json") == run.path / ".irrx" / "out.json"


# 3. recorded_output: changed bytes, schema mismatch, unrecorded path, board schemas.


def test_recorded_output_finds_the_latest_matching_record(run: RunDir) -> None:
    ref = run.write_output("match/m.json", make_env(run))
    record = recorded_output(run, ref.path, ref.sha256, TEST_SCHEMA)
    assert record is not None
    assert record.tool == "test"


def test_recorded_output_is_none_after_the_bytes_changed(run: RunDir) -> None:
    ref = run.write_output("match/m.json", make_env(run))
    path = run.path / "match" / "m.json"
    path.write_text(path.read_text(encoding="utf-8").replace("1.2.3", "9.9.9"), encoding="utf-8")
    assert recorded_output(run, ref.path, sha(path), TEST_SCHEMA) is None


def test_recorded_output_is_none_for_an_earlier_version_of_the_path(run: RunDir) -> None:
    first = run.write_output("match/m.json", make_env(run, result={"n": 1}))
    run.write_output("match/m.json", make_env(run, result={"n": 2}))
    assert recorded_output(run, first.path, first.sha256, TEST_SCHEMA) is None


def test_recorded_output_is_none_for_a_schema_mismatch(run: RunDir) -> None:
    ref = run.write_output("match/m.json", make_env(run))
    assert recorded_output(run, ref.path, ref.sha256, "irr.test/2") is None


def test_recorded_output_is_none_for_an_unrecorded_path(run: RunDir) -> None:
    ref = run.write_output("match/m.json", make_env(run))
    assert recorded_output(run, "match/other.json", ref.sha256, TEST_SCHEMA) is None


@pytest.mark.parametrize(
    "schema",
    ["irr.verdict/1", "irr.board/1", "irr.check/2", "irr.rank/1", "irr.evidence/1", "irr.report/1"],
)
def test_recorded_output_is_none_for_the_boards_own_schemas(run: RunDir, schema: str) -> None:
    ref = run.write_output("report/verdict.json", make_env(run, schema=schema))
    assert read_ledger(run)[0].schema_ == schema
    assert recorded_output(run, ref.path, ref.sha256, schema) is None


# 4. traces_to_subject.


def test_an_output_with_a_subject_input_traces(run: RunDir) -> None:
    ref = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    assert traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_an_output_whose_input_is_a_traced_output_traces(run: RunDir) -> None:
    intake = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    match = run.write_output("match/m.json", make_env(run, [intake]))
    assert traces_to_subject(run, match.path, match.sha256, subject_refs(run))


def test_an_output_with_unrelated_inputs_does_not_trace(run: RunDir) -> None:
    page = run.path / "pages" / "a.txt"
    page.parent.mkdir()
    page.write_text("text", encoding="utf-8")
    ref = run.write_output(
        "match/m.json", make_env(run, [InputRef(path="pages/a.txt", sha256=sha(page))])
    )
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_a_subject_path_with_another_hash_does_not_trace(run: RunDir) -> None:
    wrong = InputRef(path="input/subject.jpg", sha256="0" * 64)
    ref = run.write_output("match/m.json", make_env(run, [wrong]))
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_an_output_changed_after_writing_does_not_trace(run: RunDir) -> None:
    ref = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    (run.path / "intake" / "intake.json").write_text("{}", encoding="utf-8")
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_an_unrecorded_intermediate_output_does_not_trace(run: RunDir) -> None:
    """A hand-written envelope that lists the subject cannot carry a recorded output's trace."""
    forged = run.path / "intake" / "forged.json"
    forged.parent.mkdir()
    envelope.write_envelope(forged, make_env(run, subject_refs(run)))
    ref = run.write_output(
        "match/m.json", make_env(run, [InputRef(path="intake/forged.json", sha256=sha(forged))])
    )
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_a_board_schema_intermediate_does_not_trace(run: RunDir) -> None:
    verdict = run.write_output(
        "report/verdict.json", make_env(run, subject_refs(run), schema="irr.verdict/1")
    )
    ref = run.write_output("match/m.json", make_env(run, [verdict]))
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_an_intermediate_overwritten_later_does_not_trace(run: RunDir) -> None:
    intake = run.write_output("intake/intake.json", make_env(run, subject_refs(run)))
    match = run.write_output("match/m.json", make_env(run, [intake]))
    run.write_output("intake/intake.json", make_env(run, subject_refs(run), result={"v": 2}))
    assert not traces_to_subject(run, match.path, match.sha256, subject_refs(run))


def test_a_cycle_of_two_outputs_does_not_trace(
    run: RunDir, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Real sha256 values cannot form a cycle; a constant hash makes one to test the guard."""
    digest = "a" * 64
    monkeypatch.setattr(outputs, "sha256_bytes", lambda data: digest)
    for name, other in (("a", "b"), ("b", "a")):
        path = run.path / "loop" / f"{name}.json"
        path.parent.mkdir(exist_ok=True)
        envelope.write_envelope(
            path, make_env(run, [InputRef(path=f"loop/{other}.json", sha256=digest)])
        )
        append_record(
            run,
            OutputRecord.model_validate(
                {
                    "path": f"loop/{name}.json",
                    "sha256": digest,
                    "schema": TEST_SCHEMA,
                    "tool": "test",
                    "tool_version": "1.2.3",
                }
            ),
        )
    # A depth limit far beyond Python's recursion limit: only the cycle guard stops the walk.
    assert not traces_to_subject(run, "loop/a.json", digest, subject_refs(run), max_depth=10**6)


def test_diamonds_are_expanded_once_per_level(run: RunDir, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ten stacked diamonds have 2**10 routes; memoising files keeps the reads linear."""
    ref = run.write_output("d/0.json", make_env(run, [InputRef(path="x.json", sha256="0" * 64)]))
    for n in range(1, 11):
        left = run.write_output(f"d/{n}l.json", make_env(run, [ref]))
        right = run.write_output(f"d/{n}r.json", make_env(run, [ref]))
        ref = run.write_output(f"d/{n}.json", make_env(run, [left, right]))
    reads: list[str] = []
    real = outputs._read_envelope_bytes

    def counting(run_: RunDir, path: str) -> bytes | None:
        reads.append(path)
        return real(run_, path)

    monkeypatch.setattr(outputs, "_read_envelope_bytes", counting)
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run), max_depth=64)
    assert len(reads) == len(set(reads)) <= 3 * 10 + 2


def chain(run: RunDir, length: int) -> InputRef:
    """`length` outputs, each citing the one before; only the first lists the subject."""
    ref = run.write_output("chain/0.json", make_env(run, subject_refs(run)))
    for n in range(1, length):
        ref = run.write_output(f"chain/{n}.json", make_env(run, [ref]))
    return ref


def test_a_chain_of_sixteen_outputs_traces(run: RunDir) -> None:
    ref = chain(run, 16)
    assert traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))


def test_a_chain_beyond_sixteen_levels_does_not_trace(run: RunDir) -> None:
    ref = chain(run, 17)
    assert not traces_to_subject(run, ref.path, ref.sha256, subject_refs(run))
    assert traces_to_subject(run, ref.path, ref.sha256, subject_refs(run), max_depth=17)


def test_a_short_path_is_found_after_a_long_one_through_the_same_output(run: RunDir) -> None:
    """Depth limits must not hide a shorter route through an output first seen too deep."""
    deep = chain(run, 16)
    shared = run.write_output("shared.json", make_env(run, [deep]))
    # `top` reaches `shared` at level 3 through `via` first (subject at level 19), then
    # directly at level 2 (subject at level 18).
    via = run.write_output("via.json", make_env(run, [shared]))
    top = run.write_output("top.json", make_env(run, [via, shared]))
    assert not traces_to_subject(run, top.path, top.sha256, subject_refs(run), max_depth=17)
    assert traces_to_subject(run, top.path, top.sha256, subject_refs(run), max_depth=18)


# 5. Malformed ledgers; a missing ledger is empty.


def test_a_missing_ledger_reads_as_empty(run: RunDir) -> None:
    assert read_ledger(run) == []
    assert latest_records(run) == {}
    assert recorded_output(run, "match/m.json", "0" * 64, TEST_SCHEMA) is None


@pytest.mark.parametrize(
    "bad_line",
    [
        b"not json",
        b'{"path": "a.json"}',
        b"[]",
        b"",
        b'{"path":"../x.json","schema":"irr.test/1","sha256":"' + b"0" * 64 + b'","tool":"t",'
        b'"tool_version":"1"}',
        b'{"path":"a.json","schema_":"irr.test/1","sha256":"' + b"0" * 64 + b'","tool":"t",'
        b'"tool_version":"1"}',
    ],
)
def test_a_malformed_ledger_line_is_reported_with_its_line_number(
    run: RunDir, bad_line: bytes
) -> None:
    run.write_output("match/m.json", make_env(run))
    with (run.path / LEDGER_PATH).open("ab") as handle:
        handle.write(bad_line + b"\n")
    with pytest.raises(BadInputError, match="line 2") as exc:
        read_ledger(run)
    assert exc.value.code == ExitCode.BAD_INPUT


def test_a_ledger_without_a_final_newline_is_malformed(run: RunDir) -> None:
    run.write_output("match/m.json", make_env(run))
    ledger = run.path / LEDGER_PATH
    ledger.write_bytes(ledger.read_bytes().rstrip(b"\n"))
    with pytest.raises(BadInputError, match="line 1"):
        read_ledger(run)


def test_an_oversized_ledger_is_refused(run: RunDir, monkeypatch: pytest.MonkeyPatch) -> None:
    run.write_output("match/m.json", make_env(run))
    monkeypatch.setattr(outputs, "MAX_LEDGER_BYTES", 10)
    with pytest.raises(RefusedError):
        read_ledger(run)


def test_a_ledger_that_is_a_symlink_is_refused(run: RunDir, tmp_path: Path) -> None:
    (run.path / ".irr").mkdir()
    outside = tmp_path / "elsewhere.jsonl"
    outside.write_text("", encoding="utf-8")
    try:
        (run.path / LEDGER_PATH).symlink_to(outside)
    except OSError:
        pytest.skip("cannot create symlinks here")
    with pytest.raises(RefusedError):
        read_ledger(run)
    with pytest.raises(RefusedError):
        run.write_output("match/m.json", make_env(run))
    assert outside.read_text(encoding="utf-8") == ""


def test_a_ledger_directory_that_is_a_symlink_is_refused(run: RunDir, tmp_path: Path) -> None:
    elsewhere = run.path / "match"
    elsewhere.mkdir()
    try:
        (run.path / ".irr").symlink_to(elsewhere, target_is_directory=True)
    except OSError:
        pytest.skip("cannot create symlinks here")
    with pytest.raises(RefusedError):
        run.write_output("report/x.json", make_env(run))
    assert not (elsewhere / "outputs.jsonl").exists()


def test_a_hard_linked_ledger_is_refused(run: RunDir) -> None:
    run.write_output("match/m.json", make_env(run))
    os.link(run.path / LEDGER_PATH, run.path / "match" / "linked.jsonl")
    with pytest.raises(RefusedError, match="hard links"):
        run.write_output("match/n.json", make_env(run))
    with pytest.raises(RefusedError, match="hard links"):
        read_ledger(run)


# 8. Determinism.


def test_the_same_writes_give_a_byte_identical_ledger(tmp_path: Path) -> None:
    def build(root: Path) -> bytes:
        subject = root / "subject.jpg"
        root.mkdir()
        subject.write_bytes(b"fake jpeg bytes")
        run = RunDir.create(root / "irr-runs", subject, run_id="20260304T050607Z-0badcafe")
        inputs = [run.copy_input(subject)]
        intake = run.write_output("intake/intake.json", make_env(run, inputs))
        run.write_output("match/m.json", make_env(run, [intake]))
        run.write_output("intake/intake.json", make_env(run, inputs, result={"v": 2}))
        return ledger_bytes(run)

    assert build(tmp_path / "one") == build(tmp_path / "two")
