"""The claims report and the wording check after M10-05, by acceptance criterion of its spec."""

import json
import re
from collections.abc import Iterator, Mapping
from pathlib import Path
from typing import Any

import factcheck
import pytest
import report
import search
from irr_common import envelope, report_claims, report_text
from irr_common.board_gates import clear_gates_for_tests, register_gate, register_origin_resolver
from irr_common.board_rules import ClaimStatus, ClaimsVerdict, Verdict
from irr_common.report_claims_wording import claims_wording_violations
from irr_common.report_text import (
    ONE_OFFICE_LINE,
    StatedLevels,
    label_conflict,
    load_verdict_terms,
    wording_violations,
)
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    FIXED_NOW,
    SPAN_NUMBER,
    SPAN_OPINION,
    SPAN_QUOTE,
    TEST_SCHEMA,
    claim,
    claims_run,
    cli,
    gate_item,
    ok,
    verdict,
)
from tests.test_board_claims_gates import CLAIMED, page
from tests.test_board_claims_gates import Run as ClaimsRun
from tests.test_board_claims_networks import SOURCE_SCHEMA, source_origin, tags_from_file
from tests.test_report_claims import (
    LISTED,
    OPEN,
    both_sides,
    draft,
    refuse_report,
    skip,
    strict_run,
    undecided,
    write_report,
)

Capsys = pytest.CaptureFixture[str]
TERMS = load_verdict_terms()


@pytest.fixture(autouse=True)
def registry(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SOURCE_SCHEMA, tags_from_file)
    register_origin_resolver(SOURCE_SCHEMA, source_origin)
    yield
    clear_gates_for_tests()


def plain(markdown: str) -> list[str]:
    """The lines of a rendered file without their Markdown escapes."""
    return [re.sub(r"\\(.)", r"\1", line) for line in markdown.splitlines()]


# --- AC1: the words of a private statement --------------------------------------------------------


