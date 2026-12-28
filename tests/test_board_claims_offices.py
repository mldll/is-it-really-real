"""Tests for `OFFICE_RECORD` and its path to `SUPPORTED` (tasks M11-01, M11-07 and M11-10;
ADR-0039 section 1, EVIDENCE-RULES 11.5, 11.6 and I33), by acceptance criterion. The list and its
lookup are in `tests/test_offices.py`, the auditor's attacks in
`tests/adversarial/test_board_m11_01_attacks.py`.

Pages are fetched by `fetch.py` from a scripted site (no network); every text on them is invented.
"""

import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import report
from irr_common.board_model import GateTag
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board
from irr_common.envelope import Envelope
from irr_common.report_claims_model import ClaimsReportResult
from irr_common.report_text import (
    CLAIMS_MISSING_HINTS,
    CLAIMS_OFFICE_SENTENCE,
    OFFICE_NEEDED_LINE,
    OFFICE_RECORD_LINE,
    ONE_OFFICE_LINE,
)
from irr_common.rundir import RunDir

from tests.fixtures.pdf_fixtures import Page, line, pdf
from tests.test_board_claims import (
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    issue_codes,
    media_run,
    ok,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    verdict,
)
from tests.test_board_claims_gates import FALSE_URL, REVIEW, SITE, fetch_url, page, read_argv
from tests.test_textmatch import compare, post_run
from tests.textmatch_fixtures import PAGES, POST, SPAN_POST

Capsys = pytest.CaptureFixture[str]
OFFICE = "https://www.ssb.no/en/befolkning/riverton-register"
OFFICE_2 = "https://ec.europa.eu/eurostat/web/riverton"
NEWS = "https://riverton-reporter.com/evacuees"
QUOTE = "a total of 1 200 residents were registered as evacuated"
RECORD = (
    f"Statistics on evacuations. On 3 May 2026 {QUOTE} from the municipality of Riverton, "
    "according to the register of residents. The figure covers persons who spent at least one "
    "night at another address and includes residents of the old town and the harbour district. "
    "Definitions and earlier releases are listed below the table. Next release: June."
)
OTHER = (
    "The European release puts the register count for Riverton at a total of 1 200 residents "
    "were registered as evacuated, the same as the national one. Data come from the national "
    "authorities and are revised twice a year. Methods, units and the reference date are set out "
    "in the metadata file of this data set, together with the contact of the unit in charge."
)
DENIAL = (
    "Our reporters counted far fewer people. The shelter lists show 85 households in all, and the "
    "harbour master says that nobody left the northern bank. The town hall did not answer when "
    "we asked where the larger number in the posts had come from, and removed its own notice "
    "from the website later that evening without giving a reason."
)
STRICT = ("--judgement", "strict", "--report", "strict")
DENIED = "The shelter lists show 85 households in all"


class Run:
    """A claims run on POST with one claim, whose pages come through `fetch.py`."""

    def __init__(
        self, tmp_path: Path, capsys: Capsys, *extra: str, kind: str = "number",
        span: str = SPAN_POST,
    ) -> None:  # fmt: skip
        self.tmp_path = tmp_path
        self.capsys = capsys
        self.run = post_run(tmp_path, capsys, *extra)
        self.claim(kind, span)
        self.fetches: list[str] = []

    def claim(self, kind: str = "number", span: str = SPAN_POST) -> None:
        argv = ["claim", "add", "--run", str(self.run.path), "--kind", kind]
        ok([*argv, "--text", "What the post says.", "--span", span], self.capsys)

    def quote(
        self, url: str = OFFICE, body: str = RECORD, quote: str = QUOTE, *, target: str = "C1",
        **kw: Any,
    ) -> None:  # fmt: skip
        """Fetch `url` serving `body` and cite its text."""
        record, text = fetch_url(self.run, self.tmp_path, url, page(body=body))
        self.fetches.append(record)
        argv = read_argv(self.run, text, quote, **kw)
        argv[argv.index("--target") + 1] = target
        ok(argv, self.capsys)

    def deny(self, url: str = NEWS, **kw: Any) -> None:
        self.quote(url, DENIAL, DENIED, direction="contradicts", **kw)

    def rate_false(self, **kw: Any) -> None:
        record, _ = fetch_url(self.run, self.tmp_path, FALSE_URL, SITE[FALSE_URL])
        self.fetches.append(record)
        argv = read_argv(
            self.run, record, "1,200 people were evacuated from Riverton", "--pointer", REVIEW,
            direction="contradicts", **kw,
        )  # fmt: skip
        ok(argv, self.capsys)

    def verdict(self) -> VerdictReport:
        compare(self.run, self.capsys, self.fetches)
        return verdict(self.run, self.capsys)

    def tags(self) -> list[set[GateTag]]:
        return [set(e.gate_tags) for e in load_board(self.run).evidence]


