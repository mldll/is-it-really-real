"""Tests for the ClaimReview markup and lead pictures `fetch.py` reads from a page, and for
`fetch.py --candidates` on an `irr.factcheck/1` record (task M5-03, acceptance criteria 5 and 6;
ADR-0026 section 6).

No test opens a socket. The review pages are the fixtures of
`tests/fixtures/http/factcheck/pages/` (Full Fact and Snopes trimmed from pages recorded on
2026-11-16, the others written), served by an `httpx.MockTransport`; the pictures they name are
synthetic images.
"""

import io
import json
from pathlib import Path
from typing import Any

import board
import factcheck
import fetch
import httpx
import pytest
from irr_common.cli import run_main
from irr_common.factcheck_rules import classify_rating
from irr_common.fetch_model import FetchItem, FetchResult
from irr_common.gates.match import page_key
from irr_common.hashing import sha256_file
from irr_common.http import HttpClient, Throttle
from irr_common.rundir import RunDir
from irr_common.visible_text import claim_review_nodes
from PIL import Image

from tests.fixtures.factcheck_fixtures import (
    AFP_URL,
    AOSFATOS_URL,
    CORRECTIV_URL,
    FULLFACT_RATING,
    FULLFACT_URL,
    MALDITA_URL,
    PAGE_RATINGS,
    PAGE_URLS,
    QUERY,
    RECORDINGS,
    REUTERS_URL,
    SNOPES_URL,
    TEST_KEY,
    VOX_URL,
    page_bytes,
)
from tests.fixtures.make_fixtures import MediaFixtures

PUBLIC_IP = "93.184.216.34"
FULLFACT_IMAGE = "https://fullfact.org/media/images/gaza-cropped_sfLSOh3.6c5b7db7.fill-1200x630.jpg"
SNOPES_IMAGE = (
    "https://mediaproxy.snopes.com/width/1200/https://media.snopes.com/2024/10/"
    "hurricane_milton_footage.png"
)