def test_ac1_the_words_of_a_private_statement_are_in_no_file_of_the_report(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    skip(run, capsys)
    skip(run, capsys, SPAN_QUOTE, "private")
    result, markdown, answer = write_report(run, capsys)
    record = (run.path / "report/report.json").read_text(encoding="utf-8")
    words = [w for w in re.findall(r"\w{5,}", SPAN_QUOTE) if w not in SPAN_NUMBER + SPAN_OPINION]
    assert words
    for word in words:
        assert word not in markdown + record + answer, word
    assert (
        "- N2 (private): a statement about a private person; its words are not repeated here"
        in plain(markdown)
    )
    assert f"- “{SPAN_OPINION}” (untrusted): opinion" in markdown  # the other reasons as before
    assert result.not_checked[1].span is None
    assert json.loads(record)["result"]["not_checked"][1]["span"] is None
    board = json.loads((run.path / "board.json").read_text(encoding="utf-8"))["result"]
    assert board["not_checked"][1]["span"] == SPAN_QUOTE


# --- AC2: the site an item resembles --------------------------------------------------------------

_SHARED = " ".join(f"evacuee{i} walked to shelter{i}" for i in range(30))
_FIRST = " ".join(f"firstword{i} besides secondword{i}" for i in range(30))
_LAST = " ".join(f"lastword{i} against otherword{i}" for i in range(30))


def chain(claims: ClaimsRun, capsys: Capsys, direction: str = "supports") -> None:
    """Three fetched pages, cited in turn: A holds the start of B's text, B the listed page's
    whole text after it, so A and the listed page (C) share too little to be a pair."""
    bodies = {
        "https://a-paper.org/a": f"{CLAIMED}. {_FIRST}",
        "https://b-paper.org/b": f"{CLAIMED}. {_FIRST} {_LAST}",
        LISTED: f"{CLAIMED}. {_LAST}",
    }
    for url, body in bodies.items():
        _, text = claims.fetch(url, page(body=body))
        ok(claims.argv(text, CLAIMED, direction=direction), capsys)
    claims.compare()


def test_ac2_an_item_joined_through_another_page_does_not_resemble_the_listed_site(
    tmp_path: Path, capsys: Capsys
) -> None:
    claims = ClaimsRun(tmp_path, capsys)
    chain(claims, capsys)
    result, markdown, answer = write_report(claims.run, capsys, *undecided(tmp_path))
    assert [(s.evidence, s.shared, s.through) for s in result.network_sources] == [
        ("E1", True, ["domain:a-paper.org", "domain:b-paper.org"]),
        ("E2", True, []),
        ("E3", False, []),
    ]
    for shown in (markdown, answer):
        [a] = [x for x in plain(shown) if x.startswith("- E1: ")]
        [b] = [x for x in plain(shown) if x.startswith("- E2: ")]
        assert "pravda-fr.com" not in a
        assert "through other pages of its group (a-paper.org, b-paper.org)" in a
        assert "VIGINUM (SGDSN)" in a  # the network's name never stands without its list
        assert "one source with a page of pravda-fr.com" in b
        assert "through other pages" not in b


def test_ac2_the_listed_site_named_is_the_one_the_page_is_joined_with(
    tmp_path: Path, capsys: Capsys
) -> None:
    """Two listed sites in one group: b-copy.org redirects to the second of them in order."""
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"], origin="domain:b-copy.org")
    for copy in ("b-copy.org", "pravda-en.com"):
        _, file = record_fetch(
            run, "https://pravda-fr.com/s", "A copy.\n", requested_url=f"https://{copy}/s"
        )
        argv = ["origins", "merge", "--run", str(run.path), "--into", "domain:pravda-fr.com"]
        argv += ["--from", f"domain:{copy}", "--file", file, "--pointer", "/result/items/0"]
        ok([*argv, "--why", f"{copy} redirects to pravda-fr.com."], capsys)
    result, _, _ = write_report(run, capsys)
    [row] = result.network_sources
    assert (row.domain, row.shared, row.through) == ("pravda-fr.com", True, [])


def test_ac2_a_contradicting_item_is_joined_by_a_recorded_merge_only(
    tmp_path: Path, capsys: Capsys
) -> None:
    """11.5: no text match makes a contradicting item a network item, so none is named."""
    claims = ClaimsRun(tmp_path, capsys)
    chain(claims, capsys, "contradicts")
    result, _, _ = write_report(claims.run, capsys, *undecided(tmp_path))
    assert [s.evidence for s in result.network_sources] == ["E3"]


def test_ac2_a_note_gives_the_items_own_origin_and_the_counted_one(
    tmp_path: Path, capsys: Capsys
) -> None:
    claims = ClaimsRun(tmp_path, capsys)
    for url in ("https://a-paper.org/a", "https://b-paper.org/b"):
        _, text = claims.fetch(url, page(body=f"{CLAIMED}. {_FIRST}"))
        ok(claims.argv(text, CLAIMED), capsys)
    claims.compare()
    [note] = [n for n in claims.verdict().notes if n.startswith("open: C1 ")]
    assert note.endswith(
        "cited by E1 (supports, read, domain:a-paper.org); "
        "E2 (supports, read, domain:b-paper.org, counted as domain:a-paper.org)"
    )


# --- AC3: the text searches -----------------------------------------------------------------------

HOSTILE = "**Riverton** [flood](https://x.org) | ev\u200bacuated"


def searches(run: RunDir, tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IRR_OFFLINE", "1")
    path = str(run.path)
    links = ["links", "--run", path, "--query", "Riverton evacuated", "--language", "en"]
    found = tmp_path / "found.txt"
    found.write_text("https://a-news.org/1\nhttps://b-news.org/2\n", encoding="utf-8")
    imported = ["import", "--run", path, "--query", HOSTILE, "--results", str(found)]
    for argv in (links, [*imported, "--engine", "web-search"]):
        code, _, err = cli(argv, capsys, main=search.main)
        assert code == 0, err


def api_record(run: RunDir) -> str:
    """A recorded `factcheck.py api` answer with one review (no service is called)."""
    rel = "factcheck/api-1.json"
    review = dict.fromkeys((
        "claim_text", "claimant", "claim_date", "publisher_name", "publisher_site", "title",
        "textual_rating", "review_date", "language", "listed_publisher",
    ))  # fmt: skip
    review |= {"id": "K1", "url": "https://a.org/r"}
    result: dict[str, Any] = {
        "mode": "api", "query": {"text": "evacuated Riverton", "untrusted": True},
        "image_url": None, "language": "en", "links": [], "reviews": [review],
        "tools": {"factcheckers_sha256": "0" * 64},
    }  # fmt: skip
    write_test_output(run, rel, result, schema="irr.factcheck/1", tool="factcheck")
    return rel


def test_ac3_the_section_lists_links_an_import_and_an_api_record(
    tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = strict_run(tmp_path, capsys)
    searches(run, tmp_path, capsys, monkeypatch)
    rel = api_record(run)
    result, markdown, _ = write_report(run, capsys)
    rows = result.text_searches
    assert sorted((r.tool, r.mode) for r in rows) == [
        ("factcheck", "api"), ("search", "import"), ("search", "links"),
    ]  # fmt: skip
    assert [r.record for r in rows] == sorted(r.record for r in rows)
    assert rel in [r.record for r in rows]
    by_mode = {r.mode: r for r in rows}
    assert (by_mode["import"].engine, by_mode["import"].results) == ("web-search", 2)
    assert (by_mode["links"].engine, by_mode["links"].results) == (None, None)
    assert (by_mode["api"].results, by_mode["api"].language) == (1, "en")
    query = by_mode["import"].query
    assert query is not None
    assert "\u200b" not in query.text
    assert query.untrusted
    assert "\\*\\*Riverton\\*\\* \\[flood\\]" in markdown
    row = next(
        line
        for line in markdown.splitlines()
        if by_mode["import"].record in re.sub(r"\\(.)", r"\1", line)
    )
    assert len(re.findall(r"(?<!\\)\|", row)) == 7  # the pipe of the query is escaped
    assert "<https://x.org>" not in markdown
    data = json.loads((run.path / "report/report.json").read_text(encoding="utf-8"))
    assert set(data["result"]["text_searches"][0]) == {
        "record", "tool", "mode", "engine", "query", "language", "results",
    }  # fmt: skip
    assert {r.record for r in rows} <= {i["path"] for i in data["inputs"]}
    again, markdown_again, _ = write_report(run, capsys)
    assert (again.text_searches, markdown_again) == (rows, markdown)


def test_ac3_a_run_without_a_search_says_so(tmp_path: Path, capsys: Capsys) -> None:
    result, markdown, _ = write_report(strict_run(tmp_path, capsys), capsys)
    assert result.text_searches == []
    section = markdown.split("## Text searches\n", 1)[1].split("\n## ", 1)[0]
    assert "no text search is recorded" in section.casefold()
    assert "outside the scripts" in section


def test_ac3_a_picture_search_of_the_fact_check_index_is_no_text_search(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    result: dict[str, Any] = {
        "mode": "api", "query": None, "image_url": "https://a.org/p.jpg", "language": None,
        "links": [], "reviews": [], "tools": {"factcheckers_sha256": "0" * 64},
    }  # fmt: skip
    write_test_output(run, "factcheck/i.json", result, schema="irr.factcheck/1", tool="factcheck")
    assert write_report(run, capsys)[0].text_searches == []
    assert factcheck.TOOL == "factcheck"


def test_ac3_a_draft_cannot_bring_its_own_text_searches_section(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys, "--judgement", "strict", "--report", "agent")
    claim(run, capsys)
    _, markdown, _ = write_report(
        run, capsys, "--text", draft(tmp_path, "## Text searches\n\nMany were run.\n")
    )
    assert len(re.findall(r"(?m)^## Text searches$", markdown)) == 1


# --- AC4: one office's figure ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("origins", "shown"),
    [((), False), (("domain:a.org",), True), (("domain:a.org", "domain:b.org"), False)],
)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_ac4_the_line_of_one_office_appears_with_one_origin(
    origins: tuple[str, ...], shown: bool, direction: str, tmp_path: Path, capsys: Capsys
) -> None:
    run = strict_run(tmp_path, capsys)
    for origin in origins:  # weak, so that two origins leave the claim undecided too
        gate_item(run, capsys, ["SOURCE_QUOTED"], origin=origin, strength=1.6, direction=direction)
    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert [x for x in out.splitlines() if ONE_OFFICE_LINE in x] == (
        [f"C1: {ONE_OFFICE_LINE}"] if shown else []
    )
    result, _, _ = write_report(run, capsys)
    assert result.claims[0].status == "UNVERIFIED"
    assert [m.note[:8] for m in result.missing if ONE_OFFICE_LINE in m.hint] == (
        ["open: C1"] if shown else []
    )


def test_ac4_a_decided_claim_gets_no_such_line(tmp_path: Path, capsys: Capsys) -> None:
    """One rating decides against a claim with one origin: nothing is missing."""
    run = strict_run(tmp_path, capsys)
    gate_item(run, capsys, ["FACTCHECK_RATED"], direction="contradicts", origin="domain:a.org")
    assert verdict(run, capsys).claims["C1"] == "CONTRADICTED"
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.path)], capsys)


