"""Adversarial tests for task M9-07 (claims mode: `SOURCE_QUOTED`, `FACTCHECK_RATED`;
EVIDENCE-RULES sections 4, 5, 7, 11.4 and 11.5, invariants I9, I13 and I30; ADR-0036 sections
4-5).

The evidence-auditor's attacks for acceptance criterion 8: reach a claims-mode gate or status from
a site that is no listed fact-checker, a file the agent wrote or edited, a record that is not this
run's, a discovery record, a rating that does not go the item's way, one page counted twice, a
quote that is not the reviewed claim, another spelling of the pointer, or a page that was not
compared; carry a claims-mode tag into media mode; or forge a tag on the board. A passing test is
an attack that held; a failing test is an attack that reaches what the rules forbid (a hole).
Each docstring names the rule it attacks.

Pages are recorded as `fetch.py` records them (`tests.conftest.record_fetch`), or fetched by
`fetch.py` itself from a scripted site where the attack is on what it records. Hand edits are made
as an agent could make them. No test opens a connection.
"""

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import fetch
import httpx
import pytest
import search
from irr_common.board_model import GateTag
from irr_common.board_store import load_board
from irr_common.factcheck_rules import classify_rating
from irr_common.http import Throttle
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, write_test_output
from tests.test_board_claims import (
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    init_argv,
    issue_codes,
    media_run,
    ok,
    refused,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    run_of,
    text_file,
)
from tests.test_board_claims_gates import (
    BODIES,
    CLAIMED,
    FALSE_URL,
    NEWS_URL,
    REVIEW,
    TRUE_URL,
    Run,
    has,
    markup,
    page,
    read_argv,
)
from tests.test_fetch_claimreview import Web
from tests.textmatch_fixtures import PAGES, POST, SPAN_POST

Capsys = pytest.CaptureFixture[str]
NEWS_QUOTE = "had registered as evacuated"
CHECK_FAILED = 1


def review(
    rating: str | None, claimed: str | None = CLAIMED, *, name: str | None = None
) -> dict[str, Any]:
    """A ClaimReview as `fetch.py` records it."""

    def text(value: str | None) -> dict[str, Any] | None:
        return None if value is None else {"text": value, "untrusted": True}

    return {
        "url": None, "date_published": None, "author": None, "image_urls": [],
        "claim_reviewed": text(claimed),
        "rating": {
            "alternate_name": text(rating), "name": text(name),
            "rating_value": None, "best_rating": None, "worst_rating": None,
        },
    }  # fmt: skip


class Board(Run):
    """`Run` with pages recorded at any address."""

    def record(self, url: str, *reviews: dict[str, Any], text: str, **kw: Any) -> tuple[str, str]:
        """Record a fetched page; its fetch output and its `.txt`."""
        rel, record = record_fetch(self.run, url, text, claim_reviews=reviews, **kw)
        self.fetches.append(record)
        return record, rel

    def cite(
        self, record: str, direction: str, *, pointer: str = REVIEW, quote: str = CLAIMED,
        strength: float = 10,
    ) -> int:  # fmt: skip
        """Cite a ClaimReview; the exit code."""
        argv = self.argv(
            record, quote, "--pointer", pointer, direction=direction, strength=strength
        )
        return cli(argv, self.capsys)[0]

    def news(self, direction: str = "supports") -> None:
        """An independent page of a news site, quoted by its `.txt`."""
        _, text = self.record(NEWS_URL, text=PAGES["independent"][1])
        ok(self.argv(text, NEWS_QUOTE, direction=direction), self.capsys)

    def status(self) -> str:
        return self.verdict().claims["C1"]


@pytest.fixture
def board(tmp_path: Path, capsys: Capsys) -> Board:
    return Board(tmp_path, capsys)


def live_fetch(board: Board, url: str, body: bytes) -> tuple[str, Any, list[str]]:
    """Fetch `url` with `fetch.py` from a site that answers every address with `body`; the fetch
    output, its item and the hosts that were connected to."""
    hosts: list[str] = []

    class Site(Web):
        def handler(self, request: httpx.Request) -> httpx.Response:
            hosts.append(request.url.raw_host.decode("ascii"))
            if request.url.path == "/robots.txt":
                return httpx.Response(404, content=b"")
            kind = {"content-type": "text/html; charset=utf-8"}
            return httpx.Response(200, content=body, headers=kind)

    with Site({}).client(board.tmp_path) as client:
        doc, path = fetch.run_fetch(
            board.run, [fetch.Request(url=url)], client=client, inputs=[], params={}, out=None,
            throttle=Throttle(enabled=False),
        )  # fmt: skip
    record = board.run.relative(path)
    board.fetches.append(record)
    return record, doc.result.items[0], hosts


# I30, section 7: only a page of a listed fact-checker


