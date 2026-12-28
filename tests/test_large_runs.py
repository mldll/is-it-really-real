"""Tests for large runs (task M11-04), by acceptance criterion: one `check` parses each fetch
output and the ledger once (AC1), prints and writes what it did without the memory (AC2), reads
a replaced file anew (AC3), and nobody can change a remembered value (AC4). The times of AC5 are
in the task's pull request; the attacks of AC6 in `tests/adversarial/test_board_m11_04_attacks.py`.
"""

import dataclasses
import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import run_case
from irr_common import envelope, outputs
from irr_common.board_check import check_board
from irr_common.board_store import load_board
from irr_common.cli import BadInputError
from irr_common.envelope import FETCH_SCHEMA, parse_any_envelope
from irr_common.fetch_model import FetchResult
from irr_common.outputs import (
    LEDGER_PATH,
    latest_records,
    parse_fetch_output,
    read_ledger,
    recorded_fetch_results,
)
from irr_common.parse_memory import ParseMemory
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.conftest import REPO_ROOT, record_fetch
from tests.delete_tree import delete_tree
from tests.large_run import large_run
from tests.test_board_claims import (
    claims_run,
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    registry,  # noqa: F401 - the autouse gate registry of that module
    snapshot,
)

OFFLINE_CASES = sorted(
    p.parent
    for p in (REPO_ROOT / "cases").glob("*/case.json")
    if json.loads(p.read_text("utf-8")).get("offline")
)


def forget(monkeypatch: pytest.MonkeyPatch) -> None:
    """Continue like a new process: nothing parsed so far is remembered."""
    limit = 64 * 1024 * 1024
    monkeypatch.setattr(envelope, "_FETCH_DOCUMENTS", ParseMemory[dict[str, Any]](limit))
    monkeypatch.setattr(outputs, "_FETCH_OUTPUTS", ParseMemory[outputs.FetchOutput](limit))
    monkeypatch.setattr(outputs, "_LEDGERS", ParseMemory[tuple[outputs.OutputRecord, ...]](limit))


@pytest.fixture(autouse=True)
def empty_memories(monkeypatch: pytest.MonkeyPatch) -> None:
    forget(monkeypatch)


