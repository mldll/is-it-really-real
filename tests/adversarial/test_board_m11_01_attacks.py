"""Adversarial tests for task M11-01 (claims mode: a statistics office's record of its own figure;
ADR-0039 section 1, EVIDENCE-RULES sections 7, 11.5 and 11.6, invariant I33).

The evidence-auditor's attacks: reach `SUPPORTED` through a page that is not a listed office's own,
for another kind of claim, from an unrecorded or edited fetch output, against a contradicting gate
item, without a text comparison, or with a figure the page does not hold; get `high`,
`CONTRADICTED` or another origin out of the tag; change a board that has none; and make `rank`,
`show` or the report disagree with the verdict. A passing test is an attack that held; a failing
test is an attack that reaches what the rules forbid (a hole). Each docstring names the rule it
attacks. No test opens a connection.
"""

import encodings.idna
import json
import math
import random
import re
import sys
from pathlib import Path
from typing import Any

import idna
import pytest
from irr_common.board_model import Board, GateTag
from irr_common.board_rules import RunFacts, derive_verdict
from irr_common.board_rules_claims import claims_counts
from irr_common.board_store import load_board
from irr_common.offices import holds_figures, office_for
from irr_common.origin import domain_origin, network_origin
from irr_common.report_text import CLAIMS_MISSING_HINTS
from irr_common.textmatch_model import ItemPage, PageRef, TextCluster, TextFacts
from irr_common.urlforms import ascii_url, web_host

from tests.conftest import record_fetch
from tests.test_board_claims import (
    SPAN_NUMBER,
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    gate_item,
    issue_codes,
    ok,
    refused,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
)
from tests.test_board_claims_gates import read_argv
from tests.test_board_claims_offices import (
    BOTH,
    NEWS,
    OFFICE,
    ONE,
    OTHER,
    QUOTE,
    RECORD,
    Run,
    outcome,
    second,
    write_report,
)
from tests.textmatch_fixtures import POST

Capsys = pytest.CaptureFixture[str]
OWN = ("--url", "https://www.ssb.no/en/news/post")
PRAVDA = "https://pravda-fr.com/riverton"
UNVERIFIED = ("UNVERIFIED", "none")


def cite(run: Run, url: str, text: str = RECORD, quote: str = QUOTE, **kw: Any) -> str:
    """Record `text` as fetched from `url` and quote it; the fetch output. `requested_url` and
    `redirects` are the fetch's, anything else the item's."""
    fetched = {k: kw.pop(k) for k in ("requested_url", "redirects") if k in kw}
    page, record = record_fetch(run.run, url, text, **fetched)
    run.fetches.append(record)
    ok(read_argv(run.run, page, quote, **kw), run.capsys)
    return record


# --- the figure: what the office's page holds ------------------------------------------------


@pytest.mark.parametrize(
    ("span", "held", "quote"),
    [
        (
            "1,200 people were evacuated from Riverton",
            "a total of 1,200,000 residents were registered",
            "a total of 1,200",
        ),
        (
            "200 people were evacuated from Riverton",
            "a total of 7 200 residents were registered",
            "200 residents were registered",
        ),
        (
            "1,200 people were evacuated from Riverton",
            "Evacuated by region\nRegion 1\n200 residents\nRegion 2\n300 residents",
            "Region 1 200 residents",
        ),
    ],
    ids=["thousands-cut-off", "millions-cut-off", "two-table-cells"],
)
def test_a_figure_the_page_does_not_hold_gives_no_record(
    span: str, held: str, quote: str, tmp_path: Path, capsys: Capsys
) -> None:
    """Section 7 (`OFFICE_RECORD` "says that the office's page shows these numbers") and 11.5
    (whole figures). A quote matches at any separator, so it can stop inside a number (1,200 of
    1,200,000), and any white space of the page matches a space, so two cells read as one number.
    The audit found that figures read from the quote as typed let the office's page support a
    figure it does not publish. They are now read where the quote stands in the page."""
    run = Run(tmp_path, capsys, span=span)
    cite(run, OFFICE, f"Statistics on evacuations. {held} in the municipality. Next: June.", quote)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize(
    ("asked", "final"),
    [
        ("https://www.ssb.no/en/sok?q=1200", None),
        ("https://www.ssb.no/en/sok/1200", None),
        ("https://www.ssb.no/en/sok?q=1200+people+were+evacuated", None),
        ("https://www.ssb.no/en/sok?q=1200", "https://www.ssb.no/en/sok-resultat"),
    ],
    ids=["query", "search-route", "longer-query", "query-before-a-redirect"],
)
def test_the_requesters_own_figure_is_no_record(
    asked: str, final: str | None, tmp_path: Path, capsys: Capsys
) -> None:
    """I14a and I33: a figure the request put on the office's page is the requester's, not the
    office's record. A search page (or an inflation calculator) repeats the figure it was asked for,
    and the echo rule reads a part inside a quote only from 8 letters or digits, so "Your search
    for 1200 gave 0 hits" passes it. The audit found that this supported a figure alone; a figure
    the page's addresses hold now does not count (11.5)."""
    run = Run(tmp_path, capsys)
    text = "Search statistics. Your search for 1200 gave 0 hits. Check the spelling or browse."
    page, record = record_fetch(run.run, final or asked, text, requested_url=asked)
    run.fetches.append(record)
    argv = read_argv(run.run, page, "Your search for 1200 gave 0 hits")
    code, _, _ = cli(argv, capsys)
    if code == 0:  # refused as an echo would do as well
        assert run.tags() == [ONE]
        assert outcome(run.verdict()) == UNVERIFIED