def test_ac4_the_words_are_the_specs() -> None:
    assert ONE_OFFICE_LINE == (
        "If only one office can have this figure, no second source exists, and UNVERIFIED is the "
        "right status under the rules."
    )


# --- AC5: "true of" -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("This is true of all registered voters.", True),
        ("The same holds true of the second town.", True),
        ("Both figures are true of 2025 only.", True),
        ("C1 is true of course.", False),
        ("C1 is true of  course", False),
        ("C1 is true, of course.", False),
        ("C1 is true", False),
        ("The text is true.", False),
        ("C1: true", False),
    ],
)
def test_ac5_true_of_is_no_status(text: str, passes: bool) -> None:
    found = claims_wording_violations(text, "UNVERIFIED", {"C1": "UNVERIFIED"}, TERMS)
    assert (found == []) is passes, found


# --- AC6: the media wording check, and stated confidence in both modes ----------------------------


def media(
    text: str, verdict: Verdict = "OUT_OF_CONTEXT", stated: StatedLevels | None = None,
    **statuses: ClaimStatus,
) -> list[str]:  # fmt: skip
    return wording_violations(text, verdict, statuses, TERMS, stated=stated)


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("The picture is OUT_OF_CONTEXT.", True),
        ("The picture is not OUT_OF_CONTEXT.", False),
        ("The picture isn't OUT_OF_CONTEXT.", False),
        ("The picture isn\u2019t OUT_OF_CONTEXT.", False),
        ("It was never OUT_OF_CONTEXT.", False),
        ("The picture is **not** `OUT_OF_CONTEXT`.", False),
        ("The picture isn't out of context.", False),
        ("The picture is not new, so it is OUT_OF_CONTEXT.", True),
        ("The date does not hold: OUT_OF_CONTEXT.", True),
        ("The picture is not only old but OUT_OF_CONTEXT.", True),
        ("Verdict \u2014 authentic", False),
        ("Verdict \u2013 manipulated", False),
        ("Verdict \u2014 out of context", True),
        ("Verdict: authentic", False),
    ],
)
def test_ac6_denials_and_dashes(text: str, passes: bool) -> None:
    found = media(text)
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("C1 and C2 are SUPPORTED.", False),
        ("C2 and C1 are SUPPORTED.", False),
        ("C1, C2: SUPPORTED", False),
        ("C1-C3 are SUPPORTED.", False),
        ("C1, like C2, is SUPPORTED.", False),
        ("C2 and C3 are SUPPORTED.", True),
        ("C2-C3 are SUPPORTED.", True),
        ("C1 is CONTRADICTED and C2 is SUPPORTED.", True),
        ("C1 is CONTRADICTED, C2 is SUPPORTED.", True),
        ("C1 stays open and C2 is SUPPORTED.", True),
        ("C1 (time) fails, while C2 (place) is SUPPORTED.", True),
        ("C1 is SUPPORTED, not CONTRADICTED.", False),
        ("C2 is SUPPORTED, not CONTRADICTED.", False),  # as before: a negated status is read
        ("* C1 (time)\n* SUPPORTED", False),
        ("- C1 (time)\n- SUPPORTED", False),
        ("* C2 (place)\n* SUPPORTED", True),
        ("- C1 fails\n- The place, C2, is SUPPORTED.", True),
        ("* C1 fails\n* The place, C2, is SUPPORTED.", True),
    ],
)
def test_ac6_a_status_is_that_of_every_claim_it_is_tied_to(text: str, passes: bool) -> None:
    found = media(text, C1="CONTRADICTED", C2="SUPPORTED", C3="SUPPORTED")
    assert (found == []) is passes, found


