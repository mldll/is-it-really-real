"""Tests for the claims-mode gate tags `SOURCE_QUOTED` and `FACTCHECK_RATED` (task M9-07; ADR-0036
section 5, EVIDENCE-RULES sections 7 and 11), by acceptance criterion. AC6 is in
`tests/test_search.py`, AC8 in `tests/adversarial/test_board_m9_07_attacks.py`.

Pages are fetched by `fetch.py` itself from a scripted site (no network): the recorded Full Fact
page (rated false) and Snopes page (mixed), and written pages with ClaimReview markup on a listed
fact-checker's address (rated true, rated false) and on an unlisted one.
"""

import json
import math
from pathlib import Path
from typing import Any

import fetch
import pytest
from irr_common.board_model import GateTag
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board
from irr_common.http import Throttle
from irr_common.rundir import RunDir

from tests.conftest import record_fetch, write_test_output
from tests.fixtures.factcheck_fixtures import FULLFACT_URL, SNOPES_URL, page_bytes
from tests.test_board_claims import (
    cli,
    edit_board,
    fixed_clock,  # noqa: F401 - an autouse fixture of that module, used here too
    issue_codes,
    media_run,
    ok,
    refused,
    registry,  # noqa: F401 - the autouse gate registry of that module (irr.test/1)
    verdict,
)
from tests.test_fetch_claimreview import Web
from tests.test_textmatch import compare, post_run
from tests.textmatch_fixtures import PAGES, SPAN_POST

Capsys = pytest.CaptureFixture[str]
CLAIMED = "About 1,200 people were evacuated from Riverton"
FALSE_URL = "https://www.factcheck.org/2026/05/riverton-evacuation/"
TRUE_URL = "https://www.politifact.com/factchecks/2026/may/05/riverton-evacuation/"
MIXED_URL = "https://leadstories.com/hoax-alert/2026/05/riverton-evacuation.html"
UNLISTED_URL = "https://checkdesk-daily.org/riverton-evacuation"
NEWS_URL = "https://riverton-reporter.com/evacuees"
FULLFACT_CLAIM = "A photo shows Palestinians celebrating in the streets"
SNOPES_CLAIM = "genuinely showed views of Hurricane Milton from space"
REVIEW = "/result/items/0/claim_reviews/0"
BODIES = {
    FALSE_URL: "County records list 85 households that left their homes on Sunday, far fewer than "
    "the figure in the post. We asked the sheriff, the shelter and the river authority, and each "
    "gave us its own log for the night. None of the three logs comes near the number that was "
    "shared online, and the shelter closed its doors before noon on Monday.",
    TRUE_URL: "The figure holds up. The emergency office sent us the register of arrivals at four "
    "shelters, which adds up to 1,204 names after duplicates are removed. Two reporters checked "
    "a sample of thirty entries by telephone and found every one of those residents had in fact "
    "spent the night away from home while the water was still rising.",
}


def markup(rating: str | None, claimed: str | None = CLAIMED, **fields: Any) -> dict[str, Any]:
    review: dict[str, Any] = {"@context": "https://schema.org", "@type": "ClaimReview", **fields}
    if claimed is not None:
        review["claimReviewed"] = claimed
    if rating is not None:
        review["reviewRating"] = {"@type": "Rating", "alternateName": rating}
    return review


def page(*reviews: dict[str, Any], body: str = "A page.") -> bytes:
    scripts = "".join(
        f'<script type="application/ld+json">{json.dumps(r)}</script>' for r in reviews
    )
    return (
        f"<!doctype html><html><head><title>t</title>{scripts}</head><body><p>{body}</p></body>"
        "</html>"
    ).encode()


SITE = {
    # The recorded markup; the fixture's page body was trimmed away, so visible text is put back.
    FULLFACT_URL: page_bytes("fullfact-ceasefire-photo.html").replace(
        b"<body>", f"<body><p>{BODIES[FALSE_URL]}</p>".encode()
    ),
    SNOPES_URL: page_bytes("snopes-hurricane-milton.html"),
    FALSE_URL: page(markup("False"), body=BODIES[FALSE_URL]),
    TRUE_URL: page(markup("True"), body=BODIES[TRUE_URL]),
    MIXED_URL: page(markup("Mixture")),
    UNLISTED_URL: page(markup("False")),
    NEWS_URL: page(body=PAGES["independent"][1]),
}