# --- the report ------------------------------------------------------------------------------


def test_the_report_does_not_deny_a_source_it_counts(tmp_path: Path, capsys: Capsys) -> None:
    """11.6 (the report says that the claim rests on one source). On a text from the office's
    own site a second, independent outlet confirms the figure and is counted ("1 for
    (domain:riverton-reporter.com)"), so the report must not say that "nobody else confirmed it in
    this run"."""
    run = Run(tmp_path, capsys, *OWN, "--judgement", "strict", "--report", "strict")
    run.quote()
    second(run)
    assert outcome(run.verdict()) == ("SUPPORTED", "medium")
    result, markdown, answer = write_report(run.run, capsys)
    assert result.claims[0].origins_for == ["domain:riverton-reporter.com"]
    assert "nobody else confirmed" not in markdown + answer


# --- the page: a listed office's own, or no tag ----------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        # copies on archives and proxies, one inside another too
        "https://web.archive.org/web/2026/https://web.archive.org/web/2026/https://www.ssb.no/x",
        "https://web.archive.org/web/20260503000000id_/https://www.ssb.no/en/x",
        "https://wayback.archive-it.org/123/20260503000000/https://www.ssb.no/en/x",
        "https://arquivo.pt/noFrame/replay/20260503000000/https://www.ine.pt/x",
        "https://webarchive.loc.gov/all/20260503000000/https://www.census.gov/x",
        "https://www-ssb-no.cdn.ampproject.org/c/s/www.ssb.no/en/x",
        "https://www.google.com/amp/s/www.ssb.no/en/x",
        "https://r.jina.ai/https://www.ssb.no/en/x",
        "https://webcache.example.org/?u=https://www.ssb.no/en/x",
        # look-alikes and neighbours
        "https://www.ssb.no.example.org/en/x",
        "https://ssb-no.org/en/x",
        "https://xssb.no/en/x",
        "https://\u00dfb.no/en/x",
        "https://xn--b-kfa.no/en/x",
        "https://www.ssb.no@example.org/en/x",
        "https://regjeringen.no/ssb.no",
        "https://www.admin.ch/bfs.admin.ch",
        # out of Eurostat's part of a shared host
        "https://ec.europa.eu/eurostat/../budget/x",
        "https://ec.europa.eu/eurostat/%2e%2e/budget/x",
        "https://ec.europa.eu/eurostat/%252e%252e%252fbudget",
        "https://ec.europa.eu/budget?next=/eurostat/x",
        "https://ec.europa.eu/budget#/eurostat/x",
        "https://ec.europa.eu//eurostat/x",
    ],
)
def test_another_page_gives_no_record(url: str, tmp_path: Path, capsys: Capsys) -> None:
    """I33 ("only for a page of `data/statistics-offices.json`") over recorded fetches. Where a page
    has no origin at all, the board refuses the item."""
    run = Run(tmp_path, capsys)
    page, record = record_fetch(run.run, ascii_url(url) or url, RECORD)
    run.fetches.append(record)
    code, _, err = cli(read_argv(run.run, page, QUOTE), capsys)
    if code:
        assert code == 2, err
        assert load_board(run.run).evidence == []
        return
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize("redirects", [(), (OFFICE,)])
def test_a_redirect_off_the_offices_site_gives_no_record(
    redirects: tuple[str, ...], tmp_path: Path, capsys: Capsys
) -> None:
    """11.5: the recorded final URL decides, not the address asked for nor one passed through."""
    run = Run(tmp_path, capsys)
    cite(run, NEWS, requested_url=OFFICE, redirects=redirects)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


