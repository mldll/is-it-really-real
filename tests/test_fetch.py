"""Tests for `fetch.py`: pages, images, visible text, dates, statements, limits (task M3-02).

No test opens a socket: responses come from `httpx.MockTransport` through `irr_common.http`
(with an injected resolver), or are recorded with it into a fixture directory and replayed by
the CLI offline (the fixture format of tests/fixtures/http/README.md). Pages and images are
synthetic, written here.
"""

import ast
import gzip
import io
import json
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import board
import fetch
import httpx
import pytest
import revsearch
from irr_common.cli import run_main
from irr_common.fetch_model import MAX_IMAGE_URLS, FetchItem, FetchResult
from irr_common.hashing import sha256_file
from irr_common.http import HttpClient, Throttle
from irr_common.outputs import recorded_output
from irr_common.robots import RobotsChecker
from irr_common.rundir import RunDir
from irr_common.visible_text import PageFacts
from PIL import Image

from tests.conftest import SCRIPTS_DIR
from tests.fixtures.make_fixtures import MediaFixtures

PUBLIC_IP = "93.184.216.34"
Route = httpx.Response | Callable[[httpx.Request], httpx.Response]


def cli(
    main: Callable[[list[str] | None], int], argv: list[str], capsys: Any
) -> tuple[int, str, str]:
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


class Site:
    """Scripted responses by URL; robots.txt answers 404 unless given; every request recorded."""

    def __init__(self, routes: dict[str, Route]) -> None:
        self.routes = routes
        self.requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.requests.append(url)
        route = self.routes.get(url)
        if route is None:
            if url.endswith("/robots.txt"):
                return httpx.Response(404, content=b"not found")
            raise AssertionError(f"unexpected request: {url}")
        return route(request) if callable(route) else route

    def client(self, tmp_path: Path, **kwargs: Any) -> HttpClient:
        kwargs.setdefault("offline", False)
        kwargs.setdefault("max_bytes", fetch.MAX_IMAGE_BYTES)
        return HttpClient(
            tmp_path / "cache",
            transport=httpx.MockTransport(self.handler),
            resolver=lambda host: [PUBLIC_IP],
            sleep=lambda s: None,
            **kwargs,
        )


def html(body: str, head: str = "", **headers: str) -> httpx.Response:
    page = f"<!doctype html><html><head>{head}</head><body>{body}</body></html>"
    return httpx.Response(
        200,
        content=page.encode("utf-8"),
        headers={"content-type": "text/html; charset=utf-8", **headers},
    )


def jpeg(color: tuple[int, int, int] = (200, 30, 30), xmp: bytes | None = None) -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", (64, 48), color)
    if xmp is None:
        image.save(buffer, "JPEG", quality=90)
    else:
        image.save(buffer, "JPEG", quality=90, xmp=xmp)
    return buffer.getvalue()


class Stream(httpx.SyncByteStream):
    """A body sent as a stream, so the client reads it raw (as from a live server)."""

    def __init__(self, data: bytes) -> None:
        self.data = data

    def __iter__(self) -> Any:
        yield self.data


def streamed(data: bytes, **headers: str) -> httpx.Response:
    return httpx.Response(200, stream=Stream(data), headers=headers)


def image_response(data: bytes) -> httpx.Response:
    return httpx.Response(200, content=data, headers={"content-type": "image/jpeg"})


def do_fetch(
    run: RunDir, client: HttpClient, urls: list[str], **kwargs: Any
) -> tuple[FetchResult, Path]:
    requests = [fetch.Request(url=url) for url in urls]
    doc, path = fetch.run_fetch(
        run,
        requests,
        client=client,
        inputs=[],
        params={},
        out=kwargs.pop("out", None),
        throttle=Throttle(enabled=False),
    )
    return doc.result, path


def item_for(result: FetchResult, url: str) -> FetchItem:
    found = [item for item in result.items if item.requested_url == url]
    assert len(found) == 1, result.items
    return found[0]


# --- AC1: a page with a redirect -----------------------------------------------------------------


def test_a_page_is_stored_with_its_text_and_final_url(run: RunDir, tmp_path: Path) -> None:
    site = Site(
        {
            "https://old.example.org/story": httpx.Response(
                301, headers={"location": "https://news.example.org/story"}
            ),
            "https://news.example.org/story": html(
                "<p>Flood in the old town.</p>", "<title>Flood</title>"
            ),
        }
    )
    result, _ = do_fetch(run, site.client(tmp_path), ["https://old.example.org/story"])
    item = item_for(result, "https://old.example.org/story")
    assert (item.outcome, item.status, item.kind) == ("fetched", 200, "page")
    assert item.final_url == "https://news.example.org/story"
    assert item.title is not None
    assert item.title.text == "Flood"
    assert item.body is not None
    assert item.text is not None
    assert item.body.path.endswith(".html")
    assert item.text.path.endswith(".txt")
    for file in (item.body, item.text):
        assert sha256_file(run.path / file.path) == file.sha256
    assert (run.path / item.text.path).read_text(encoding="utf-8") == "Flood in the old town.\n"
    assert item.sha1_base32 is not None
    assert len(item.sha1_base32) == 32