MEDIUM = StatedLevels({"OUT_OF_CONTEXT": frozenset({"medium"})}, rules=frozenset({"medium"}))
CONFIDENCE = [
    ("OUT_OF_CONTEXT (high)", False),
    ("OUT_OF_CONTEXT (medium)", True),
    ("OUT_OF_CONTEXT, high.", False),
    ("OUT_OF_CONTEXT \u2014 high", False),
    ("**OUT_OF_CONTEXT** (**high**)", False),
    ("| OUT_OF_CONTEXT | high |", False),
    ("| OUT_OF_CONTEXT | medium |", True),
    ("The picture is out of context with high confidence.", False),
    ("The picture is out of context with medium confidence.", True),
    ("With HIGH confidence.", False),
    ("A high level of confidence.", False),
    ("Confidence: high", False),
    ("Confidence: medium", True),
    ("The confidence is therefore low.", False),
    ("| Confidence | high |", False),
    ("The confidence (high) follows.", False),
    ("OUT_OF_CONTEXT (high resolution copy found)", True),
    ("The picture shows a high wall.", True),
    ("OUT_OF_CONTEXT: high water in an older picture.", True),
    ("A low, medium or high building.", True),
]


@pytest.mark.parametrize(("text", "passes"), CONFIDENCE)
def test_ac6_a_stated_confidence_is_the_boards(text: str, passes: bool) -> None:
    found = media(text, stated=MEDIUM)
    assert (found == []) is passes, found


