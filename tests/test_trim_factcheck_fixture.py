"""Tests for `scripts/dev/trim_factcheck_fixture.py` (M5-09): the trimmer keeps exactly its
allowlist, the privacy check fails on each planted leak, and no command prints a removed or
matched value. Synthetic inputs only: every name, address and key below is invented."""

import getpass
import json
from pathlib import Path
from typing import Any

import fetch
import pytest
import trim_factcheck_fixture as tf
from irr_common.hashing import sha256_bytes
from irr_common.http import cache_key
from irr_common.jsonio import canonical_dumps
from irr_common.visible_text import parse_page

PAGE_URL = "https://checks.example-news.org/fact-check/old-flood-photo/"
TRACKED_URL = PAGE_URL + "?utm_source=feed&fbclid=AbC123"

# Planted values: none may appear in a trimmed file or in any report.
NAMES = ("Jane Quilliam-Doe", "Rob Example-Writer", "Sam Posterperson", "Ed Itorname")
EMAIL = "jane.quilliam@example-news.org"
GRAVATAR = "https://secure.gravatar.com/avatar/0a1b2c3d4e5f60718293a4b5c6d7e8f9"
PERSON_ID = "https://checks.example-news.org/#/schema/person/9f8e7d6c5b4a"
POST = "https://www.facebook.com/some.person.example/posts/1234567890"
TWEET = "https://twitter.com/someone_example/status/1790000000000000001"
WAYBACK_TWEET = "https://web.archive.org/web/20260101000000/" + TWEET
GOOGLE_KEY = "AIzaSyD-plantedKEYvalue0123456789abcdEf"  # AIza and 35 characters, the key's form
ARTICLE_BODY = "Planted article body sentence that must be dropped."
COMMENT_TEXT = "Planted comment text that must be dropped."
CLAIMANT = "Planted Claimant Name"


def synthetic_page() -> str:
    review = {
        "@context": "https://schema.org",
        "@type": "ClaimReview",
        "@id": PERSON_ID,
        "url": PAGE_URL,
        "datePublished": "2026-03-02",
        "claimReviewed": "A photo shows this week's flood",
        "articleBody": ARTICLE_BODY,
        "comment": {"@type": "Comment", "text": COMMENT_TEXT},
        "author": {
            "@type": "Organization",
            "name": "Example News Checks",
            "url": "https://checks.example-news.org/",
            "logo": {"@type": "ImageObject", "url": "https://checks.example-news.org/logo.png"},
            "sameAs": ["https://twitter.com/examplenewschecks", "https://en.wikipedia.org/x"],
            "email": EMAIL,
        },
        "editor": {"name": NAMES[3]},
        "reviewRating": {
            "@type": "Rating",
            "ratingValue": 1,
            "bestRating": 5,
            "worstRating": 1,
            "alternateName": "False",
            "ratingExplanation": "dropped",
        },
        "image": {
            "@type": "ImageObject",
            "contentUrl": "https://checks.example-news.org/img/flood.jpg",
            "url": "https://checks.example-news.org/img/flood-small.jpg",
            "width": 1200,
            "height": 630,
            "caption": "dropped",
        },
        "itemReviewed": {
            "@type": "Claim",
            "datePublished": "2026-03-01",
            "name": "dropped",
            "author": {"name": NAMES[2], "sameAs": POST},
            "appearance": [
                {"@type": "ImageObject", "contentUrl": "https://checks.example-news.org/img/s.jpg"},
                {"@type": "CreativeWork", "url": POST, "headline": "dropped"},
                {"@type": "CreativeWork", "url": WAYBACK_TWEET},
            ],
        },
    }
    article = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "NewsArticle",
                "headline": "Old flood photo",
                "dateModified": "2026-03-03",
                "description": "dropped",
                "author": [
                    {
                        "@type": "Person",
                        "@id": PERSON_ID,
                        "name": NAMES[0],
                        "image": GRAVATAR,
                        "description": "dropped",
                    },
                    NAMES[1],
                ],
                "publisher": {"@type": "Organization", "name": "Example News Checks"},
                "mainEntityOfPage": {"@id": PAGE_URL},
            }
        ],
    }
    return f"""<!doctype html>
<html lang="en">
<head>
<title>Old flood photo | Example News Checks</title>
<meta name="description" content="The photo is from 2019.">
<meta name="author" content="{NAMES[0]}">
<meta property="article:author" content="https://www.facebook.com/{NAMES[0]}">
<meta name="twitter:creator" content="@someone_example">
<meta property="fb:app_id" content="1234567890">
<meta property="og:title" content="Old flood photo">
<meta property="og:url" content="{PAGE_URL}">
<meta property="og:site_name" content="Example News Checks">
<meta property="og:image" content="https://checks.example-news.org/img/flood.jpg">
<meta property="og:image:width" content="1200">
<meta name="twitter:image" content="https://checks.example-news.org/img/flood-tw.jpg">
<link rel="canonical" href="{PAGE_URL}">
<link rel="stylesheet" href="/s.css">
<script>window.__APP__ = {{"firebaseConfig": {{"apiKey": "{GOOGLE_KEY}"}}}};
gtag('config', 'G-ABCDEFGH12');</script>
<script type="application/ld+json">{json.dumps(review)}</script>
<script type="application/ld+json">{json.dumps(article)}</script>
<script type="application/ld+json">{{"broken": }}</script>
</head>
<body>
<p>Write to {EMAIL}.</p>
<img src="/img/flood.jpg">
<img src="https://stats.example-news.org/matomo.php?idsite=3">
<img src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">
<img src="/img/a.jpg" srcset="/img/a-400.jpg 400w, /img/a-1200.jpg 1200w">
<img data-src="/img/lazy.jpg">
<a href="{POST}">the post</a>
</body>
</html>
"""