def test_every_redirect_hop_is_recorded_and_replayed(run: RunDir, tmp_path: Path) -> None:
    """M5-06 AC3 (ADR-0025 section 3): a two-hop redirect writes `redirects` in order, secrets
    redacted as in `final_url`; the recorded response replays offline with the same chain."""
    start = "https://sho.rt/Ab3?key=SECRET123"
    hop = "https://news.example.org/search?q=flood+photo"
    final = "https://news.example.org/results/77"
    site = Site(
        {
            start: httpx.Response(302, headers={"location": hop}),
            hop: httpx.Response(301, headers={"location": "/results/77"}),
            final: html("<p>No results.</p>"),
        }
    )
    record_dir = tmp_path / "recorded"
    result, _ = do_fetch(run, site.client(tmp_path, record_dir=record_dir), [start])
    (item,) = result.items
    assert item.redirects == [hop, final]
    assert item.final_url == final
    assert item.requested_url == "https://sho.rt/Ab3?key=REDACTED"
    offline = HttpClient(tmp_path / "other-cache", offline=True, fixtures_dir=record_dir)
    replayed, _ = do_fetch(run, offline, [start], out="pages/fetch-replayed.json")
    assert replayed.items[0].redirects == [hop, final]


def test_an_item_without_a_redirect_records_none(run: RunDir, tmp_path: Path) -> None:
    site = Site({"https://news.example.org/a": html("<p>Flood.</p>")})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://news.example.org/a"])
    assert result.items[0].redirects == []


# --- AC2: hidden content ----------------------------------------------------------------------


HIDDEN_PAGE = (
    "<p>Visible one.</p>"
    "<script>hidden script</script><style>hidden style</style><noscript>hidden noscript</noscript>"
    "<template>hidden template</template><svg><text>hidden svg</text></svg>"
    "<iframe>hidden iframe</iframe><object>hidden object</object><!-- hidden comment -->"
    '<div hidden>hidden attribute</div><div aria-hidden="true">hidden aria</div>'
    '<span style="display: none">hidden display</span>'
    '<span style="visibility:hidden">hidden visibility</span>'
    '<span style="font-size:0px">hidden fontsize</span>'
    '<span style="opacity: 0">hidden opacity</span>'
    '<span style="color:#fff;background-color:#FFF">hidden samecolour</span>'
    "<p>Vis\u200dible\ufe0f two\u3164.</p>"
)


def test_hidden_content_and_invisible_characters_are_not_in_the_text(
    run: RunDir, tmp_path: Path
) -> None:
    site = Site(
        {"https://example.org/p": html(HIDDEN_PAGE, "<title>t</title><meta name=x content=hidden>")}
    )
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/p"])
    item = item_for(result, "https://example.org/p")
    assert item.text is not None
    text = (run.path / item.text.path).read_text(encoding="utf-8")
    assert text == "Visible one.\nVisible two.\n"
    assert "hidden" not in text


# --- AC3: dates -----------------------------------------------------------------------------


def test_dates_from_jsonld_meta_time_and_last_modified(run: RunDir, tmp_path: Path) -> None:
    head = (
        '<script type="application/ld+json">{"@type":"NewsArticle",'
        '"datePublished":"2019-05-17T14:32:10+02:00"}</script>'
        '<meta property="article:published_time" content="2019-05-17T12:00:00Z">'
    )
    body = '<p>Posted <time datetime="2019-05-18T08:00:00-04:00">May 18</time>, also '
    body += '<time datetime="2019-05-18 08:00">local</time>.</p>'
    page = html(body, head, **{"last-modified": "Fri, 17 May 2019 15:00:00 GMT"})
    site = Site({"https://example.org/d": page})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/d"])
    dates = {
        (d.source, d.raw.text): d.value for d in item_for(result, "https://example.org/d").dates
    }
    assert dates == {
        ("http_last_modified", "Fri, 17 May 2019 15:00:00 GMT"): "2019-05-17T15:00:00Z",
        ("jsonld_date_published", "2019-05-17T14:32:10+02:00"): "2019-05-17T12:32:10Z",
        ("og_published_time", "2019-05-17T12:00:00Z"): "2019-05-17T12:00:00Z",
        ("time_element", "2019-05-18T08:00:00-04:00"): "2019-05-18T12:00:00Z",
        ("time_element", "2019-05-18 08:00"): None,
    }


