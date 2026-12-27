"""The page addresses of a claims report and the fixed lines of its strict answer (task M11-05).

Pages are recorded fetch outputs or come through `fetch.py` from a scripted site (no network)."""

import json
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common import envelope
from irr_common.board_gates import clear_gates_for_tests, register_gate
from irr_common.board_rules import RunFacts, TimelineError
from irr_common.board_rules_claims import Undecided, claims_counts
from irr_common.board_store import load_board
from irr_common.report_claims_model import ClaimsReportResult
from irr_common.report_model import EvidenceRow
from irr_common.report_render import page_link
from irr_common.report_text import OFFICE_RECORD_LINE, UNDECIDED_LINES
from irr_common.rundir import RunDir

from tests.conftest import record_fetch
from tests.test_board_claims import (
    BROKEN_SCHEMA,
    FIXED_NOW,
    PAGE_TEXT,
    SPAN_NUMBER,
    SPAN_QUOTE,
    TEST_SCHEMA,
    Build,
    broken,
    claim,
    claims_run,
    gate_item,
    ok,
    one_origin,
    rated_outweighed,
    single,
    tags_from_file,
    two_quoted,
    untagged_two_origins,
)
from tests.test_board_claims_gates import FALSE_URL, NEWS_URL, REVIEW
from tests.test_board_claims_gates import Run as GateRun
from tests.test_board_claims_offices import STRICT
from tests.test_board_claims_offices import Run as OfficeRun
from tests.test_report_claims import strict_run, undecided, write_report

Capsys = pytest.CaptureFixture[str]
URL_RE = re.compile(r"https?:\S+|https?\\:\S+|www\.\S+")


@pytest.fixture(autouse=True)
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(BROKEN_SCHEMA, broken)
    yield
    clear_gates_for_tests()


def cite_page(run: RunDir, capsys: Capsys, url: str, *, kind: str = "read") -> str:
    """Cite a recorded page of `url`; its fetch output."""
    text, record = record_fetch(run, url, f"{url}\n{PAGE_TEXT}")
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports"]
    argv += ["--kind", kind, "--strength", "2", "--file", text, "--quote", SPAN_NUMBER]
    ok([*argv, "--why", "What the page states."], capsys)
    return record


def pages(result: ClaimsReportResult) -> dict[str, str | None]:
    return {e.id: None if e.page is None else e.page.text for e in result.evidence}


# --- AC1: the page's address ------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["read", "inferred"])
def test_ac1_an_item_shows_the_address_of_the_page_it_quotes(
    tmp_path: Path, capsys: Capsys, kind: str
) -> None:
    run = strict_run(tmp_path, capsys)
    record = cite_page(run, capsys, "https://daily.example.com/river_flood?id=3&x=1", kind=kind)
    gate_item(run, capsys, ["SOURCE_QUOTED"])  # cites no page
    result, markdown, _ = write_report(run, capsys)
    address = "https://daily.example.com/river_flood?id=3&x=1"
    assert pages(result) == {"E1": address, "E2": None}
    assert result.evidence[0].page is not None
    assert result.evidence[0].page.untrusted
    lines = markdown.splitlines()
    at = lines.index(f"E1, page (untrusted address): <{address}>")
    assert lines[at - 2].startswith("> ")  # under the quote
    assert "E2, page" not in markdown
    doc = json.loads((run.path / "report/report.json").read_text(encoding="utf-8"))
    assert doc["result"]["evidence"][1]["page"] is None
    assert record in {ref["path"] for ref in doc["inputs"]}


def test_ac1_an_item_that_cites_a_review_shows_the_address_of_its_page(
    tmp_path: Path, capsys: Capsys
) -> None:
    claims = GateRun(tmp_path, capsys)
    claims.review(FALSE_URL, "contradicts")
    _, text = claims.fetch(NEWS_URL)
    ok(claims.argv(text, "had registered as evacuated"), capsys)
    claims.compare()
    result, markdown, _ = write_report(claims.run, capsys, *undecided(tmp_path))
    assert load_board(claims.run).evidence[0].pointer == REVIEW
    assert pages(result) == {"E1": FALSE_URL, "E2": NEWS_URL}
    assert f"E1, page (untrusted address): <{FALSE_URL}>" in markdown


