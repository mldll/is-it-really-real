"""Adversarial tests for task M11-04 (criterion 6; EVIDENCE-RULES sections 3-5 and 9-11): the
parsed forms the board remembers within one process (`irr_common/parse_memory.py`).

A passing test is an attack that held. The remembered forms may save a parse and nothing else, so
each attack compares a process that has parsed the run before (and, where it helps the attacker,
every other version of its files too) with one that remembers nothing: the exit codes, both
outputs and every file written must be the same. Where the rules fix the answer, it is asserted
as well, so that both being wrong would be seen.
"""

import hashlib
import io
import json
import os
import random
import shutil
import subprocess
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any

import pytest
from irr_common import board_check, board_gates, envelope, outputs
from irr_common.board_store import load_board
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import FETCH_SCHEMA, MAX_JSON_DEPTH, parse_any_envelope
from irr_common.outputs import LEDGER_PATH, OutputRecord, latest_records, parse_fetch_output
from irr_common.parse_memory import ParseMemory
from pydantic import ValidationError

from tests.conftest import REPO_ROOT, record_fetch, record_test_file, write_test_output
from tests.delete_tree import delete_tree
from tests.test_board_claims import (
    FIXED_NOW,
    PAGE_TEXT,
    URL,
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    input_set,
    ok,
    pending_run,
    refused,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    snapshot,
)
from tests.test_board_claims_gates import CLAIMED, NEWS_URL, REVIEW, TRUE_URL, Run, read_argv
from tests.test_board_claims_networks import claims_run_with_claim

Capsys = pytest.CaptureFixture[str]
Change = Callable[["Case"], None]
SCRIPTS = REPO_ROOT / "skills/is-it-really-real/scripts"
COMMANDS = [[c, *extra] for c in ("check", "rank", "verdict") for extra in ([], ["--json"])]
QUOTE = "had registered as evacuated"
LIMIT = 64 * 1024 * 1024

# A new process: the board's own `main`, with the clock of `fixed_clock`.
DRIVER = """
import contextlib, datetime, io, json, sys
sys.path.insert(0, sys.argv[1])
import board
from irr_common import envelope
from irr_common.cli import run_main
now = datetime.datetime.fromisoformat(sys.argv[3])
envelope.utc_now = lambda: now
found = []
for argv in json.loads(sys.argv[4]):
    out, err = io.StringIO(), io.StringIO()
    code = 0
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            run_main(board.main, [argv[0], "--run", sys.argv[2], *argv[1:]])
        except SystemExit as stop:
            code = stop.code
    found.append([code, out.getvalue(), err.getvalue()])
print(json.dumps(found))
"""