# --- AC4: credits and AI statements -----------------------------------------------------------


CREDITS_PAGE = (
    "<p>Photo: Jane Doe for the Example Gazette.</p><p>Photograph by J. Smith.</p>"
    "<p>\u00a9 Example Agency 2019</p><p>Credit: Agency X</p><p>Courtesy of the museum.</p>"
    "<p>This picture is AI-generated, the artist says.</p>"
)


def test_credits_and_ai_statements_match_the_rules(run: RunDir, tmp_path: Path) -> None:
    head = '<meta name="author" content="Jane Doe">'
    head += '<script type="application/ld+json">'
    head += '{"author":{"@type":"Person","name":"J. Smith"}}</script>'
    site = Site({"https://example.org/c": html(CREDITS_PAGE, head)})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/c"])
    item = item_for(result, "https://example.org/c")
    rules = {s.rule for s in item.attributions}
    assert rules == {
        "meta:author",
        "jsonld:author",
        "photo-credit",
        "photograph-by",
        "copyright-sign",
        "credit-line",
        "courtesy-of",
    }
    assert [s.rule for s in item.ai_statements] == ["ai-generated"]
    assert "AI-generated" in item.ai_statements[0].excerpt.text
    assert item.ai_statements[0].excerpt.untrusted is True


@pytest.mark.parametrize(
    "sentence",
    [
        "This picture is not AI-generated.",
        "No, it was never made with AI.",
        "It falsely claimed the photo was generated by AI.",
    ],
)
def test_negated_ai_statements_do_not_count(run: RunDir, tmp_path: Path, sentence: str) -> None:
    site = Site({"https://example.org/n": html(f"<p>{sentence}</p>")})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/n"])
    assert item_for(result, "https://example.org/n").ai_statements == []


@pytest.mark.parametrize(
    ("sentence", "rule"),
    [
        ("Generated with AI by the poster.", "generated-with-ai"),
        ("Made with AI for this story.", "made-with-ai"),
        ("The image was created with Midjourney.", "created-with-tool"),
        ("Label: AI info.", "platform-ai-label"),
    ],
)
def test_each_ai_rule_matches(run: RunDir, tmp_path: Path, sentence: str, rule: str) -> None:
    site = Site({"https://example.org/r": html(f"<p>{sentence}</p>")})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/r"])
    assert [s.rule for s in item_for(result, "https://example.org/r").ai_statements] == [rule]


XMP = (
    b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF '
    b'xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
    b'<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/" '
    b'xmlns:Iptc4xmpExt="http://iptc.org/std/Iptc4xmpExt/2008-02-29/" '
    b'Iptc4xmpExt:DigitalSourceType="http://cv.iptc.org/newscodes/digitalsourcetype/trainedAlgorithmicMedia">'
    b"<dc:creator><rdf:Seq><rdf:li>Jane Doe</rdf:li></rdf:Seq></dc:creator>"
    b"</rdf:Description></rdf:RDF></x:xmpmeta>"
)


def test_an_image_gets_its_metadata_credit_and_ai_declaration(run: RunDir, tmp_path: Path) -> None:
    data = jpeg(xmp=XMP)
    site = Site({"https://cdn.example.org/a.jpg": image_response(data)})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://cdn.example.org/a.jpg"])
    item = item_for(result, "https://cdn.example.org/a.jpg")
    assert (item.outcome, item.kind) == ("fetched", "image")
    assert item.body is not None
    assert item.body.path.startswith("pages/images/")
    assert item.body.path.endswith(".jpg")
    assert item.text is None
    assert [s.rule for s in item.ai_statements] == ["metadata:xmp-digital-source-type"]
    assert [(s.rule, s.excerpt.text) for s in item.attributions] == [("XMP-dc:Creator", "Jane Doe")]


# --- AC5: robots.txt --------------------------------------------------------------------------


def test_robots_disallow_404_and_503(run: RunDir, tmp_path: Path) -> None:
    site = Site(
        {
            "https://a.example.org/robots.txt": httpx.Response(
                200, content=b"User-agent: *\nDisallow: /private\n"
            ),
            "https://a.example.org/public": html("<p>ok</p>"),
            "https://b.example.org/page": html("<p>ok</p>"),
            "https://c.example.org/robots.txt": httpx.Response(503),
        }
    )
    urls = [
        "https://a.example.org/private/1",
        "https://a.example.org/private/2",
        "https://a.example.org/public",
        "https://b.example.org/page",
        "https://c.example.org/page",
    ]
    result, _ = do_fetch(run, site.client(tmp_path, max_retries=0), urls)
    outcomes = {item.requested_url: item.outcome for item in result.items}
    assert outcomes == {
        "https://a.example.org/private/1": "robots_disallowed",
        "https://a.example.org/private/2": "robots_disallowed",
        "https://a.example.org/public": "fetched",
        "https://b.example.org/page": "fetched",
        "https://c.example.org/page": "robots_unreadable",
    }
    assert "https://a.example.org/private/1" not in site.requests
    assert site.requests.count("https://a.example.org/robots.txt") == 1  # cached per host