class Run:
    """A claims run with one claim; pages come from SITE through `fetch.py`."""

    def __init__(self, tmp_path: Path, capsys: Capsys) -> None:
        self.tmp_path = tmp_path
        self.capsys = capsys
        self.run = post_run(tmp_path, capsys)
        argv = ["claim", "add", "--run", str(self.run.path), "--kind", "number"]
        ok([*argv, "--text", f"{CLAIMED}.", "--span", SPAN_POST], capsys)
        self.fetches: list[str] = []

    def fetch(self, url: str, body: bytes | None = None) -> tuple[str, str]:
        """Fetch one page; its fetch output and its `.txt`."""
        record, text = fetch_url(self.run, self.tmp_path, url, body)
        self.fetches.append(record)
        return record, text

    def argv(self, file: str, quote: str, *extra: str, **kw: Any) -> list[str]:
        return read_argv(self.run, file, quote, *extra, **kw)

    def review(
        self, url: str, direction: str, *, strength: float = 10, quote: str = CLAIMED
    ) -> str:
        """Fetch `url` and cite its first ClaimReview; the fetch output."""
        record, _ = self.fetch(url)
        argv = self.argv(record, quote, "--pointer", REVIEW, direction=direction, strength=strength)
        ok(argv, self.capsys)
        return record

    def compare(self) -> None:
        compare(self.run, self.capsys, self.fetches)

    def tags(self) -> list[list[GateTag]]:
        return [e.gate_tags for e in load_board(self.run).evidence]

    def verdict(self) -> VerdictReport:
        return verdict(self.run, self.capsys)


def fetch_url(run: RunDir, tmp_path: Path, url: str, body: bytes | None = None) -> tuple[str, str]:
    with Web({url: SITE[url] if body is None else body}).client(tmp_path) as client:
        doc, path = fetch.run_fetch(
            run, [fetch.Request(url=url)], client=client, inputs=[], params={}, out=None,
            throttle=Throttle(enabled=False),
        )  # fmt: skip
    text = doc.result.items[0].text
    assert text is not None
    return run.relative(path), text.path


def read_argv(
    run: RunDir,
    file: str,
    quote: str,
    *extra: str,
    direction: str = "supports",
    strength: float = 10,
    kind: str = "read",
) -> list[str]:
    argv = ["evidence", "add", "--run", str(run.path), "--target", "C1", "--direction", direction]
    argv += ["--kind", kind, "--strength", f"{strength:g}", "--file", file, "--quote", quote]
    return [*argv, "--why", "What the page states.", *extra]


@pytest.fixture
def claims(tmp_path: Path, capsys: Capsys) -> Run:
    return Run(tmp_path, capsys)


def has(report: VerdictReport, text: str) -> bool:
    return any(text in note for note in report.notes)


# AC1: SOURCE_QUOTED


def test_a_quote_of_a_fetched_page_carries_source_quoted(claims: Run) -> None:
    _, text = claims.fetch(NEWS_URL)
    ok(claims.argv(text, "had registered as evacuated"), claims.capsys)
    (item,) = load_board(claims.run).evidence
    assert item.gate_tags == [GateTag.SOURCE_QUOTED]
    assert item.origin == "domain:riverton-reporter.com"
    assert issue_codes(claims.run, claims.capsys) == {}


def test_media_mode_gives_no_source_quoted(tmp_path: Path, capsys: Capsys) -> None:
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    _, text = fetch_url(run, tmp_path, NEWS_URL)
    ok(read_argv(run, text, "had registered as evacuated"), capsys)
    assert load_board(run).evidence[0].gate_tags == []


def test_an_agent_written_text_is_refused(claims: Run) -> None:
    path = claims.run.path / "notes.txt"
    path.write_text(f"{CLAIMED}, all sources say.\n", encoding="utf-8")
    assert "must quote a fetched page" in refused(claims.argv("notes.txt", CLAIMED), claims.capsys)


def test_an_inferred_item_on_a_page_text_carries_nothing(claims: Run) -> None:
    _, text = claims.fetch(NEWS_URL)
    quote = "had registered as evacuated"
    ok(claims.argv(text, quote, kind="inferred", strength=2), claims.capsys)
    assert claims.tags() == [[]]


# AC2: a false rating of a listed fact-checker contradicts