def test_no_character_makes_another_host_the_offices() -> None:
    """11.5 ("the host is read as the origin reads it"): for every character put into or in place
    of one of a listed host's, the lookup finds the office only where the HTTP client would connect
    to the office's host, or to none."""
    wrong = []
    for code in range(0x80, sys.maxunicode + 1):
        char = chr(code)
        try:
            if not encodings.idna.nameprep(char).isascii():
                continue  # it stays another letter, so the host is another one
        except UnicodeError:
            continue
        for host in (f"s{char}b.no", f"ss{char}b.no", f"ssb{char}no"):
            if web_host(f"https://{host}/x") != "ssb.no":
                continue
            try:
                asked = idna.encode(host.lower()).decode("ascii")
            except idna.IDNAError, UnicodeError:
                continue
            if asked != "ssb.no":
                wrong.append((hex(code), host, asked))
    assert wrong == []


def test_an_office_is_found_only_on_its_own_origin() -> None:
    """11.5 and I33 over random addresses: a listed page's origin is the listed host's, and an
    address with a listed name elsewhere in it is no office's (an address without an origin backs no
    item at all)."""
    rng = random.Random(1101)
    hosts = ("www.ssb.no", "ssb.no", "ec.europa.eu", "dzs.gov.hr", "www.llv.li", "example.org")
    bits = ("/", "//", "\\", "@", ":443", ".", "?", "#", "%2f", "..", "eurostat", "de", ";", "\t")
    own = {domain_origin(f"https://{h}/") for h in hosts[:5]} | {None}
    found = 0
    for _ in range(20000):
        parts = [rng.choice(hosts), *rng.choices((*bits, *hosts), k=rng.randint(0, 5))]
        url = f"https://{''.join(parts)}"
        if office_for(url) is None:
            continue
        found += 1
        assert domain_origin(url) in own, url
    assert found > 1000


# --- the record and the item -----------------------------------------------------------------


def test_a_fetch_output_nobody_recorded_is_refused(tmp_path: Path, capsys: Capsys) -> None:
    """11.5 Tracing: a page and a fetch output written by hand, not in the ledger, back no quote."""
    run = Run(tmp_path, capsys)
    page, record = record_fetch(run.run, NEWS, RECORD)
    doc = json.loads((run.run.path / record).read_text(encoding="utf-8"))
    text = run.run.path / "pages" / "mine.txt"
    text.write_text(f"{RECORD} Mine.\n", encoding="utf-8")
    doc["result"]["items"][0].update(final_url=OFFICE, requested_url=OFFICE)
    doc["result"]["items"][0]["text"]["path"] = "pages/mine.txt"
    (run.run.path / "fetch" / "mine.json").write_text(json.dumps(doc), encoding="utf-8")
    refused(read_argv(run.run, "pages/mine.txt", QUOTE), capsys)
    ok(read_argv(run.run, page, QUOTE), capsys)
    assert run.tags() == [ONE]


@pytest.mark.parametrize("when", ["before", "after"])
def test_an_edited_final_url_gives_no_record(when: str, tmp_path: Path, capsys: Capsys) -> None:
    """11.5 Tracing and I5: a recorded output whose final URL is changed to an office's gives no
    tag, before the item is added or after it, and no verdict."""
    run = Run(tmp_path, capsys)
    page, record = record_fetch(run.run, NEWS, RECORD)
    argv = read_argv(run.run, page, QUOTE)
    if when == "after":
        ok(argv, capsys)
    path = run.run.path / record
    path.chmod(0o644)
    path.write_text(path.read_text(encoding="utf-8").replace(NEWS, OFFICE), encoding="utf-8")
    if when == "before":
        refused(argv, capsys)
        return
    assert run.tags() == [ONE]
    assert issue_codes(run.run, capsys)
    code, _, _ = cli(["verdict", "--run", str(run.run.path)], capsys)
    assert code != 0


@pytest.mark.parametrize(
    ("field", "value"),
    [("quote", "a total of 1,200 residents"), ("kind", "number"), ("span", "1 200 residents")],
)
def test_a_board_edited_by_hand_gives_no_verdict(
    field: str, value: str, tmp_path: Path, capsys: Capsys
) -> None:
    """I33 and I9: the quote, the claim's kind and its span decide the tag, so `check` reports each
    of them changed by hand to one that would give it."""
    kind, quote = ("event", QUOTE) if field == "kind" else ("number", QUOTE)
    if field == "quote":
        quote = "according to the register of residents"
    span = "the river flooded the old town" if field == "span" else SPAN_NUMBER_OF_POST
    run = Run(tmp_path, capsys, kind=kind, span=span)
    cite(run, OFFICE, RECORD.replace("1 200", "1 300") if field == "quote" else RECORD,
         quote)  # fmt: skip
    assert run.tags() == [ONE]

    def change(result: dict[str, Any]) -> None:
        result["evidence" if field == "quote" else "claims"][0][field] = value

    edit_board(run.run, change)
    assert issue_codes(run.run, capsys)
    code, _, _ = cli(["verdict", "--run", str(run.run.path)], capsys)
    assert code != 0