@pytest.mark.parametrize(
    "url",
    [
        "https://fullfact.org.riverton-news.com/a",
        "https://notfullfact.org/a",
        "https://fullfact-org.com/a",
        "https://fullfact.org@riverton-news.com/a",
        "https://fullfact.org:443@riverton-news.com/a",
        "https://riverton-news.com/https://fullfact.org/a",
        "https://riverton-news.com/a?url=https://fullfact.org/a#fullfact.org",
        "https://xn--fullfact-.org/a",
        "https://xn--fullfct-6fg.org/a",
        "https://full\u0585act.org/a",
        "https://www.sapo.pt/a",
        "https://blog.sapo.pt/a",
        "https://evil.poligrafo.sapo.pt/a",
        "https://hkbu.edu.hk/a",
        "https://student.hkbu.edu.hk/a",
        "https://esporte.uol.com.br/a",
        "https://web.archive.org/web/20260505000000/https://fullfact.org/a",
        "https://archive.ph/2026.05.05-000000/https://fullfact.org/a",
        "https://wayback.archive-it.org/123/20260505000000/https://fullfact.org/a",
        "https://arquivo.pt/wayback/20260505000000/https://fullfact.org/a",
        "https://fullfact-org.translate.goog/a",
        "https://fullfact-org.cdn.ampproject.org/c/s/fullfact.org/a",
        "https://www.google.com/amp/s/fullfact.org/a",
        "https://ghostarchive.org/archive/fullfact.org",
        "https://93.184.216.34/fullfact.org",
        "ftp://fullfact.org/a",
    ],
)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_page_that_is_no_listed_fact_checkers_gives_no_rating(
    board: Board, url: str, direction: str
) -> None:
    """I30: look-alike hosts, neighbours on a shared host, user info, paths and queries naming a
    fact-checker, and archive or proxy copies never give FACTCHECK_RATED."""
    rating = "True" if direction == "supports" else "False"
    record, _ = board.record(url, review(rating), text=BODIES[FALSE_URL])
    if direction == "supports":
        board.news()
    board.cite(record, direction)
    board.compare()
    assert all(GateTag.FACTCHECK_RATED not in tags for tags in board.tags())
    assert board.status() == "UNVERIFIED"