def cli(main: Any, argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000000a"
    argv = ["init", "--run", str(target), "--context", "a picture", "--subject", str(media.camera)]
    code, _, err = cli(board.main, argv, capsys)
    assert code == 0, err
    return RunDir.open(target)


def picture(seed: int) -> bytes:
    """A synthetic picture above the page-picture size floor, different for each seed."""
    buffer = io.BytesIO()
    Image.new("RGB", (320, 240), (seed * 37 % 256, seed * 91 % 256, 80)).save(buffer, "JPEG")
    return buffer.getvalue()


class Web:
    """Pages by URL; `robots.txt` answers 404; any other address serves a synthetic picture."""

    def __init__(self, pages: dict[str, bytes]) -> None:
        self.pages = pages
        self.requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        if url.endswith("/robots.txt") or "missing" in url or url.startswith("https://blog-d.org"):
            return httpx.Response(404, content=b"not found")
        if url in self.pages:
            return httpx.Response(
                200, content=self.pages[url], headers={"content-type": "text/html; charset=utf-8"}
            )
        return httpx.Response(
            200, content=picture(len(self.requests)), headers={"content-type": "image/jpeg"}
        )

    def client(self, tmp_path: Path) -> HttpClient:
        return HttpClient(
            tmp_path / "cache",
            offline=False,
            max_bytes=fetch.MAX_IMAGE_BYTES,
            transport=httpx.MockTransport(self.handler),
            resolver=lambda host: [PUBLIC_IP],
            sleep=lambda s: None,
        )


FIXTURE_PAGES = {url: page_bytes(name) for name, url in PAGE_URLS.items()}


def fetch_page(run: RunDir, tmp_path: Path, url: str, body: bytes | None = None) -> FetchItem:
    web = Web(FIXTURE_PAGES if body is None else {url: body})
    with web.client(tmp_path) as client:
        doc, _ = fetch.run_fetch(
            run,
            [fetch.Request(url=url)],
            client=client,
            inputs=[],
            params={},
            out=None,
            throttle=Throttle(enabled=False),
        )
    (item,) = doc.result.items
    assert item.outcome == "fetched"
    assert item.kind == "page"
    return item


def html_with(*blocks: Any, head: str = "") -> bytes:
    scripts = "".join(
        '<script type="application/ld+json">'
        + (block if isinstance(block, str) else json.dumps(block, ensure_ascii=False))
        + "</script>"
        for block in blocks
    )
    return (
        f"<!doctype html><html><head><title>t</title>{head}{scripts}</head>"
        "<body><p>A page.</p></body></html>"
    ).encode()


def review(**fields: Any) -> dict[str, Any]:
    return {"@context": "https://schema.org", "@type": "ClaimReview", **fields}


# --- AC5: the recorded pages -----------------------------------------------------------------


def test_full_fact_states_its_rating_sentence_and_lead_picture(run: RunDir, tmp_path: Path) -> None:
    item = fetch_page(run, tmp_path, FULLFACT_URL)
    (found,) = item.claim_reviews
    assert found.url == FULLFACT_URL
    assert found.date_published == "2025-01-21"
    assert found.rating is not None
    assert found.rating.alternate_name is not None
    assert found.rating.alternate_name.text == FULLFACT_RATING
    assert found.rating.alternate_name.untrusted is True
    assert found.rating.name is None
    assert found.rating.rating_value is None  # null in the markup
    assert found.rating.best_rating is None
    assert found.rating.worst_rating is None
    assert found.claim_reviewed is not None
    assert found.claim_reviewed.text == (
        "A photo shows Palestinians celebrating in the streets after the announcement of the "
        "recent Gaza ceasefire deal."
    )
    assert found.author is not None
    assert found.author.name is not None
    assert found.author.name.text == "Full Fact"
    assert found.author.url == "https://fullfact.org"
    assert found.image_urls == []  # the markup names no picture: the lead picture is the review's
    assert item.lead_image_urls == [FULLFACT_IMAGE]  # og:image and twitter:image are the same
    assert item.image_urls[0] == FULLFACT_IMAGE
    assert item.notes == []


def test_snopes_states_mixture(run: RunDir, tmp_path: Path) -> None:
    item = fetch_page(run, tmp_path, SNOPES_URL)
    (found,) = item.claim_reviews
    assert found.rating is not None
    assert found.rating.alternate_name is not None
    assert found.rating.alternate_name.text == "Mixture"
    assert found.url == "https://www.snopes.com//fact-check/hurricane-milton-from-space/"
    # ADR-0030 section 11 (3): the doubled slash still names the page itself.
    assert page_key(found.url) == page_key(SNOPES_URL)
    assert found.date_published == "2024-10-10T12:24:29Z"
    assert found.author is not None
    assert found.author.url == "https://www.snopes.com"
    assert found.image_urls == []  # `itemReviewed` is an empty CreativeWork
    assert item.lead_image_urls == [SNOPES_IMAGE]


# --- AC5: the markup shapes ------------------------------------------------------------------


def test_a_review_in_a_graph(run: RunDir, tmp_path: Path) -> None:
    item = fetch_page(run, tmp_path, MALDITA_URL)
    (found,) = item.claim_reviews
    assert found.url == MALDITA_URL
    assert found.rating is not None
    assert found.rating.alternate_name is not None
    assert found.rating.alternate_name.text == "Falso"
    assert found.rating.rating_value is not None
    assert found.rating.rating_value.text == "1"  # a number in the markup, kept as text
    assert found.rating.best_rating is not None
    assert found.rating.best_rating.text == "5"
    assert found.date_published == "2026-03-02T09:30:00+01:00"
    assert found.image_urls == ["https://maldita.es/media/written-fixture/inundacion.jpg"]


def test_reviews_in_a_top_level_list(run: RunDir, tmp_path: Path) -> None:
    item = fetch_page(run, tmp_path, AFP_URL)
    first, second = item.claim_reviews
    assert first.rating is not None
    assert first.rating.alternate_name is not None
    assert second.rating is not None
    assert second.rating.alternate_name is not None
    assert [first.rating.alternate_name.text, second.rating.alternate_name.text] == [
        "Hors contexte",
        "Vrai",
    ]
    # An ImageObject gives its contentUrl, not its url.
    assert first.image_urls == [
        "https://factuel.afp.com/sites/default/files/written-fixture/manif.jpg"
    ]
    assert second.image_urls == []
    assert item.lead_image_urls == [
        "https://factuel.afp.com/sites/default/files/written-fixture/manif.jpg",
        "https://factuel.afp.com/sites/default/files/written-fixture/manif-twitter.jpg",
    ]


def test_a_nested_item_reviewed_gives_its_image_appearance_only(
    run: RunDir, tmp_path: Path
) -> None:
    item = fetch_page(run, tmp_path, CORRECTIV_URL)
    (found,) = item.claim_reviews
    assert found.image_urls == [
        "https://correctiv.org/wp-content/uploads/written-fixture/beitrag-screenshot.jpg"
    ]  # the CreativeWork appearance (a post's address) does not count
    assert found.rating is not None
    assert found.rating.name is not None
    assert found.rating.name.text == "Fehlender Kontext"
    reuters = fetch_page(run, tmp_path, REUTERS_URL)
    assert reuters.claim_reviews[0].image_urls == []


def test_a_type_list_a_relative_address_and_a_malformed_block(run: RunDir, tmp_path: Path) -> None:
    item = fetch_page(run, tmp_path, AOSFATOS_URL)
    (found,) = item.claim_reviews
    assert found.url == AOSFATOS_URL  # resolved against the page's address
    assert found.rating is not None
    assert found.rating.alternate_name is not None
    assert found.rating.alternate_name.text == "Fora de contexto"
    assert item.notes == ["malformed JSON-LD block ignored"]
    ukrainian = fetch_page(run, tmp_path, VOX_URL)
    assert ukrainian.claim_reviews[0].rating is not None
    assert ukrainian.claim_reviews[0].rating.alternate_name is not None
    assert ukrainian.claim_reviews[0].rating.alternate_name.text == "Неправда"


def test_at_most_five_reviews_are_kept(run: RunDir, tmp_path: Path) -> None:
    url = "https://many.example/reviews"
    blocks = [review(claimReviewed=f"claim {n}", url=f"/r/{n}") for n in range(7)]
    item = fetch_page(run, tmp_path, url, html_with(blocks[:3], *blocks[3:]))
    assert [r.claim_reviewed.text for r in item.claim_reviews if r.claim_reviewed] == [
        f"claim {n}" for n in range(5)
    ]  # document order
    assert item.notes == ["more ClaimReview objects on the page than are listed"]


def test_review_text_is_cleaned_and_bounded(run: RunDir, tmp_path: Path) -> None:
    url = "https://dirty.example/review"
    block = review(
        claimReviewed="A\u200b claim\u202e   with\nhidden text " + "x" * 600,
        datePublished="yesterday",
        reviewRating={"@type": "Rating", "alternateName": "Fal\u200bse\u2028", "name": "y" * 400,
                      "ratingValue": 2.5, "bestRating": True, "worstRating": {"a": 1}},
        author={"@type": "Organization", "name": "Some\u200d Checker", "url": "javascript:x()"},
        image=["data:image/png;base64,AAAA", "ftp://x.example/a.jpg", "/ok.jpg#frag", 7,
               "/ok.jpg"],
    )  # fmt: skip
    item = fetch_page(run, tmp_path, url, html_with(block))
    (found,) = item.claim_reviews
    assert found.url is None  # a review without `url` is kept
    assert found.date_published is None
    assert found.claim_reviewed is not None
    assert found.claim_reviewed.text.startswith("A claim with hidden text xxx")
    assert len(found.claim_reviewed.text) == 500
    assert found.rating is not None
    assert found.rating.alternate_name is not None
    assert found.rating.alternate_name.text == "False"
    assert classify_rating(found.rating.alternate_name.text) == "false_context"
    assert found.rating.name is not None
    assert len(found.rating.name.text) == 300
    assert found.rating.rating_value is not None
    assert found.rating.rating_value.text == "2.5"
    assert found.rating.best_rating is None
    assert found.rating.worst_rating is None
    assert found.author is not None
    assert found.author.name is not None
    assert found.author.name.text == "Some Checker"
    assert found.author.url is None
    assert found.image_urls == ["https://dirty.example/ok.jpg"]
    assert "\u200b" not in item.model_dump_json()


@pytest.mark.parametrize(
    "date",
    ["2025-01-21T10", "2025-01-21T10:00:00+01", "2025-01-21T10:00:00.1234567890Z",
     "2025-13-45", "20250121", "21/01/2025", "2025-01-21 10:00", 20250121, None],
)  # fmt: skip
def test_an_odd_date_never_drops_its_review(run: RunDir, tmp_path: Path, date: Any) -> None:
    url = "https://dates.example/review"
    block = review(datePublished=date, reviewRating={"alternateName": "False"})
    (found,) = fetch_page(run, tmp_path, url, html_with(block)).claim_reviews
    assert found.date_published is None
    assert found.rating is not None
    assert found.rating.alternate_name is not None


@pytest.mark.parametrize(
    "date", ["2025-01-21", "2025-01-21T10:00", "2025-01-21T10:00:00Z", "2025-01-21T10:00:00+0100",
             "2025-01-21T10:00:00.123+01:00"],
)  # fmt: skip
def test_iso_dates_are_kept_as_written(run: RunDir, tmp_path: Path, date: str) -> None:
    url = "https://dates.example/review"
    (found,) = fetch_page(run, tmp_path, url, html_with(review(datePublished=date))).claim_reviews
    assert found.date_published == date


def test_only_the_pages_own_reviews_are_read(run: RunDir, tmp_path: Path) -> None:
    """A ClaimReview inside another object's property is not the page's own statement."""
    url = "https://nested.example/article"
    article = {
        "@context": "https://schema.org",
        "@type": "Article",
        "mentions": review(claimReviewed="someone else's review"),
        "mainEntity": [review(claimReviewed="also not read")],
    }
    typed = {"@type": "Review", "claimReviewed": "another type"}
    item = fetch_page(run, tmp_path, url, html_with(article, typed, "{broken", "[1, 2"))
    assert item.claim_reviews == []
    assert item.notes == ["malformed JSON-LD block ignored"]
    nodes, malformed = claim_review_nodes(
        ['{"@graph": [{"@graph": [' + json.dumps(review()) + "]}]}"]
    )
    assert len(nodes) == 1
    assert malformed == 0


def test_author_as_text_or_a_list(run: RunDir, tmp_path: Path) -> None:
    url = "https://authors.example/review"
    blocks = [
        review(author="A Checker", claimReviewed="one"),
        review(author=[{"name": "First"}, {"name": "Second"}], claimReviewed="two"),
        review(author=[], reviewRating="False", claimReviewed="three"),
    ]
    item = fetch_page(run, tmp_path, url, html_with(*blocks))
    one, two, three = item.claim_reviews
    assert one.author is not None
    assert one.author.name is not None
    assert one.author.name.text == "A Checker"
    assert two.author is not None
    assert two.author.name is not None
    assert two.author.name.text == "First"
    assert three.author is None
    assert three.rating is None  # a rating that is not an object is not read


def test_lead_pictures_are_og_then_twitter(run: RunDir, tmp_path: Path) -> None:
    url = "https://lead.example/story"
    head = (
        '<meta name="twitter:image" content="/tw.jpg">'
        '<meta property="og:image" content="/og-1.jpg">'
        '<meta property="og:image" content="https://cdn.lead.example/og-2.jpg#x">'
        '<meta property="og:image" content="javascript:alert(1)">'
        '<meta property="og:image:secure_url" content="/secure.jpg">'
        '<meta name="twitter:image" content="/og-1.jpg">'
    )
    item = fetch_page(run, tmp_path, url, html_with(head=head))
    assert item.lead_image_urls == [
        "https://lead.example/og-1.jpg",
        "https://cdn.lead.example/og-2.jpg",
        "https://lead.example/tw.jpg",
    ]
    assert item.claim_reviews == []


def test_an_image_item_and_an_older_record_have_empty_fields(run: RunDir, tmp_path: Path) -> None:
    web = Web({})
    with web.client(tmp_path) as client:
        doc, _ = fetch.run_fetch(
            run,
            [fetch.Request(url="https://img.example/a.jpg")],
            client=client,
            inputs=[],
            params={},
            out=None,
            throttle=Throttle(enabled=False),
        )
    (item,) = doc.result.items
    assert item.kind == "image"
    assert item.claim_reviews == []
    assert item.lead_image_urls == []
    older = item.model_dump()
    del older["claim_reviews"], older["lead_image_urls"]  # a record written before M5-03
    assert FetchItem.model_validate(older) == item


@pytest.mark.parametrize("name", sorted(PAGE_RATINGS))
def test_every_fixture_rating_is_read_and_classified(
    run: RunDir, tmp_path: Path, name: str
) -> None:
    item = fetch_page(run, tmp_path, PAGE_URLS[name])
    stated = [
        r.rating.alternate_name.text
        for r in item.claim_reviews
        if r.rating is not None and r.rating.alternate_name is not None
    ]
    assert stated == [text for text, _ in PAGE_RATINGS[name]]
    assert [classify_rating(text) for text in stated] == [cls for _, cls in PAGE_RATINGS[name]]


def test_the_page_fixtures_are_trimmed_and_name_no_person() -> None:
    assert sorted(PAGE_RATINGS) == sorted(PAGE_URLS)
    for name in PAGE_URLS:
        text = page_bytes(name).decode("utf-8")
        assert len(text) < 8000, name
        assert "<p" not in text, name  # no article body
        assert name.startswith("written-") == ("WRITTEN fixture" in text)
        for block in text.split('"@type": "Person"')[1:]:
            assert block.lstrip(' ,\n"name:')[:7] == "Person ", name


# --- AC6: review pages as candidates ---------------------------------------------------------


@pytest.fixture
def factcheck_record(run: RunDir, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> str:
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    monkeypatch.setenv(factcheck.KEY_ENV, TEST_KEY)
    argv = ["api", "--run", str(run.path), "--query", QUERY, "--language", "en", "--offline"]
    code, _, err = cli(factcheck.main, argv, capsys)
    assert code == 0, err
    monkeypatch.delenv("IRR_HTTP_FIXTURES")
    (path,) = (run.path / "factcheck").glob("factcheck-*.json")
    return run.relative(path)


def test_review_urls_become_page_only_candidates_with_their_pictures(
    run: RunDir, tmp_path: Path, factcheck_record: str
) -> None:
    requests, ref = fetch.candidate_requests(run, factcheck_record, top=20)
    sha = sha256_file(run.path / factcheck_record)
    assert ref.path == factcheck_record
    assert ref.sha256 == sha
    assert [(r.url, r.candidate.id if r.candidate else None) for r in requests] == [
        (FULLFACT_URL, "K1"),
        (SNOPES_URL, "K2"),
        ("https://blog-d.org/checks/milton", "K3"),
        (MALDITA_URL, "K4"),
        (REUTERS_URL, "K5"),
    ]
    for request in requests:
        assert request.candidate is not None
        assert request.candidate.revsearch_sha256 == sha
        assert request.requested_as == "page"
        assert request.engine is False
        assert request.image is False
    web = Web(FIXTURE_PAGES)
    with web.client(tmp_path) as client:
        doc, path = fetch.run_fetch(
            run,
            requests,
            client=client,
            inputs=[ref],
            params={},
            out=None,
            throttle=Throttle(enabled=False),
            page_pictures=4,
        )
    result: FetchResult = doc.result
    pages = {item.candidate.id: item for item in result.items
             if item.candidate and item.requested_as == "page"}  # fmt: skip
    assert sorted(pages) == ["K1", "K2", "K3", "K4", "K5"]
    assert pages["K3"].outcome == "http_error"
    for key in ("K1", "K2", "K4", "K5"):
        assert pages[key].outcome == "fetched"
        assert len(pages[key].claim_reviews) == 1
    pictures = [item for item in result.items if item.page_image_index is not None]
    by_page: dict[str, list[FetchItem]] = {}
    for item in pictures:
        assert item.candidate is not None
        by_page.setdefault(item.candidate.id, []).append(item)
        assert item.outcome == "fetched"
        assert item.kind == "image"
        assert item.found_on == pages[item.candidate.id].final_url
        assert item.page_origin_basis == "listed"  # never `engine`: a review is not a search hit
    assert sorted(by_page) == ["K1", "K2", "K4", "K5"]
    lead = {item.requested_url for item in pictures if item.page_image_index == 0}
    assert FULLFACT_IMAGE in lead  # the lead picture is the first page picture
    assert SNOPES_IMAGE in lead
    assert path.is_file()


def test_top_limits_the_reviews_fetched(run: RunDir, factcheck_record: str) -> None:
    requests, _ = fetch.candidate_requests(run, factcheck_record, top=2)
    assert [r.url for r in requests] == [FULLFACT_URL, SNOPES_URL]


def test_a_links_record_has_nothing_to_fetch(run: RunDir, capsys: Any) -> None:
    code, _, err = cli(factcheck.main, ["links", "--run", str(run.path)], capsys)
    assert code == 0, err
    (path,) = (run.path / "factcheck").glob("factcheck-*.json")
    argv = ["--run", str(run.path), "--candidates", run.relative(path), "--offline"]
    code, _, err = cli(fetch.main, argv, capsys)
    assert code == 2
    assert "lists no reviews" in err


def test_an_edited_factcheck_record_is_not_a_candidates_file(
    run: RunDir, factcheck_record: str, capsys: Any
) -> None:
    path = run.path / factcheck_record
    path.write_text(
        path.read_text(encoding="utf-8").replace("fullfact.org/online", "evil.example/online"),
        encoding="utf-8",
    )
    argv = ["--run", str(run.path), "--candidates", factcheck_record, "--offline"]
    code, _, err = cli(fetch.main, argv, capsys)
    assert code == 2
    assert "not a recorded irr.revsearch/1, irr.factcheck/1 or irr.search/1 output" in err