SPAN_NUMBER_OF_POST = "1,200 people were evacuated from Riverton"


def test_the_fetch_record_itself_is_no_record(tmp_path: Path, capsys: Capsys) -> None:
    """Section 7: the tag comes from the page's visible text. A quote of the fetch output's own
    fields carries none."""
    run = Run(tmp_path, capsys)
    _, record = record_fetch(run.run, "https://www.ssb.no/en/a-total-of-1-200", RECORD)
    argv = read_argv(run.run, record, "www.ssb.no/en/a-total-of-1-200", "--pointer",
                     "/result/items/0")  # fmt: skip
    code, _, _ = cli(argv, capsys)
    if code == 0:
        assert GateTag.OFFICE_RECORD not in run.tags()[0]


# --- the other side --------------------------------------------------------------------------


@pytest.mark.parametrize("extra", [(), OWN])
def test_an_untagged_gate_item_closes_the_path(
    extra: tuple[str, ...], tmp_path: Path, capsys: Capsys
) -> None:
    """11.6 ("no gate item contradicts C, whatever that item carries")."""
    run = Run(tmp_path, capsys, *extra)
    run.quote(strength=20)
    gate_item(run.run, capsys, [], direction="contradicts", strength=1.5)
    assert outcome(run.verdict()) == UNVERIFIED


def test_the_offices_own_denial_closes_the_path(tmp_path: Path, capsys: Capsys) -> None:
    """11.6 for a contradicting item of the same office, its record too."""
    run = Run(tmp_path, capsys, *OWN)
    run.quote(strength=20)
    cite(run, "https://www.ssb.no/en/other", OTHER, "a total of 1 200 residents",
         direction="contradicts", strength=1.5)  # fmt: skip
    assert run.tags() == [BOTH, BOTH]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize("extra", [(), OWN])
def test_two_denials_still_contradict(
    extra: tuple[str, ...], tmp_path: Path, capsys: Capsys
) -> None:
    """I33 ("never counts for `CONTRADICTED`"; a closed path changes nothing): on a text of the
    office's site its record does not weaken two denials; elsewhere it weighs as any page."""
    run = Run(tmp_path, capsys, *extra)
    run.deny()
    gate_item(run.run, capsys, ["SOURCE_QUOTED"], direction="contradicts", strength=20)
    before = run.verdict()
    assert outcome(before) == ("CONTRADICTED", "high")
    run.quote(strength=10)
    after = run.verdict()
    assert after.verdict == "CONTRADICTED"
    assert after.scores["C1"] == pytest.approx(-math.log(200 if extra else 20))
    assert after.confidence == ("high" if extra else "medium")


# --- merges, clusters, networks, comparisons -------------------------------------------------


def test_a_copy_of_the_record_is_no_second_origin(tmp_path: Path, capsys: Capsys) -> None:
    """I29 and I33: an outlet that prints the office's text joins it, so the claim still has one
    origin and `medium`."""
    run = Run(tmp_path, capsys)
    run.quote(strength=20)
    cite(run, NEWS, RECORD, strength=20)
    assert run.tags() == [BOTH, ONE]
    found = run.verdict()
    assert outcome(found) == ("SUPPORTED", "medium")
    assert found.scores["C1"] == pytest.approx(math.log(10))  # one group


def test_a_copy_alone_is_not_the_offices(tmp_path: Path, capsys: Capsys) -> None:
    """I33: a text cluster with the office's page does not give its tag to the copy."""
    run = Run(tmp_path, capsys)
    _, record = record_fetch(run.run, OFFICE, RECORD)  # compared, not cited
    run.fetches.append(record)
    cite(run, NEWS)
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


def test_a_listed_site_merged_with_the_office_takes_its_weight(
    tmp_path: Path, capsys: Capsys
) -> None:
    """I28 and I33 ("an item of a listed network has no weight whatever it carries"), through a
    declared merge, on a text of the office's own."""
    run = Run(tmp_path, capsys, *OWN)
    record = cite(run, OFFICE, requested_url=PRAVDA)
    argv = ["origins", "merge", "--run", str(run.run.path), "--into", "domain:ssb.no"]
    argv += ["--from", "domain:pravda-fr.com", "--file", record, "--pointer", "/result/items/0"]
    ok([*argv, "--why", "A redirect."], capsys)
    assert run.tags() == [BOTH]
    found = run.verdict()
    assert outcome(found) == UNVERIFIED
    assert found.scores["C1"] == 0