BOTH = {GateTag.SOURCE_QUOTED, GateTag.OFFICE_RECORD}
ONE = {GateTag.SOURCE_QUOTED}


def outcome(report_: VerdictReport) -> tuple[str, str]:
    return report_.verdict, report_.confidence


def write_report(run: RunDir, capsys: Capsys) -> tuple[ClaimsReportResult, str, str]:
    code, _, err = cli(["--run", str(run.path)], capsys, main=report.main)
    assert code == 0, err
    folder = run.path / "report"
    doc = Envelope[ClaimsReportResult].model_validate_json(
        (folder / "report.json").read_text(encoding="utf-8")
    )
    return (
        doc.result,
        (folder / "report.md").read_text(encoding="utf-8"),
        (folder / "answer.md").read_text(encoding="utf-8"),
    )


# --- AC1: one office's own record is enough --------------------------------------------------


@pytest.mark.parametrize(
    ("extra", "body"),
    [
        ((), RECORD),
        (("--url", "https://www.ssb.no/en/news/post"), RECORD),  # the text is the office's own
        ((), f"{POST} {QUOTE}."),  # the page holds the text itself
        (("--url", "https://www.ssb.no/en/news/post"), f"{POST} {QUOTE}."),
    ],
)
def test_ac1_one_office_supports_its_own_figure(
    tmp_path: Path, capsys: Capsys, extra: tuple[str, ...], body: str
) -> None:
    run = Run(tmp_path, capsys, *extra)
    run.quote(body=body)
    assert run.tags() == [BOTH]
    found = run.verdict()
    assert outcome(found) == ("SUPPORTED", "medium")
    assert found.claims == {"C1": "SUPPORTED"}
    [use] = found.deciding_gates
    assert (use.tag, use.evidence_ids) == (GateTag.OFFICE_RECORD, ["E1"])
    assert not [n for n in found.notes if n.startswith(("not counted: ", "missing: ", "open: "))]


def test_ac1_a_heavy_record_stays_medium(tmp_path: Path, capsys: Capsys) -> None:
    """A likelihood ratio of 100, where two origins would give `high`."""
    run = Run(tmp_path, capsys, "--url", "https://www.ssb.no/en/news/post")
    run.quote()
    second(run)
    found = run.verdict()
    assert found.scores["C1"] >= 4.6  # ln 100
    assert outcome(found) == ("SUPPORTED", "medium")


# --- AC2: when one record is not enough ------------------------------------------------------


@pytest.mark.parametrize("kind", ["event", "quote", "time", "place"])
def test_ac2_another_kind_of_claim(tmp_path: Path, capsys: Capsys, kind: str) -> None:
    run = Run(tmp_path, capsys, kind=kind)
    run.quote()
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == ("UNVERIFIED", "none")


@pytest.mark.parametrize(
    "url",
    [
        NEWS,
        "https://ec.europa.eu/eurostatistics/riverton",
        "https://web.archive.org/web/20260503000000/https://www.ssb.no/en/x",
        "https://archive.ph/2026.05.03-120000/https://www.ssb.no/en/x",
        "https://www-ssb-no.translate.goog/en/x",
    ],
)
def test_ac2_a_page_that_is_not_the_offices_own(tmp_path: Path, capsys: Capsys, url: str) -> None:
    run = Run(tmp_path, capsys)
    run.quote(url)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == ("UNVERIFIED", "none")


@pytest.mark.parametrize(
    "quote",
    [
        "according to the register of residents",  # no figure
        "On 3 May 2026",  # shares a year, with a day the claim does not hold
        "The figure covers persons who spent at least one night",
    ],
)
def test_ac2_a_quote_without_the_figure(tmp_path: Path, capsys: Capsys, quote: str) -> None:
    run = Run(tmp_path, capsys)
    run.quote(quote=quote)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == ("UNVERIFIED", "none")


def test_ac2_a_year_is_no_common_figure(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys, span="May 2026 after the river flooded the old town")
    run.quote(quote="May 2026 a total of 1 200 residents were registered")
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == ("UNVERIFIED", "none")