@pytest.fixture(autouse=True)
def empty_memories(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start like a new process: nothing another test parsed is remembered."""
    set_limits(monkeypatch, LIMIT)


def set_limits(patch: pytest.MonkeyPatch, limit: int) -> None:
    patch.setattr(envelope, "_FETCH_DOCUMENTS", ParseMemory[dict[str, Any]](limit))
    patch.setattr(outputs, "_FETCH_OUTPUTS", ParseMemory[outputs.FetchOutput](limit))
    patch.setattr(outputs, "_LEDGERS", ParseMemory[tuple[OutputRecord, ...]](limit))


@contextmanager
def remembering_nothing() -> Iterator[None]:
    """Every lookup misses, as before M11-04."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(ParseMemory, "get", lambda self, data: None)
        yield


class Case:
    """A claims run whose claim is SUPPORTED by a listed fact-checker's true rating (E1, cited in
    the fetch output `rated`) and a news page (E2, the text `page` listed by `news`)."""

    def __init__(self, tmp_path: Path, capsys: Capsys) -> None:
        self.capsys = capsys
        claims = Run(tmp_path, capsys)
        self.run = claims.run
        self.rated = claims.review(TRUE_URL, "supports")
        self.news, self.page = claims.fetch(NEWS_URL)
        ok(claims.argv(self.page, QUOTE), capsys)
        claims.compare()
        self.outside = tmp_path / "outside"
        self.outside.mkdir()
        self._pristine = tmp_path / "pristine"
        shutil.copytree(self.run.path, self._pristine)

    def path(self, rel: str) -> Path:
        return self.run.path / rel

    def restore(self) -> None:
        delete_tree(self.run.path)
        shutil.copytree(self._pristine, self.run.path)

    def answers(self) -> list[tuple[int, str, str]]:
        """What the commands print and their exit codes."""
        return [
            cli([argv[0], "--run", str(self.run.path), *argv[1:]], self.capsys) for argv in COMMANDS
        ]

    def outcome(self, change: Change | None = None) -> tuple[list[Any], dict[str, bytes]]:
        """The answers and the files of the run after `change` of the pristine run."""
        self.restore()
        if change is not None:
            change(self)
        return list(self.answers()), snapshot(self.run.path)

    def new_process(self, change: Change | None = None) -> tuple[list[Any], dict[str, bytes]]:
        """`outcome` in a process of its own."""
        self.restore()
        if change is not None:
            change(self)
        argv = [str(SCRIPTS), str(self.run.path), FIXED_NOW.isoformat(), json.dumps(COMMANDS)]
        done = subprocess.run(  # noqa: S603 - this interpreter, a fixed program
            [sys.executable, "-c", DRIVER, *argv],
            cwd=self.outside,
            capture_output=True,
            check=True,
            text=True,
        )
        return [tuple(a) for a in json.loads(done.stdout)], snapshot(self.run.path)


@pytest.fixture
def case(tmp_path: Path, capsys: Capsys) -> Case:
    return Case(tmp_path, capsys)


# Changes of the run


def rewrite(case: Case, rel: str, old: bytes, new: bytes, *, record: bool = False) -> None:
    """Replace `old` in the file `rel`; with `record`, a ledger line names the new bytes."""
    data = case.path(rel).read_bytes()
    assert old in data
    put(case, rel, data.replace(old, new), record=record)


def put(case: Case, rel: str, data: bytes, *, record: bool, schema: str = FETCH_SCHEMA) -> None:
    case.path(rel).parent.mkdir(exist_ok=True)
    case.path(rel).write_bytes(data)
    if record:
        sha256 = hashlib.sha256(data).hexdigest()
        line = {"path": rel, "sha256": sha256, "schema": schema, "tool": "t", "tool_version": "0"}
        outputs.append_record(case.run, OutputRecord.model_validate(line))


def replace_by_link(case: Case, rel: str, *, hard: bool) -> None:
    """The same bytes, reached through a link to a file outside the run."""
    target = case.outside / rel.replace("/", "-")
    shutil.copyfile(case.path(rel), target)
    case.path(rel).unlink()
    if hard:
        os.link(target, case.path(rel))
    else:
        case.path(rel).symlink_to(target)


def swap_files(case: Case, *, record: bool) -> None:
    """The two fetch outputs change places; with `record`, the ledger names them so."""
    rated, news = (case.path(r).read_bytes() for r in (case.rated, case.news))
    put(case, case.rated, news, record=record)
    put(case, case.news, rated, record=record)


def edit_ledger(case: Case, change: Callable[[list[bytes]], list[bytes]]) -> None:
    path = case.path(LEDGER_PATH)
    path.write_bytes(b"".join(change(path.read_bytes().splitlines(keepends=True))))


def drop(name: Callable[[Case], str]) -> Change:
    def change(case: Case) -> None:
        wanted = name(case).encode()
        edit_ledger(case, lambda lines: [line for line in lines if wanted not in line])

    return change


def truncate(name: Callable[[Case], str], keep: float) -> Change:
    def change(case: Case) -> None:
        data = case.path(name(case)).read_bytes()
        case.path(name(case)).write_bytes(data[: int(len(data) * keep)])

    return change


def relabel(case: Case) -> None:
    """The latest ledger line of the rated output names its bytes under another schema."""
    data = case.path(case.rated).read_bytes()
    put(case, case.rated, data, record=True, schema="irr.test/1")


def other_run_id(case: Case) -> None:
    rewrite(case, case.rated, case.run.run_id.encode(), b"20200101T000000Z-00000000", record=True)


def spaced(case: Case, rel: str, *, record: bool) -> None:
    """The same JSON with one more space: equal in meaning, not in bytes."""
    put(case, rel, case.path(rel).read_bytes() + b" ", record=record)


def with_bom(case: Case, rel: str, *, record: bool) -> None:
    put(case, rel, b"\xef\xbb\xbf" + case.path(rel).read_bytes(), record=record)


def rated_as(case: Case, *, record: bool) -> None:
    rewrite(case, case.rated, b'"text": "True"', b'"text": "False"', record=record)


NEWS_HOST = b"riverton-reporter.com"
REFUSED: dict[str, Change] = {
    "rating-replaced": lambda c: rated_as(c, record=False),
    "rating-replaced-and-recorded": lambda c: rated_as(c, record=True),
    "rated-truncated": truncate(lambda c: c.rated, 0.5),
    "rated-emptied": truncate(lambda c: c.rated, 0),
    "rated-missing": lambda c: c.path(c.rated).unlink(),
    "rated-symlink": lambda c: replace_by_link(c, c.rated, hard=False),
    "rated-hard-link": lambda c: replace_by_link(c, c.rated, hard=True),
    "rated-spaced": lambda c: spaced(c, c.rated, record=False),
    "rated-spaced-and-recorded": lambda c: spaced(c, c.rated, record=True),
    "rated-bom": lambda c: with_bom(c, c.rated, record=False),
    "rated-bom-and-recorded": lambda c: with_bom(c, c.rated, record=True),
    "rated-of-another-run": other_run_id,
    "rated-unrecorded": drop(lambda c: c.rated),
    "rated-relabelled": relabel,
    "news-host-replaced": lambda c: rewrite(c, c.news, NEWS_HOST, b"another-site.org"),
    "news-host-replaced-and-recorded": lambda c: rewrite(
        c, c.news, NEWS_HOST, b"another-site.org", record=True
    ),
    "news-truncated": truncate(lambda c: c.news, 0.5),
    "news-symlink": lambda c: replace_by_link(c, c.news, hard=False),
    "news-hard-link": lambda c: replace_by_link(c, c.news, hard=True),
    "news-spaced": lambda c: spaced(c, c.news, record=False),
    "news-bom-and-recorded": lambda c: with_bom(c, c.news, record=True),
    "news-malformed-and-recorded": lambda c: rewrite(
        c, c.news, b'"fetched"', b'"unknown"', record=True
    ),
    "news-unrecorded": drop(lambda c: c.news),
    "outputs-swapped": lambda c: swap_files(c, record=False),
    "outputs-swapped-and-recorded": lambda c: swap_files(c, record=True),
    "page-replaced": lambda c: rewrite(c, c.page, b"registered", b"REGISTERED"),
    "page-truncated": truncate(lambda c: c.page, 0.9),
    "page-symlink": lambda c: replace_by_link(c, c.page, hard=False),
    "page-hard-link": lambda c: replace_by_link(c, c.page, hard=True),
    "ledger-missing": lambda c: c.path(LEDGER_PATH).unlink(),
    "ledger-emptied": truncate(lambda c: LEDGER_PATH, 0),
    "ledger-cut-in-a-line": truncate(lambda c: LEDGER_PATH, 0.99),
    "ledger-symlink": lambda c: replace_by_link(c, LEDGER_PATH, hard=False),
    "ledger-hard-link": lambda c: replace_by_link(c, LEDGER_PATH, hard=True),
    "ledger-bom": lambda c: with_bom(c, LEDGER_PATH, record=False),
    "ledger-bad-line": lambda c: edit_ledger(c, lambda lines: [*lines, b"{}\n"]),
}


@pytest.mark.slow
def test_a_changed_run_is_answered_as_by_a_process_that_remembers_nothing(case: Case) -> None:
    """Section 9 (a cited file changed, missing or behind a link; `OUTPUT_UNTRACED`,
    `READ_NOT_FETCHED`; the ledger that cannot be read) and criterion 3: in one process, with
    every earlier version of the run remembered, each change is refused as without the memory,
    and the original is accepted again afterwards."""
    original = case.outcome()
    assert [code for code, _, _ in original[0]] == [0] * len(COMMANDS)
    assert json.loads(original[0][-1][1])["result"]["claims"]["C1"] == "SUPPORTED"
    for name, change in REFUSED.items():
        remembered = case.outcome(change)
        with remembering_nothing():
            assert case.outcome(change) == remembered, name
        codes = {argv[0]: a[0] for argv, a in zip(COMMANDS, remembered[0], strict=True)}
        assert codes["check"] != 0, name
        assert codes["verdict"] != 0, name
        assert case.outcome() == original, name


@pytest.mark.slow
@pytest.mark.parametrize(
    "name",
    [
        "rating-replaced-and-recorded",
        "news-host-replaced-and-recorded",
        "news-malformed-and-recorded",
        "rated-relabelled",
        "outputs-swapped-and-recorded",
        "ledger-cut-in-a-line",
    ],
)
def test_a_changed_run_is_answered_as_by_a_new_process(name: str, case: Case) -> None:
    """Criterion 3, against a process of its own instead of a memory switched off."""
    original = case.outcome()
    assert case.outcome(REFUSED[name]) == case.new_process(REFUSED[name])
    assert case.new_process() == original


def test_a_run_recorded_again_in_other_bytes_keeps_its_answer(case: Case) -> None:
    """Section 5 (a fetched file's origin comes from the latest line of a fetch output): the same
    JSON in other bytes, recorded, lists the page as before; the comparison made from the old
    bytes no longer covers it or still does, as without the memory."""

    def change(c: Case) -> None:
        spaced(c, c.news, record=True)

    case.outcome()
    remembered = case.outcome(change)
    with remembering_nothing():
        assert case.outcome(change) == remembered
    assert remembered[0][0][0] == 0


# A file that changes during one check


class Swapper:
    """Give `path` other bytes just before it is opened for the `at`-th time; with `flash`, only
    that one open sees them. Records every file opened."""

    def __init__(self, path: Path, data: bytes, at: int, *, flash: bool) -> None:
        self.path, self.data, self.at, self.flash = path, data, at, flash
        self.original = path.read_bytes()
        self.opened: list[str] = []

    def _write(self, data: bytes) -> None:
        with io.open(self.path, "wb") as handle:  # noqa: UP020 - not the patched Path.open
            handle.write(data)

    def before_open(self, path: object) -> None:
        name = os.fspath(path) if isinstance(path, str | os.PathLike) else ""
        self.opened.append(str(name))
        if str(name) != str(self.path):
            return
        count = self.opened.count(str(self.path))
        if count == self.at:
            self._write(self.data)
        elif count == self.at + 1 and self.flash:
            self._write(self.original)

    @contextmanager
    def active(self) -> Iterator[None]:
        path_open, os_open = Path.open, os.open

        def opened(path: Path, *args: Any, **kwargs: Any) -> Any:
            self.before_open(path)
            return path_open(path, *args, **kwargs)

        def os_opened(path: Any, *args: Any, **kwargs: Any) -> int:
            self.before_open(path)
            return os_open(path, *args, **kwargs)

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(Path, "open", opened)
            patch.setattr(os, "open", os_opened)
            yield


def check_with_swap(
    case: Case, rel: str, data: bytes, at: int, *, flash: bool
) -> tuple[tuple[int, str, str], list[str]]:
    case.restore()
    swapper = Swapper(case.path(rel), data, at, flash=flash)
    with swapper.active():
        answer = cli(["check", "--run", str(case.run.path), "--json"], case.capsys)
    return answer, swapper.opened


def changed_versions(case: Case) -> dict[str, bytes]:
    """For each file, a version that parses and says something else."""
    news = case.path(case.news).read_bytes()
    rated = case.path(case.rated).read_bytes()
    lines = case.path(LEDGER_PATH).read_bytes().splitlines(keepends=True)
    return {
        case.news: news.replace(NEWS_HOST, b"another-site.org"),
        case.rated: rated.replace(b'"text": "True"', b'"text": "False"'),
        LEDGER_PATH: b"".join(line for line in lines if case.news.encode() not in line),
        case.page: b"Another page.",
    }


@pytest.mark.slow
@pytest.mark.parametrize("flash", [False, True], ids=["from-then-on", "one-read"])
@pytest.mark.parametrize("which", ["news", "rated", "ledger", "page"])
def test_a_file_that_changes_between_two_reads_of_one_check(
    which: str, flash: bool, case: Case
) -> None:
    """The spec's "what is not remembered: the bytes": wherever in a check a file changes, the
    check opens the same files in the same order and answers as without the memory, although both
    versions were parsed before."""
    rel = {"news": case.news, "rated": case.rated, "ledger": LEDGER_PATH, "page": case.page}[which]
    versions = changed_versions(case)
    data = versions[rel]
    case.answers()
    case.path(rel).write_bytes(data)
    case.answers()  # the changed version is remembered too
    _, opened = check_with_swap(case, rel, data, 0, flash=False)
    reads = opened.count(str(case.path(rel)))
    assert reads >= 1
    refusals = 0
    for at in sorted({*range(1, min(reads, 6) + 1), *range(1, reads + 1, max(1, reads // 8))}):
        remembered = check_with_swap(case, rel, data, at, flash=flash)
        with remembering_nothing():
            assert check_with_swap(case, rel, data, at, flash=flash) == remembered, at
        refusals += remembered[0][0] != 0
        if at == 1 and not flash:
            assert remembered[0][0] == 1
    assert refusals


# Identical bytes under another path, schema or run


def test_the_same_bytes_in_another_run_are_not_its_output(
    case: Case, tmp_path: Path, capsys: Capsys
) -> None:
    """Sections 4 and 5 (a recorded output of this run): the fetch outputs accepted in one run,
    copied byte for byte into another with their pages and ledger lines, are refused there, while
    the first run still accepts them."""
    case.answers()
    other = claims_run_with_claim(tmp_path / "other", capsys)
    assert other.run_id != case.run.run_id
    for rel in (case.rated, case.news):
        data = case.path(rel).read_bytes()
        text = json.loads(data)["result"]["items"][0]["text"]["path"]
        record_test_file(other, rel, data)  # recorded there too
        record_test_file(other, text, case.path(text).read_bytes())
    for argv in (
        read_argv(other, case.rated, CLAIMED, "--pointer", REVIEW),
        read_argv(other, case.page, QUOTE),
    ):
        before = snapshot(other.path)
        warm = refused(argv, capsys)
        with remembering_nothing():
            assert refused(argv, capsys) == warm
        assert snapshot(other.path) == before
    ok(["check", "--run", str(case.run.path)], capsys)


def test_the_same_bytes_at_an_unrecorded_path_are_untraced(case: Case) -> None:
    """Section 4 (`OUTPUT_UNTRACED`, `READ_NOT_FETCHED`): the ledger records a path with its
    bytes; a copy at a path it does not record is refused, however often the bytes were read."""
    case.answers()
    put(case, "fetch/copy.json", case.path(case.rated).read_bytes(), record=False)
    argv = read_argv(case.run, "fetch/copy.json", CLAIMED, "--pointer", REVIEW)
    first = refused(argv, case.capsys)
    with remembering_nothing():
        assert refused(argv, case.capsys) == first


def test_the_same_bytes_at_two_recorded_paths_keep_their_own_path(
    tmp_path: Path, capsys: Capsys
) -> None:
    """Section 11.1 (`input set`): the board's reference and each error name the path that was
    given, not the path the bytes were first parsed from."""
    run = pending_run(tmp_path, capsys)
    _, first = record_fetch(run, URL, PAGE_TEXT)
    data = (run.path / first).read_bytes()
    second = "fetch/second.json"
    record_test_file(run, second, data)
    parse_fetch_output(data, first)
    error = refused(input_set(run, second, "/result/items/7"), capsys)
    assert second in error
    assert first not in error
    ok(input_set(run, second), capsys)
    given = load_board(run).input
    assert given is not None
    assert given.fetch is not None
    assert given.fetch.file == second
    ok(["check", "--run", str(run.path)], capsys)
    (run.path / second).unlink()  # the other copy, still recorded, does not stand in for it
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 1
    assert "INPUT_CHANGED" in out


def test_a_fetch_result_under_another_schema_lists_nothing(tmp_path: Path, capsys: Capsys) -> None:
    """Section 5 (only an `irr.fetch/1` output lists a fetched file): a valid fetch result in an
    envelope of another schema gives no page, also when the ledger calls it `irr.fetch/1`."""
    claims = Run(tmp_path, capsys)
    news, page = claims.fetch(NEWS_URL)
    data = (claims.run.path / news).read_bytes().replace(b'"irr.fetch/1"', b'"irr.test/1"')
    (claims.run.path / news).write_bytes(data)
    line = {"path": news, "sha256": hashlib.sha256(data).hexdigest(), "schema": FETCH_SCHEMA}
    record = OutputRecord.model_validate({**line, "tool": "t", "tool_version": "0"})
    outputs.append_record(claims.run, record)
    for _ in range(2):
        assert parse_fetch_output(data, news).schema == "irr.test/1"
        assert outputs.recorded_fetch_results(claims.run) == []
        refused(claims.argv(page, QUOTE), capsys)


# Malformed after valid


def test_malformed_bytes_after_valid_ones_fail_each_time_under_their_own_name(case: Case) -> None:
    """The spec's "a malformed output raises the same error as now, each time": a failure is never
    remembered, never answered by the valid parse, and names the source it was read from."""
    good = case.path(case.rated).read_bytes()
    bad = {
        "bom": b"\xef\xbb\xbf" + good,
        "cut": good[:-3],
        "two-documents": good + good,
        "duplicate-key": good.replace(b'"tool":', b'"schema": "irr.fetch/1", "tool":', 1),
        "nan": good.replace(b'"status": 200', b'"status": NaN'),
        "outcome": good.replace(b'"fetched"', b'"unknown"'),
        "extra-field": good.replace(b'"outcome":', b'"extra": 1, "outcome":', 1),
        "alias": good.replace(b'"schema":', b'"schema_":', 1),
    }
    for name, data in bad.items():
        assert data != good, name
        for source in ("one.json", "two.json"):
            errors = []
            for context in (nullcontext, nullcontext, remembering_nothing):
                parse_fetch_output(good, source)
                with context(), pytest.raises((BadInputError, ValidationError)) as caught:
                    parse_fetch_output(data, source)
                errors.append((type(caught.value), str(caught.value)))
            assert len(set(errors)) == 1, name
            if errors[0][0] is BadInputError:
                assert source in errors[0][1], name


def test_the_depth_limit_holds_for_a_remembered_output(case: Case) -> None:
    """SCRIPT-CONTRACT's strict JSON: an output nested as deeply as allowed is copied like any
    other, and one level more is refused each time."""
    doc = json.loads(case.path(case.rated).read_bytes())

    def nested(levels: int) -> bytes:
        doc["params"] = {"x": "@"}
        deep = "[" * levels + "]" * levels
        return json.dumps(doc).replace('"@"', deep).encode()

    allowed = nested(MAX_JSON_DEPTH - 2)  # the envelope and `params`
    first = parse_any_envelope(allowed, "x")
    assert parse_any_envelope(allowed, "x") == first
    for _ in range(2):
        with pytest.raises(BadInputError, match="nested too deeply"):
            parse_any_envelope(nested(MAX_JSON_DEPTH - 1), "x")


# Callers that change what they are given


def vandalise(value: Any) -> None:
    """Empty every list and object reachable from `value` (a read-only view stays as it is)."""
    if isinstance(value, dict | list):
        for item in list(value.values()) if isinstance(value, dict) else list(value):
            vandalise(item)
        value.clear()


def test_a_caller_that_destroys_its_document_reaches_nobody_else(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Section 5 (origin resolvers) and 7 (predicates): whatever a caller does to the document it
    is given, the next caller reads the file's own content."""
    original = case.outcome()
    calls = 0
    resolver, group = board_gates._RESOLVERS[FETCH_SCHEMA]
    rated_review = vars(board_check)["rated_review"]

    def hostile_resolver(document: Any, *args: Any) -> Any:
        nonlocal calls
        calls += 1
        found = resolver(document, *args)
        vandalise(document)
        return found

    def hostile_review(document: Any, *args: Any) -> Any:
        nonlocal calls
        calls += 1
        found = rated_review(document, *args)
        vandalise(document)
        return found

    with monkeypatch.context() as patch:
        patch.setitem(board_gates._RESOLVERS, FETCH_SCHEMA, (hostile_resolver, group))
        patch.setattr(board_check, "rated_review", hostile_review)
        attacked = case.outcome()
        with remembering_nothing():
            assert case.outcome() == attacked
    assert calls >= 2
    assert case.outcome() == original


def test_every_part_of_a_document_is_the_callers_own(case: Case) -> None:
    """The memory hands out values no caller can change: the copy has the parsed document's values,
    types and key order, and shares no list or object with another copy, the first one included."""
    data = case.path(case.rated).read_bytes()
    doc = json.loads(data)
    doc["params"] = {"b": True, "a": [1, 1.0, -0.0, 10**40, None, "é", {}, []], "": {"z": [[]]}}
    data = json.dumps(doc).encode()

    def containers(value: Any) -> Iterator[int]:
        if isinstance(value, dict | list):
            yield id(value)
            for item in value.values() if isinstance(value, dict) else value:
                yield from containers(item)

    copies = [parse_any_envelope(data, "x") for _ in range(3)]
    assert [json.dumps(c) for c in copies] == [json.dumps(doc)] * 3  # unsorted: order counts
    seen = [set(containers(c)) for c in copies]
    assert len(set.union(*seen)) == sum(len(ids) for ids in seen)
    vandalise(copies[0])
    vandalise(copies[1])
    assert json.dumps(parse_any_envelope(data, "x")) == json.dumps(doc)


# Eviction and the bounds


@pytest.mark.parametrize("over", ["zero", "smallest", "one-less", "exact", "both-one-less"])
def test_any_size_of_the_memory_gives_the_same_answers(
    over: str, case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Decision "Bounds": a run over the bound is as slow as before, never wrong. The limit is put
    where nothing fits, one output fits, or the two just do or do not."""
    sizes = sorted(len(case.path(r).read_bytes()) for r in (case.rated, case.news))
    limit = {
        "zero": 0,
        "smallest": sizes[0],
        "one-less": sizes[1] - 1,
        "exact": sum(sizes),
        "both-one-less": sum(sizes) - 1,
    }[over]
    with remembering_nothing():
        original = case.outcome()
        changed = case.outcome(REFUSED["rating-replaced-and-recorded"])
    set_limits(monkeypatch, limit)
    for _ in range(2):
        assert case.outcome() == original
        assert case.outcome(REFUSED["rating-replaced-and-recorded"]) == changed
    for memory in (envelope._FETCH_DOCUMENTS, outputs._FETCH_OUTPUTS, outputs._LEDGERS):
        assert memory._held <= limit


def test_the_memory_returns_only_what_was_stored_for_the_bytes() -> None:
    """Against a plain dictionary, over seeded puts and gets of small and empty byte strings: a
    form is that of its bytes or missing, and the size held is the sum of the stored sizes."""
    rng = random.Random(1104)
    keys = [bytes([n]) * (n % 9) for n in range(40)]
    memory: ParseMemory[tuple[bytes, int]] = ParseMemory(25)
    last: dict[bytes, tuple[bytes, int]] = {}
    hits = 0
    for step in range(5000):
        data = rng.choice(keys)
        if rng.random() < 0.5:
            last[data] = (data, step)
            memory.put(data, last[data])
        elif (found := memory.get(data)) is not None:
            hits += 1
            assert found == last[data]
        assert memory._held == sum(size for size, _ in memory._parsed.values()) <= 25
    assert hits > 500


def test_a_remembered_ledger_over_the_limit_is_still_refused(
    case: Case, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`read_ledger` refuses a ledger over `MAX_LEDGER_BYTES` (exit 4) before it looks for a
    remembered one."""
    latest_records(case.run)
    size = case.path(LEDGER_PATH).stat().st_size
    monkeypatch.setattr(outputs, "MAX_LEDGER_BYTES", size - 1)
    with pytest.raises(RefusedError):
        latest_records(case.run)


def test_a_ledger_that_grows_by_one_line_is_read_anew(case: Case) -> None:
    """Section 9 (the latest ledger line of a path counts): a line appended between two calls of
    one process decides, and an empty ledger is not taken for a missing or a remembered one."""
    before = latest_records(case.run)
    write_test_output(case.run, "out/new.json", {"x": 1})
    after = latest_records(case.run)
    assert set(after) - set(before) == {"out/new.json"}
    case.path(LEDGER_PATH).write_bytes(b"")
    assert [latest_records(case.run) for _ in range(2)] == [{}, {}]


def test_what_a_timeline_must_cover_is_read_anew(case: Case) -> None:
    """Section 8.0 (`PARTIAL_TIMELINE`, B-099): an output with pages only need not be covered, one
    with a fetched picture must be, and so must one that cannot be read as recorded; an intact
    output of another run never is. Each state follows the others in one process."""
    data = case.path(case.news).read_bytes()
    picture = json.loads(data)
    item = picture["result"]["items"][0]
    item.update(kind="image", body=item["text"], text=None)
    with_picture = json.dumps(picture).encode()
    foreign = with_picture.replace(case.run.run_id.encode(), b"20200101T000000Z-00000000")
    states = [
        (data, True, []),
        (with_picture, True, [case.news]),
        (data, False, [case.news]),  # changed since recorded
        (foreign, True, []),
        (with_picture, True, [case.news]),
        (with_picture[:-2], True, [case.news]),  # malformed
        (data, True, []),
    ]
    for _ in range(2):
        for number, (content, record, expected) in enumerate(states):
            put(case, case.news, content, record=record)
            assert outputs.uncovered_fetch_outputs(case.run, []) == expected, number