@contextmanager
def without_the_memory() -> Iterator[None]:
    """Every lookup misses: each call parses, as before M11-04 and as in a new process."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ParseMemory, "get", lambda self, data: None)
        yield


# AC1: each distinct fetch output and ledger is parsed once


@pytest.mark.slow
def test_one_check_parses_each_fetch_output_and_the_ledger_once(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    run = large_run(tmp_path, capsys, pages=100, outputs=5, items=20)
    board = load_board(run)
    fetches = {
        hashlib.sha256((run.path / r.path).read_bytes()).hexdigest()
        for r in latest_records(run).values()
        if r.schema_ == FETCH_SCHEMA
    }
    assert len(fetches) == 5
    forget(monkeypatch)

    parsed: Counter[str] = Counter()
    ledger_lines: Counter[str] = Counter()
    validated: list[object] = []
    parse_json = envelope.parse_json_bytes
    validate = FetchResult.model_validate

    def counting(data: bytes, source: str) -> object:
        parsed[hashlib.sha256(data).hexdigest()] += 1
        return parse_json(data, source)

    def counting_lines(data: bytes, source: str) -> object:
        ledger_lines[source] += 1
        return parse_json(data, source)

    def counting_results(obj: object) -> FetchResult:
        validated.append(obj)
        return validate(obj)

    monkeypatch.setattr(envelope, "parse_json_bytes", counting)
    monkeypatch.setattr(outputs, "parse_json_bytes", counting_lines)
    monkeypatch.setattr(FetchResult, "model_validate", counting_results)
    result, _ = check_board(board, run)
    assert result.violations == []
    assert {sha: parsed[sha] for sha in fetches} == dict.fromkeys(fetches, 1)
    assert len(validated) == 5
    assert len(ledger_lines) == len(read_ledger(run))
    assert set(ledger_lines.values()) == {1}


# AC2: the commands print and write the same bytes as without the memory


def outcomes(run: RunDir, capsys: pytest.CaptureFixture[str]) -> list[object]:
    """What `check`, `rank` and `verdict` (as text and as JSON) print, their exit codes, and
    every file of the run after them."""
    found: list[object] = []
    for command in ("check", "rank", "verdict"):
        for extra in ([], ["--json"]):
            found.append(cli([command, "--run", str(run.path), *extra], capsys))
    return [*found, snapshot(run.path)]


def assert_same_without_the_memory(
    run: RunDir, capsys: pytest.CaptureFixture[str], copy: Path
) -> None:
    """The commands run twice from the same files, with the memory and without it."""
    shutil.copytree(run.path, copy / run.path.name)
    with_memory = outcomes(run, capsys)
    delete_tree(run.path)
    shutil.copytree(copy / run.path.name, run.path)
    with without_the_memory():
        assert outcomes(run, capsys) == with_memory


@pytest.mark.slow
def test_a_large_run_gives_the_same_bytes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = large_run(tmp_path, capsys, pages=24, outputs=3, items=8)
    assert_same_without_the_memory(run, capsys, tmp_path / "copy")


@pytest.mark.slow
@pytest.mark.parametrize("case", OFFLINE_CASES, ids=[p.name for p in OFFLINE_CASES])
def test_every_recorded_board_gives_the_same_bytes(
    case: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    no_real_network: None,
) -> None:
    monkeypatch.setenv("IRR_OFFLINE", "1")
    run_case.run_case(case, tmp_path / "runs")
    boards = sorted((tmp_path / "runs").glob("*/*/board.json"))
    assert boards
    for number, board in enumerate(boards):
        run = RunDir.open(board.parent)
        assert_same_without_the_memory(run, capsys, tmp_path / f"copy-{number}")


# AC3: a file replaced between two calls is read anew


def test_a_fetch_output_replaced_between_two_calls_is_read_anew(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = large_run(tmp_path, capsys, pages=8, outputs=2, items=4)
    board = load_board(run)
    before, _ = check_board(board, run)
    assert before.violations == []
    path = run.path / "fetch/part-0.json"
    original = path.read_bytes()
    path.write_bytes(original.replace(b"outlet-0000.com", b"outlet-9999.com"))
    changed, _ = check_board(board, run)
    assert {i.code for i in changed.violations} >= {"READ_NOT_FETCHED"}
    with without_the_memory():  # what a new process reports
        assert check_board(board, run)[0] == changed
    path.write_bytes(original)
    assert check_board(board, run)[0] == before


def test_a_fetch_output_recorded_again_with_other_bytes_is_read_anew(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    record_fetch(run, "https://one.example.com/a", "Page one.", fetch_rel="fetch/f.json")
    ((_, first),) = recorded_fetch_results(run)
    record_fetch(run, "https://two.example.com/b", "Page two.", fetch_rel="fetch/f.json")
    ((_, second),) = recorded_fetch_results(run)
    assert [i.final_url for i in first.items] == ["https://one.example.com/a"]
    assert [i.final_url for i in second.items] == ["https://two.example.com/b"]


def test_a_ledger_replaced_between_two_calls_is_read_anew(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = large_run(tmp_path, capsys, pages=8, outputs=2, items=4)
    board = load_board(run)
    before, _ = check_board(board, run)
    ledger = run.path / LEDGER_PATH
    original = ledger.read_bytes()
    lines = original.splitlines(keepends=True)
    ledger.write_bytes(b"".join(line for line in lines if b"part-0" not in line))
    changed, _ = check_board(board, run)
    assert {i.code for i in changed.violations} >= {"READ_NOT_FETCHED"}
    with without_the_memory():
        assert check_board(board, run)[0] == changed
    ledger.write_bytes(original)
    assert check_board(board, run)[0] == before


# AC4: a caller cannot change what the next caller gets


def test_a_changed_envelope_does_not_reach_the_next_caller(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    _, rel = record_fetch(
        run, "https://a.example.com/", "A page.", redirects=["https://b.example.com/"]
    )
    data = (run.path / rel).read_bytes()
    pristine = json.loads(data)
    for _ in range(2):  # the first call parses, the second is remembered
        doc = parse_any_envelope(data, rel)
        assert doc == pristine
        doc["result"]["items"][0]["final_url"] = "https://evil.example.net/"
        doc["result"]["items"][0]["redirects"].clear()
        doc["inputs"].append({"path": "input/x", "sha256": "0" * 64})
        doc["run_id"] = None
    assert parse_any_envelope(data, rel) == pristine


def test_a_remembered_fetch_output_cannot_be_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    _, rel = record_fetch(run, "https://a.example.com/", "A page.")
    data = (run.path / rel).read_bytes()
    output = parse_fetch_output(data, rel)
    (item,) = output.items
    assert item.text is not None
    with pytest.raises(dataclasses.FrozenInstanceError):
        output.items = ()  # type: ignore[misc]
    with pytest.raises(dataclasses.FrozenInstanceError):
        item.final_url = "https://evil.example.net/"  # type: ignore[misc]
    with pytest.raises(ValidationError):
        item.text.sha256 = "0" * 64  # type: ignore[misc]
    assert isinstance(item.redirects, tuple)
    hash(output)  # hashable all the way down: no list, dict or set inside
    recorded_fetch_results(run).clear()
    assert [o for _, o in recorded_fetch_results(run)] == [output]


def test_a_changed_ledger_list_does_not_reach_the_next_caller(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    records = read_ledger(run)
    kept = list(records)
    assert kept
    with pytest.raises(ValidationError):
        records[0].sha256 = "0" * 64  # type: ignore[misc]
    records.clear()
    latest_records(run).clear()
    assert read_ledger(run) == kept
    assert list(latest_records(run).values()) == kept


# The memory itself: keyed by the bytes, bounded, and only for what parsed


def test_malformed_bytes_raise_the_same_error_each_time(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    _, rel = record_fetch(run, "https://a.example.com/", "A page.")
    good = (run.path / rel).read_bytes()
    bad_result = good.replace(b'"outcome": "fetched"', b'"outcome": "unknown"')
    assert bad_result != good
    for data, error in ((good[:-3], BadInputError), (bad_result, ValidationError)):
        messages = []
        for _ in range(3):
            with pytest.raises(error) as caught:
                parse_fetch_output(data, rel)
            messages.append(str(caught.value))
        assert len(set(messages)) == 1
    ledger = run.path / LEDGER_PATH
    ledger.write_bytes(ledger.read_bytes() + b"{}\n")
    for _ in range(2):
        with pytest.raises(BadInputError, match="invalid output record"):
            read_ledger(run)


def test_only_fetch_outputs_are_remembered(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = claims_run(tmp_path, capsys)
    _, rel = record_fetch(run, "https://a.example.com/", "A page.")
    parse_any_envelope((run.path / "board/init.json").read_bytes(), "board/init.json")
    assert not envelope._FETCH_DOCUMENTS._parsed
    parse_any_envelope((run.path / rel).read_bytes(), rel)
    assert len(envelope._FETCH_DOCUMENTS._parsed) == 1


def test_the_memory_is_bounded_and_drops_what_was_used_longest_ago() -> None:
    memory: ParseMemory[str] = ParseMemory(10)
    memory.put(b"aaaa", "a")
    memory.put(b"bbbb", "b")
    assert memory.get(b"aaaa") == "a"  # now used later than b
    memory.put(b"cccc", "c")
    assert (memory.get(b"aaaa"), memory.get(b"bbbb"), memory.get(b"cccc")) == ("a", None, "c")
    memory.put(b"d" * 11, "d")  # larger than the limit: not stored, nothing dropped
    assert memory.get(b"d" * 11) is None
    assert memory.get(b"aaaa") == "a"
    memory.put(b"aaaa", "a")  # stored again: counted once
    assert memory.get(b"cccc") == "c"
    assert memory._held == 8