@pytest.mark.parametrize(("text", "passes"), CONFIDENCE)
def test_ac6_the_same_in_claims_mode(text: str, passes: bool) -> None:
    text = text.replace("OUT_OF_CONTEXT", "SUPPORTED").replace("out of context", "supported")
    stated = StatedLevels({"SUPPORTED": frozenset({"medium"})}, rules=frozenset({"medium"}))
    found = claims_wording_violations(text, "SUPPORTED", {"C1": "SUPPORTED"}, TERMS, stated=stated)
    assert (found == []) is passes, found


def test_ac6_an_undecided_board_has_no_confidence_to_state() -> None:
    none = StatedLevels({"UNVERIFIED": frozenset()}, rules=frozenset())
    assert media("Confidence: low", "UNVERIFIED", none)
    assert media("The verdict is UNVERIFIED (low).", "UNVERIFIED", none)
    assert media("The verdict is UNVERIFIED (not decided).", "UNVERIFIED", none) == []


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("I say MANIPULATED with low confidence.", True),
        ("I say MANIPULATED with medium confidence.", False),  # the rules' level, not mine
        ("The picture is manipulated with medium confidence.", False),
        ("MANIPULATED (low); the rules give OUT_OF_CONTEXT (medium).", True),
        ("MANIPULATED (medium); the rules give OUT_OF_CONTEXT (low).", False),
        ("My confidence is low.", True),
        ("The confidence is medium.", True),
        ("The confidence is high.", False),
        ("The rules' confidence is low.", False),
        ("The rules' confidence is medium.", True),
        ("STAGED_SCENE (low)", True),
        ("STAGED_SCENE (medium)", False),
    ],
)
def test_ac6_in_an_open_run_each_confidence_stands_beside_its_own_verdict(
    text: str, passes: bool
) -> None:
    low, medium = frozenset({"low"}), frozenset({"medium"})
    stated = StatedLevels(
        {"MANIPULATED": low, "STAGED_SCENE": low, "OUT_OF_CONTEXT": medium}, rules=medium
    )
    found = wording_violations(
        text, "MANIPULATED", {}, TERMS, also="OUT_OF_CONTEXT", label="STAGED_SCENE", stated=stated
    )
    assert (found == []) is passes, found


def test_ac6_report_py_refuses_a_wrong_confidence_in_a_strict_claims_run(
    tmp_path: Path, capsys: Capsys
) -> None:
    run = claims_run(tmp_path, capsys, "--judgement", "strict", "--report", "agent")
    claim(run, capsys)
    both_sides(run, capsys)
    level = verdict(run, capsys).confidence
    other = "medium" if level == "high" else "high"
    err = refuse_report(
        run, capsys, "--text", draft(tmp_path, f"The text is SUPPORTED ({other}).\n")
    )
    assert "line 1" in err
    assert "confidence" in err
    write_report(run, capsys, "--text", draft(tmp_path, f"The text is SUPPORTED ({level}).\n"))


# --- AC7: new labels ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("label", "nearest", "part"),
    [
        ("AI_GENERATED_IMAGE", "UNVERIFIED", "AI_GENERATED"),
        ("AIGENERATED_IMAGE", "UNVERIFIED", "AIGENERATED"),
        ("SUPPORTED_", "UNVERIFIED", "SUPPORTED_"),
        ("SUPPORTED_", "SUPPORTED", "SUPPORTED_"),
        ("OUT__OF_CONTEXT", "OUT_OF_CONTEXT", "OUT__OF_CONTEXT"),
        ("PARTLY_SUPPORTED", "UNVERIFIED", "SUPPORTED"),
        ("STAGED_AUTHENTIC_SCENE", "OUT_OF_CONTEXT", "AUTHENTIC"),
        ("NOT", "UNVERIFIED", "NOT"),
        ("FAKE", "MANIPULATED", "FAKE"),
        ("STAGED", "OUT_OF_CONTEXT", None),
        ("MISLEADING", "CONTRADICTED", None),
        ("MISSING_CONTEXT", "SUPPORTED", None),
        ("SATIRE", "UNVERIFIED", None),
        ("STAGED_SCENE", "OUT_OF_CONTEXT", None),
        ("AUTHENTIC_BUT_CROPPED", "AUTHENTIC", None),
        ("INAUTHENTIC_SCENE", "UNVERIFIED", None),  # a word of its own, no name
    ],
)
def test_ac7_a_label_names_no_other_verdict(label: str, nearest: str, part: str | None) -> None:
    assert label_conflict(label, nearest, TERMS) == part