def test_the_recorded_false_rating_gives_factcheck_rated(claims: Run) -> None:
    record = claims.review(FULLFACT_URL, "contradicts", quote=FULLFACT_CLAIM)
    (item,) = load_board(claims.run).evidence
    assert item.gate_tags == [GateTag.FACTCHECK_RATED]
    assert (item.origin, item.file) == ("domain:fullfact.org", record)
    claims.compare()
    report = claims.verdict()
    assert report.claims["C1"] == "CONTRADICTED"
    assert report.scores["C1"] == pytest.approx(-math.log(10))
    (note,) = [n for n in report.notes if n.startswith("FACTCHECK_RATED (E1): ")]
    assert "(rating class false_context) on " + FULLFACT_URL in note
    assert "This is an old photo" in note


def test_a_page_that_shows_nothing_holds_the_status(claims: Run) -> None:
    """The fixture as trimmed: `fetch.py` writes 0 bytes of visible text for it (11.5)."""
    body = page_bytes("fullfact-ceasefire-photo.html")
    record, text = claims.fetch(FULLFACT_URL, body)
    assert (claims.run.path / text).read_bytes() == b""
    argv = claims.argv(record, FULLFACT_CLAIM, "--pointer", REVIEW, direction="contradicts")
    ok(argv, claims.capsys)
    claims.compare()
    assert claims.tags() == [[GateTag.FACTCHECK_RATED]]
    report = claims.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, f"({FULLFACT_URL}) has no visible text to compare")


def test_a_weak_false_rating_does_not_reach_the_threshold(claims: Run) -> None:
    claims.review(FALSE_URL, "contradicts", strength=9)
    claims.compare()
    assert claims.verdict().claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize("rating", ["Altered", "AI-generated"])
def test_the_other_false_classes_count_against_a_claim(claims: Run, rating: str) -> None:
    record, _ = claims.fetch(FALSE_URL, page(markup(rating), body=BODIES[FALSE_URL]))
    argv = claims.argv(record, CLAIMED, "--pointer", REVIEW, direction="contradicts")
    ok(argv, claims.capsys)
    claims.compare()
    assert claims.verdict().claims["C1"] == "CONTRADICTED"


# AC3: direction and class


def test_a_true_rating_supports_with_a_second_origin(claims: Run) -> None:
    claims.review(TRUE_URL, "supports")
    _, text = claims.fetch(NEWS_URL)
    ok(claims.argv(text, "had registered as evacuated"), claims.capsys)
    claims.compare()
    report = claims.verdict()
    assert report.claims["C1"] == "SUPPORTED"
    assert {use.tag for use in report.deciding_gates} == {
        GateTag.SOURCE_QUOTED,
        GateTag.FACTCHECK_RATED,
    }
    assert has(report, "(rating class true)")


def test_a_false_rating_cited_as_support_is_not_counted(claims: Run) -> None:
    claims.review(FALSE_URL, "supports")
    _, text = claims.fetch(NEWS_URL)
    ok(claims.argv(text, "had registered as evacuated"), claims.capsys)
    claims.compare()
    report = claims.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "not counted: the rating false_context does not support the claim: E1")
    assert has(report, "(it has 1)")


def test_a_false_rating_cited_as_support_adds_no_weight(claims: Run) -> None:
    """Two weak quotes (1.5 each) stay below T: a "False" review cited as support at strength 10
    must not lift them over it (reviewer finding, as for a listed network's item, 11.5)."""
    claims.review(FALSE_URL, "supports")
    body = page(body=BODIES[TRUE_URL])
    for url, content in ((NEWS_URL, None), ("https://riverton-times.com/a", body)):
        _, text = claims.fetch(url, content)
        quote = (
            "had registered as evacuated"
            if content is None
            else " ".join(BODIES[TRUE_URL].split()[:8])
        )
        ok(claims.argv(text, quote, strength=1.5), claims.capsys)
    claims.compare()
    report = claims.verdict()
    assert report.scores["C1"] == pytest.approx(2 * math.log(1.5))
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "FACTCHECK_RATED for C1 (supports), which adds no weight")


def test_a_true_rating_cited_as_contradicting_is_not_counted(claims: Run) -> None:
    claims.review(TRUE_URL, "contradicts")
    claims.compare()
    report = claims.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, "not counted: the rating true does not contradict the claim: E1")
    assert has(report, "(it has 0)")


@pytest.mark.parametrize(
    ("url", "quote"),
    [(SNOPES_URL, SNOPES_CLAIM), (MIXED_URL, CLAIMED), (UNLISTED_URL, CLAIMED)],
    ids=["recorded-mixture", "mixed", "unlisted-site"],
)
def test_a_mixed_rating_or_an_unlisted_site_gives_no_tag(claims: Run, url: str, quote: str) -> None:
    claims.review(url, "contradicts", quote=quote)
    claims.compare()
    assert claims.tags() == [[]]
    assert claims.verdict().claims["C1"] == "UNVERIFIED"