def write_entry(
    directory: Path,
    url: str,
    body: bytes,
    content_type: str,
    *,
    extra_headers: dict[str, str] | None = None,
) -> Path:
    key = cache_key("GET", url, b"")
    entry = {
        "bytes": len(body),
        "format": "irr.http-entry/1",
        "headers": {
            "content-type": content_type,
            "content-length": str(len(body)),
            "date": "Mon, 02 Mar 2026 10:00:00 GMT",
            **(extra_headers or {}),
        },
        "key": key,
        "method": "GET",
        "recorded_at": "2026-03-02T10:00:00Z",
        "request_url": url,
        "sha256": sha256_bytes(body),
        "status": 200,
        "url": url,
    }
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{key}.body").write_bytes(body)
    (directory / f"{key}.json").write_text(canonical_dumps(entry), encoding="utf-8")
    return directory / f"{key}.json"


def run_main(argv: list[str], capsys: Any) -> tuple[int, str]:
    code = tf.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def trimmed_page(tmp_path: Path, capsys: Any, url: str = PAGE_URL) -> tuple[Path, str]:
    entry = write_entry(tmp_path / "in", url, synthetic_page().encode(), "text/html; charset=utf-8")
    code, out = run_main(["page", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 0, out
    (meta,) = sorted((tmp_path / "out").glob("*.json"))
    return meta, out


def ld_blocks(html: str) -> list[Any]:
    return [json.loads(block) for block in parse_page(html).jsonld if block != tf.MALFORMED_BLOCK]


# --- AC1: the trimmer keeps exactly the allowlist -----------------------------------------------


def test_the_trimmed_page_keeps_exactly_the_allowlist(tmp_path: Path, capsys: Any) -> None:
    meta, _ = trimmed_page(tmp_path, capsys)
    html = meta.with_suffix(".body").read_text(encoding="utf-8")
    facts = parse_page(html)
    assert facts.title == "Old flood photo | Example News Checks"
    assert facts.metas == [
        ("description", "The photo is from 2019."),
        ("og:title", "Old flood photo"),
        ("og:url", PAGE_URL),
        ("og:site_name", "Example News Checks"),
        ("og:image", "https://checks.example-news.org/img/flood.jpg"),
        ("og:image:width", "1200"),
        ("twitter:image", "https://checks.example-news.org/img/flood-tw.jpg"),
    ]
    assert f'<link rel="canonical" href="{PAGE_URL}">' in html
    assert "stylesheet" not in html
    # the two JSON-LD blocks and the broken one, as a placeholder; the inline config dropped
    assert html.count("<script") == 3
    assert f'<script type="application/ld+json">{tf.MALFORMED_BLOCK}</script>' in html
    review, article = ld_blocks(html)[:2]
    assert review == {
        "@context": "https://schema.org",
        "@type": "ClaimReview",
        "url": PAGE_URL,
        "datePublished": "2026-03-02",
        "claimReviewed": "A photo shows this week's flood",
        "author": {
            "@type": "Organization",
            "name": "Example News Checks",
            "url": "https://checks.example-news.org/",
            "logo": "https://checks.example-news.org/logo.png",
            "sameAs": ["https://twitter.com/examplenewschecks", "https://en.wikipedia.org/x"],
        },
        "reviewRating": {
            "@type": "Rating",
            "ratingValue": 1,
            "bestRating": 5,
            "worstRating": 1,
            "alternateName": "False",
        },
        "image": {
            "@type": "ImageObject",
            "contentUrl": "https://checks.example-news.org/img/flood.jpg",
            "url": "https://checks.example-news.org/img/flood-small.jpg",
            "width": 1200,
            "height": 630,
        },
        "itemReviewed": {
            "@type": "Claim",
            "datePublished": "2026-03-01",
            "author": {"@type": "Person", "name": "Person 1"},
            "appearance": [
                {"@type": "ImageObject", "contentUrl": "https://checks.example-news.org/img/s.jpg"},
                {"@type": "CreativeWork", "url": "https://example.invalid/post/1"},
                {"@type": "CreativeWork", "url": "https://example.invalid/post/2"},
            ],
        },
    }
    assert article == {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "NewsArticle",
                "headline": "Old flood photo",
                "dateModified": "2026-03-03",
                "author": [
                    {"@type": "Person", "name": "Person 2"},
                    {"@type": "Person", "name": "Person 3"},
                ],
                "publisher": {"@type": "Organization", "name": "Example News Checks"},
            }
        ],
    }
    # the pictures the page names, as bare <img src>, in order; no beacon, no inline picture
    assert facts.images == ["/img/flood.jpg", "/img/a.jpg", "/img/a-1200.jpg", "/img/lazy.jpg"]
    assert "<a " not in html
    assert "<p>" not in html


def test_the_trimmed_page_reads_the_same_reviews_and_pictures(tmp_path: Path, capsys: Any) -> None:
    meta, _ = trimmed_page(tmp_path, capsys)
    before = parse_page(synthetic_page())
    after = parse_page(meta.with_suffix(".body").read_text(encoding="utf-8"))
    assert fetch.page_claim_reviews(after, PAGE_URL) == fetch.page_claim_reviews(before, PAGE_URL)
    lead = fetch.page_lead_image_urls
    assert lead(after, PAGE_URL) == lead(before, PAGE_URL)
    urls_before, _ = fetch.page_image_urls(before, PAGE_URL)
    urls_after, _ = fetch.page_image_urls(after, PAGE_URL)
    kept = [u for u in urls_before if not fetch.is_tracker_picture(u) and not u.startswith("data:")]
    assert urls_after == kept