@pytest.mark.parametrize("label", ["PARTLY_SUPPORTED", "NOT", "CONTRADICTED_"])
def test_ac7_the_refusal_names_the_part(label: str, tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    flags = ["--verdict", label, "--nearest", "UNVERIFIED", "--verdict-sentence", "Unclear.",
             "--why-new", "None of the three says it."]  # fmt: skip
    err = refuse_report(run, capsys, "--text", draft(tmp_path, "Nothing decides it.\n"), *flags)
    part = {"PARTLY_SUPPORTED": "SUPPORTED"}.get(label, label)
    assert f"holds {part}" in " ".join(err.split())
    assert "choose a label without it" in err


# --- AC8: the rules' line -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("The rules give: MANIPULATED (high).", False),
        ("The rules give MANIPULATED.", False),
        ("The rules' verdict is MANIPULATED.", False),
        ("The rules\u2019 verdict: manipulated", False),
        ("The board's verdict is that the picture is manipulated.", False),
        ("**The board's verdict** \u2014 MANIPULATED", False),
        ("MANIPULATED is the board's verdict.", False),
        ("The rules give OUT_OF_CONTEXT, but I say MANIPULATED.", True),
        ("The rules' verdict is OUT_OF_CONTEXT; mine is MANIPULATED.", True),
        ("I say MANIPULATED, and the rules' verdict is OUT_OF_CONTEXT.", True),
        ("MANIPULATED differs from the rules' verdict.", True),
        ("The rules give no more; I say MANIPULATED.", True),
    ],
)
def test_ac8_the_rules_line_names_the_rules_verdict(text: str, passes: bool) -> None:
    found = wording_violations(text, "MANIPULATED", {}, TERMS, also="OUT_OF_CONTEXT")
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("The rules give: SUPPORTED.", False),
        ("The rules' verdict is supported.", False),
        ("The rules give true.", False),
        ("The rules give UNVERIFIED; I read the text as SUPPORTED.", True),
        ("The rules give SUPPORTED for C1.", True),  # a claim's status, not the verdict
    ],
)
def test_ac8_the_same_in_claims_mode(text: str, passes: bool) -> None:
    statuses: Mapping[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "UNVERIFIED"}
    nearest: ClaimsVerdict = "SUPPORTED"
    found = claims_wording_violations(text, nearest, statuses, TERMS, also="UNVERIFIED")
    assert (found == []) is passes, found


