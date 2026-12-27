"""A statement about a private person is never a claim at the same time (task M11-05; ADR-0039
section 5, EVIDENCE-RULES 11.2 and 11.3). The text and the person in it are invented."""

import re
from pathlib import Path

import pytest
from irr_common.board_store import load_board
from irr_common.rundir import RunDir
from irr_common.textnorm import spans_overlap

from tests.test_board_claims import (
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    init_argv,
    issue_codes,
    ok,
    refused,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    run_of,
    snapshot,
    text_file,
)

Capsys = pytest.CaptureFixture[str]
# "Quillon emptied" stands twice: in the private statement and in a sentence of its own.
TEXT = (
    "Floodwater reached Riverton at dawn. Neighbour Quillon emptied the pharmacy shelves "
    "overnight, everybody noticed. Wardens closed both bridges. Quillon emptied sandbags too.\n"
)
PRIVATE = "Neighbour Quillon emptied the pharmacy shelves overnight"
TWICE = "Quillon emptied"
OVERLAPS = {
    "equal": PRIVATE,
    "equal-but-for-case-and-spacing": "neighbour  QUILLON emptied the pharmacy\nshelves overnight",
    "contained": "emptied the pharmacy shelves",
    "containing": f"dawn. {PRIVATE}, everybody noticed",
    "shares-its-start": "reached Riverton at dawn. Neighbour",
    "shares-its-end": "shelves overnight, everybody noticed",
    "stands-twice": TWICE,
}
APART = {
    "adjacent-before": "Floodwater reached Riverton at dawn.",
    "adjacent-after": ", everybody noticed. Wardens closed",
    "elsewhere": "Wardens closed both bridges",
}


@pytest.fixture
def run(tmp_path: Path, capsys: Capsys) -> RunDir:
    source = str(text_file(tmp_path, TEXT))
    return run_of(ok(init_argv(tmp_path, "--mode", "claims", "--text", source), capsys))


def claim_argv(run: RunDir, span: str) -> list[str]:
    argv = ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "It happened."]
    return [*argv, "--span", span]


def skip_argv(run: RunDir, span: str, reason: str = "private") -> list[str]:
    return ["skip", "add", "--run", str(run.path), "--span", span, "--reason", reason]


def assert_no_word_of_the_statement(message: str) -> None:
    said = set(re.findall(r"\w+", message.casefold()))
    assert not said & (set(re.findall(r"\w+", PRIVATE.casefold())) - {"the"})


@pytest.mark.parametrize("span", OVERLAPS.values(), ids=OVERLAPS.keys())
def test_ac3_a_claim_over_a_private_statement_is_refused(
    run: RunDir, capsys: Capsys, span: str
) -> None:
    ok(skip_argv(run, PRIVATE), capsys)
    before = snapshot(run.path)
    err = refused(claim_argv(run, span), capsys)
    assert "N1" in err
    assert_no_word_of_the_statement(err)
    assert snapshot(run.path) == before


@pytest.mark.parametrize("span", OVERLAPS.values(), ids=OVERLAPS.keys())
def test_ac3_a_private_entry_over_a_claim_is_refused(
    run: RunDir, capsys: Capsys, span: str
) -> None:
    ok(claim_argv(run, span), capsys)
    before = snapshot(run.path)
    err = refused(skip_argv(run, PRIVATE), capsys)
    assert "C1" in err
    assert "start a new run without that claim" in err
    assert_no_word_of_the_statement(err)
    assert snapshot(run.path) == before


@pytest.mark.parametrize("span", APART.values(), ids=APART.keys())
@pytest.mark.parametrize("claim_first", [True, False])
def test_ac3_adjacent_and_separate_spans_pass(
    run: RunDir, capsys: Capsys, span: str, claim_first: bool
) -> None:
    steps = [claim_argv(run, span), skip_argv(run, PRIVATE)]
    for argv in steps if claim_first else reversed(steps):
        ok(argv, capsys)
    board = load_board(run)
    assert (len(board.claims), len(board.not_checked)) == (1, 1)


def test_ac3_a_private_span_that_stands_twice_covers_both_places(
    run: RunDir, capsys: Capsys
) -> None:
    """The second place is outside every other span of the statement."""
    ok(skip_argv(run, TWICE), capsys)
    assert "N1" in refused(claim_argv(run, "emptied sandbags too"), capsys)
    assert "N1" in refused(claim_argv(run, "emptied the pharmacy"), capsys)
    ok(claim_argv(run, "sandbags too"), capsys)


@pytest.mark.parametrize("reason", ["opinion", "prediction", "other"])
def test_other_reasons_are_not_affected(run: RunDir, capsys: Capsys, reason: str) -> None:
    ok(skip_argv(run, PRIVATE, reason), capsys)
    ok(claim_argv(run, PRIVATE), capsys)
    ok(skip_argv(run, PRIVATE, reason), capsys)


def test_every_overlapping_entry_is_named(run: RunDir, capsys: Capsys) -> None:
    ok(skip_argv(run, "Wardens closed", "opinion"), capsys)
    ok(skip_argv(run, "Neighbour Quillon"), capsys)
    ok(skip_argv(run, "pharmacy shelves"), capsys)
    err = refused(claim_argv(run, PRIVATE), capsys)
    assert "N2" in err
    assert "N3" in err
    assert "N1" not in err


def test_a_board_that_already_holds_both_is_read_as_before(run: RunDir, capsys: Capsys) -> None:
    ok(claim_argv(run, PRIVATE), capsys)
    ok(skip_argv(run, "Wardens closed both bridges", "other"), capsys)

    def both(board: dict[str, object]) -> None:
        board["not_checked"] = [{"id": "N1", "span": PRIVATE, "reason": "private"}]

    edit_board(run, both)
    assert set(issue_codes(run, capsys)) == {"CLAIM_UNTESTED"}  # a warning about evidence only
    ok(["verdict", "--run", str(run.path)], capsys)
    ok(claim_argv(run, "Wardens closed both bridges"), capsys)


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("one two", "two three", True),
        ("one two", "three four", False),
        ("two", "five two", True),  # its second place only
        ("one", "five", False),
        ("absent", "one two", False),
        ("two three", "two three", True),
    ],
)
def test_spans_overlap_is_symmetric(a: str, b: str, expected: bool) -> None:
    text = "One  two\nthree four five two."
    assert spans_overlap(text, a, b) is expected
    assert spans_overlap(text, b, a) is expected
