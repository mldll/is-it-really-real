"""Tests for the claims board's use of text comparisons (task M9-06; ADR-0036 section 4 rule 3,
EVIDENCE-RULES 11.5), by acceptance criterion: AC2 (syndicated copies are one origin), AC3 (the
withholding rule), AC4 (a page holding the input text is the input's origin) and AC6 (media
mode ignores `irr.textmatch/1`). AC1 and AC5 are in `tests/test_textmatch.py`; AC7 in
`tests/adversarial/test_board_m9_06_attacks.py`. Invariant I29 of EVIDENCE-RULES
section 10 is held by these tests and those attacks.

The board derives `SOURCE_QUOTED` for every claims-mode `read` item quoting a fetched page's
`.txt` (M9-07). Pages are recorded as `fetch.py` records them and compared with `textmatch.py`
itself.
"""

import math
from pathlib import Path

import pytest
from irr_common.board_check import check_board
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board
from irr_common.board_textmatch import text_facts
from irr_common.outputs import LEDGER_PATH

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    cli,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    media_run,
    ok,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    verdict,
)
from tests.test_textmatch import compare, post_run
from tests.textmatch_fixtures import PAGES, SPAN_POST

# A sentence of each page that supports the claim (quoted by its read item).
QUOTES = {
    "daily": "About 1,200 people were evacuated from Riverton on Sunday",
    "herald": "About 1,200 people were evacuated from Riverton on Sunday",
    "post": "About 1,200 people were evacuated from Riverton on Sunday",
    "cut": "About 1,200 people were evacuated from Riverton on Sunday",
    "rewritten": "roughly 1,200 residents of Riverton had to leave their homes",
    "independent": "around 1,200 people had registered as evacuated",
    "quoting": "1,200 people were evacuated from Riverton on 3 May 2026",
}
INPUT_URL = "https://social.example-posts.com/user/status/1"
INPUT_ORIGIN = "domain:example-posts.com"


class Run:
    """A claims run of the synthetic post with one claim and the fixture pages fetched."""

    def __init__(self, tmp_path: Path, capsys: pytest.CaptureFixture[str], *init: str) -> None:
        self.capsys = capsys
        self.run = post_run(tmp_path, capsys, *init)
        argv = ["claim", "add", "--run", str(self.run.path), "--kind", "number", "--text"]
        argv += ["About 1,200 people were evacuated from Riverton.", "--span", SPAN_POST]
        ok(argv, capsys)
        self.texts: dict[str, str] = {}
        self.fetches: dict[str, str] = {}

    def fetch(self, *names: str) -> None:
        for name in names:
            self.texts[name], self.fetches[name] = record_fetch(self.run, *PAGES[name])

    def read(self, name: str, strength: float = 20, direction: str = "supports") -> None:
        argv = ["evidence", "add", "--run", str(self.run.path), "--target", "C1"]
        argv += ["--direction", direction, "--kind", "read", "--strength", f"{strength:g}"]
        argv += ["--file", self.texts[name], "--quote", QUOTES[name]]
        argv += ["--why", "The page states it."]
        ok(argv, self.capsys)

    def compare(self, *names: str) -> str:
        """`textmatch.py` over the fetch outputs of `names` (default: every one); its path."""
        fetches = [self.fetches[n] for n in names or self.fetches]
        return compare(self.run, self.capsys, fetches)[1]

    def verdict(self) -> VerdictReport:
        return verdict(self.run, self.capsys)


def notes_with(report: VerdictReport, text: str) -> list[str]:
    return [note for note in report.notes if text in note]


# AC2: three syndicated copies are one origin


def test_three_syndicated_outlets_are_one_origin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "post")
    for name in ("daily", "herald", "post"):
        board.read(name)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, "from two distinct canonical origins (it has 1)")
    # the score counts the three copies as one group: ln 10 (read cap), not ln 1000
    assert report.scores["C1"] == pytest.approx(math.log(10))