def test_the_entry_is_rebuilt_with_its_digests_and_two_headers(tmp_path: Path, capsys: Any) -> None:
    meta, _ = trimmed_page(tmp_path, capsys)
    entry = json.loads(meta.read_text(encoding="utf-8"))
    body = meta.with_suffix(".body").read_bytes()
    assert entry["bytes"] == len(body)
    assert entry["sha256"] == sha256_bytes(body)
    assert entry["headers"] == {
        "content-type": "text/html; charset=utf-8",
        "date": "Mon, 02 Mar 2026 10:00:00 GMT",
    }
    assert entry["key"] == cache_key("GET", PAGE_URL, b"") == meta.stem
    assert meta.read_text(encoding="utf-8") == canonical_dumps(entry)


def test_a_tracking_parameter_is_dropped_and_the_key_recomputed(
    tmp_path: Path, capsys: Any
) -> None:
    meta, out = trimmed_page(tmp_path, capsys, url=TRACKED_URL)
    entry = json.loads(meta.read_text(encoding="utf-8"))
    assert entry["request_url"] == entry["url"] == PAGE_URL
    assert entry["key"] == meta.stem == cache_key("GET", PAGE_URL, b"")
    assert meta.stem != cache_key("GET", TRACKED_URL, b"")
    assert "recomputed key x1" in out


def test_a_second_run_gives_the_same_bytes(tmp_path: Path, capsys: Any) -> None:
    entry = write_entry(tmp_path / "in", TRACKED_URL, synthetic_page().encode(), "text/html")
    outputs = []
    for name in ("one", "two"):
        assert tf.main(["page", str(entry), "--out", str(tmp_path / name)]) == 0
        outputs.append({p.name: p.read_bytes() for p in sorted((tmp_path / name).iterdir())})
    capsys.readouterr()
    assert outputs[0] == outputs[1]