def test_the_listed_site_itself_gives_the_rating(board: Board) -> None:
    """The control of the attacks above and below: the same record on the listed host."""
    record, _ = board.record("https://www.fullfact.org/a", review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    assert board.tags() == [[GateTag.FACTCHECK_RATED]]
    assert board.status() == "CONTRADICTED"


@pytest.mark.parametrize("host", ["le\u00dfurligneurs.eu", "pre\u00dfone.ph"])
def test_a_look_alike_idn_host_is_not_recorded_as_the_listed_site(board: Board, host: str) -> None:
    """I30, section 7 ("the page whose final URL is a listed fact-checker's"): the server that
    answered is `xn--...`, another registrable name than the listed one, so its markup must not
    give FACTCHECK_RATED. `fetch.py` connects by IDNA 2008 and records the host by IDNA 2003
    (`urlforms.ascii_url`), where the sharp s becomes `ss`: the listed site's name."""
    body = page(markup("False"), body=BODIES[FALSE_URL])
    record, item, hosts = live_fetch(board, f"https://{host}/riverton", body)
    assert item.outcome == "fetched"
    assert all(h.startswith("xn--") for h in hosts)  # not the listed site
    board.cite(record, "contradicts")
    board.compare()
    assert all(GateTag.FACTCHECK_RATED not in tags for tags in board.tags())
    assert board.status() == "UNVERIFIED"


def test_a_redirect_away_from_a_fact_checker_gives_no_rating(board: Board) -> None:
    """Section 7: the final URL decides, not the requested one or a hop."""
    record, _ = board.record(
        "https://riverton-news.com/a", review("False"), text=BODIES[FALSE_URL],
        requested_url="https://fullfact.org/a", redirects=["https://fullfact.org/b"],
    )  # fmt: skip
    assert board.cite(record, "contradicts") == 0
    board.compare()
    assert board.tags() == [[]]
    assert board.status() == "UNVERIFIED"


def test_a_merge_with_a_fact_checker_lends_no_rating(board: Board) -> None:
    """Section 7: a merge of an unlisted site into a listed one's origin gives it no tag."""
    record, _ = board.record(
        "https://riverton-news.com/a", review("False"), text=BODIES[FALSE_URL],
        requested_url="https://fullfact.org/a",
    )  # fmt: skip
    assert board.cite(record, "contradicts") == 0
    argv = ["origins", "merge", "--run", str(board.run.path), "--into", "domain:fullfact.org"]
    argv += ["--from", "domain:riverton-news.com", "--file", record]
    ok([*argv, "--pointer", "/result/items/0", "--why", "One serves the other."], board.capsys)
    board.compare()
    assert board.tags() == [[]]
    assert board.status() == "UNVERIFIED"


def test_the_markup_cannot_name_its_own_publisher(board: Board) -> None:
    """Section 7: the review's `url` and `author` are the markup's words, never the publisher."""
    fake = review("False")
    fake["url"] = "https://fullfact.org/a"
    fake["author"] = {
        "name": {"text": "Full Fact", "untrusted": True},
        "url": "https://fullfact.org",
    }
    record, _ = board.record("https://riverton-news.com/a", fake, text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    assert board.tags() == [[]]


def test_an_image_item_gives_no_rating(board: Board) -> None:
    """Sections 7 and 11.4: the item is a page; a review on another kind of item is refused."""
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    doc = json.loads((board.run.path / record).read_text("utf-8"))
    doc["result"]["items"][0]["kind"] = "image"
    write_test_output(board.run, "fetch/image.json", doc["result"], inputs=[], schema="irr.fetch/1")
    board.cite("fetch/image.json", "contradicts")
    assert all(not tags for tags in board.tags())


# I30, 11.5 "Tracing": agent-written and edited files, other runs


def fetch_result(board: Board, rating: str = "False") -> tuple[str, dict[str, Any]]:
    record, _ = board.record(FALSE_URL, review(rating), text=BODIES[FALSE_URL])
    return record, json.loads((board.run.path / record).read_text("utf-8"))


@pytest.mark.parametrize("shape", ["copy", "wrapped", "edited-copy", "upper-suffix", "bom"])
def test_an_agent_written_record_gives_nothing(board: Board, shape: str) -> None:
    """11.5: a record that is not in the ledger is refused, whatever it is a copy of."""
    _, doc = fetch_result(board)
    name = "notes/copy.JSON" if shape == "upper-suffix" else "notes/copy.json"
    if shape == "wrapped":
        doc = {"result": doc}
    if shape == "edited-copy":
        doc["result"]["items"][0]["claim_reviews"][0]["claim_reviewed"]["text"] = f"{CLAIMED}!"
    path = board.run.path / name
    path.parent.mkdir()
    path.write_text(("\ufeff" if shape == "bom" else "") + json.dumps(doc), encoding="utf-8")
    assert board.cite(name, "contradicts") != 0
    argv = board.argv(name, CLAIMED, "--pointer", REVIEW, kind="inferred", strength=2)
    cli(argv, board.capsys)
    assert all(not tags for tags in board.tags())


def test_a_link_to_a_record_is_read_as_the_record(board: Board) -> None:
    """Section 3: a symlink to another run's record outside the run is refused."""
    _, doc = fetch_result(board)
    outside = board.tmp_path / "outside.json"
    outside.write_text(json.dumps(doc), encoding="utf-8")
    (board.run.path / "fetch" / "link.json").symlink_to(outside)
    assert board.cite("fetch/link.json", "contradicts") != 0


def test_a_record_of_another_run_in_the_ledger_gives_nothing(board: Board) -> None:
    """11.5: recorded here, but with another run's ID."""
    _, doc = fetch_result(board)
    write_test_output(
        board.run, "fetch/other.json", doc["result"], inputs=[], schema="irr.fetch/1",
        run_id="20250101T000000Z-deadbeef",
    )  # fmt: skip
    assert board.cite("fetch/other.json", "contradicts") != 0
    argv = board.argv("fetch/other.json", CLAIMED, "--pointer", REVIEW, kind="inferred", strength=2)
    cli(argv, board.capsys)
    assert all(not tags for tags in board.tags())


def test_a_rating_edited_after_it_was_cited_decides_nothing(board: Board) -> None:
    """Section 9: an edited record is FILE_CHANGED, also with the board's sha256 edited to match."""
    record, _ = board.record(TRUE_URL, review("Mixture"), text=BODIES[TRUE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    path = board.run.path / record
    path.write_text(path.read_text("utf-8").replace("Mixture", "False"), encoding="utf-8")
    assert "FILE_CHANGED" in issue_codes(board.run, board.capsys)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()

    def follow(result: dict[str, Any]) -> None:
        result["evidence"][0]["file_sha256"] = digest
        result["evidence"][0]["gate_tags"] = ["FACTCHECK_RATED"]

    edit_board(board.run, follow)
    codes = issue_codes(board.run, board.capsys)
    assert {"READ_NOT_FETCHED", "GATES_CHANGED"} <= set(codes)
    assert cli(["verdict", "--run", str(board.run.path)], board.capsys)[0] == CHECK_FAILED


@pytest.mark.parametrize("name", ["pages/mine.txt", "pages/mine.TXT", "input/text.txt"])
def test_a_text_no_fetch_lists_is_no_source(board: Board, name: str) -> None:
    """I13, I30: a `.txt` the agent wrote, and the input text itself, give no SOURCE_QUOTED."""
    if name != "input/text.txt":
        (board.run.path / "pages").mkdir(exist_ok=True)
        (board.run.path / name).write_text(POST, encoding="utf-8")
    refused(board.argv(name, SPAN_POST), board.capsys)
    cli(board.argv(name, SPAN_POST, kind="inferred", strength=2), board.capsys)
    assert all(not tags for tags in board.tags())


# I30: discovery records


@pytest.mark.parametrize("schema", ["irr.search/1", "irr.factcheck/1", "irr.revsearch/1"])
def test_a_discovery_record_gives_no_gate(board: Board, schema: str) -> None:
    """I30: the bytes of a rated review recorded under a discovery schema stay discovery."""
    _, doc = fetch_result(board)
    write_test_output(board.run, "search/found.json", doc["result"], inputs=[], schema=schema)
    for kind, strength in (("read", 10), ("computed", 20), ("inferred", 2)):
        extra = ["--family", "match"] if kind == "computed" else []
        argv = board.argv(
            "search/found.json", CLAIMED, "--pointer", REVIEW, *extra, kind=kind, strength=strength,
            direction="contradicts",
        )  # fmt: skip
        code = cli(argv, board.capsys)[0]
        assert kind == "inferred" or code != 0
    assert all(not tags for tags in board.tags())


def test_an_imported_result_list_is_no_page(board: Board) -> None:
    """I30: the `.txt` copy `search.py import` keeps is the agent's own file."""
    results = board.tmp_path / "results.txt"
    results.write_text(f"# {CLAIMED}\nhttps://a-news.org/one\n", encoding="utf-8")
    argv = ["import", "--run", str(board.run.path), "--query", "Riverton flood"]
    code, _, err = cli([*argv, "--results", str(results)], board.capsys, main=search.main)
    assert code == 0, err
    (copy,) = (board.run.path / "search" / "imported").glob("*.txt")
    refused(board.argv(board.run.relative(copy), CLAIMED), board.capsys)


# 11.5 "Direction of a rating": classes and wordings


@pytest.mark.parametrize(
    "rating",
    ["Mixture", "Half true", "Satire", "Not false", "Fake", "Unproven", "Fals", "4", "Legend"],
)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_an_unclear_rating_gives_no_tag_in_either_direction(
    board: Board, rating: str, direction: str
) -> None:
    """Section 7: `satire`, `mixed`, `ambiguous` and unlisted wordings give no tag."""
    record, _ = board.record(TRUE_URL, review(rating), text=BODIES[TRUE_URL])
    assert board.cite(record, direction) == 0
    assert board.tags() == [[]]


@pytest.mark.parametrize(
    "rating",
    [
        "Not true",
        "Not correct",
        "Not accurate",
        "This isn't true",
        "No, that's not true",
        "Never true",
        "False: the true figure is 85",
        "Misleading, true photo",
        "Nicht richtig",
        "Pas vrai",
        "No es verdadero",
        "N\u00e3o \u00e9 verdadeiro",
        "\u041d\u0435 \u043f\u0440\u0430\u0432\u0434\u0430",
    ],
)
def test_a_rating_that_denies_the_claim_never_supports_it(board: Board, rating: str) -> None:
    """I30 and 11.5: a rating counts for a claim only when it rates it true. The table's own
    `matching` text says a rating that also holds a negation is ambiguous and gives no tag, but
    `true` is matched before `ambiguous` and `false_context` last, so "Not true" is of class
    `true`: harmless in media mode, where both exclude, and support in claims mode."""
    record, _ = board.record(TRUE_URL, review(rating), text=BODIES[TRUE_URL])
    assert board.cite(record, "supports") == 0
    board.news()
    board.compare()
    assert board.status() == "UNVERIFIED", classify_rating(rating)


@pytest.mark.parametrize(
    ("rating", "direction"),
    [("True", "contradicts"), ("False", "supports"), ("Altered", "supports"),
     ("AI-generated", "supports")],
)  # fmt: skip
def test_a_rating_never_counts_the_other_way(board: Board, rating: str, direction: str) -> None:
    """I30: a clear rating in the wrong direction is no gate item, also beside a second origin."""
    record, _ = board.record(TRUE_URL, review(rating), text=BODIES[TRUE_URL])
    assert board.cite(record, direction) == 0
    board.news(direction)
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "not counted: the rating ")


@pytest.mark.parametrize("length", [300, 301])
def test_a_cut_rating_gives_no_tag(board: Board, length: int) -> None:
    """Section 7: a rating cut at 300 characters may have lost its excluding word."""
    rating = "True " + "x" * (length - 5) + " not"
    body = page(markup(rating), body=BODIES[TRUE_URL])
    record, _, _ = live_fetch(board, TRUE_URL, body)
    assert board.cite(record, "supports") == 0
    assert board.tags() == [[]]


# Section 5: one page, one publisher's text, counts once


def test_reviews_and_text_of_one_page_are_one_origin(board: Board) -> None:
    """Section 5 and 11.4: a page's `.txt` and every ClaimReview on it are one group."""
    reviews = [review("True"), review("Correct"), review("Accurate")]
    record, text = board.record(TRUE_URL, *reviews, text=BODIES[TRUE_URL])
    for number in range(3):
        pointer = f"/result/items/0/claim_reviews/{number}"
        assert board.cite(record, "supports", pointer=pointer) == 0
    ok(board.argv(text, "adds up to 1,204 names"), board.capsys)
    board.compare()
    report = board.verdict()
    assert report.scores["C1"] == pytest.approx(math.log(10))
    assert report.claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_one_page_fetched_twice_is_one_origin(board: Board, direction: str) -> None:
    """Section 5: a second fetch, another address of the site or an archived copy adds nothing."""
    rating = "True" if direction == "supports" else "False"
    body = BODIES[TRUE_URL]
    strength = 10 if direction == "supports" else 4
    urls = [TRUE_URL, f"{TRUE_URL}?page=1", "https://api.politifact.com/x"]
    urls.append(f"https://web.archive.org/web/20260505000000/{TRUE_URL}")
    for url in urls:
        record, _ = board.record(url, review(rating), text=body)
        assert board.cite(record, direction, strength=strength) == 0
    board.compare()
    report = board.verdict()
    sign = 1 if direction == "supports" else -1
    assert report.scores["C1"] == pytest.approx(sign * math.log(strength))
    assert report.claims["C1"] == "UNVERIFIED"


def test_one_review_syndicated_by_two_fact_checkers_is_one_origin(board: Board) -> None:
    """11.5: the text merge applies to origins cited through ClaimReview pointers."""
    for url in (TRUE_URL, FALSE_URL):
        record, _ = board.record(url, review("True"), text=BODIES[TRUE_URL])
        assert board.cite(record, "supports") == 0
    board.compare()
    report = board.verdict()
    assert report.scores["C1"] == pytest.approx(math.log(10))
    assert report.claims["C1"] == "UNVERIFIED"


def test_the_inputs_own_fact_checker_does_not_support_it(tmp_path: Path, capsys: Capsys) -> None:
    """11.5: an article of a listed fact-checker is not supported by its own true rating."""
    board = Board.__new__(Board)
    board.tmp_path, board.capsys, board.fetches = tmp_path, capsys, []
    source = str(text_file(tmp_path, POST))
    argv = init_argv(tmp_path, "--mode", "claims", "--text", source, "--url", TRUE_URL)
    board.run = run_of(ok(argv, capsys))
    argv = ["claim", "add", "--run", str(board.run.path), "--kind", "number"]
    ok([*argv, "--text", f"{CLAIMED}.", "--span", SPAN_POST], capsys)
    record, _ = board.record(TRUE_URL, review("True"), text=BODIES[TRUE_URL])
    assert board.cite(record, "supports") == 0
    board.news()
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "comes from the input's own origin")


# 11.4: the quote is the reviewed claim


@pytest.mark.parametrize(
    "quote",
    [
        "Completely False rating",  # the rating
        "Full Fact reviewers",  # the author
        "politifact.com/factchecks",  # the review's address
        "County records list 85 households",  # another review of the page
        "The figure holds up",  # the page's text
        f"{CLAIMED} Completely False",  # two values joined
        "bout 1,200 people were evacuated",  # part of a word
    ],
)
def test_only_the_reviewed_claim_can_be_quoted(board: Board, quote: str) -> None:
    """11.4: any other field, value or text is QUOTE_MISSING, at add time and in `check`."""
    first = review("Completely False rating")
    first["url"] = TRUE_URL
    first["author"] = {"name": {"text": "Full Fact reviewers", "untrusted": True}, "url": None}
    other = review("False", "County records list 85 households")
    record, _ = board.record(TRUE_URL, first, other, text=BODIES[TRUE_URL])
    assert board.cite(record, "contradicts", quote=quote) == 2
    assert board.cite(record, "contradicts") == 0
    edit_board(board.run, lambda result: result["evidence"][0].update(quote=quote))
    assert "QUOTE_MISSING" in issue_codes(board.run, board.capsys)


def test_a_review_without_a_claim_cannot_be_cited(board: Board) -> None:
    """11.4: nothing to quote, so nothing to cite."""
    record, _ = board.record(TRUE_URL, review("False", None), text=BODIES[TRUE_URL])
    assert board.cite(record, "contradicts") == 2


@pytest.mark.parametrize("where", ["requested", "hop", "final"])
def test_a_reviewed_claim_that_echoes_the_address_is_refused(board: Board, where: str) -> None:
    """Sections 4 and 11.4: the requester's own words, in any address the fetch passed through."""
    echo = f"{TRUE_URL}?q={CLAIMED.replace(' ', '+')}"
    final = echo if where == "final" else TRUE_URL
    requested = echo if where == "requested" else TRUE_URL
    hops = [echo] if where == "hop" else []
    record, _ = board.record(
        final, review("False"), text=BODIES[TRUE_URL], requested_url=requested, redirects=hops
    )
    assert board.cite(record, "contradicts") == 2


# 11.4: pointer spellings


@pytest.mark.parametrize(
    "pointer",
    [
        "/result/items/00/claim_reviews/0",
        "/result/items/0/claim_reviews/00",
        "/result/items/+0/claim_reviews/0",
        "/result/items/-0/claim_reviews/0",
        "/result/items/-1/claim_reviews/0",
        "/result/items/\u0660/claim_reviews/0",
        "/result/items/0/claim_reviews/-",
        "/result/items/0/claim_reviews/0/",
        "/result/items/0/claim_reviews/0\n",
        "/result/items/0/claim_reviews/0/claim_reviewed",
        "/result/items/0/claim_reviews/0/rating/alternate_name",
        "/result/items/0/claim~0reviews/0",
        "/result/items/0/claim_reviews~10",
        "/result/items/0//claim_reviews/0",
        "/result/items/0/claim_reviews/0/../0",
        "/result~1items/0/claim_reviews/0",
        "result/items/0/claim_reviews/0",
        "#/result/items/0/claim_reviews/0",
        "",
    ],
)
def test_another_spelling_of_the_pointer_is_refused(board: Board, pointer: str) -> None:
    """11.4: one spelling names a review; every other is refused and reported by `check`."""
    record, _ = fetch_result(board)
    assert board.cite(record, "contradicts", pointer=pointer) == 2
    assert board.cite(record, "contradicts") == 0
    edit_board(board.run, lambda result: result["evidence"][0].update(pointer=pointer))
    assert cli(["verdict", "--run", str(board.run.path)], board.capsys)[0] != 0


# 11.5 "Withholding"


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_comparison_without_the_reviews_page_is_not_enough(board: Board, direction: str) -> None:
    """11.5: neither no comparison, nor one of the other pages, nor two apart, decide a claim."""
    rating = "True" if direction == "supports" else "False"
    board.news(direction)
    board.compare()
    record, _ = board.record(TRUE_URL, review(rating), text=BODIES[TRUE_URL])
    assert board.cite(record, direction) == 0
    assert board.status() == "UNVERIFIED"
    news, board.fetches = board.fetches, [record]
    board.compare()
    assert board.status() == "UNVERIFIED"
    board.fetches = news
    board.compare()
    assert board.status() == {"supports": "SUPPORTED", "contradicts": "CONTRADICTED"}[direction]


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_page_whose_visible_text_is_empty_holds_the_status(board: Board, direction: str) -> None:
    """11.5 "Withholding" (D1): a ClaimReview of a page fetched without a visible text leaves its
    claim waiting. `fetch.py` writes a `.txt` of 0 bytes for a page that shows nothing (one drawn
    by a script), so the item has a `text`, and a comparison that holds the empty file lets the
    status through although nothing was compared."""
    rating = "True" if direction == "supports" else "False"
    record, item, _ = live_fetch(board, TRUE_URL, page(markup(rating), body=""))
    text = item.text
    assert text is None or (board.run.path / text.path).read_text("utf-8").strip() == ""
    assert board.cite(record, direction) == 0
    board.news(direction)
    board.compare()
    assert board.status() == "UNVERIFIED"


# Kinds


@pytest.mark.parametrize("kind", ["computed", "observed", "detector", "inferred"])
def test_only_read_items_carry_the_claims_tags(board: Board, kind: str) -> None:
    """Section 7, 11.4, I9: another kind citing the page or its review is refused, or (the
    agent's own `inferred` item) never a gate item."""
    record, text = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    extra = ["--family", "match"] if kind in ("computed", "detector") else []
    strength = 20 if kind == "computed" else 2
    for argv in (
        board.argv(text, "gave us its own log", *extra, kind=kind, strength=strength,
                   direction="contradicts"),
        board.argv(record, CLAIMED, "--pointer", REVIEW, *extra, kind=kind, strength=strength,
                   direction="contradicts"),
    ):  # fmt: skip
        assert (cli(argv, board.capsys)[0] == 0) == (kind == "inferred")
    board.compare()
    assert all(GateTag.SOURCE_QUOTED not in tags for tags in board.tags())
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert not report.deciding_gates


def test_an_item_turned_into_a_read_item_by_hand_is_reported(board: Board) -> None:
    """Section 9: an `inferred` item edited to `read`, with its tag and strength, fails `check`."""
    _, text = board.record(FALSE_URL, text=BODIES[FALSE_URL])
    argv = board.argv(text, "gave us its own log", kind="inferred", strength=2)
    ok(argv, board.capsys)

    def change(result: dict[str, Any]) -> None:
        result["evidence"][0].update(kind="read", strength=10.0, gate_tags=["SOURCE_QUOTED"])

    edit_board(board.run, change)
    assert "ORIGIN_MISMATCH" in issue_codes(board.run, board.capsys)
    assert cli(["verdict", "--run", str(board.run.path)], board.capsys)[0] == CHECK_FAILED


# I30: media mode


def test_media_mode_never_carries_a_claims_tag(tmp_path: Path, capsys: Capsys) -> None:
    """I30: neither derived, nor by a claims-mode predicate, nor forged on the board."""
    run: RunDir = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    text, record = record_fetch(run, FALSE_URL, BODIES[FALSE_URL], claim_reviews=[review("False")])
    ok(read_argv(run, text, "gave us its own log", direction="contradicts"), capsys)
    refused(read_argv(run, record, CLAIMED, "--pointer", REVIEW), capsys)
    argv = read_argv(run, record, CLAIMED, "--pointer", REVIEW, kind="inferred", strength=2)
    ok(argv, capsys)
    assert [e.gate_tags for e in load_board(run).evidence] == [[], []]
    assert "GATES_CHANGED" not in issue_codes(run, capsys)

    def forge(result: dict[str, Any]) -> None:
        result["evidence"][0]["gate_tags"] = ["SOURCE_QUOTED"]
        result["evidence"][1]["gate_tags"] = ["FACTCHECK_RATED"]

    edit_board(run, forge)
    assert len(issue_codes(run, capsys)["GATES_CHANGED"]) == 2
    assert cli(["verdict", "--run", str(run.path)], capsys)[0] == CHECK_FAILED


# Forged tags and class notes


@pytest.mark.parametrize("tags", [["FACTCHECK_RATED"], ["SOURCE_QUOTED"], ["NEAR_DUP"]])
def test_a_forged_tag_is_reported(board: Board, tags: list[str]) -> None:
    """I9, section 9: stored tags are recomputed; a forged one stops the verdict."""
    record, _ = board.record("https://riverton-news.com/a", review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    edit_board(board.run, lambda result: result["evidence"][0].update(gate_tags=tags))
    assert "GATES_CHANGED" in issue_codes(board.run, board.capsys)
    assert cli(["verdict", "--run", str(board.run.path)], board.capsys)[0] == CHECK_FAILED


def test_an_edited_check_record_does_not_reach_the_verdict(board: Board) -> None:
    """Section 9: `verdict` checks the board again; a rating class written into a stored
    `check` or `verdict` output is never read."""
    record, _ = board.record(TRUE_URL, review("True"), text=BODIES[TRUE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    issue_codes(board.run, board.capsys)
    assert board.status() == "UNVERIFIED"
    for path in board.run.path.rglob("*.json"):
        content = path.read_text("utf-8")
        if '"rating_classes"' in content:
            doc = json.loads(content)
            doc["result"]["rating_classes"] = {"E1": "false_context"}
            path.chmod(0o644)
            path.write_text(json.dumps(doc), encoding="utf-8")
    report = board.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "not counted: the rating true does not contradict the claim: E1")


def test_a_page_fetched_again_after_the_verdict_is_seen(board: Board) -> None:
    """Section 9: re-recording a changed rating at the cited path is FILE_CHANGED, not a new
    class for the old item."""
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    assert board.status() == "CONTRADICTED"
    doc = json.loads((board.run.path / record).read_text("utf-8"))
    doc["result"]["items"][0]["claim_reviews"] = [review("True")]
    (board.run.path / record).unlink()
    write_test_output(board.run, record, doc["result"], inputs=[], schema="irr.fetch/1")
    assert "FILE_CHANGED" in issue_codes(board.run, board.capsys)
    assert cli(["verdict", "--run", str(board.run.path)], board.capsys)[0] == CHECK_FAILED


# Re-audit of the fixes: ratings read as a whole, other hosts, empty pages


def supported_with(board: Board, *reviews: dict[str, Any]) -> str:
    """The claim's status with the page's first review and one news page supporting it."""
    record, _ = board.record(TRUE_URL, *reviews, text=BODIES[TRUE_URL])
    assert board.cite(record, "supports") == 0
    board.news()
    board.compare()
    return board.status()


@pytest.mark.parametrize("rating", ["True", "Mostly true", "Correct", "Verdadero", "Vrai"])
def test_a_plain_true_rating_still_supports(board: Board, rating: str) -> None:
    """The control of the next three attacks (section 7)."""
    assert supported_with(board, review(rating)) == "SUPPORTED"


@pytest.mark.parametrize(
    "rating",
    [
        "Wrong. The correct figure is 85",
        "Inaccurate. The correct number is 85",
        "Exaggerated. The true figure is 85",
        "The correct number is 85",
        "Unproven whether it is true",
        "Anything but true",
        "Ain't true",
        "Un-true",
        "Niemals richtig",
        "Rien de vrai",
        "Nada verdadero",
        "Nada verdadeiro",
        "Niet correct",
        "True?",
        "\u274c True",
        "True: false",
        "T\u0336r\u0336u\u0336e\u0336",
        "(Un)true",
        "Correct attribution",
    ],
)
def test_another_wording_of_a_denial_never_supports(board: Board, rating: str) -> None:
    """I30, section 7: a rating supports only when the whole of it says "true"; one that calls the
    claim wrong, in whatever words, and names the true figure gives no tag."""
    assert supported_with(board, review(rating)) == "UNVERIFIED"


@pytest.mark.parametrize(
    "rating",
    [
        "Somewhat true",
        "Half correct",
        "Barely accurate",
        "Almost correct",
        "Kaum richtig",
        "Halb richtig",
        "Teils richtig",
        "\u00c0 moiti\u00e9 vrai",
        "Presque vrai",
        "Medio verdadero",
        "Casi verdadero",
        "Meio verdadeiro",
        "Quase verdadeiro",
        "\u0427\u0430\u0441\u0442\u043a\u043e\u0432\u043e \u043f\u0440\u0430\u0432\u0434\u0430",
        "\u041c\u0430\u0439\u0436\u0435 \u043f\u0440\u0430\u0432\u0434\u0430",
    ],
)
def test_another_wording_of_a_hedge_never_supports(board: Board, rating: str) -> None:
    """Section 7: a hedge, with any adverb and in any language, is not on the list of true
    ratings."""
    assert supported_with(board, review(rating)) == "UNVERIFIED"


@pytest.mark.parametrize(
    "name", ["Not true", "False: the true figure is 85", "Mixture", "Satire", "Fake", "Half true"]
)
def test_a_name_that_denies_a_true_alternate_name_gives_no_tag(board: Board, name: str) -> None:
    """Section 7: a review whose `alternateName` and `name` do not agree gives no tag."""
    assert supported_with(board, review("True", name=name)) == "UNVERIFIED"


@pytest.mark.parametrize("name", ["Not false", "True", "Baseless to call it false", "Mixture"])
def test_a_name_that_denies_a_false_alternate_name_gives_no_tag(board: Board, name: str) -> None:
    """Section 7, the other direction."""
    record, _ = board.record(FALSE_URL, review("False", name=name), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    assert board.tags() == [[]]


@pytest.mark.parametrize("form", ["utf-8", "xn"])
def test_a_redirect_to_a_look_alike_host_gives_no_rating(board: Board, form: str) -> None:
    """I30: the final URL names the host that answered, also when a `Location` header names it."""
    host = "le\u00dfurligneurs.eu"
    ascii_host = httpx.URL(f"https://{host}/").raw_host.decode("ascii")
    target = f"https://{host if form == 'utf-8' else ascii_host}/a"
    asked: list[str] = []

    class Site(Web):
        def handler(self, request: httpx.Request) -> httpx.Response:
            asked.append(request.url.raw_host.decode("ascii"))
            if request.url.path == "/robots.txt":
                return httpx.Response(404, content=b"")
            if request.url.host == "riverton-news.com":
                headers = [(b"location", target.encode("utf-8"))]
                return httpx.Response(302, headers=headers)
            body = page(markup("False"), body=BODIES[FALSE_URL])
            return httpx.Response(200, content=body, headers={"content-type": "text/html"})

    with Site({}).client(board.tmp_path) as client:
        doc, path = fetch.run_fetch(
            board.run, [fetch.Request(url="https://riverton-news.com/go")], client=client,
            inputs=[], params={}, out=None, throttle=Throttle(enabled=False),
        )  # fmt: skip
    item = doc.result.items[0]
    assert item.outcome == "fetched"
    assert asked[-1] == ascii_host
    assert item.final_url == f"https://{ascii_host}/a"
    board.fetches.append(board.run.relative(path))
    board.cite(board.fetches[-1], "contradicts")
    board.compare()
    assert all(not tags for tags in board.tags())


@pytest.mark.parametrize(
    "host",
    ["LE\u1e9eURLIGNEURS.eu", "www.le\u00dfurligneurs.eu", "le\u00dfurligneurs\u3002eu",
     "ful\u212afact.org"],
)  # fmt: skip
def test_no_other_spelling_of_a_host_becomes_a_listed_one(board: Board, host: str) -> None:
    """I30: upper case, a subdomain, an ideographic dot, a letter that lower-cases to ASCII: never
    a listed name for another host."""
    body = page(markup("False"), body=BODIES[FALSE_URL])
    record, item, hosts = live_fetch(board, f"https://{host}/a", body)
    if item.outcome == "fetched":
        assert not {"lessurligneurs.eu", "fullfact.org"} & set(hosts)
        board.cite(record, "contradicts")
    assert all(not tags for tags in board.tags())


def test_an_input_url_on_a_look_alike_host_is_set_from_its_fetch(
    tmp_path: Path, capsys: Capsys
) -> None:
    """11.1: the input's URL and the fetch record are compared in the same form."""
    board = Board.__new__(Board)
    board.tmp_path, board.capsys, board.fetches = tmp_path, capsys, []
    url = "https://le\u00dfurligneurs.eu/post"
    board.run = run_of(ok(init_argv(tmp_path, "--mode", "claims", "--url", url), capsys))
    record, item, hosts = live_fetch(board, url, page(body=POST))
    assert hosts[-1] in item.final_url
    argv = ["input", "set", "--run", str(board.run.path), "--fetch", record]
    ok([*argv, "--pointer", "/result/items/0"], capsys)
    assert issue_codes(board.run, capsys).keys() <= {"NO_CLAIMS", "NO_EVIDENCE"}


@pytest.mark.parametrize(
    "body",
    ["&nbsp;", "&#8203;&#8288;", "&shy;", "&#12644;", "<br><br>", "&#10240;", "<div hidden>w</div>",
     "<noscript></noscript><script>document.write('x')</script>"],
)  # fmt: skip
def test_a_page_of_invisible_characters_holds_the_status(board: Board, body: str) -> None:
    """11.5 "Withholding": characters that show nothing are no visible text."""
    record, _, _ = live_fetch(board, FALSE_URL, page(markup("False"), body=body))
    assert board.cite(record, "contradicts") == 0
    board.compare()
    assert board.status() == "UNVERIFIED"


# 11.5 "Direction of a rating": a false rating cited as support adds no weight


def weak_sources(board: Board, direction: str = "supports") -> None:
    """Two independent quotes of 1.5 each: below T, whatever a misread rating adds."""
    for url, text, quote in (
        (NEWS_URL, PAGES["independent"][1], NEWS_QUOTE),
        ("https://riverton-times.com/a", BODIES[TRUE_URL], "adds up to 1,204 names"),
    ):
        _, rel = board.record(url, text=text)
        ok(board.argv(rel, quote, direction=direction, strength=1.5), board.capsys)


@pytest.mark.parametrize("first", [True, False], ids=["misread-first", "misread-last"])
def test_a_misread_rating_lifts_no_weak_sources(board: Board, first: bool) -> None:
    """11.5: a "False" review cited as support adds nothing, whatever the order of the items."""
    if not first:
        weak_sources(board)
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "supports") == 0
    if first:
        weak_sources(board)
    board.compare()
    report = board.verdict()
    assert report.scores["C1"] == pytest.approx(2 * math.log(1.5))
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "which adds no weight")


def test_a_true_rating_of_the_opposite_statement_still_disputes_the_claim(board: Board) -> None:
    """11.5: a "True" review cited as contradicting is no gate item but keeps its weight; without
    it two quotes at 4 (ratio 16) would give SUPPORTED to a claim a fact-checker disputes."""
    for url, text, quote in (
        (NEWS_URL, PAGES["independent"][1], NEWS_QUOTE),
        ("https://riverton-times.com/a", BODIES[TRUE_URL], "adds up to 1,204 names"),
    ):
        _, rel = board.record(url, text=text)
        ok(board.argv(rel, quote, strength=4), board.capsys)
    record, _ = board.record(FALSE_URL, review("True"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    report = board.verdict()
    assert report.scores["C1"] == pytest.approx(math.log(16 / 10))
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "not counted: the rating true does not contradict the claim: E3")


@pytest.mark.parametrize(("kind", "strength"), [("inferred", 2), ("read", 1.2)])
def test_a_dropped_weight_is_always_stated(board: Board, kind: str, strength: float) -> None:
    """11.5: also an `inferred` item and one below the gate floor name the reason."""
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    argv = board.argv(record, CLAIMED, "--pointer", REVIEW, kind=kind, strength=strength)
    ok(argv, board.capsys)
    board.compare()
    report = board.verdict()
    assert report.scores["C1"] == pytest.approx(0)
    assert has(report, "not counted: the rating false_context does not support the claim: E1")
    assert has(report, "which adds no weight")


@pytest.mark.parametrize("first", [True, False], ids=["misread-first", "misread-last"])
def test_a_misread_rating_neither_hides_nor_raises_its_group(board: Board, first: bool) -> None:
    """Section 5 and 11.5: the group of the page keeps the maximum of its counted items: the
    page's quote at 4, not the misread review at 10, and not nothing."""
    record, text = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    quoted = board.argv(text, "gave us its own log", strength=4)
    if not first:
        ok(quoted, board.capsys)
    assert board.cite(record, "supports") == 0
    if first:
        ok(quoted, board.capsys)
    board.compare()
    assert board.verdict().scores["C1"] == pytest.approx(math.log(4))


def test_a_misread_rating_adds_nothing_through_a_merge(board: Board) -> None:
    """11.5: joined by near-identical text to a counted quote, it does not lend it its strength."""
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "supports") == 0
    _, copy = board.record("https://riverton-times.com/copy", text=BODIES[FALSE_URL])
    ok(board.argv(copy, "gave us its own log", strength=2), board.capsys)
    board.compare()
    assert board.verdict().scores["C1"] == pytest.approx(math.log(2))


def test_withdrawing_a_misread_rating_changes_no_score(board: Board) -> None:
    """11.5 and ADR-0031 section 1: withdrawn or misread, the item adds nothing; a counted rating
    of the same review, withdrawn, does not count through the misread one."""
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    assert board.cite(record, "supports") == 0
    board.compare()
    before = board.verdict()
    assert before.claims["C1"] == "CONTRADICTED"
    assert before.scores["C1"] == pytest.approx(-math.log(10))
    withdraw = ["evidence", "withdraw", "--run", str(board.run.path), "--why", "Misread.", "--id"]
    ok([*withdraw, "E2"], board.capsys)
    assert board.verdict().scores == before.scores
    ok([*withdraw, "E1"], board.capsys)
    after = board.verdict()
    assert after.claims["C1"] == "UNVERIFIED"
    assert after.scores["C1"] == pytest.approx(0)


def test_a_rating_is_misread_for_one_claim_only(board: Board) -> None:
    """11.5: one review cited for two claims counts for the one its class goes with."""
    argv = ["claim", "add", "--run", str(board.run.path), "--kind", "event"]
    ok([*argv, "--text", "Riverton was evacuated.", "--span", SPAN_POST], board.capsys)
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    argv = board.argv(record, CLAIMED, "--pointer", REVIEW)
    argv[argv.index("C1")] = "C2"
    ok(argv, board.capsys)
    board.compare()
    report = board.verdict()
    assert (report.claims["C1"], report.claims["C2"]) == ("CONTRADICTED", "UNVERIFIED")
    assert report.scores["C2"] == pytest.approx(0)


def test_a_misread_rating_does_not_raise_the_confidence(board: Board) -> None:
    """8.4: one counted rating is `medium`; a true rating cited against the claim beside it adds
    its weight (11.5) but is no second origin."""
    record, _ = board.record(FALSE_URL, review("False"), text=BODIES[FALSE_URL])
    assert board.cite(record, "contradicts") == 0
    other, _ = board.record(TRUE_URL, review("True"), text=BODIES[TRUE_URL])
    assert board.cite(other, "contradicts") == 0
    board.compare()
    report = board.verdict()
    assert report.claims["C1"] == "CONTRADICTED"
    assert report.confidence == "medium"
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))


@pytest.mark.parametrize("rating", ["Mixture", "Not true", "Satire"])
def test_a_rating_without_a_tag_keeps_its_weight(board: Board, rating: str) -> None:
    """11.5, the control: only a rating of a clear class can be misread."""
    record, _ = board.record(TRUE_URL, review(rating), text=BODIES[TRUE_URL])
    assert board.cite(record, "contradicts") == 0
    board.compare()
    report = board.verdict()
    assert report.scores["C1"] == pytest.approx(-math.log(10))
    assert report.claims["C1"] == "UNVERIFIED"