def test_two_independent_reports_still_support(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The control: a copy and an independent report, compared, are two origins."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily")
    board.read("independent")
    board.compare()
    assert board.verdict().claims["C1"] == "SUPPORTED"


def test_a_rewrite_is_not_found(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A stated limit (docs/LIMITATIONS.md): a rewritten copy of the story is its own origin."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "rewritten")
    board.read("daily")
    board.read("rewritten")
    board.compare()
    assert board.verdict().claims["C1"] == "SUPPORTED"


def test_a_merge_joins_contradicting_copies(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (decided by the maintainer on 2026-12-21): in claims mode merges apply to
    contradicting items too, so two contradicting copies of one story are one origin: no
    `CONTRADICTED` from two origins, and one origin's weight in the score."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily", direction="contradicts")
    board.read("herald", direction="contradicts")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.scores["C1"] == pytest.approx(-math.log(10))


# AC3: SUPPORTED waits for a comparison of every page it counts


def test_an_uncompared_page_withholds_supported_until_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily")
    board.read("independent")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    note = (
        "a text comparison of every page it counts: "
        f"{', '.join(sorted([board.texts['daily'], board.texts['independent']]))} are in none; "
        "run textmatch.py"
    )
    assert notes_with(report, f"missing: SUPPORTED needs claim C1 (number) SUPPORTED: {note}")
    assert notes_with(report, "open: C1 (number) is UNVERIFIED")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "SUPPORTED"
    assert not notes_with(report, "text comparison")


def test_a_page_added_after_the_comparison_withholds_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily")
    board.read("independent")
    board.compare()
    board.fetch("rewritten")
    board.read("rewritten")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{board.texts['rewritten']} is in none; run textmatch.py")


def test_an_edited_comparison_withholds_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily")
    board.read("independent")
    rel = board.compare()
    assert board.verdict().claims["C1"] == "SUPPORTED"
    path = board.run.path / rel
    path.write_text(path.read_text(encoding="utf-8").replace('"T1"', '"T1" '), encoding="utf-8")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert notes_with(report, f"{rel} cannot be read as recorded; run textmatch.py again onto it")


def test_an_uncompared_page_withholds_contradicted_until_compared(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5 (decided by the maintainer on 2026-12-21): merges join contradicting origins in
    claims mode, so `CONTRADICTED` waits for a comparison of every page its contradicting items
    count, as `SUPPORTED` does; two independent reports then give it."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily", direction="contradicts")
    board.read("independent", direction="contradicts")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    texts = sorted([board.texts["daily"], board.texts["independent"]])
    note = (
        f"missing: CONTRADICTED needs a text comparison of every page it counts: "
        f"{', '.join(texts)} are in none; run textmatch.py, for claim C1"
    )
    assert note in report.notes
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"


def test_contradicting_pages_split_across_records_withhold_contradicted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """D3 for `CONTRADICTED`: two contradicting copies compared only in separate records were
    never compared with each other, so the contradiction waits for one record of both."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald", "independent")
    board.read("daily", direction="contradicts")
    board.read("herald", direction="contradicts")
    board.compare("daily", "independent")
    board.compare("herald", "independent")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert any("no textmatch output holds all of" in n for n in report.notes), report.notes
    board.compare()
    assert board.verdict().claims["C1"] == "UNVERIFIED"  # one origin once compared


def test_items_without_a_page_need_no_comparison(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Only items that count a page wait for it: test-predicate items cite none."""
    board = Run(tmp_path, capsys)
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin="domain:a.org")
    gate_item(board.run, capsys, ["SOURCE_QUOTED"], origin="domain:b.org")
    assert board.verdict().claims["C1"] == "SUPPORTED"


# AC4: a page holding the input text is the input's origin


@pytest.mark.parametrize("init", [(), ("--url", INPUT_URL)], ids=["pasted", "with-url"])
def test_a_page_holding_the_input_text_is_the_inputs_origin(
    init: tuple[str, ...], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys, *init)
    board.fetch("quoting", "independent")
    board.read("quoting")
    board.read("independent")
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    own = notes_with(report, "from the input's own origin")
    assert len(own) == 1
    assert own[0].startswith("not counted: E1 comes from")
    if init:
        assert "domain:checkdesk.org" in own[0]  # the smallest key of {checkdesk, the input}
    # only the independent report counts: one origin, ln 10 (read cap)
    assert report.scores["C1"] == pytest.approx(math.log(10))


def test_a_page_holding_the_input_text_still_counts_against_it(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """11.5: a contradicting item of the input's own origin still counts."""
    board = Run(tmp_path, capsys)
    board.fetch("quoting", "independent")
    board.read("quoting", direction="contradicts")
    board.read("independent", direction="contradicts")
    board.compare()
    assert board.verdict().claims["C1"] == "CONTRADICTED"


# AC6: media mode ignores irr.textmatch/1


def test_media_mode_ignores_textmatch_outputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = media_run(tmp_path, capsys)
    write_test_output(run, "textmatch/forged.json", {"anything": 1}, schema="irr.textmatch/1")
    board = load_board(run)
    assert text_facts(board, run).model_dump() == {
        "clusters": [], "contradicting": [], "comparisons": [], "item_pages": [], "textless": [],
        "errors": [],
    }  # fmt: skip
    result, _ = check_board(board, run)
    assert result.run_facts.texts.errors == []
    code, _, err = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == 0, err


# M10-06 (B-378): a ledger that cannot be read


@pytest.mark.parametrize("damage", ["not a ledger line\n", '{"path": "cut'], ids=["line", "cut"])
def test_an_unreadable_ledger_is_one_error_and_no_comparison(
    damage: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """What the comparisons merged is then unknown: one error names the ledger, and no cluster or
    comparison is reported. `check` and `verdict` refuse the run without a traceback."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily")
    board.compare()
    before = text_facts(load_board(board.run), board.run)
    assert before.errors == []
    assert before.clusters
    with (board.run.path / LEDGER_PATH).open("a", encoding="utf-8", newline="") as ledger:
        ledger.write(damage)
    facts = text_facts(load_board(board.run), board.run)
    assert [(e.file, e.reason) for e in facts.errors] == [
        (".irr/outputs.jsonl", "the ledger cannot be read")
    ]
    assert (facts.clusters, facts.contradicting, facts.comparisons) == ([], [], [])
    for command in ("check", "verdict"):
        code, out, err = cli([command, "--run", str(board.run.path)], capsys)
        assert code == 2, command  # bad input: the ledger is malformed
        assert "Traceback" not in out + err
        assert "ledger" in out + err or "outputs.jsonl" in out + err


def test_pages_compared_in_separate_records_withhold_supported(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Decision D3: two copies each compared in its own record were never compared with each
    other; SUPPORTED waits until one record holds both, which then merges them."""
    board = Run(tmp_path, capsys)
    board.fetch("daily", "herald")
    board.read("daily")
    board.read("herald")
    board.compare("daily")
    board.compare("herald")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    pages = ", ".join(sorted([board.texts["daily"], board.texts["herald"]]))
    assert notes_with(report, f"in one record: no textmatch output holds all of {pages}")
    board.compare()
    report = board.verdict()
    assert notes_with(report, "from two distinct canonical origins (it has 1)")
    assert not notes_with(report, "text comparison")


def test_rerunning_onto_an_edited_record_lifts_the_hold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    board = Run(tmp_path, capsys)
    board.fetch("daily", "independent")
    board.read("daily")
    board.read("independent")
    rel = board.compare()
    path = board.run.path / rel
    path.write_text(path.read_text(encoding="utf-8") + " ", encoding="utf-8")
    assert board.verdict().claims["C1"] == "UNVERIFIED"
    assert board.compare() == rel
    assert board.verdict().claims["C1"] == "SUPPORTED"