def test_ac8_report_py_refuses_it_in_an_open_claims_run(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    gate_item(run, capsys, ["SOURCE_QUOTED"])
    text = draft(tmp_path, "One paper states it (E1).\n")
    flags = ["--verdict", "SUPPORTED", "--confidence", "low", "--verdict-sentence"]
    err = refuse_report(run, capsys, "--text", text, *flags, "The rules give: SUPPORTED (low).")
    assert "--verdict-sentence" in err
    write_report(run, capsys, "--text", text, *flags, "The paper is right, with low confidence.")


def test_the_open_label_example_still_passes(tmp_path: Path, capsys: Capsys) -> None:
    run = claims_run(tmp_path, capsys)
    claim(run, capsys)
    both_sides(run, capsys)
    result, _, _ = write_report(run, capsys, "--text", draft(tmp_path, "See E1, E2.\n"), *OPEN)
    assert result.agent_verdict is not None
    assert result.agent_verdict.value == "MISLEADING"
    assert report.CLAIMS_WORDS.values == report_text.CLAIMS_VERDICTS


def test_ac9_a_claim_after_unlike_is_not_what_the_status_is_said_of() -> None:
    statuses: dict[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "UNVERIFIED"}
    terms = load_verdict_terms()
    assert wording_violations("Unlike C1, C2 is UNVERIFIED.", "UNVERIFIED", statuses, terms) == []
    assert wording_violations("Unlike C2, C1 is UNVERIFIED.", "UNVERIFIED", statuses, terms)


# --- found in the review --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "shown"),
    [
        (f"Riverton {SPAN_QUOTE}", False),
        ("Riverton FLOODS", False),  # another form of a private word
        ("Riverton evacuated people", True),  # words a claim holds too
        ("Hochwasser Riverton", True),  # another language is not known to be the same words
    ],
)
def test_ac1_a_recorded_query_does_not_repeat_the_words_of_a_private_statement(
    query: str, shown: bool, tmp_path: Path, capsys: Capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("IRR_OFFLINE", "1")
    run = strict_run(tmp_path, capsys)
    skip(run, capsys, SPAN_QUOTE, "private")
    argv = ["links", "--run", str(run.path), "--query", query, "--language", "en"]
    assert cli(argv, capsys, main=search.main)[0] == 0
    result, markdown, answer = write_report(run, capsys)
    [row] = result.text_searches
    record = (run.path / "report/report.json").read_text(encoding="utf-8")
    assert (row.query is not None, row.withheld) == (shown, not shown)
    assert (query in markdown + record + answer) is shown
    assert (report_text.PRIVATE_QUERY in markdown) is not shown
    assert ('"withheld"' in record) is not shown


def test_ac4_one_origin_on_each_side_is_two_offices(tmp_path: Path, capsys: Capsys) -> None:
    run = strict_run(tmp_path, capsys)
    for origin, direction in (("domain:a.org", "supports"), ("domain:b.org", "contradicts")):
        gate_item(run, capsys, ["SOURCE_QUOTED"], origin=origin, strength=1.6, direction=direction)
    assert ONE_OFFICE_LINE not in ok(["verdict", "--run", str(run.path)], capsys)
    result, _, _ = write_report(run, capsys)
    assert result.claims[0].status == "UNVERIFIED"
    assert not [m for m in result.missing if ONE_OFFICE_LINE in m.hint]


@pytest.mark.parametrize(
    ("text", "verdict", "passes"),
    [
        ("## What I could not check\n\nUNVERIFIED is the result.", "UNVERIFIED", True),
        ("# Why not\n\nThe picture is unverified.", "UNVERIFIED", True),
        ("## What does not fit\nOUT_OF_CONTEXT: it is from 2019.", "OUT_OF_CONTEXT", True),
        ("- It is not new.\n- OUT_OF_CONTEXT by E1.", "OUT_OF_CONTEXT", True),
        ('The picture is not "OUT_OF_CONTEXT".', "OUT_OF_CONTEXT", False),
        ("The picture is not (OUT_OF_CONTEXT).", "OUT_OF_CONTEXT", False),
        ("The date does not hold (OUT_OF_CONTEXT).", "OUT_OF_CONTEXT", True),
        ("The place is not Kyiv (OUT_OF_CONTEXT).", "OUT_OF_CONTEXT", True),
        ("The picture is not\nOUT_OF_CONTEXT.", "OUT_OF_CONTEXT", False),
        ("The picture isn't out of context.", "OUT_OF_CONTEXT", False),
    ],
)
def test_ac6_a_denial_is_read_in_its_own_block(text: str, verdict: Verdict, passes: bool) -> None:
    found = media(text, verdict)
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("For C2 the status is CONTRADICTED; C1 holds.", True),
        ("C1 holds, and for C2 the status is CONTRADICTED.", True),
        ("C1 and C2 differ: C2 alone is CONTRADICTED.", True),
        ("C2 depends on C1, which is SUPPORTED.", True),
        ("C1 depends on C2, which is SUPPORTED.", False),
        ("C2 alone is SUPPORTED.", False),
    ],
)
def test_ac6_a_status_right_after_one_claim_is_said_of_it(text: str, passes: bool) -> None:
    found = media(text, C1="SUPPORTED", C2="CONTRADICTED")
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("High confidence would need two origins.", True),
        ("- Confidence: medium\n- High water marks differ between E1 and E2.", True),
        ("Confidence: medium\n\n- Low light in E1.", True),
        ("The confidence is medium and low light is no reason to doubt it.", True),
        ("The confidence is medium - low light aside.", True),
        ("OUT_OF_CONTEXT high", False),
        ("OUT_OF_CONTEXT / high", False),
        ("OUT_OF_CONTEXT (high \u2013 two origins)", False),
        ("The confidence is quite high.", False),
        ("OUT_OF_CONTEXT high up on the page", True),
    ],
)
def test_ac6_more_forms_of_a_stated_confidence(text: str, passes: bool) -> None:
    medium = frozenset({"medium"})
    found = media(text, stated=StatedLevels({"OUT_OF_CONTEXT": medium}, rules=medium))
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("The rules give OUT_OF_CONTEXT, but with low confidence I say MANIPULATED.", True),
        ("The rules give OUT_OF_CONTEXT, but with medium confidence I say MANIPULATED.", False),
        ("Unlike OUT_OF_CONTEXT, my confidence is low.", True),
        ("My confidence is medium.", False),  # the rules' level, not mine
        ("The rules give OUT_OF_CONTEXT and with low confidence I say MANIPULATED.", True),
        ("The rules give OUT_OF_CONTEXT and with low confidence.", False),
        ("The board found a manipulated copy of the picture (E2).", True),
        ("The board found the picture manipulated.", False),
        ("I go against the rules' verdict: MANIPULATED.", False),  # a stated cost
        ("I agree with the rules' verdict: MANIPULATED.", False),
        ("OUT_OF_CONTEXT (medium) is the rules' verdict, MANIPULATED (low) is mine.", True),
        ("OUT_OF_CONTEXT is the rules' verdict, MANIPULATED is mine.", True),
        ("I differ from the rules' verdict, MANIPULATED fits better.", True),
        ("## What speaks against\n\nThe rules' verdict is MANIPULATED.", False),
        ("MANIPULATED, with low confidence.", True),
        ("MANIPULATED, with medium confidence.", False),
        ("MANIPULATED (the board's verdict is OUT_OF_CONTEXT)", True),
        ("My verdict is MANIPULATED (the rules' verdict: OUT_OF_CONTEXT).", True),
        ("MANIPULATED (the rules' verdict differs)", True),
        ("MANIPULATED (the rules' verdict)", False),
        ("MANIPULATED is the board's own verdict.", False),
        ('The rules give "MANIPULATED".', False),
        ("The rules' verdict on the picture is MANIPULATED.", False),
        ("The board's own verdict is MANIPULATED.", False),
    ],
)
def test_ac6_ac8_both_verdicts_and_levels_in_one_sentence(text: str, passes: bool) -> None:
    low, medium = frozenset({"low"}), frozenset({"medium"})
    stated = StatedLevels({"MANIPULATED": low, "OUT_OF_CONTEXT": medium}, medium, low)
    found = wording_violations(text, "MANIPULATED", {}, TERMS, also="OUT_OF_CONTEXT", stated=stated)
    assert (found == []) is passes, found