def test_a_listed_sites_text_on_the_offices_page(tmp_path: Path, capsys: Capsys) -> None:
    """I28: the text comes from a listed site and the office's page holds it: the page is the
    network's copy, and the exception for the text's own office does not lift that."""
    run = Run(tmp_path, capsys, "--url", PRAVDA)
    cite(run, OFFICE, f"{POST} {QUOTE}.")
    assert run.tags() == [BOTH]
    assert outcome(run.verdict()) == UNVERIFIED


def test_a_later_uncompared_page_withholds_the_status(tmp_path: Path, capsys: Capsys) -> None:
    """11.6 ("both ways wait for the text comparison"): every page the claim counts, also a weak
    item's that came after the comparison."""
    run = Run(tmp_path, capsys)
    run.quote()
    assert outcome(run.verdict()) == ("SUPPORTED", "medium")
    page, record = record_fetch(run.run, NEWS, OTHER)
    ok(read_argv(run.run, page, "a total of 1 200 residents", strength=1.2), capsys)
    out = json.loads(ok(["verdict", "--run", str(run.run.path), "--json"], capsys))["result"]
    assert out["claims"] == {"C1": "UNVERIFIED"}
    run.fetches.append(record)
    assert outcome(run.verdict()) == ("SUPPORTED", "medium")


# --- one count everywhere --------------------------------------------------------------------