# M11-09: `robots.txt` without a usable answer is not a refusal


def no_answer(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectError("refused", request=request)


UNREADABLE: dict[str, Callable[[], Route]] = {
    "503": lambda: httpx.Response(503),
    "500": lambda: httpx.Response(500),
    "304": lambda: httpx.Response(304),
    "network failure": lambda: no_answer,
    "too large": lambda: streamed(b"#" * 5000, **{"content-type": "text/plain"}),
    "refused encoding": lambda: streamed(b"x", **{"content-encoding": "br"}),
}
ROBOTS_URL = "https://example.org/robots.txt"
PAGE_URLS = ["https://example.org/a", "https://example.org/b"]


@pytest.mark.parametrize("answer", list(UNREADABLE.values()), ids=list(UNREADABLE))
def test_m11_09_an_unread_robots_file_is_told_apart_from_a_refusal(
    run: RunDir, tmp_path: Path, answer: Callable[[], Route]
) -> None:
    site = Site({ROBOTS_URL: answer()})  # a request for a page would fail the test
    result, _ = do_fetch(run, site.client(tmp_path, max_retries=0, max_bytes=1000), PAGE_URLS)
    assert [item.outcome for item in result.items] == ["robots_unreadable"] * 2
    assert site.requests == [ROBOTS_URL]
    for item in result.items:
        assert (item.final_url, item.status, item.content_type) == (None, None, None)
        assert (item.kind, item.body, item.text, item.notes) == (None, None, None, [])


def test_m11_09_a_robots_file_over_the_time_limit_is_unreadable(
    run: RunDir, tmp_path: Path
) -> None:
    class Clock:
        now = 0.0

    clock = Clock()

    def slow(request: httpx.Request) -> httpx.Response:
        clock.now += 61
        return httpx.Response(200, content=b"")

    site = Site({ROBOTS_URL: slow})
    result, _ = do_fetch(run, site.client(tmp_path, clock=lambda: clock.now), PAGE_URLS)
    assert [item.outcome for item in result.items] == ["robots_unreadable"] * 2
    assert site.requests == [ROBOTS_URL]


def test_m11_09_disallow_all_stays_a_refusal(run: RunDir, tmp_path: Path) -> None:
    site = Site({ROBOTS_URL: httpx.Response(200, content=b"User-agent: *\nDisallow: /\n")})
    result, _ = do_fetch(run, site.client(tmp_path), PAGE_URLS)
    assert [item.outcome for item in result.items] == ["robots_disallowed"] * 2


@pytest.mark.parametrize("status", [403, 404, 429])
def test_m11_09_a_4xx_robots_answer_still_allows_all(
    run: RunDir, tmp_path: Path, status: int
) -> None:
    pages = {url: html("<p>ok</p>") for url in PAGE_URLS}
    site = Site({ROBOTS_URL: httpx.Response(status), **pages})
    result, _ = do_fetch(run, site.client(tmp_path, max_retries=0), PAGE_URLS)
    assert [item.outcome for item in result.items] == ["fetched"] * 2


def test_m11_09_offline_without_a_recorded_robots_file_stays_unavailable(
    run: RunDir, tmp_path: Path
) -> None:
    page = "https://example.org/a"
    site = Site({page: html("<p>ok</p>")})
    site.client(tmp_path).get(page)  # the page is in the cache, its robots.txt is not
    other = "https://other.example.net/b"
    site.routes[other] = html("<p>ok</p>")
    do_fetch(run, site.client(tmp_path), [other])
    result, _ = do_fetch(run, site.client(tmp_path, offline=True), [page, other])
    assert item_for(result, page).outcome == "unavailable"
    assert item_for(result, other).outcome == "fetched"


@pytest.mark.parametrize("name", ["503", "500", "network failure", "too large", "refused encoding"])
def test_m11_09_a_second_call_asks_again_and_fetches_when_the_site_is_back(
    run: RunDir, tmp_path: Path, name: str
) -> None:
    page = "https://example.org/a"
    site = Site({ROBOTS_URL: UNREADABLE[name](), page: html("<p>Back.</p>")})
    limits = {"max_retries": 0, "max_bytes": 1000}
    first, first_path = do_fetch(run, site.client(tmp_path, **limits), [page])
    assert item_for(first, page).outcome == "robots_unreadable"
    site.routes[ROBOTS_URL] = httpx.Response(404)
    second, second_path = do_fetch(run, site.client(tmp_path, **limits), [page])
    assert item_for(second, page).outcome == "fetched"
    assert site.requests == [ROBOTS_URL, ROBOTS_URL, page]
    assert first_path != second_path  # the first record stays as it was


@pytest.mark.parametrize("status", [300, 301, 304])
def test_m11_09_a_final_3xx_robots_answer_stays_in_the_cache(
    run: RunDir, tmp_path: Path, status: int
) -> None:
    """What is cached did not change with M11-09: a 3xx answer that leads nowhere is kept as any
    answer below 400, so the next call does not ask again (a follow-up of the task)."""
    page = "https://example.org/a"
    site = Site({ROBOTS_URL: httpx.Response(status), page: html("<p>Back.</p>")})
    for _ in range(2):
        result, _path = do_fetch(run, site.client(tmp_path), [page])
        assert item_for(result, page).outcome == "robots_unreadable"
    assert site.requests == [ROBOTS_URL]


def test_m11_09_the_summary_tells_the_two_outcomes_apart(run: RunDir, tmp_path: Path) -> None:
    refusing, down = "https://a.example.org/x", "https://c.example.org/y"
    site = Site(
        {
            "https://a.example.org/robots.txt": httpx.Response(
                200, content=b"User-agent: *\nDisallow: /\n"
            ),
            "https://c.example.org/robots.txt": httpx.Response(503),
        }
    )
    doc, path = fetch.run_fetch(
        run,
        [fetch.Request(url=refusing), fetch.Request(url=down)],
        client=site.client(tmp_path, max_retries=0),
        inputs=[],
        params={},
        out=None,
        throttle=Throttle(enabled=False),
    )
    lines = fetch.summary_lines(doc, run.relative(path))
    assert lines[0] == "items: 2 (robots_disallowed 1, robots_unreadable 1)"
    (unread,) = [line for line in lines if down in line]
    assert unread.startswith("robots_unreadable ")
    assert unread.endswith(f"{down} robots.txt could not be read: page not requested")
    (refused,) = [line for line in lines if refusing in line]
    assert refused.endswith(refusing)


# --- AC6: candidates --------------------------------------------------------------------------


def test_candidates_fetch_pages_and_images_with_their_candidate(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    results = tmp_path / "results.txt"
    results.write_text(
        "https://example.org/p1\thttps://cdn.example.org/1.jpg\n"
        "https://example.net/p2\thttps://cdn.example.org/1.jpg\n"
        "https://example.com/p3\n",
        encoding="utf-8",
    )
    argv = ["import", "--run", str(run.path), "--engine", "bing", "--results", str(results)]
    assert cli(revsearch.main, argv, capsys)[0] == 0
    rev = next(run.path.glob("search/revsearch-bing-*.json"))
    rev_rel = run.relative(rev)
    site = Site(
        {
            "https://example.org/p1": html("<p>one</p>"),
            "https://example.net/p2": html("<p>two</p>"),
            "https://cdn.example.org/1.jpg": image_response(jpeg()),
        }
    )
    requests, ref = fetch.candidate_requests(run, rev_rel, top=2)
    assert ref.path == rev_rel
    doc, _ = fetch.run_fetch(
        run,
        requests,
        client=site.client(tmp_path),
        inputs=[ref],
        params={},
        out=None,
        throttle=Throttle(enabled=False),
    )
    items = doc.result.items
    assert [(i.requested_url, i.candidate.id if i.candidate else None) for i in items] == [
        ("https://cdn.example.org/1.jpg", "K1"),
        ("https://cdn.example.org/1.jpg", "K2"),
        ("https://example.net/p2", "K2"),
        ("https://example.org/p1", "K1"),
    ]
    assert site.requests.count("https://cdn.example.org/1.jpg") == 1  # fetched once
    images = [i for i in items if i.kind == "image"]
    assert {i.found_on for i in images} == {"https://example.org/p1", "https://example.net/p2"}
    assert all(i.candidate and i.candidate.revsearch_sha256 == ref.sha256 for i in items)
    assert doc.inputs == [ref]


def test_a_candidates_file_that_is_not_a_revsearch_output_is_refused(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    fake = run.path / "search" / "fake.json"
    fake.parent.mkdir(parents=True)
    fake.write_text("{}", encoding="utf-8")
    code, _, err = cli(
        fetch.main, ["--run", str(run.path), "--candidates", "search/fake.json"], capsys
    )
    assert code == 2
    assert "recorded irr.revsearch/1" in err


# --- AC7: limits ------------------------------------------------------------------------------


def test_limits_size_encoding_and_deadline(run: RunDir, tmp_path: Path) -> None:
    big_page = "<p>" + "x" * (fetch.MAX_PAGE_BYTES + 10) + "</p>"
    bomb = gzip.compress(b"<html>" + b" " * (fetch.MAX_IMAGE_BYTES + 1))

    class Clock:
        now = 0.0

    clock = Clock()

    def slow(request: httpx.Request) -> httpx.Response:
        clock.now += 61
        return html("<p>late</p>")

    site = Site(
        {
            "https://example.org/big": html(big_page),
            "https://example.org/bomb": streamed(
                bomb, **{"content-type": "text/html", "content-encoding": "gzip"}
            ),
            "https://example.org/br": streamed(
                b"x", **{"content-type": "text/html", "content-encoding": "br"}
            ),
            "https://example.org/slow": slow,
        }
    )
    client = site.client(tmp_path, clock=lambda: clock.now)
    urls = [
        "https://example.org/big",
        "https://example.org/bomb",
        "https://example.org/br",
        "https://example.org/slow",
    ]
    result, _ = do_fetch(run, client, urls)
    outcomes = {item.requested_url: (item.outcome, item.body) for item in result.items}
    assert outcomes == {
        "https://example.org/big": ("too_large", None),
        "https://example.org/bomb": ("too_large", None),
        "https://example.org/br": ("refused", None),
        "https://example.org/slow": ("unavailable", None),
    }
    assert not list((run.path / "pages").glob("*.html"))


def test_gzip_and_deflate_bodies_are_decoded(run: RunDir, tmp_path: Path) -> None:
    page = b"<!doctype html><p>packed</p>"
    site = Site(
        {
            "https://example.org/gz": streamed(
                gzip.compress(page), **{"content-type": "text/html", "content-encoding": "gzip"}
            ),
            "https://example.org/zl": streamed(
                zlib.compress(page), **{"content-type": "text/html", "content-encoding": "deflate"}
            ),
            "https://example.org/raw": streamed(
                zlib.compress(page)[2:-4],
                **{"content-type": "text/html", "content-encoding": "deflate"},
            ),
        }
    )
    result, _ = do_fetch(
        run,
        site.client(tmp_path),
        ["https://example.org/gz", "https://example.org/zl", "https://example.org/raw"],
    )
    for item in result.items:
        assert item.outcome == "fetched"
        assert item.text is not None
        assert (run.path / item.text.path).read_text(encoding="utf-8") == "packed\n"


# --- AC9-AC11: offline replay, determinism, recorded output -----------------------------------


def record(tmp_path: Path, routes: dict[str, Route], urls: list[str]) -> Path:
    """Record `urls` (and their robots.txt) into a fixture directory through a recording client."""
    fixtures = tmp_path / "fixtures"
    site = Site(routes)
    client = site.client(tmp_path / "rec", record_dir=fixtures)
    checker = RobotsChecker(client)
    for url in urls:
        checker.allowed(url)
        client.get(url)
    return fixtures


def test_offline_replay_misses_and_determinism(
    run: RunDir, tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixtures = record(
        tmp_path, {"https://example.org/a": html("<p>A page.</p>")}, ["https://example.org/a"]
    )
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(fixtures))
    base = ["--run", str(run.path), "--offline", "--url", "https://example.org/a"]
    outs = []
    for name in ("one", "two"):
        code, _out, err = cli(
            fetch.main,
            [*base, "--url", "https://example.org/missing", "--out", f"pages/{name}.json"],
            capsys,
        )
        assert code == 0, err
        outs.append(json.loads((run.path / f"pages/{name}.json").read_text(encoding="utf-8")))
    assert outs[0]["result"] == outs[1]["result"]
    items = {i["requested_url"]: i["outcome"] for i in outs[0]["result"]["items"]}
    assert items == {
        "https://example.org/a": "fetched",
        "https://example.org/missing": "unavailable",
    }
    urls = {r["url"] for r in outs[0]["network"]["requests"]}
    assert {"https://example.org/robots.txt", "https://example.org/a"} <= urls
    path = run.path / "pages/one.json"
    assert recorded_output(run, "pages/one.json", sha256_file(path), "irr.fetch/1") is not None
    text_rel = next(i for i in outs[0]["result"]["items"] if i["text"])["text"]["path"]
    assert recorded_output(run, text_rel, sha256_file(run.path / text_rel), "irr.fetch/1") is None
    code, _, err = cli(
        fetch.main,
        ["--run", str(run.path), "--offline", "--url", "https://example.org/missing"],
        capsys,
    )
    assert code == 3
    assert "no recorded response" in err


def test_out_outside_the_run_is_refused(run: RunDir, capsys: Any) -> None:
    argv = [
        "--run",
        str(run.path),
        "--url",
        "https://example.org/",
        "--out",
        "../x.json",
        "--offline",
    ]
    assert cli(fetch.main, argv, capsys)[0] == 4


# --- AC12: contract ---------------------------------------------------------------------------


def test_help_says_what_a_fetched_page_means(capsys: Any) -> None:
    with pytest.raises(SystemExit):
        fetch.main(["--help"])
    text = " ".join(capsys.readouterr().out.split())
    assert "nothing here checks them" in text
    assert "not evidence that the page does not exist" in text


def test_fetch_opens_no_connection_of_its_own() -> None:
    tree = ast.parse((SCRIPTS_DIR / "fetch.py").read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert not imported & {"socket", "httpx", "httpcore", "urllib3", "requests", "http"}


# --- review findings ---------------------------------------------------------------------------


@pytest.mark.parametrize("charset", ["idna", "rot13", "base64", "no-such-charset"])
def test_a_hostile_charset_falls_back_to_utf8(run: RunDir, tmp_path: Path, charset: str) -> None:
    page = httpx.Response(
        200,
        content=b"<!doctype html><p>caf\xc3\xa9</p>",
        headers={"content-type": f"text/html; charset={charset}"},
    )
    site = Site({"https://example.org/cs": page})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/cs"])
    item = item_for(result, "https://example.org/cs")
    assert item.outcome == "fetched"
    assert item.text is not None
    assert (run.path / item.text.path).read_text(encoding="utf-8") == "caf\u00e9\n"


def test_urls_and_headers_in_the_envelope_are_visible_ascii_and_bounded(
    run: RunDir, tmp_path: Path
) -> None:
    body = (
        '<img src="/a\u200b\u202eb.jpg"><img src="/a b.jpg#1"><img src="/a b.jpg#2">'
        '<img src="/' + "x" * 3000 + '.jpg">'
    )
    page = httpx.Response(
        200,
        content=f"<!doctype html><p>{body}</p>".encode(),
        headers={"content-type": "text/html; x=" + "y" * 500},
    )
    site = Site({"https://example.org/u": page})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/u"])
    item = item_for(result, "https://example.org/u")
    assert item.image_urls == [
        "https://example.org/a%E2%80%8B%E2%80%AEb.jpg",
        "https://example.org/a%20b.jpg",
    ]
    assert item.content_type is not None
    assert len(item.content_type) <= 200


def test_a_literal_ip_url_is_refused_not_robots_disallowed(run: RunDir, tmp_path: Path) -> None:
    site = Site({})
    result, _ = do_fetch(run, site.client(tmp_path), ["https://10.0.0.1/a", "http://localhost/b"])
    assert {item.outcome for item in result.items} == {"refused"}
    assert site.requests == []


def test_safe_url_keeps_idn_hosts_and_encodes_the_rest() -> None:
    assert (
        fetch.safe_url("https://b\u00fccher.example/a b") == "https://xn--bcher-kva.example/a%20b"
    )


@pytest.mark.parametrize(
    "host",
    ["le\u00dfurligneurs.eu", "LE\u1e9eURLIGNEURS.eu", "\u03b2\u03cc\u03bb\u03bf\u03c2.com"],
)
def test_safe_url_names_the_host_the_client_connects_to(host: str) -> None:
    """M9-07: `\u00df` and `\u03c2` stay their own letters, as in the HTTP client's IDNA 2008, so a
    look-alike of a listed site (`lessurligneurs.eu`) is never recorded under its name."""
    connected = httpx.URL(f"https://{host}/a").raw_host.decode("ascii")
    assert connected.startswith("xn--")
    assert fetch.safe_url(f"https://{host}/a") == f"https://{connected}/a"


def test_a_meta_utf16_declaration_is_read_as_utf8() -> None:
    page = b'<!doctype html><meta charset="utf-16"><p>caf\xc3\xa9</p>'
    text, guessed = fetch.decode_page(page, "text/html")
    assert "caf\u00e9" in text
    assert guessed is False


# --- M4-09: robots answers replay, lazy-loaded page pictures --------------------------------


@pytest.mark.parametrize("status", [400, 401, 403, 429])
def test_a_4xx_robots_answer_replays_offline_from_the_cache(
    run: RunDir, tmp_path: Path, status: int
) -> None:
    site = Site(
        {
            "https://example.org/robots.txt": httpx.Response(status),
            "https://example.org/a": html("<p>A page.</p>"),
        }
    )
    live, _ = do_fetch(run, site.client(tmp_path, max_retries=0), ["https://example.org/a"])
    assert item_for(live, "https://example.org/a").outcome == "fetched"
    replay, _ = do_fetch(
        run, site.client(tmp_path, offline=True), ["https://example.org/a"], out="pages/r.json"
    )
    assert item_for(replay, "https://example.org/a").outcome == "fetched"
    assert site.requests == ["https://example.org/robots.txt", "https://example.org/a"]


LAZY_PAGE = (
    '<img src="a.jpg"><img srcset="b.jpg 480w, c.jpg 1200w">'
    '<picture><source srcset="d.jpg 2x, e.jpg 1x"><img src="a.jpg"></picture>'
    '<img data-src="f.jpg"><img srcset="/img/og.jpg 2x"><img data-lazy-src="c.jpg#x">'
    '<img data-src="javascript:alert(1)"><img srcset="data:image/png;base64,AAAA 2x">'
    '<img data-original="../up/g.jpg">'
)


def test_srcset_and_data_src_pictures_follow_img_src(run: RunDir, tmp_path: Path) -> None:
    site = Site(
        {
            "https://old.example.org/p": httpx.Response(
                301, headers={"location": "https://news.example.org/s/story"}
            ),
            "https://news.example.org/s/story": html(
                LAZY_PAGE,
                '<meta property="og:image" content="/img/og.jpg">'
                '<meta name="twitter:image" content="https://cdn.example.org/t.jpg">',
            ),
        }
    )
    result, _ = do_fetch(run, site.client(tmp_path), ["https://old.example.org/p"])
    base = "https://news.example.org/s/"
    assert item_for(result, "https://old.example.org/p").image_urls == [
        "https://news.example.org/img/og.jpg",
        "https://cdn.example.org/t.jpg",
        base + "a.jpg",
        base + "c.jpg",
        base + "d.jpg",
        base + "f.jpg",
        "https://news.example.org/up/g.jpg",
    ]


def test_page_image_urls_order_and_cap() -> None:
    facts = PageFacts(
        images=[f"s{i}.jpg" for i in range(30)],
        srcset_images=[f"w{i}.jpg" for i in range(30)],
        lazy_images=["s0.jpg", "z.jpg"],
    )
    urls, more = fetch.page_image_urls(facts, "https://example.org/")
    assert urls[:31] == [f"https://example.org/s{i}.jpg" for i in range(30)] + [
        "https://example.org/w0.jpg"
    ]
    assert len(urls) == MAX_IMAGE_URLS == 50
    assert more is True


def test_base_href_is_not_read_for_any_picture_address(run: RunDir, tmp_path: Path) -> None:
    body = '<img src="s.jpg"><img srcset="w.jpg 2x"><img data-src="d.jpg">'
    site = Site(
        {"https://example.org/a/p": html(body, '<base href="https://other.example.net/x/">')}
    )
    result, _ = do_fetch(run, site.client(tmp_path), ["https://example.org/a/p"])
    assert item_for(result, "https://example.org/a/p").image_urls == [
        "https://example.org/a/s.jpg",
        "https://example.org/a/w.jpg",
        "https://example.org/a/d.jpg",
    ]


def test_a_repeated_fetch_never_replaces_a_recorded_fetch_output(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    """ADR-0023 section 3.1 as amended in M4-13 (maintainer decision 2026-11-10): a retry with
    the same URL list writes `pages/fetch-<sha8>-2.json`, leaving the first output (and the
    picture it fetched, now answering 404) recorded for `match.py` and the board; `--out` onto a
    recorded fetch output is refused (exit 4), also once the file was deleted."""
    url = "https://img.example.org/old.jpg"
    first, first_path = do_fetch(run, Site({url: image_response(jpeg())}).client(tmp_path), [url])
    assert item_for(first, url).outcome == "fetched"
    assert run.relative(first_path).startswith("pages/fetch-")
    gone = Site({url: httpx.Response(404, content=b"gone")})
    second, second_path = do_fetch(run, gone.client(tmp_path / "c2"), [url])
    assert item_for(second, url).outcome == "http_error"
    assert run.relative(second_path) == run.relative(first_path).removesuffix(".json") + "-2.json"
    assert recorded_output(run, run.relative(first_path), sha256_file(first_path),
                           "irr.fetch/1") is not None  # fmt: skip
    _, third_path = do_fetch(run, gone.client(tmp_path / "c3"), [url])
    assert third_path.name.endswith("-3.json")
    argv = ["--run", str(run.path), "--offline", "--url", url, "--out", run.relative(first_path)]
    code, _, err = cli(fetch.main, argv, capsys)
    assert code == 4
    assert "refusing to replace the recorded fetch output" in err
    first_path.unlink()
    code, _, err = cli(fetch.main, argv, capsys)
    assert code == 4