@pytest.mark.parametrize(
    "review",
    [markup("Satire"), markup("Not false"), markup(None), markup("False " + "x" * 400)],
    ids=["satire", "ambiguous", "no-rating", "cut-rating"],
)
def test_an_unclear_rating_gives_no_tag(claims: Run, review: dict[str, Any]) -> None:
    record, _ = claims.fetch(FALSE_URL, page(review))
    argv = claims.argv(record, CLAIMED, "--pointer", REVIEW, direction="contradicts")
    ok(argv, claims.capsys)
    assert claims.tags() == [[]]


def rated_markup(rating: Any) -> dict[str, Any]:
    return {**markup("False"), "reviewRating": rating}


@pytest.mark.parametrize(
    ("rating", "tagged"),
    [
        ({"@type": "Rating", "alternateName": "True", "name": "False"}, False),
        ({"@type": "Rating", "alternateName": "False", "name": "True"}, False),
        ({"@type": "Rating", "alternateName": ["False"], "name": "True"}, False),
        ({"@type": "Rating", "alternateName": "False", "name": "Rating"}, True),
        ({"@type": "Rating", "alternateName": "False", "name": "Misleading"}, True),
        ({"@type": "Rating", "name": "False"}, True),
        ({"@type": "Rating", "alternateName": "True", "name": "Not true"}, False),
        ({"@type": "Rating", "alternateName": "True", "name": "Mixture"}, False),
        ({"@type": "Rating", "alternateName": "True", "name": "Mostly true"}, True),
        ({"@type": "Rating", "alternateName": "False", "name": "Not false"}, False),
        ({"@type": "Rating", "alternateName": "False", "name": "Satire"}, False),
        ({"@type": "Rating", "alternateName": "Claims that this is false are baseless"}, False),
    ],
    ids=[
        *("true-false", "false-true", "list-dropped", "neutral-name", "both-false", "name-only"),
        *("true-not-true", "true-mixed", "both-true", "false-not-false", "false-satire", "denied"),
    ],
)
def test_opposite_or_unread_rating_fields_give_no_tag(
    claims: Run, rating: dict[str, Any], tagged: bool
) -> None:
    record, _ = claims.fetch(FALSE_URL, page(rated_markup(rating), body=BODIES[FALSE_URL]))
    argv = claims.argv(record, CLAIMED, "--pointer", REVIEW, direction="contradicts")
    ok(argv, claims.capsys)
    assert claims.tags() == [[GateTag.FACTCHECK_RATED] if tagged else []]


# AC4: what the quote and the pointer may be


@pytest.mark.parametrize(
    "quote", ["About 5,000 people were evacuated", "www.factcheck.org", "factcheck.org/2026/05"]
)
def test_a_quote_outside_claim_reviewed_is_refused(claims: Run, quote: str) -> None:
    body = page(markup("False", url=FALSE_URL), body="About 5,000 people were evacuated.")
    record, _ = claims.fetch(FALSE_URL, body)
    err = refused(claims.argv(record, quote, "--pointer", REVIEW), claims.capsys)
    assert f"quote not found in {record} below {REVIEW}/claim_reviewed/text" in err


def test_a_short_quote_is_refused(claims: Run) -> None:
    record, _ = claims.fetch(FALSE_URL)
    refused(claims.argv(record, "1,200", "--pointer", REVIEW), claims.capsys)


@pytest.mark.parametrize(
    "pointer",
    [
        None,
        "/result",
        "/result/items/0",
        "/result/items/0/claim_reviews",
        f"{REVIEW}/claim_reviewed",
        f"{REVIEW}/claim_reviewed/text",
        "/result/items/0/claim_reviews/7",
        "/result/items/9/claim_reviews/0",
    ],
)
def test_other_pointers_of_a_fetch_output_are_refused(claims: Run, pointer: str | None) -> None:
    record, _ = claims.fetch(FALSE_URL)
    extra = [] if pointer is None else ["--pointer", pointer]
    err = refused(claims.argv(record, CLAIMED, *extra), claims.capsys)
    assert f"read evidence cannot quote {record}" in err