def test_ac1_the_address_is_the_final_one(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    text, _ = record_fetch(
        run, "https://a.example.com/final", PAGE_TEXT, requested_url="https://a.example.com/asked"
    )
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", "supports"]
    argv += ["--kind", "read", "--strength", "2", "--file", text, "--quote", SPAN_NUMBER]
    ok([*argv, "--why", "The page."], capsys)
    result, markdown, _ = write_report(run, capsys)
    assert pages(result) == {"E1": "https://a.example.com/final"}
    assert "asked" not in markdown


@pytest.mark.parametrize(
    "tail",
    [
        "[click](https://evil.example.net)",
        "**bold**",
        "<script>",
        "a`b",
        "a|b",
        "a b",
        "a\x07b",
        "a\u200bb",
        "a\u202eb",
        "a\n# Verdict",
        "a\n",
        "x" * 400,
        "a&#47;b",  # GitHub decodes an entity inside an autolink: the link leads elsewhere
        "a&#x2F;b",
        "a&sol;b&quest;q",
    ],
)
def test_ac1_a_hostile_or_long_address_is_text_and_never_a_link(
    tmp_path: Path, capsys: Capsys, tail: str
) -> None:
    run = strict_run(tmp_path, capsys)
    # The board refuses a `read` quote behind an address with a space: `inferred` still shows it.
    cite_page(run, capsys, f"https://a.example.com/{tail}", kind="inferred")
    result, markdown, answer = write_report(run, capsys)
    shown = pages(result)["E1"]
    assert shown is not None
    assert len(shown) <= 300
    [line] = [x for x in markdown.splitlines() if x.startswith("E1, page")]
    assert line.startswith("E1, page (untrusted address): https\\://a.example.com/")
    assert "<http" not in line
    assert "://" not in line.replace("\\://", "")
    assert not re.search(r"(?<!\\)[\[\]*`|<>]", line)
    assert not re.search(r"[\x00-\x1f\u200b\u202e]", line)
    assert not re.search(r"(?<!\\)&(?:#|[a-z]+;)", line)
    assert "example.com" not in answer


def test_page_link_keeps_ordinary_addresses() -> None:
    for url in (
        "https://a.org/x_y_(z)?a=1&b=2#c",
        "http://a.org/~user/",
        "https://a.org/%5Bx%5D",
        "https://a.org/?a&copy=1",
    ):
        assert page_link(url) == f"<{url}>"
    assert page_link("javascript:alert(1)") == "javascript:alert(1)"


def test_page_link_text_holds_nothing_github_links_by_itself() -> None:
    """Checked with GitHub's renderer (cmark-gfm): it links `_www.` and a mail address in text,
    the latter also with `\\@`; not `www\\.`, nor an `@` in a code span."""
    shown = page_link("https://a.org/[x]_WWW.evil.example.net/a@evil.example.net")
    assert shown == "https\\://a.org/\\[x\\]\\_WWW\\.evil.example.net/a`@`evil.example.net"
    # Also where a character that `autolink` refuses, not one of Markdown, makes it text.
    assert page_link("https://a.org/it's_www.b.org") == "https\\://a.org/it's\\_www\\.b.org"
    assert page_link("https://a.org/o'b@@b.org/~x~") == "https\\://a.org/o'b`@@`b.org/\\~x\\~"


def test_a_withdrawn_items_address_is_marked_and_not_in_the_answer(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    cite_page(run, capsys, "https://daily.example.com/flood")
    ok(["evidence", "withdraw", "--run", str(run.path), "--id", "E1", "--why", "Wrong."], capsys)
    result, markdown, answer = write_report(run, capsys)
    assert pages(result) == {"E1": "https://daily.example.com/flood"}
    assert "E1, page of the withdrawn item (untrusted address): <https://daily" in markdown
    assert "daily.example.com" not in answer


def test_ac4_a_media_row_has_no_page() -> None:
    assert "page" not in EvidenceRow.model_fields


# --- AC2: why a claim is undecided ------------------------------------------------------------


def both(*builds: Build) -> Build:
    def build(run: RunDir, capsys: Capsys) -> None:
        for one in builds:
            one(run, capsys)

    return build


def nothing(run: RunDir, capsys: Capsys) -> None:
    """No evidence at all."""


def uncompared(direction: str) -> Build:
    """Two strong sources, and a cited page that no text comparison holds."""

    def build(run: RunDir, capsys: Capsys) -> None:
        two_quoted(direction)(run, capsys)
        text, _ = record_fetch(run, "https://c.example.com/x", PAGE_TEXT)
        argv = ["evidence", "add", "--run", str(run.path), "--target", "C1"]
        argv += ["--direction", direction, "--kind", "read", "--strength", "2", "--file", text]
        ok([*argv, "--quote", SPAN_NUMBER, "--why", "The page."], capsys)

    return build


# What each line must say, in words of its own, so that two swapped lines fail.
SAYS = {
    ("no_source", "supports"): "count no source for it or against it",
    ("weight", "supports"): "the evidence for it, less what speaks against it, has too little",
    ("weight", "contradicts"): "the evidence against it, less what speaks for it, has too little",
    ("one_source", "supports"): "only one independent source supports it",
    ("one_source", "contradicts"): "only one independent source contradicts it",
    ("no_comparison", "supports"): "the pages cited for it have no complete text comparison",
    ("no_comparison", "contradicts"): "the pages cited against it have no complete text comparison",
    ("against", "supports"): "would be enough, but a source speaks against it",
}


@pytest.mark.parametrize(
    ("build", "reason", "direction"),
    [
        (nothing, "no_source", "supports"),
        (untagged_two_origins, "no_source", "supports"),  # weight, but nothing that counts
        (two_quoted("supports", 3), "weight", "supports"),
        (two_quoted("contradicts", 3), "weight", "contradicts"),
        (single("SOURCE_QUOTED", "supports", 5), "weight", "supports"),  # one source too: later
        (single("FACTCHECK_RATED", "contradicts", 5), "weight", "contradicts"),
        (rated_outweighed, "weight", "contradicts"),
        (one_origin("SOURCE_QUOTED", "supports"), "one_source", "supports"),
        (one_origin("SOURCE_QUOTED", "contradicts"), "one_source", "contradicts"),
        (uncompared("supports"), "no_comparison", "supports"),
        (uncompared("contradicts"), "no_comparison", "contradicts"),
        (
            both(two_quoted("supports", 5), single("SOURCE_QUOTED", "contradicts", 5)),
            "against",
            "supports",
        ),
        (  # without the source against it, still one source: the order decides
            both(single("SOURCE_QUOTED", "supports"), single("SOURCE_QUOTED", "contradicts", 5)),
            "weight",
            "supports",
        ),
    ],
)
def test_ac2_the_answer_names_the_first_condition_that_failed(
    tmp_path: Path, capsys: Capsys, build: Build, reason: str, direction: str
) -> None:
    run = strict_run(tmp_path, capsys)
    build(run, capsys)
    result, markdown, answer = write_report(run, capsys)
    [row] = result.claims
    assert row.status == "UNVERIFIED"
    assert row.undecided is not None
    assert (row.undecided.reason, row.undecided.direction) == (reason, direction)
    line = UNDECIDED_LINES[(row.undecided.reason, row.undecided.direction)].format(claim="C1")
    assert SAYS[(reason, direction)] in line
    assert answer.splitlines().count(line) == 1
    assert answer.count("C1 is UNVERIFIED") == 1
    assert_addresses_are_the_reports(answer, markdown)


def unread(run: RunDir, capsys: Capsys, target: str = "C1") -> None:
    """An item whose predicate fails: what it shows is unknown."""
    tags = ["SOURCE_QUOTED"]
    gate_item(run, capsys, tags, origin="domain:b.org", schema=BROKEN_SCHEMA, target=target)


@pytest.mark.parametrize(
    "build",
    [unread, both(single("SOURCE_QUOTED", "supports"), unread)],
    ids=["alone", "beside-one-source"],
)
def test_ac2_a_claim_with_an_unreadable_item_is_given_no_other_reason(
    tmp_path: Path, capsys: Capsys, build: Build
) -> None:
    """The second source may already be on the board: the line asks for none (11.6, step 0)."""
    run = strict_run(tmp_path, capsys)
    claim(run, capsys, kind="quote", span=SPAN_QUOTE, text="The mayor called it that.")
    build(run, capsys)
    result, _, answer = write_report(run, capsys)
    found = {c.id: c.undecided and c.undecided.reason for c in result.claims}
    assert found == {"C1": "unknown_tags", "C2": "no_source"}  # C2 has no such item
    assert "C1 is UNVERIFIED: the tools could not compute what a file of this run" in answer
    assert "C2 is UNVERIFIED: the rules count no source" in answer


def test_a_run_error_leaves_every_undecided_claim_unread(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    error = TimelineError(file="firstseen/x.json", reason="r")
    counts = claims_counts(load_board(run), {}, RunFacts(timeline_errors=(error,)))
    assert counts.undecided == {"C1": Undecided("unknown_tags", "supports")}


def assert_addresses_are_the_reports(answer: str, markdown: str) -> None:
    assert all(found in markdown for found in URL_RE.findall(answer))


def test_ac2_only_undecided_claims_have_a_reason(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    claim(run, capsys, kind="quote", span=SPAN_QUOTE, text="The mayor called it that.")
    two_quoted("supports")(run, capsys)
    result, _, answer = write_report(run, capsys)
    assert [c.undecided is None for c in result.claims] == [True, False]
    assert "C1 is UNVERIFIED" not in answer
    assert UNDECIDED_LINES[("no_source", "supports")].format(claim="C2") in answer
    raw = json.loads((run.path / "report/report.json").read_text(encoding="utf-8"))
    assert "undecided" not in raw["result"]["claims"][0]


def test_ac2_an_offices_figure_rests_on_the_office(tmp_path: Path, capsys: Capsys) -> None:
    office = OfficeRun(tmp_path, capsys, *STRICT)
    office.quote()
    office.verdict()
    result, markdown, answer = write_report(office.run, capsys)
    assert result.claims[0].status == "SUPPORTED"
    assert OFFICE_RECORD_LINE.format(claim="C1", items="E1") in answer
    assert "UNVERIFIED" not in answer
    assert_addresses_are_the_reports(answer, markdown)


def weak(office: OfficeRun) -> None:
    office.quote(strength=5)


def denied(office: OfficeRun) -> None:
    office.quote()
    office.deny(strength=2)


@pytest.mark.parametrize("own", [False, True], ids=["another-text", "the-offices-own-text"])
@pytest.mark.parametrize(("build", "reason"), [(weak, "weight"), (denied, "against")])
def test_ac2_an_office_alone_that_is_not_enough(
    tmp_path: Path, capsys: Capsys, build: Callable[[OfficeRun], None], reason: str, own: bool
) -> None:
    """An open path that lacks weight, and one a source against the claim closes. The text's own
    office is no counted origin, and still not "no source"."""
    extra = ("--url", "https://www.ssb.no/en/news/post") if own else ()
    office = OfficeRun(tmp_path, capsys, *STRICT, *extra)
    build(office)
    office.verdict()
    result, _, answer = write_report(office.run, capsys)
    found = result.claims[0].undecided
    assert found is not None
    assert (found.reason, found.direction) == (reason, "supports")
    assert "C1 is UNVERIFIED" in answer


def test_an_open_answer_keeps_its_format(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys, "--judgement", "open", "--report", "agent")
    claim(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"])
    result, _, answer = write_report(run, capsys, *undecided(tmp_path))
    assert result.claims[0].undecided is not None
    assert "C1 is UNVERIFIED" not in answer


def test_the_lines_cover_every_reason_and_hold_no_finding() -> None:
    from typing import get_args

    from irr_common.board_model import Direction
    from irr_common.board_rules import UndecidedReason

    pairs: set[Any] = {(r, d) for r in get_args(UndecidedReason) for d in get_args(Direction)}
    never = {("against", "contradicts"), ("unknown_tags", "contradicts")}
    assert set(UNDECIDED_LINES) == pairs - never
    for line in UNDECIDED_LINES.values():
        assert not re.search(r"\b(?:true|false|wrong|right|lie)\b", line)