@pytest.mark.parametrize(
    ("text", "passes"),
    [
        ("My verdict is SUPPORTED (the rules' verdict is UNVERIFIED), since E1 states it.", True),
        ("The rules give SUPPORTED to C1 and leave C2 open.", True),
        ("The rules give SUPPORTED only for C1.", True),
        ("The rules give SUPPORTED for the first claim and UNVERIFIED for the text.", True),
        ("The rules say supported claims need two origins.", True),
        ("The rules give SUPPORTED to the text.", False),
    ],
)
def test_ac8_a_status_the_rules_give_a_claim_is_no_verdict(text: str, passes: bool) -> None:
    statuses: Mapping[str, ClaimStatus] = {"C1": "SUPPORTED", "C2": "UNVERIFIED"}
    found = claims_wording_violations(text, "SUPPORTED", statuses, TERMS, also="UNVERIFIED")
    assert (found == []) is passes, found


@pytest.mark.parametrize("text", ["C1 true of course.", "C1: true of course", "C1 holds true."])
def test_ac5_true_of_course_after_a_claim_id_is_a_status(text: str) -> None:
    passes = text == "C1 holds true."  # no listed form, as before
    found = claims_wording_violations(text, "UNVERIFIED", {"C1": "UNVERIFIED"}, TERMS)
    assert (found == []) is passes, found


def test_ac7_a_digit_hides_no_name() -> None:
    assert label_conflict("MANIPULATED1", "UNVERIFIED", TERMS) == "MANIPULATED1"
    assert label_conflict("OUT_OF_CONTEXT2", "MANIPULATED", TERMS) == "OUT_OF_CONTEXT2"
    assert label_conflict("MANIPULATED1_SCENE", "UNVERIFIED", TERMS) == "MANIPULATED"
    assert label_conflict("SCENE_OF_2019", "UNVERIFIED", TERMS) is None


@pytest.mark.parametrize(
    ("words", "given"),
    [
        ("C1 does not hold (CONTRADICTED).", "CONTRADICTED"),
        ("The figure is not in the register (CONTRADICTED).", "CONTRADICTED"),
        ("No second page was found, so C1 is not decided (UNVERIFIED).", "UNVERIFIED"),
    ],
)
def test_ac9_a_status_in_brackets_after_a_reason_is_not_denied(
    words: str, given: ClaimsVerdict
) -> None:
    statuses: Mapping[str, ClaimStatus] = {"C1": given}
    assert claims_wording_violations(words, given, statuses, TERMS) == []


@pytest.mark.parametrize(
    ("span", "query", "shown"),
    [
        ("jan li stole it", "jan li", False),
        ("my neighbour kim stole it", "kim riverton", False),
        ("My neighbour Said emptied the pharmacy", "Said Riverton", False),
        ("My neighbour Will took it", "Will Riverton", False),
        ("Jan Nov\u00e1k stole it", "J. Novak Riverton", False),
        ("O'Neil took it", "oneil", False),
        ("Novak took it", "#JanNovak", False),
        ("I saw him with the police, he said that they were there", "flood with evacuees", True),
        ("he told me that story", "number of people that were evacuated", True),
        ("\u738b\u5c0f\u660e\u5077\u4e86\u836f", "\u738b\u5c0f\u660e", False),
    ],
)
def test_ac1_the_private_words_of_a_query(span: str, query: str, shown: bool) -> None:
    text, withheld = report_claims._query(query, frozenset(report_claims._marks(span)))
    assert (text is not None, withheld) == (shown, not shown)