def test_media_mode_refuses_a_claim_review_quote(tmp_path: Path, capsys: Capsys) -> None:
    run = media_run(tmp_path, capsys)
    ok(["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."], capsys)
    record, _ = fetch_url(run, tmp_path, FALSE_URL)
    err = refused(read_argv(run, record, CLAIMED, "--pointer", REVIEW), capsys)
    assert "read evidence may not quote" in err


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("quote", "About 5,000 people were evacuated", "QUOTE_MISSING"),
        ("pointer", "/result/items/0", "READ_NOT_FETCHED"),
        ("origin", "domain:other.org", "ORIGIN_MISMATCH"),
    ],
)
def test_check_reports_an_edited_item(claims: Run, field: str, value: str, code: str) -> None:
    claims.review(FALSE_URL, "contradicts")

    def change(result: dict[str, Any]) -> None:
        result["evidence"][0][field] = value

    edit_board(claims.run, change)
    assert code in issue_codes(claims.run, claims.capsys)


def test_the_requesters_words_are_no_quote(claims: Run) -> None:
    """A review page that repeats the search words of its own address (B-089)."""
    url = "https://www.factcheck.org/?s=About+1,200+people+were+evacuated+from+Riverton"
    record, _ = claims.fetch(url, page(markup("False")))
    err = refused(claims.argv(record, CLAIMED, "--pointer", REVIEW), claims.capsys)
    assert "part of the URL that was requested" in err


# AC5: two quoted sources, compared


def test_two_quoted_sources_support_once_compared(claims: Run) -> None:
    _, news = claims.fetch(NEWS_URL)
    _, check = claims.fetch(TRUE_URL)
    ok(claims.argv(news, "had registered as evacuated"), claims.capsys)
    ok(claims.argv(check, "adds up to 1,204 names"), claims.capsys)
    before = claims.verdict()
    assert before.claims["C1"] == "UNVERIFIED"
    assert has(before, "a text comparison of every page it counts")
    claims.compare()
    after = claims.verdict()
    assert (after.verdict, after.claims["C1"]) == ("SUPPORTED", "SUPPORTED")


# AC9: tracing


def test_a_fetch_output_not_in_the_ledger_is_refused(claims: Run) -> None:
    record, _ = claims.fetch(FALSE_URL)
    copy = claims.run.path / "fetch" / "copy.json"
    copy.parent.mkdir(exist_ok=True)
    copy.write_bytes((claims.run.path / record).read_bytes())
    refused(claims.argv("fetch/copy.json", CLAIMED, "--pointer", REVIEW), claims.capsys)
    argv = claims.argv("fetch/copy.json", CLAIMED, "--pointer", REVIEW, kind="inferred", strength=2)
    ok(argv, claims.capsys)  # the agent's own item may cite it, without a tag
    assert claims.tags() == [[]]


def test_a_changed_fetch_output_gives_no_tag(claims: Run) -> None:
    record = claims.review(TRUE_URL, "contradicts")
    path = claims.run.path / record
    path.write_text(path.read_text("utf-8").replace('"True"', '"False"'), encoding="utf-8")
    codes = issue_codes(claims.run, claims.capsys)
    assert "FILE_CHANGED" in codes
    assert cli(["verdict", "--run", str(claims.run.path)], claims.capsys)[0] != 0
    refused(claims.argv(record, CLAIMED, "--pointer", REVIEW), claims.capsys)


def test_a_fetch_output_of_another_run_is_refused(claims: Run) -> None:
    record, _ = claims.fetch(FALSE_URL)
    doc = json.loads((claims.run.path / record).read_text("utf-8"))
    write_test_output(
        claims.run, "fetch/foreign.json", doc["result"], inputs=[], schema="irr.fetch/1",
        run_id="20250101T000000Z-deadbeef",
    )  # fmt: skip
    refused(claims.argv("fetch/foreign.json", CLAIMED, "--pointer", REVIEW), claims.capsys)


@pytest.mark.parametrize("mode", ["claims", "media"])
def test_a_computed_item_citing_a_fetch_output_is_refused(
    tmp_path: Path, capsys: Capsys, mode: str
) -> None:
    if mode == "claims":
        run = Run(tmp_path, capsys).run
    else:
        run = media_run(tmp_path, capsys)
        argv = ["claim", "add", "--run", str(run.path), "--kind", "event", "--text", "A flood."]
        ok(argv, capsys)
    record, _ = fetch_url(run, tmp_path, FALSE_URL)
    argv = read_argv(
        run, record, CLAIMED, "--pointer", REVIEW, "--family", "match", kind="computed"
    )
    refused(argv, capsys)