@pytest.mark.parametrize(
    ("quote", "tags"),
    [
        ("Statistics on evacuations. On 3 May 2026", ONE),  # the day alone
        (QUOTE, ONE),  # the number alone
        (f"On 3 May 2026 {QUOTE}", BOTH),
    ],
)
def test_ac2_the_quote_holds_every_figure_of_the_claim(
    tmp_path: Path, capsys: Capsys, quote: str, tags: set[GateTag]
) -> None:
    """Decided by the maintainer on 2026-12-26: a date shared with the claim is no record."""
    text = tmp_path / "dated.txt"
    text.write_text("1,200 people were evacuated from Riverton on 3 May 2026.\n", encoding="utf-8")
    run = Run(tmp_path, capsys, "--text", str(text), span="1,200 people were evacuated from "
              "Riverton on 3 May 2026")  # fmt: skip
    run.quote(quote=quote)
    assert run.tags() == [tags]


@pytest.mark.parametrize(
    ("said", "tags", "expected"),
    [
        ("72 %", ONE, ("UNVERIFIED", "none")),  # wrong by a factor of ten
        ("7,2 %", BOTH, ("SUPPORTED", "medium")),
        ("7.2 %", BOTH, ("SUPPORTED", "medium")),
    ],
)
def test_the_figure_is_compared_as_a_number(
    tmp_path: Path, capsys: Capsys, said: str, tags: set[GateTag], expected: tuple[str, str]
) -> None:
    """M11-07, criterion 1."""
    text = tmp_path / "said.txt"
    span = f"prices in Riverton rose by {said}"
    text.write_text(f"The register says {span} within a year.", encoding="utf-8")
    run = Run(tmp_path, capsys, "--text", str(text), span=span)
    quote = "prices in Riverton rose by 7,2 %"
    run.quote(body=f"{RECORD} In the same period {quote} on average.", quote=quote)
    assert run.tags() == [tags]
    assert outcome(run.verdict()) == expected


@pytest.mark.parametrize(
    ("printed", "said", "held"),
    [
        ("7\ufffd2 %", "2 %", False),
        ("7\ufffd2 %", "7 %", False),
        ("7\ufffd2 %", "72 %", False),
        ("7,2 % \ufffd", "7,2 %", True),
    ],
)
def test_m11_10_ac6_a_figure_beside_an_unknown_letter_is_no_record(
    tmp_path: Path, capsys: Capsys, printed: str, said: str, held: bool
) -> None:
    """The page is a PDF whose font does not name one glyph (it prints `7,2 %` first), and is read
    by `fetch.py`."""
    text = tmp_path / "said.txt"
    span = f"prices in Riverton rose by {said}"
    text.write_text(f"The register says {span} within a year.", encoding="utf-8")
    run = Run(tmp_path, capsys, "--text", str(text), span=span)
    drawn = f"prices in Riverton rose by {printed.replace('\ufffd', '~')} on average"
    lines = [RECORD[i : i + 90].strip() for i in range(0, len(RECORD), 90)]
    sheet = Page([line(t, y=700 - 16 * n, size=8) for n, t in enumerate([*lines, drawn])])
    data = pdf([sheet], unnamed={"~": 48})
    record, stored = fetch_url(run.run, tmp_path, f"{OFFICE}.pdf", data)
    run.fetches.append(record)
    ok(read_argv(run.run, stored, f"prices in Riverton rose by {printed} on average"), capsys)
    assert run.tags() == [BOTH if held else ONE]
    assert outcome(run.verdict()) == (("SUPPORTED", "medium") if held else ("UNVERIFIED", "none"))


def test_ac2_a_score_below_the_threshold(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys, *STRICT)
    run.quote(strength=9)
    assert run.tags() == [BOTH]
    found = run.verdict()
    assert outcome(found) == ("UNVERIFIED", "none")
    [missing] = [n for n in found.notes if n.startswith("missing: SUPPORTED")]
    assert "likelihood ratio >= 10" in missing
    assert "two distinct canonical origins" not in missing  # a second one is not needed
    assert "for a statistics office's own record (E1)" in missing
    assert_no_second_source_is_asked_for(run, capsys)


def assert_no_second_source_is_asked_for(run: Run, capsys: Capsys) -> None:
    """Neither `verdict` nor the report says that this claim lacks a second origin: it does not."""
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.run.path)], capsys)
    result, markdown, _ = write_report(run.run, capsys)
    assert ONE_OFFICE_LINE not in markdown
    assert result.missing
    assert not [m for m in result.missing if "wo independent sources that state" in m.hint]
    for row in result.missing:
        assert len([p for p, _ in CLAIMS_MISSING_HINTS if re.search(p, row.note)]) == 1, row.note