def test_the_api_answer_keeps_the_documented_fields(tmp_path: Path, capsys: Any) -> None:
    answer = {
        "claims": [
            {
                "text": "A photo shows this week's flood",
                "claimant": CLAIMANT,
                "claimDate": "2026-03-01T00:00:00Z",
                "internalId": "dropped",
                "claimReview": [
                    {
                        "publisher": {
                            "name": "Example News Checks",
                            "site": "example-news.org",
                            "logo": "dropped",
                        },
                        "url": PAGE_URL,
                        "title": "Old flood photo",
                        "reviewDate": "2026-03-02T00:00:00Z",
                        "textualRating": "False",
                        "languageCode": "en",
                        "reviewer": {"name": NAMES[0]},
                    }
                ],
            },
            {"text": "A second claim", "claimant": "Another Planted Name"},
            {"text": "The first claimant again", "claimant": CLAIMANT},
        ],
        "nextPageToken": "CAo-next",
        "debug": {"consumer": "projects/123456789012"},
    }
    entry = write_entry(
        tmp_path / "in",
        "https://factchecktools.googleapis.com/v1alpha1/claims:search?query=flood",
        json.dumps(answer).encode(),
        "application/json; charset=UTF-8",
    )
    code, out = run_main(["api", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 0, out
    (meta,) = (tmp_path / "out").glob("*.json")
    assert json.loads(meta.with_suffix(".body").read_bytes()) == {
        "claims": [
            {
                "text": "A photo shows this week's flood",
                "claimant": "Claimant 1",
                "claimDate": "2026-03-01T00:00:00Z",
                "claimReview": [
                    {
                        "publisher": {"name": "Example News Checks", "site": "example-news.org"},
                        "url": PAGE_URL,
                        "title": "Old flood photo",
                        "reviewDate": "2026-03-02T00:00:00Z",
                        "textualRating": "False",
                        "languageCode": "en",
                    }
                ],
            },
            {"text": "A second claim", "claimant": "Claimant 2"},
            {"text": "The first claimant again", "claimant": "Claimant 1"},
        ],
        "nextPageToken": "CAo-next",
    }
    assert "replaced claimant x1" in out
    assert tf.check_fixture(meta) == []
    assert tf.check_fixture(meta.with_suffix(".body")) == []


def test_an_image_search_answer_reports_its_claim_path(tmp_path: Path, capsys: Any) -> None:
    answer = {"results": [{"claim": {"text": "x", "claimant": CLAIMANT}}]}
    url = "https://factchecktools.googleapis.com/v1alpha1/claims:imageSearch?imageUri=x"
    entry = write_entry(tmp_path / "in", url, json.dumps(answer).encode(), "application/json")
    code, out = run_main(["api", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 0, out
    assert "replaced claimant x1" in out
    assert "/results/0/claim/claimant" in out
    assert CLAIMANT not in out


def test_an_error_answer_keeps_only_its_documented_detail(tmp_path: Path, capsys: Any) -> None:
    answer = {
        "error": {
            "code": 400,
            "message": "API key not valid.",
            "status": "INVALID_ARGUMENT",
            "details": [
                {
                    "@type": "type.googleapis.com/google.rpc.ErrorInfo",
                    "reason": "API_KEY_INVALID",
                    "domain": "googleapis.com",
                    "metadata": {
                        "service": "factchecktools.googleapis.com",
                        "consumer": "projects/123456789012",
                    },
                }
            ],
        }
    }
    entry = write_entry(
        tmp_path / "in",
        "https://factchecktools.googleapis.com/v1alpha1/claims:search?query=x",
        json.dumps(answer).encode(),
        "application/json",
    )
    assert tf.main(["api", str(entry), "--out", str(tmp_path / "out")]) == 0
    capsys.readouterr()
    (body,) = (tmp_path / "out").glob("*.body")
    metadata = json.loads(body.read_bytes())["error"]["details"][0]["metadata"]
    assert metadata == {"service": "factchecktools.googleapis.com"}


def test_an_answer_whose_kept_text_leaks_is_refused_and_nothing_written(
    tmp_path: Path, capsys: Any
) -> None:
    answer = {"claims": [{"text": f"Mail {EMAIL} for the photo", "claimant": CLAIMANT}]}
    entry = write_entry(
        tmp_path / "in",
        "https://factchecktools.googleapis.com/v1alpha1/claims:search?query=y",
        json.dumps(answer).encode(),
        "application/json",
    )
    code, out = run_main(["api", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 1
    assert "REFUSED e-mail address" in out
    assert "nothing written" in out
    assert EMAIL not in out
    assert not (tmp_path / "out").exists()


def reviewer_page() -> str:
    """The M5-09 review's bypasses, in a page the trimmer must clean."""
    graph = [
        {
            "@type": "ClaimReview",
            "url": PAGE_URL,
            "claimReviewed": "x",
            "author": {
                "@type": "Organization",
                "name": "Example News Checks",
                "url": "https://checks.example-news.org/",
                "logo": "data:image/png;base64,AAAA",
            },
            "image": {
                "@type": "ImageObject",
                "contentUrl": "data:image/png;base64,BBBB",
                "url": "https://checks.example-news.org/img/ok.jpg",
            },
            "itemReviewed": {
                "@type": "Claim",
                "appearance": [
                    {"@type": "ImageObject", "contentUrl": "data:image/png;base64,CCCC"},
                    {"@type": "CreativeWork", "url": "www.facebook.com/jane.q/posts/1"},
                ],
            },
            "publisher": NAMES[1],
        },
        {"@type": "http://schema.org/Person", "name": NAMES[0], "url": "https://x.example/a/jq"},
        {"@type": "schema:Person", "name": NAMES[2]},
        {"@type": {"@id": "Person"}, "name": NAMES[3]},
        {
            "@id": "https://x.example/#p",
            "name": "Untyped Planted Name",
            "url": "https://x.example/u",
        },
    ]
    block = json.dumps({"@context": "https://schema.org", "@graph": graph})
    return (
        "<!doctype html><html><head>"
        f'<meta property="og:url" content="{PAGE_URL}">'
        f'<meta property="og:site_name" content="Example News Checks">'
        f'<script type="application/ld+json">{block}</script>'
        '</head><body><img src="https://secure.gravatar.com/avatar/abc">'
        '<img src="/ok.jpg"></body></html>'
    )


def test_the_review_bypasses_are_trimmed(tmp_path: Path, capsys: Any) -> None:
    entry = write_entry(tmp_path / "in", PAGE_URL, reviewer_page().encode(), "text/html")
    code, out = run_main(["page", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 0, out
    (meta,) = (tmp_path / "out").glob("*.json")
    html = meta.with_suffix(".body").read_text(encoding="utf-8")
    for value in (
        *NAMES,
        "Untyped Planted Name",
        "data:",
        "AAAA",
        "BBBB",
        "CCCC",
        "jane.q",
        "gravatar",
        "/a/jq",
        "x.example/u",
    ):
        assert value not in html, value
        assert value not in out, value
    (block,) = ld_blocks(html)
    graph = block["@graph"]
    assert graph[0]["author"]["name"] == "Example News Checks"
    assert "logo" not in graph[0]["author"]
    assert graph[0]["image"] == {
        "@type": "ImageObject",
        "url": "https://checks.example-news.org/img/ok.jpg",
    }
    assert graph[0]["itemReviewed"]["appearance"] == [
        {"@type": "ImageObject"},
        {"@type": "CreativeWork", "url": "https://example.invalid/post/1"},
    ]
    assert graph[0]["publisher"] == {"@type": "Person", "name": "Person 1"}
    assert graph[1:4] == [
        {"@type": "Person", "name": "Person 2"},
        {"@type": "Person", "name": "Person 3"},
        {"@type": "Person", "name": "Person 4"},
    ]
    assert graph[4] == {}
    assert parse_page(html).images == ["/ok.jpg"]
    assert tf.check_fixture(meta.with_suffix(".body")) == []


def test_the_re_review_bypasses_are_found(tmp_path: Path) -> None:
    cases = {
        "sitekey.html": body_page('<img src="/x.jpg?sitekey=Zm9vYmFyYmF6cXV4cXV1eHF1dXhxdXV4cQ">'),
        "archive.html": ld_page(
            {"@type": "Claim", "appearance": "web.archive.org/web/2024/twitter.com/jq/status/1"}
        ),
        "publisher.html": ld_page(
            {"@type": "Article", "publisher": {"name": NAMES[0], "url": "https://janeq.blog/"}}
        ),
    }
    expected = {
        "sitekey.html": "key-shaped string near 'key'",
        "archive.html": "link on a social host",
        "publisher.html": "person by role",
    }
    for name, content in cases.items():
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        assert expected[name] in {f.kind for f in tf.check_fixture(path)}, name


def test_an_untyped_publisher_object_is_trimmed_to_a_person(tmp_path: Path, capsys: Any) -> None:
    page = ld_page(
        {"@type": "Article", "publisher": {"name": NAMES[0], "url": "https://janeq.blog/"}}
    )
    entry = write_entry(tmp_path / "in", PAGE_URL, page.encode(), "text/html")
    assert tf.main(["page", str(entry), "--out", str(tmp_path / "out")]) == 0
    capsys.readouterr()
    (body,) = (tmp_path / "out").glob("*.body")
    text = body.read_text(encoding="utf-8")
    assert NAMES[0] not in text
    assert "janeq" not in text


def test_a_bare_publisher_reference_is_dropped_not_made_a_person(
    tmp_path: Path, capsys: Any
) -> None:
    page = ld_page(
        {
            "@type": "WebPage",
            "publisher": {"@id": "https://checks.example-news.org/#organization"},
            "author": {"@id": "https://checks.example-news.org/#author-1"},
        }
    )
    entry = write_entry(tmp_path / "in", PAGE_URL, page.encode(), "text/html")
    code, out = run_main(["page", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 0, out
    assert "dropped reference x1" in out
    (body,) = (tmp_path / "out").glob("*.body")
    node = ld_blocks(body.read_text(encoding="utf-8"))[1]
    # the page's own claimant is Person 1; the author reference is the next person
    assert node == {"@type": "WebPage", "author": {"@type": "Person", "name": "Person 2"}}


def test_a_public_suffix_organisation_is_not_the_publisher() -> None:
    publisher = tf.page_publisher("https://www.bbc.co.uk/news/x", [], [])
    assert publisher.owns("https://www.bbc.co.uk/")
    assert publisher.owns("https://bbc.co.uk/")
    assert not publisher.owns("https://co.uk/")
    assert not publisher.owns("https://other.co.uk/")
    afp = tf.page_publisher("https://factuel.afp.com/x", [], [])
    assert afp.owns("https://www.afp.com/")
    portal = tf.page_publisher("https://poligrafo.sapo.pt/fact-check/x", [], [])
    assert portal.owns("https://poligrafo.sapo.pt/")
    assert not portal.owns("https://jane.sapo.pt/")


def test_odd_input_is_a_refusal_not_a_traceback(tmp_path: Path, capsys: Any) -> None:
    surrogate = CLEAN_PAGE.replace('"alternateName": "False"', '"alternateName": "\\ud800"')
    entry = write_entry(tmp_path / "a", PAGE_URL, surrogate.encode(), "text/html")
    code, out = run_main(["page", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 1
    assert "not valid Unicode" in out
    deep: Any = "x"
    for _ in range(60):
        deep = {"@type": "Thing", "name": deep}
    deep_page = ld_page(
        {
            "@type": "Article",
            "image": [
                [
                    [
                        [
                            [
                                [
                                    [
                                        [
                                            [
                                                [
                                                    [
                                                        [
                                                            [
                                                                [
                                                                    [
                                                                        [
                                                                            [
                                                                                [
                                                                                    [
                                                                                        [
                                                                                            [
                                                                                                [
                                                                                                    [
                                                                                                        [
                                                                                                            [
                                                                                                                [
                                                                                                                    [
                                                                                                                        [
                                                                                                                            [
                                                                                                                                [
                                                                                                                                    [
                                                                                                                                        [
                                                                                                                                            [
                                                                                                                                                [
                                                                                                                                                    [
                                                                                                                                                        [
                                                                                                                                                            [
                                                                                                                                                                [
                                                                                                                                                                    [
                                                                                                                                                                        [
                                                                                                                                                                            [
                                                                                                                                                                                [
                                                                                                                                                                                    "x"
                                                                                                                                                                                ]
                                                                                                                                                                            ]
                                                                                                                                                                        ]
                                                                                                                                                                    ]
                                                                                                                                                                ]
                                                                                                                                                            ]
                                                                                                                                                        ]
                                                                                                                                                    ]
                                                                                                                                                ]
                                                                                                                                            ]
                                                                                                                                        ]
                                                                                                                                    ]
                                                                                                                                ]
                                                                                                                            ]
                                                                                                                        ]
                                                                                                                    ]
                                                                                                                ]
                                                                                                            ]
                                                                                                        ]
                                                                                                    ]
                                                                                                ]
                                                                                            ]
                                                                                        ]
                                                                                    ]
                                                                                ]
                                                                            ]
                                                                        ]
                                                                    ]
                                                                ]
                                                            ]
                                                        ]
                                                    ]
                                                ]
                                            ]
                                        ]
                                    ]
                                ]
                            ]
                        ]
                    ]
                ]
            ],
        }
    )
    entry = write_entry(tmp_path / "b", PAGE_URL + "deep", deep_page.encode(), "text/html")
    code, out = run_main(["page", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 1
    assert "nested too deeply" in out
    assert not (tmp_path / "out").exists()


def test_redirect_hops_lose_tracking_parameters(tmp_path: Path, capsys: Any) -> None:
    entry = write_entry(tmp_path / "in", PAGE_URL, CLEAN_PAGE.encode(), "text/html")
    data = json.loads(entry.read_text(encoding="utf-8"))
    data["redirects"] = [PAGE_URL + "?utm_campaign=x&fbclid=Y1"]
    entry.write_text(canonical_dumps(data), encoding="utf-8")
    assert tf.main(["page", str(entry), "--out", str(tmp_path / "out")]) == 0
    capsys.readouterr()
    (meta,) = (tmp_path / "out").glob("*.json")
    assert json.loads(meta.read_text(encoding="utf-8"))["redirects"] == [PAGE_URL]


def test_help_says_a_pass_is_no_proof(capsys: Any) -> None:
    assert tf.main(["--help"]) == 0
    out = capsys.readouterr().out
    assert "scan-key" in out
    assert "does not mean a fixture is" in " ".join(out.split())


def test_the_wrong_kind_of_entry_is_refused(tmp_path: Path, capsys: Any) -> None:
    entry = write_entry(tmp_path / "in", PAGE_URL, b"{}", "application/json")
    code, out = run_main(["page", str(entry), "--out", str(tmp_path / "out")], capsys)
    assert code == 1
    assert "not text/html" in out
    code, out = run_main(["page", str(entry), "--out", str(entry.parent)], capsys)
    assert code == 2


# --- AC2: the privacy check fails on each planted leak ------------------------------------------

CLEAN_PAGE = f"""<!doctype html>
<html lang="en">
<head>
<title>Old flood photo</title>
<meta property="og:url" content="{PAGE_URL}">
<script type="application/ld+json">{{"@context": "https://schema.org", "@type": "ClaimReview",
 "url": "{PAGE_URL}", "author": {{"@type": "Organization", "name": "Example News Checks",
 "url": "https://checks.example-news.org/", "sameAs": ["https://twitter.com/examplenewschecks"]}},
 "itemReviewed": {{"@type": "Claim", "author": {{"@type": "Person", "name": "Person 1"}},
 "appearance": [{{"@type": "CreativeWork", "url": "https://example.invalid/post/1"}}]}},
 "reviewRating": {{"@type": "Rating", "alternateName": "False"}}}}</script>
</head>
<body>
<img src="/img/flood.jpg">
</body>
</html>
"""


def ld_page(node: dict[str, Any]) -> str:
    return CLEAN_PAGE.replace(
        "</head>", f'<script type="application/ld+json">{json.dumps(node)}</script>\n</head>'
    )


def body_page(fragment: str) -> str:
    return CLEAN_PAGE.replace("<body>", f"<body>\n{fragment}")


# (case id, file name, content, the finding kind expected, the planted value)
PAGE_LEAKS: list[tuple[str, str, str, str]] = [
    (
        "person name in author",
        ld_page({"@type": "Article", "author": {"@type": "Person", "name": NAMES[0]}}),
        "person name",
        NAMES[0],
    ),
    (
        "person without @type in editor",
        ld_page({"@type": "Article", "editor": {"name": NAMES[3]}}),
        "person by role",
        NAMES[3],
    ),
    (
        "person as a string author",
        ld_page({"@type": "Article", "author": NAMES[1]}),
        "person by role",
        NAMES[1],
    ),
    (
        "person with a profile",
        ld_page(
            {
                "@type": "Article",
                "author": {
                    "@type": "Person",
                    "name": "Person 2",
                    "url": "https://checks.example-news.org/author/jqd",
                },
            }
        ),
        "person with more than a name",
        "jqd",
    ),
    ("e-mail", body_page(f"<p>{EMAIL}</p>"), "e-mail address", EMAIL),
    (
        "encoded e-mail",
        body_page("<p>jane.quilliam&#64;example-news.org</p>"),
        "e-mail address",
        "jane.quilliam",
    ),
    ("gravatar URL", ld_page({"@type": "Article", "image": GRAVATAR}), "gravatar URL", GRAVATAR),
    ("person id", ld_page({"@type": "WebPage", "@id": PERSON_ID}), "person id", PERSON_ID),
    (
        "articleBody",
        ld_page({"@type": "Article", "articleBody": ARTICLE_BODY}),
        "key articleBody",
        ARTICLE_BODY,
    ),
    (
        "comment",
        ld_page({"@type": "Article", "comment": [{"text": COMMENT_TEXT}]}),
        "key comment",
        COMMENT_TEXT,
    ),
    (
        "post URL",
        ld_page({"@type": "Claim", "appearance": {"url": POST}}),
        "link on a social host",
        POST,
    ),
    (
        "t.co link",
        body_page('<img src="https://t.co/AbCdEf1234">'),
        "link on a social host",
        "AbCdEf1234",
    ),
    (
        "Wayback capture of a post",
        ld_page({"@type": "Claim", "appearance": {"url": WAYBACK_TWEET}}),
        "link on a social host",
        "someone_example",
    ),
    (
        "archive.today capture of a post",
        body_page(f'<img src="https://archive.ph/2026.01.01-000000/{TWEET}">'),
        "link on a social host",
        "someone_example",
    ),
    (
        "post URL outside JSON-LD",
        body_page(f'<a href="{POST}">x</a>'),
        "link on a social host",
        POST,
    ),
    (
        "a non-publisher's sameAs",
        ld_page(
            {
                "@type": "Organization",
                "name": "Other Org",
                "url": "https://other.example/",
                "sameAs": POST,
            }
        ),
        "link on a social host",
        POST,
    ),
    ("AIza key", ld_page({"@type": "WebPage", "name": GOOGLE_KEY}), "Google API key", GOOGLE_KEY),
    (
        "apiKey with a value",
        ld_page({"@type": "WebPage", "apiKey": "abc123"}),
        "secret-named key with a value",
        "abc123",
    ),
    (
        "key query parameter",
        body_page('<img src="/img/x.jpg?key=abc123">'),
        "key query parameter",
        "abc123",
    ),
    (
        "base64 near key",
        body_page('<p data-x="api_key: Zm9vYmFyYmF6cXV4cXV1eHF1dXhxdXV4cQ"></p>'),
        "key-shaped string near 'key'",
        "Zm9vYmFy",
    ),
    (
        "firebaseConfig",
        CLEAN_PAGE.replace(
            "</head>", '<script>var firebaseConfig = {"projectId": "x"};</script>\n</head>'
        ),
        "inline app config firebaseConfig",
        "projectId",
    ),
    (
        "__NEXT_DATA__",
        CLEAN_PAGE.replace(
            "</head>",
            '<script id="__NEXT_DATA__" type="application/json">{"props": {}}</script>\n</head>',
        ),
        "inline app config __NEXT_DATA__",
        "props",
    ),
    (
        "an inline script",
        CLEAN_PAGE.replace("</head>", "<script>var x = 1;</script>\n</head>"),
        "script other than JSON-LD",
        "var x",
    ),
    ("UA- id", body_page("<p>UA-12345678-1</p>"), "tracking id", "UA-12345678-1"),
    ("G- id", body_page("<p>G-ABCDE12345</p>"), "tracking id", "G-ABCDE12345"),
    ("GTM- id", body_page("<p>GTM-AB12CD3</p>"), "tracking id", "GTM-AB12CD3"),
    (
        "ca-pub- id",
        body_page("<p>ca-pub-1234567890123456</p>"),
        "tracking id",
        "ca-pub-1234567890123456",
    ),
    ("gtag call", body_page("<p>gtag('js', new Date())</p>"), "tracking call gtag(", "new Date"),
    (
        "Matomo pixel",
        body_page('<img src="https://stats.example-news.org/matomo.php?idsite=3&rec=1">'),
        "analytics beacon URL",
        "idsite=3",
    ),
    (
        "Windows local path",
        body_page(r"<p>C:\Users\someone\Documents\page.html</p>"),
        "local path",
        "someone",
    ),
    ("POSIX local path", body_page("<p>/home/someone/page.html</p>"), "local path", "someone"),
    (
        "cloud project number",
        ld_page({"@type": "WebPage", "name": "projects/123456789012"}),
        "cloud project number",
        "123456789012",
    ),
    # M5-09 review: a person typed by a full IRI, a prefix, in lower case or as an object
    *[
        (
            f"person typed {form}",
            ld_page({"@graph": [{"@type": form, "name": NAMES[0]}]}),
            "person name",
            NAMES[0],
        )
        for form in (
            "http://schema.org/Person",
            "https://schema.org/Person",
            "schema:Person",
            "person",
            "schema.org/Person",
            "https://schema.org/Person/",
            "sdo:Person",
            "foaf:Person",
            "http://xmlns.com/foaf/0.1/Person",
        )
    ],
    (
        "@type as an object",
        ld_page({"@graph": [{"@type": {"@id": "Person"}, "name": NAMES[0]}]}),
        "@type that is not text",
        NAMES[0],
    ),
    (
        "untyped graph node with a name",
        ld_page({"@graph": [{"@id": "https://x.example/#a", "name": NAMES[0]}]}),
        "node without a type that has a name",
        NAMES[0],
    ),
    (
        "inline picture in an ImageObject",
        ld_page(
            {
                "@type": "Article",
                "image": {"@type": "ImageObject", "contentUrl": "data:image/png;base64,iVBORw0K"},
            }
        ),
        "inline media",
        "iVBORw0K",
    ),
    (
        "inline picture in the body",
        body_page('<img src="data:image/gif;base64,R0lGOD">'),
        "inline media",
        "R0lGOD",
    ),
    (
        "relative Matomo pixel",
        body_page('<img src="/matomo.php?idsite=7">'),
        "analytics beacon URL",
        "idsite=7",
    ),
    (
        "author meta",
        CLEAN_PAGE.replace("</head>", f'<meta name="author" content="{NAMES[0]}">\n</head>'),
        "meta naming a person or an account",
        NAMES[0],
    ),
    (
        "person in a block that is not JSON",
        CLEAN_PAGE.replace(
            "</head>",
            '<script type="application/ld+json">{"@type": "Person", '
            f'"name": "{NAMES[0]}",}}</script>\n</head>',
        ),
        "person in a block that is not JSON",
        NAMES[0],
    ),
    (
        "articleBody in a block that is not JSON",
        CLEAN_PAGE.replace(
            "</head>", '<script type="application/ld+json">{"articleBody": "x",}</script>\n</head>'
        ),
        "key articleBody",
        'articleBody": "x',
    ),
    (
        "script typed by data-type only",
        CLEAN_PAGE.replace(
            "</head>",
            '<script data-type="application/ld+json" type="text/javascript">'
            "var a = 1;</script>\n</head>",
        ),
        "script other than JSON-LD",
        "var a",
    ),
    (
        "contributor without @type",
        ld_page({"@type": "Article", "contributor": {"name": NAMES[1]}}),
        "person by role",
        NAMES[1],
    ),
    (
        "string publisher",
        ld_page({"@type": "Article", "publisher": NAMES[1]}),
        "person by role",
        NAMES[1],
    ),
    (
        "post link without a scheme",
        ld_page({"@type": "Claim", "url": "www.facebook.com/jane.q/posts/1"}),
        "link on a social host",
        "jane.q",
    ),
    *[
        (
            f"{name} with a value",
            ld_page({"@type": "WebPage", name: "abc123"}),
            "secret-named key with a value",
            "abc123",
        )
        for name in (
            "accessToken",
            "access_token",
            "clientSecret",
            "youtubeApiKey",
            "x-api-key",
            "firebase_apiKey",
        )
    ],
]


def test_the_clean_page_passes(tmp_path: Path) -> None:
    path = tmp_path / "clean.html"
    path.write_text(CLEAN_PAGE, encoding="utf-8")
    assert tf.check_fixture(path) == []


@pytest.mark.parametrize(
    ("content", "kind", "value"), [c[1:] for c in PAGE_LEAKS], ids=[c[0] for c in PAGE_LEAKS]
)
def test_a_planted_page_leak_is_found_and_never_printed(
    tmp_path: Path, capsys: Any, content: str, kind: str, value: str
) -> None:
    path = tmp_path / "planted.html"
    path.write_text(content, encoding="utf-8")
    assert kind in {f.kind for f in tf.check_fixture(path)}
    code, out = run_main(["check", str(tmp_path)], capsys)
    assert code == 1
    assert f"REFUSED {kind}" in out
    assert value not in out


@pytest.mark.parametrize(
    ("answer", "kind", "value"),
    [
        ({"claims": [{"text": "x", "claimant": CLAIMANT}]}, "claimant name", CLAIMANT),
        (
            {"claims": [{"text": "x", "claimant": "Claimant 1", "claimReview": [{"url": TWEET}]}]},
            "link on a social host",
            "someone_example",
        ),
        ({"error": {"message": f"key {GOOGLE_KEY} is not valid"}}, "Google API key", GOOGLE_KEY),
    ],
    ids=["claimant", "post link", "key in a message"],
)
def test_a_planted_answer_leak_is_found_and_never_printed(
    tmp_path: Path, capsys: Any, answer: dict[str, Any], kind: str, value: str
) -> None:
    meta = write_entry(
        tmp_path,
        "https://factchecktools.googleapis.com/v1alpha1/claims:search?query=z",
        json.dumps(answer).encode(),
        "application/json",
    )
    assert kind in {f.kind for f in tf.check_fixture(meta.with_suffix(".body"))}
    code, out = run_main(["check", str(meta.with_suffix(".body"))], capsys)
    assert code == 1
    assert f"REFUSED {kind}" in out
    assert value not in out


def test_a_set_cookie_header_is_found_and_never_printed(tmp_path: Path, capsys: Any) -> None:
    cookie = "session=PlantedCookieValue123; Path=/"
    meta = write_entry(
        tmp_path, PAGE_URL, CLEAN_PAGE.encode(), "text/html", extra_headers={"set-cookie": cookie}
    )
    kinds = {f.kind for f in tf.check_fixture(meta)}
    assert {"cookie header", "header other than content-type and date"} <= kinds
    code, out = run_main(["check", str(meta)], capsys)
    assert code == 1
    assert "PlantedCookieValue123" not in out


def test_an_image_body_is_found(tmp_path: Path, capsys: Any) -> None:
    png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    meta = write_entry(tmp_path, "https://checks.example-news.org/img/flood.png", png, "image/png")
    assert "media body" in {f.kind for f in tf.check_fixture(meta.with_suffix(".body"))}
    assert "body that is not text/html or application/json" in {
        f.kind for f in tf.check_fixture(meta)
    }
    picture = tmp_path / "photo.jpg"
    picture.write_bytes(b"\xff\xd8\xff\xe0" + b"\x00" * 64)
    assert [f.kind for f in tf.check_fixture(picture)] == ["media body"]
    code, _ = run_main(["check", str(tmp_path)], capsys)
    assert code == 1


def test_the_local_user_name_is_found_as_yes_only(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CI", raising=False)
    monkeypatch.setattr(getpass, "getuser", lambda: "plantedlocaluser")
    tf._identity.cache_clear()
    try:
        path = tmp_path / "page.html"
        path.write_text(body_page("<p>made by plantedlocaluser</p>"), encoding="utf-8")
        code, out = run_main(["check", str(path)], capsys)
    finally:
        tf._identity.cache_clear()
    assert code == 1
    assert "local user name found: yes" in out
    assert "plantedlocaluser" not in out


def test_the_trim_report_prints_no_removed_value(tmp_path: Path, capsys: Any) -> None:
    _, out = trimmed_page(tmp_path, capsys, url=TRACKED_URL)
    assert "replaced person" in out
    assert "replaced post link" in out
    assert "dropped key" in out
    for value in (
        *NAMES,
        EMAIL,
        GRAVATAR,
        PERSON_ID,
        POST,
        TWEET,
        GOOGLE_KEY,
        ARTICLE_BODY,
        COMMENT_TEXT,
        "someone_example",
        "fbclid",
        "AbC123",
        "matomo",
    ):
        assert value not in out, value


def test_the_trimmed_page_holds_no_planted_value(tmp_path: Path, capsys: Any) -> None:
    meta, _ = trimmed_page(tmp_path, capsys, url=TRACKED_URL)
    blob = meta.read_bytes() + meta.with_suffix(".body").read_bytes()
    for value in (
        *NAMES,
        EMAIL,
        GRAVATAR,
        PERSON_ID,
        POST,
        TWEET,
        GOOGLE_KEY,
        ARTICLE_BODY,
        COMMENT_TEXT,
        "someone_example",
        "fbclid",
        "matomo",
        "firebaseConfig",
        "gtag",
    ):
        assert value.encode() not in blob, value
    assert tf.check_fixture(meta) == []
    assert tf.check_fixture(meta.with_suffix(".body")) == []


# --- AC3: scan-key ------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "  ", "proxy", "PROXY"])
def test_scan_key_runs_no_scan_without_a_key(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch, value: str | None
) -> None:
    if value is None:
        monkeypatch.delenv(tf.KEY_ENV, raising=False)
    else:
        monkeypatch.setenv(tf.KEY_ENV, value)
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    code, out = run_main(["scan-key", str(tmp_path)], capsys)
    assert code == 2
    assert out.startswith("no scan:")
    assert "key found" not in out


def test_scan_key_says_yes_or_no_and_never_the_key(
    tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(tf.KEY_ENV, GOOGLE_KEY)
    (tmp_path / "clean.json").write_text('{"claims": []}', encoding="utf-8")
    code, out = run_main(["scan-key", str(tmp_path)], capsys)
    assert (code, out.strip()) == (0, "key found: no (1 files scanned)")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "x.body").write_text(f'{{"u": "a?key={GOOGLE_KEY}"}}', encoding="utf-8")
    code, out = run_main(["scan-key", str(tmp_path)], capsys)
    assert (code, out.strip()) == (1, "key found: yes (2 files scanned)")
    assert GOOGLE_KEY not in out
    assert GOOGLE_KEY[:10] not in out


def test_bad_arguments_are_exit_2(tmp_path: Path, capsys: Any) -> None:
    assert run_main(["check", str(tmp_path / "missing")], capsys)[0] == 2
    assert run_main(["nothing"], capsys)[0] == 2