@pytest.mark.parametrize("denied", [False, True])
def test_rank_show_and_the_report_score_as_the_verdict(
    denied: bool, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 ("the scores `show` and `rank` print are the verdict's"), with the text's own office on
    an open and on a closed path."""
    run = Run(tmp_path, capsys, *OWN, "--judgement", "strict", "--report", "strict")
    run.quote(strength=20)
    second(run, 5)
    if denied:
        run.deny("https://northernpost.net/shelters", strength=2)
    found = run.verdict()
    where = ["--run", str(run.run.path)]
    ranked = json.loads(ok(["rank", *where, "--json"], capsys))["result"]
    assert {t["target"]: t["score"] for t in ranked["targets"]} == found.scores
    assert found.scores["C1"] == pytest.approx(math.log(2.5 if denied else 50))
    assert f"C1 {found.scores['C1']:.3f}" in ok(["show", *where], capsys)
    ok(["verdict", *where], capsys)
    result, _, _ = write_report(run.run, capsys)
    assert result.claims[0].status == found.claims["C1"] == ("UNVERIFIED" if denied else
                                                            "SUPPORTED")  # fmt: skip
    assert result.claims[0].office_alone == ([] if denied else ["E1"])


OFFICES = ("domain:ssb.no", "domain:europa.eu")
POOL = (*OFFICES, "domain:a.org", "domain:b.org", "domain:ap.org", "domain:apnews.com",
        "domain:pravda-fr.com")  # fmt: skip


def random_case(rng: random.Random) -> tuple[Board, dict[str, frozenset[GateTag]], RunFacts]:
    """A random claims board with offices' records among its items, merges and text clusters."""
    kinds = {c: rng.choice(("number", "number", "event")) for c in ("C1", "C2")}
    evidence, tags = [], {}
    for n in range(1, rng.randint(2, 8)):
        origin, target = rng.choice((*POOL, *OFFICES)), rng.choice(("C1", "C2"))
        evidence.append(
            {"id": f"E{n}", "target": target,
             "direction": rng.choice(("supports", "supports", "supports", "contradicts")),
             "kind": "computed", "strength": rng.choice((1.0, 1.4, 1.5, 5.0, 10.0, 20.0)),
             "file": f"test/{n}.json", "file_sha256": f"{n:064x}", "cited_schema": "irr.test/1",
             "family": rng.choice(("test", "other")), "origin": origin, "why": "w"}
        )  # fmt: skip
        given = {rng.choice((GateTag.SOURCE_QUOTED,) * 4 + (GateTag.FACTCHECK_RATED,))}
        if origin in OFFICES and kinds[target] == "number" and rng.random() < 0.8:
            given = set(BOTH)
        tags[f"E{n}"] = frozenset(given)
    merges = []
    if rng.random() < 0.3:
        into, from_ = rng.sample(POOL, 2)
        merges = [{"into": into, "from": from_, "file": "test/1.json", "file_sha256": f"{1:064x}",
                   "pointer": "/result", "why": "w"}]  # fmt: skip
    url = f"https://{rng.choice((*POOL, *OFFICES)).removeprefix('domain:')}/a"
    board = Board.model_validate(
        {"mode": "claims", "run_id": "20260304T050607Z-c500f9e5", "revision": 1,
         "input": {"text": {"path": "input/text.txt", "sha256": "0" * 64}, "url": url,
                   "origin": domain_origin(url)},
         "claims": [{"id": c, "kind": k, "text": "t", "span": SPAN_NUMBER}
                    for c, k in kinds.items()],
         "evidence": evidence, "merges": merges}
    )  # fmt: skip
    clusters, parts = [], []
    if rng.random() < 0.4:
        origins = sorted(rng.sample(POOL, 2))
        made = {"file": "textmatch/t.json", "sha256": "a" * 64, "pointer": "/result/clusters/0"}
        clusters = [TextCluster(**made, origins=origins, input=rng.random() < 0.3)]
        if kept := [o for o in origins if network_origin(o) is None]:
            parts = [TextCluster(**made, origins=kept, input=False)]
    return board, tags, RunFacts(texts=TextFacts(clusters=clusters, contradicting=parts))


@pytest.mark.parametrize("seed", range(4))
def test_random_boards_hold_the_invariant(seed: int) -> None:
    """I33 and I4 against the same board without the tag: no origin more, no `CONTRADICTED` gained,
    lost or changed, no `high` that was not there; a claim changes from `UNVERIFIED` to `SUPPORTED`
    only, with T, an office's gate item and no gate item against it; a claim with one keeps its
    score. `rank` and the verdict score alike and the order of the items changes nothing."""
    rng = random.Random(seed)
    lifted = closed = 0
    for _ in range(400):
        board, tags, facts = random_case(rng)
        plain = {e: t - {GateTag.OFFICE_RECORD} for e, t in tags.items()}
        found = derive_verdict(board, tags, frozenset(), facts)
        base = derive_verdict(board, plain, frozenset(), facts)
        counts = claims_counts(board, tags, facts)
        assert found.scores == {k: s.score for k, s in counts.scores.items()}
        assert counts.origins == claims_counts(board, plain, facts).origins
        mixed = board.model_copy(
            update={"evidence": rng.sample(board.evidence, len(board.evidence))}
        )
        assert derive_verdict(mixed, tags, frozenset(), facts) == found
        assert set(claims_counts(mixed, tags, facts).office_alone) == set(counts.office_alone)
        networks = {u.item.id for u in counts.uncounted if u.reason == "network"}
        changed = set()
        for claim in board.claims:
            gates = [
                e for e in board.evidence
                if e.target == claim.id and e.strength >= 1.5 and e.id not in networks
            ]  # fmt: skip
            against = [e for e in gates if e.direction == "contradicts"]
            if against or claim.kind != "number":
                closed += 1
                assert found.scores[claim.id] == base.scores[claim.id]
                assert found.claims[claim.id] == base.claims[claim.id]
            if found.claims[claim.id] == base.claims[claim.id]:
                continue
            changed.add(claim.id)
            assert (base.claims[claim.id], found.claims[claim.id]) == ("UNVERIFIED", "SUPPORTED")
            assert found.scores[claim.id] >= math.log(10) - 1e-9
            assert [e for e in gates if GateTag.OFFICE_RECORD in tags[e.id]]
        assert changed == set(counts.office_alone)
        lifted += len(changed)
        if changed:
            assert found.confidence != "high" or found.verdict == "CONTRADICTED"
        if not changed or found.verdict == "CONTRADICTED":
            assert outcome(found) == outcome(base)
    assert lifted > 20
    assert closed > 100


# --- the three conditions of 2026-12-26 (11.5 "The comparison") ------------------------------

DATED = "1,950 people were evacuated from Riverton on 3 May 2026"
SENTENCE = "1,200 people were evacuated from Riverton"


def input_file(tmp_path: Path, text: str) -> tuple[str, str]:
    """Init flags for a run that checks `text` (the last `--text` counts)."""
    path = tmp_path / "checked.txt"
    path.write_text(text, encoding="utf-8")
    return "--text", str(path)


def test_a_number_that_looks_like_a_year_is_not_passed_over(tmp_path: Path, capsys: Capsys) -> None:
    """11.5 condition (1) ("the quote holds every figure of the claim's span") and LIMITATIONS ("a
    figure from 1900 to 2099 (read as a year)" gets "no such support"). The audit found that such a
    figure was left out of what the quote must hold: the claim says 1,950, the office's page 9,900,
    and the date they share supported the claim. The quote must hold it now (decided by the
    maintainer on 2026-12-26)."""
    run = Run(tmp_path, capsys, *input_file(tmp_path, f"{DATED}.\n"), span=DATED)
    text = RECORD.replace("1 200", "9 900")
    cite(run, OFFICE, text, "Statistics on evacuations. On 3 May 2026")
    assert run.tags() == [ONE]
    assert outcome(run.verdict()) == UNVERIFIED


@pytest.mark.parametrize(
    "query",
    [
        "amount=1,200.00",
        "amount=1.200,00",
        "amount=1%20200,00",
        "amount=0001200",
        "thousands=1&rest=200",
        "q=in+2026+1+200",
    ],
    ids=["cents", "european-cents", "space-and-cents", "leading-zeros", "two-parameters",
         "after-a-year"],
)  # fmt: skip
def test_a_requested_figure_in_another_spelling_is_the_requesters(
    query: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 condition (3) ("a figure that the page's addresses hold in a part the echo rule reads
    is the requester's"), however the address spells it. The audit found that a part was read as one
    joined figure or as single runs of digits, so `1,200.00` held 120000, 1, 200 and 00, never the
    1200 the calculator prints for it."""
    run = Run(tmp_path, capsys)
    text = "Inflation calculator. $1,200 in 2020 has the same buying power as $1,466 in 2026."
    cite(run, f"https://www.bls.gov/data/calculator.htm?{query}", text,
         "$1,200 in 2020 has the same buying power")  # fmt: skip
    assert run.tags() == [ONE]


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="stated limit (11.5 and LIMITATIONS, decided by the maintainer on 2026-12-26): fetch.py "
    "stores every gap inside a line as one space and a raised mark as a digit, so only a line "
    "break of a fetched page keeps two numbers apart",
)
@pytest.mark.parametrize(
    ("body", "quote", "said"),
    [
        ("<pre>Evacuated\nWeek 1\t200 residents</pre>", "Week 1 200 residents", SENTENCE),
        ("<pre>Evacuated\nWeek 1     200 residents</pre>", "Week 1 200 residents", SENTENCE),
        ("Evacuated: Week 1&nbsp;&nbsp;&nbsp;200 residents", "Week 1 200 residents", SENTENCE),
        ("Evacuated: a total of 120<sup>1</sup> residents", "a total of 1201 residents",
         "1,201 people were evacuated"),
    ],
    ids=["pre-tab", "pre-columns", "no-break-spaces", "raised-note"],
)  # fmt: skip
def test_a_gap_of_the_fetched_page_joins_no_digits(
    body: str, quote: str, said: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 condition (2) ("a line break, a tab or a wider gap than one space joins no digits") on a
    page as `fetch.py` reads it: the visible text (`.txt`) has every gap of a line as one
    space, those of a `<pre>` table too, and a raised note mark as a digit of its number, so the
    board never sees the gap: only a line break is kept."""
    run = Run(tmp_path, capsys, *input_file(tmp_path, f"{said}.\n"), span=said)
    run.quote(body=f"{body} by the register of residents", quote=quote)
    assert run.tags() == [ONE]


def test_a_number_with_a_fraction_is_not_its_whole_part() -> None:
    """11.5 condition (2) ("only whole ones count"; ADR-0015 section 8 keeps the fraction signs).
    The audit found that the 3 of "3\u00bd per cent" counted as the whole figure 3."""
    page = "The rate was 3\u00bd per cent of all residents."
    said = "The rate was 3 per cent."
    assert not holds_figures(page, "The rate was 3\u00bd per cent", said, said, [])
    assert holds_figures(page.replace("\u00bd", ""), "The rate was 3 per cent", said, said, [])


@pytest.mark.parametrize(
    ("page", "quote"),
    [
        ("In all 1,200.5 residents left.", "In all 1,200."),  # the edge is a full stop
        ("In all 1,200,000 residents left.", "In all 1,200,"),
        ("In all 1,200\u202f000 residents left.", "In all 1,200"),
        ("In all \uff11,\uff12\uff10\uff10,000 residents left.", "In all 1,200"),
        ("In all \u0661,\u0662\u0660\u0660.\u0665 left.", "In all \u0661,\u0662\u0660\u0660"),
        ("Stra\u00dfe \ufb03 \u0130 \u2026 in all 1,200,000 left. 1,200 is not here.",
         "stra\u00dfe ffi i\u0307 ... in all 1,200"),  # positions move under normalisation
        ("In all 1,\n200 residents left.", "In all 1, 200 residents"),
        ("In all 1\u2028200 residents left.", "In all 1 200 residents"),
        ("In all 1\x85200 residents left.", "In all 1 200 residents"),
        ("In all 1\u3000\u3000200 residents left.", "In all 1 200 residents"),
        ("In all 1\u2076 200 residents left.", "In all 1\u2076 200 residents"),
        ("In all 1,200 000 left. In all 1,200,5 left.", "In all 1,200"),  # cut at every place
        ("Of 1,2 and 1,200,000 left.", "Of 1,2 and 1,200"),  # a whole figure beside a cut one
    ],
)  # fmt: skip
def test_no_cut_or_broken_number_is_held(page: str, quote: str) -> None:
    """11.5 condition (2) under normalisation, other scripts and several places."""
    assert not holds_figures(page, quote, f"{SENTENCE}.", SENTENCE, [])


def test_figures_of_two_places_are_not_added_up() -> None:
    """11.5 condition (1): one place of the quote holds every figure of the span."""
    said = "1,200 people and 85 homes were hit"
    page = "In all 7 1,200 and 85 were hit. In all: 1,200 and 85 000 were hit."
    assert not holds_figures(page, "1,200 and 85", said, said, [])
    assert holds_figures(f"{page} Hit: 1,200 and 85.", "1,200 and 85", said, said, [])


@pytest.mark.parametrize(
    ("requested", "redirects", "final"),
    [
        ("https://ssb.no/go", ("https://www.ssb.no/s?q=1%C2%A0200", OFFICE), OFFICE),
        ("https://t.example.org/x?y=1200", (), OFFICE),
        ("https://www.ssb.no/x", (), f"{OFFICE}?q=%D9%A1%D9%A2%D9%A0%D9%A0"),
        ("https://www.ssb.no/x", (), f"{OFFICE}?q=12%E2%80%8B00"),
        ("https://www.ssb.no/x", (), f"{OFFICE}?1200"),
        ("https://www.ssb.no/x", (), f"{OFFICE};n=1200"),
        ("https://www.ssb.no/x", (), "https://www.ssb.no/en/SEARCH/a/1200"),
        ("https://www.ssb.no/x", (), f"{OFFICE}?a=b;c=1200"),
    ],
)  # fmt: skip
def test_a_figure_of_any_address_of_the_fetch_does_not_count(
    requested: str, redirects: tuple[str, ...], final: str, tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 condition (3) for every address and every part the echo rule reads."""
    run = Run(tmp_path, capsys)
    cite(run, final, requested_url=requested, redirects=redirects)
    assert run.tags() == [ONE]


def test_a_second_fetch_with_the_figure_in_its_address_counts_too(
    tmp_path: Path, capsys: Capsys
) -> None:
    """11.5 condition (3): one page text of two fetches, one of which asked for the figure."""
    run = Run(tmp_path, capsys)
    page, _ = record_fetch(run.run, OFFICE, RECORD)
    record_fetch(run.run, OFFICE, rel=page, requested_url="https://www.ssb.no/en/x?q=1200",
                 fetch_rel="fetch/second.json")  # fmt: skip
    ok(read_argv(run.run, page, QUOTE), capsys)
    assert run.tags() == [ONE]


@pytest.mark.parametrize("change", ["edited", "missing"])
def test_a_changed_input_text_gives_no_record(change: str, tmp_path: Path, capsys: Capsys) -> None:
    """11.5 condition (2) reads the checked text as recorded: with the file changed or gone there is
    no tag and no verdict."""
    run = Run(tmp_path, capsys)
    run.quote()
    path = run.run.path / "input" / "text.txt"
    path.chmod(0o644)
    if change == "missing":
        path.unlink()
    else:
        path.write_text(f"{path.read_text(encoding='utf-8')} More.\n", encoding="utf-8")
    assert {"INPUT_CHANGED", "GATES_CHANGED"} <= set(issue_codes(run.run, capsys))
    code, _, _ = cli(["verdict", "--run", str(run.run.path)], capsys)
    assert code != 0


# --- the lines and the hints -----------------------------------------------------------------


@pytest.mark.parametrize("seed", range(3))
def test_every_note_has_one_hint_and_every_line_is_true(seed: int) -> None:
    """The hint table's own rule (one row per form of note), and 11.6 ("as its one source when no
    other item with weight supports it, else that the evidence is not enough without it"), on
    random boards, some with an uncompared page."""
    rng = random.Random(seed)
    lines = {True: 0, False: 0}
    for _ in range(300):
        board, tags, facts = random_case(rng)
        if rng.random() < 0.3:
            item = rng.choice(board.evidence)
            page = PageRef(path="pages/x.txt", sha256="b" * 64)
            texts = facts.texts.model_copy(
                update={"item_pages": [ItemPage(evidence=item.id, page=page)]}
            )
            facts = RunFacts(texts=texts)
        for note in derive_verdict(board, tags, frozenset(), facts).notes:
            if note.startswith(("missing: ", "open: ")):
                rows = [p for p, _ in CLAIMS_MISSING_HINTS if re.search(p, note)]
                assert len(rows) == 1, (note, rows)
        counts = claims_counts(board, tags, facts)
        for cid, alone in counts.office_alone.items():
            counted = {
                e.origin for e in board.evidence
                if e.target == cid and e.direction == "supports" and e.id not in counts.weightless
                and e.strength > 1
            }  # fmt: skip
            lines[alone.sole] += 1
            assert alone.sole == (len(counted) == 1), (cid, counted, alone)
    assert min(lines.values()) > 3