# AC10, AC11: the page of a ClaimReview waits for the text comparison


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_claim_review_item_waits_for_its_page(claims: Run, direction: str) -> None:
    wanted = {"supports": "SUPPORTED", "contradicts": "CONTRADICTED"}[direction]
    url = TRUE_URL if direction == "supports" else FALSE_URL
    if direction == "supports":  # a second origin, on a page compared before the review is cited
        _, text = claims.fetch(NEWS_URL)
        ok(claims.argv(text, "had registered as evacuated"), claims.capsys)
        claims.compare()
    claims.review(url, direction)
    report = claims.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, f"{wanted} needs")
    assert has(report, "is in none; run textmatch.py")
    claims.compare()
    assert claims.verdict().claims["C1"] == wanted


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_claim_review_of_a_page_without_text_holds_the_status(
    claims: Run, direction: str
) -> None:
    """AC11: no comparison can hold a page that lists no text, so its claim waits, both ways."""
    rating = "True" if direction == "supports" else "False"
    review: dict[str, Any] = {
        "url": None, "date_published": None, "author": None, "image_urls": [],
        "claim_reviewed": {"text": CLAIMED, "untrusted": True},
        "rating": {
            "alternate_name": {"text": rating, "untrusted": True}, "name": None,
            "rating_value": None, "best_rating": None, "worst_rating": None,
        },
    }  # fmt: skip
    _, record = record_fetch(claims.run, TRUE_URL, "x", claim_reviews=[review], list_text=False)
    for url in (NEWS_URL, FALSE_URL):  # two origins that would decide the claim alone
        _, text = claims.fetch(url)
        quote = "had registered as evacuated" if url == NEWS_URL else "gave us its own log"
        ok(claims.argv(text, quote, direction=direction), claims.capsys)
    claims.compare()
    wanted = {"supports": "SUPPORTED", "contradicts": "CONTRADICTED"}[direction]
    assert claims.verdict().claims["C1"] == wanted
    argv = claims.argv(record, CLAIMED, "--pointer", REVIEW, direction=direction)
    ok(argv, claims.capsys)
    assert claims.tags()[-1] == [GateTag.FACTCHECK_RATED]
    report = claims.verdict()
    assert report.claims["C1"] == "UNVERIFIED"
    assert has(report, f"the fetched page of E3 ({TRUE_URL}) has no visible text to compare")
    ok(["evidence", "withdraw", "--run", str(claims.run.path), "--id", "E3", "--why", "No text."],
       claims.capsys)  # fmt: skip
    assert claims.verdict().claims["C1"] == wanted


def test_a_page_body_cannot_be_quoted(claims: Run) -> None:
    record, _ = claims.fetch(FALSE_URL)
    doc = json.loads((claims.run.path / record).read_text("utf-8"))
    body = doc["result"]["items"][0]["body"]["path"]
    assert body.endswith(".html")
    refused(claims.argv(body, "gave us its own log"), claims.capsys)


# One page quoted both ways counts once


def test_a_page_quoted_by_text_and_by_claim_review_is_one_group(claims: Run) -> None:
    record, text = claims.fetch(FALSE_URL)
    ok(claims.argv(text, "far fewer than the figure", direction="contradicts", strength=4),
       claims.capsys)  # fmt: skip
    argv = claims.argv(record, CLAIMED, "--pointer", REVIEW, direction="contradicts", strength=4)
    ok(argv, claims.capsys)
    claims.compare()
    report = claims.verdict()
    assert report.scores["C1"] == pytest.approx(-math.log(4))
    assert report.claims["C1"] == "UNVERIFIED"


def test_a_false_rating_of_a_fakery_claim_still_counts_in_claims_mode(
    tmp_path: Path, capsys: Capsys
) -> None:
    """M10-02, criterion 7 (ADR-0038 section 3): the rule reads a picture's match row only. A text
    claim "the photo is fake" that a fact-checker rates "False" is contradicted by that rating."""
    claimed = f"The photo is fake: {CLAIMED}"
    run = post_run(tmp_path, capsys)
    argv = ["claim", "add", "--run", str(run.path), "--kind", "number"]
    ok([*argv, "--text", f"{CLAIMED}.", "--span", SPAN_POST], capsys)
    url = FALSE_URL
    record, _ = fetch_url(run, tmp_path, url, page(markup("False", claimed), body=BODIES[url]))
    ok(read_argv(run, record, claimed, "--pointer", REVIEW, direction="contradicts",
                 strength=10), capsys)  # fmt: skip
    assert load_board(run).evidence[-1].gate_tags == [GateTag.FACTCHECK_RATED]