def test_ac2_a_strength_below_the_gate_floor(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.quote(strength=1.4)
    found = run.verdict()
    assert outcome(found) == ("UNVERIFIED", "none")
    [note] = [n for n in found.notes if n.startswith("not counted: ")]
    assert "SOURCE_QUOTED" in note  # one note for the item, not one per tag


@pytest.mark.parametrize("extra", [(), ("--url", "https://www.ssb.no/en/news/post")])
def test_ac2_a_contradicting_gate_item_closes_the_path(
    tmp_path: Path, capsys: Capsys, extra: tuple[str, ...]
) -> None:
    run = Run(tmp_path, capsys, *extra)
    run.quote(strength=20)
    run.deny(strength=1.5)
    found = run.verdict()
    assert outcome(found) == ("UNVERIFIED", "none")
    assert [n for n in found.notes if "E1, is not enough alone while E2 contradicts" in n]


def test_ac2_an_uncompared_page_withholds_the_status(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys, *STRICT)
    run.quote()
    found = verdict(run.run, capsys)
    assert outcome(found) == ("UNVERIFIED", "none")
    [missing] = [n for n in found.notes if n.startswith("missing: SUPPORTED")]
    assert missing.endswith("run textmatch.py")
    assert_no_second_source_is_asked_for(run, capsys)
    assert outcome(run.verdict()) == ("SUPPORTED", "medium")


def test_a_network_items_denial_does_not_close_the_path(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.quote()
    run.deny("https://pravda-fr.com/riverton")  # a listed influence network's site
    assert outcome(run.verdict()) == ("SUPPORTED", "medium")


def test_an_office_page_joined_to_a_listed_site_supports_nothing(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = Run(tmp_path, capsys)
    run.quote()
    run.quote("https://pravda-fr.com/riverton", RECORD)  # the same text on a listed site
    assert run.tags()[0] == BOTH
    found = run.verdict()
    assert outcome(found) == ("UNVERIFIED", "none")
    assert found.scores["C1"] == 0


# --- AC3: it never contradicts ---------------------------------------------------------------


def test_ac3_one_offices_contradicting_quote_alone(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.quote(direction="contradicts", strength=20)
    assert outcome(run.verdict()) == ("UNVERIFIED", "none")


def test_ac3_two_origins_still_contradict(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.quote(direction="contradicts")
    run.deny()
    found = run.verdict()
    assert outcome(found) == ("CONTRADICTED", "high")
    assert {u.tag for u in found.deciding_gates} == {GateTag.SOURCE_QUOTED}


def test_ac3_an_own_record_does_not_soften_a_false_rating(tmp_path: Path, capsys: Capsys) -> None:
    """A text on the office's site that a listed fact-checker rates false: the office's record has
    no weight there, as before the exception."""
    run = Run(tmp_path, capsys, "--url", "https://www.ssb.no/en/news/post")
    run.quote()
    run.rate_false()
    found = run.verdict()
    assert outcome(found) == ("CONTRADICTED", "medium")
    assert [n for n in found.notes if n.startswith("not counted: E1 comes from the input's own")]


# --- AC4: with a second origin ---------------------------------------------------------------


def second(run: Run, strength: float = 10) -> None:
    text = PAGES["independent"][1]
    run.quote(NEWS, text, " ".join(text.split()[:8]), strength=strength)


@pytest.mark.parametrize(("strength", "confidence"), [(10, "high"), (2, "medium")])
def test_ac4_a_second_origin_gives_the_ordinary_confidence(
    tmp_path: Path, capsys: Capsys, strength: float, confidence: str
) -> None:
    run = Run(tmp_path, capsys)
    run.quote()
    second(run, strength)
    found = run.verdict()
    assert outcome(found) == ("SUPPORTED", confidence)
    assert {u.tag for u in found.deciding_gates} == {GateTag.SOURCE_QUOTED}


def test_ac4_the_texts_own_office_is_not_one_of_two_origins(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys, "--url", "https://www.ssb.no/en/news/post")
    run.quote()
    second(run)
    found = run.verdict()
    assert outcome(found) == ("SUPPORTED", "medium")  # one other origin: still one office alone
    [use] = found.deciding_gates
    assert (use.tag, use.evidence_ids) == (GateTag.OFFICE_RECORD, ["E1"])


def test_ac4_two_offices_are_two_origins(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.quote()
    run.quote(OFFICE_2, OTHER)
    assert run.tags() == [BOTH, BOTH]
    assert outcome(run.verdict()) == ("SUPPORTED", "high")


def test_ac4_another_office_confirms_the_texts_own(tmp_path: Path, capsys: Capsys) -> None:
    """Both records open the path, and the gate names both: the weight can be either's."""
    run = Run(tmp_path, capsys, "--url", "https://www.ssb.no/en/news/post")
    run.quote()
    run.quote(OFFICE_2, OTHER)
    found = run.verdict()
    assert outcome(found) == ("SUPPORTED", "medium")
    assert [u.evidence_ids for u in found.deciding_gates] == [["E1", "E2"]]


def test_ac4_one_office_makes_the_whole_verdict_medium(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.claim("event", "the river flooded the old town")
    run.quote(strength=20)
    for url, text in (PAGES["independent"], ("https://example.org/riverton", OTHER)):
        run.quote(url, text, " ".join(text.split()[:8]), target="C2", strength=10)
    found = run.verdict()
    assert found.claims == {"C1": "SUPPORTED", "C2": "SUPPORTED"}
    assert found.confidence == "medium"


# --- I33: where the tag comes from -----------------------------------------------------------


def test_media_mode_gives_no_office_record(tmp_path: Path, capsys: Capsys) -> None:
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "x"], capsys)
    _, text = fetch_url(run, tmp_path, OFFICE, page(body=RECORD))
    ok(read_argv(run, text, QUOTE), capsys)
    assert [e.gate_tags for e in load_board(run).evidence] == [[]]


def test_a_typed_tag_is_a_violation(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys)
    run.quote(NEWS)

    def add(result: dict[str, Any]) -> None:
        result["evidence"][0]["gate_tags"] = ["OFFICE_RECORD", "SOURCE_QUOTED"]

    edit_board(run.run, add)
    assert "GATES_CHANGED" in issue_codes(run.run, capsys)


# --- the report ------------------------------------------------------------------------------


def test_the_report_says_that_one_office_stands_alone(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys, *STRICT)
    run.quote()
    run.verdict()
    line = OFFICE_RECORD_LINE.format(claim="C1", items="E1")
    out = ok(["verdict", "--run", str(run.run.path)], capsys)
    assert out.count(line) == 1
    assert ONE_OFFICE_LINE not in out
    result, markdown, answer = write_report(run.run, capsys)
    assert result.claims[0].office_alone == ["E1"]
    assert result.verdict.sentence == CLAIMS_OFFICE_SENTENCE
    assert markdown.count(line) == answer.count(line) == 1
    assert "at least two independent origins, with" not in markdown


@pytest.mark.parametrize(("strength", "alone"), [(1.0, True), (1.4, False)])
def test_a_page_without_weight_confirms_nothing(
    tmp_path: Path, capsys: Capsys, strength: float, alone: bool
) -> None:
    """The method gives a page that only passes the record on strength 1."""
    run = Run(tmp_path, capsys)
    run.quote()
    second(run, strength)
    run.verdict()
    out = ok(["verdict", "--run", str(run.run.path)], capsys)
    assert ("nobody else confirmed" in out) is alone


def second_source(run: Run) -> None:
    second(run)


def weak_source(run: Run) -> None:
    second(run, 2)


def second_office(run: Run) -> None:
    run.quote(OFFICE_2, OTHER, strength=2)


@pytest.mark.parametrize(
    ("add", "items"), [(second_source, "E1"), (weak_source, "E1"), (second_office, "E1, E2")]
)
def test_the_report_does_not_hide_other_support(
    tmp_path: Path, capsys: Capsys, add: Callable[[Run], None], items: str
) -> None:
    """The text is the office's own, so its record is no second origin beside the other page. Yet
    "nobody else confirmed it" would be wrong."""
    extra = ("--url", "https://www.ssb.no/en/news/post")
    run = Run(tmp_path, capsys, *extra, *STRICT)
    run.quote()
    add(run)
    assert outcome(run.verdict()) == ("SUPPORTED", "medium")
    line = OFFICE_NEEDED_LINE.format(claim="C1", items=items)
    out = ok(["verdict", "--run", str(run.run.path)], capsys)
    _, markdown, answer = write_report(run.run, capsys)
    for text in (out, markdown, answer):
        assert text.count(line) == 1
        assert "nobody else" not in text


def test_the_report_has_no_such_line_with_two_origins(tmp_path: Path, capsys: Capsys) -> None:
    run = Run(tmp_path, capsys, *STRICT)
    run.quote()
    second(run)
    run.verdict()
    result, markdown, _ = write_report(run.run, capsys)
    assert result.claims[0].office_alone == []
    assert "rests on one source" not in markdown
    raw = json.loads((run.run.path / "report" / "report.json").read_text(encoding="utf-8"))
    assert not {"office_alone", "office_sole"} & set(raw["result"]["claims"][0])


def test_an_undecided_office_claim_keeps_the_line_of_one_office(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = Run(tmp_path, capsys, kind="event")
    run.quote()
    run.verdict()
    assert ONE_OFFICE_LINE in ok(["verdict", "--run", str(run.run.path)], capsys)
