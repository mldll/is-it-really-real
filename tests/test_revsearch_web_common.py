"""Tests for `irr_common/engines/web_common.py`, the helpers of the browser-mode parsers
(task M3-15, AC10; ADR-0019 section 5)."""

import base64

import pytest
from irr_common.engines import Hit
from irr_common.engines.web_common import collect, keep, resolve, unwrap_redirect


def bing_ck(target: str) -> str:
    encoded = base64.urlsafe_b64encode(target.encode()).decode().rstrip("=")
    return f"https://www.bing.com/ck/a?!&&p=abc&u=a1{encoded}&ntb=1"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (bing_ck("https://news-a.org/flood?id=1"), "https://news-a.org/flood?id=1"),
        ("https://www.bing.com/ck/a?u=a1!!!notbase64", "https://www.bing.com/ck/a?u=a1!!!notbase64"),
        (bing_ck("javascript:alert(1)"), bing_ck("javascript:alert(1)")),
        ("https://www.bing.com/ck/a?u=b2abc", "https://www.bing.com/ck/a?u=b2abc"),
        ("https://www.google.com/url?q=https://site-b.net/p&sa=U", "https://site-b.net/p"),
        ("https://www.google.de/url?url=https%3A%2F%2Fsite-c.com%2Fx", "https://site-c.com/x"),
        ("https://www.google.com/url?q=/relative", "https://www.google.com/url?q=/relative"),
        ("https://www.google.com/search?q=https://x.org", "https://www.google.com/search?q=https://x.org"),
        ("https://news-a.org/url?q=https://elsewhere.org/", "https://news-a.org/url?q=https://elsewhere.org/"),
        ("https://news-a.org/plain", "https://news-a.org/plain"),
    ],
    ids=["bing", "bing-bad-base64", "bing-not-web", "bing-other-prefix", "google-q", "google-url",
         "google-relative", "google-search", "not-an-engine", "plain"],
)  # fmt: skip
def test_unwrap_redirect(url: str, expected: str) -> None:
    assert unwrap_redirect(url) == expected


@pytest.mark.parametrize(
    ("href", "expected"),
    [
        ("/images/x?a=1", "https://www.bing.com/images/x?a=1"),
        ("page.html", "https://www.bing.com/dir/page.html"),
        ("//cdn.example.org/i.jpg", "https://cdn.example.org/i.jpg"),
        ("https://other.org/p", "https://other.org/p"),
        ("  /trimmed  ", "https://www.bing.com/trimmed"),
    ],
)
def test_resolve(href: str, expected: str) -> None:
    assert resolve("https://www.bing.com/dir/", href) == expected


def hit(page: str | None, image: str | None = None, title: str | None = None) -> Hit:
    return Hit(page_url=page, image_url=image, crawl_date=None, title=title)


def test_keep_unwraps_drops_own_domains_and_duplicates_in_page_order() -> None:
    hits = [
        hit(bing_ck("https://news-a.org/flood"), "https://img.news-a.org/f.jpg", "A"),
        hit("https://www.bing.com/images/search?q=x", "https://th.bing.com/t.jpg"),  # own
        hit("https://cn.bing.com/x"),  # own, another subdomain
        hit("https://news-a.org/flood", "https://img.news-a.org/f.jpg", "A again"),  # duplicate
        hit("https://news-a.org/flood", None),  # same page, other image: kept
        hit(None, "https://cdn-e.com/x.jpg"),
        hit("https://site-c.com/p"),
    ]
    kept = keep(hits, frozenset({"bing.com"}), limit=10)
    assert [(h.page_url, h.image_url, h.title) for h in kept] == [
        ("https://news-a.org/flood", "https://img.news-a.org/f.jpg", "A"),
        ("https://news-a.org/flood", None, None),
        (None, "https://cdn-e.com/x.jpg", None),
        ("https://site-c.com/p", None, None),
    ]


def test_keep_cuts_at_the_limit() -> None:
    hits = [hit(f"https://site{i}.org/") for i in range(5)]
    assert [h.page_url for h in keep(hits, frozenset(), limit=2)] == [
        "https://site0.org/",
        "https://site1.org/",
    ]


def test_collect_gathers_elements_text_and_children_and_skips_scripts() -> None:
    html = (
        '<div class="r"><a href="/a">First <b>bold</b></a><script>var x="no";</script>'
        '<img src="/i.jpg"></div><div class="r"><a href="/b">Second</a></div>'
        '<a href="/c">outside'  # never closed
    )
    found = collect(html, lambda tag, attrs: tag in ("a", "img") or attrs.get("class") == "r")
    tags = [
        (e.tag, e.attrs.get("href") or e.attrs.get("src") or e.attrs.get("class")) for e in found
    ]
    assert tags == [("div", "r"), ("a", "/a"), ("img", "/i.jpg"), ("div", "r"), ("a", "/b"),
                    ("a", "/c")]  # fmt: skip
    first = found[0]
    assert first.text == "First bold"
    assert [c.tag for c in first.children] == ["a", "img"]
    assert found[-1].text == "outside"


# --- ADR-0020 section 4 (M3-20, AC12): engine thumbnails are not image URLs ------------------


@pytest.mark.parametrize(
    ("thumbnail", "own"),
    [
        ("https://tse1.mm.bing.net/th?id=OIP.abc&pid=Api", frozenset({"bing.com", "bing.net"})),
        (
            "https://encrypted-tbn0.gstatic.com/images?q=tbn:abc",
            frozenset({"google.com", "gstatic.com"}),
        ),
    ],
    ids=["bing", "lens"],
)
def test_keep_turns_an_engine_thumbnail_into_a_page_only_hit(
    thumbnail: str, own: frozenset[str]
) -> None:
    hits = [
        hit("https://news-a.org/flood", thumbnail, "A"),
        hit("https://site-b.net/p", "https://img.site-b.net/b.jpg", "B"),  # another domain: kept
        hit(None, thumbnail),  # neither URL left: dropped
        hit("https://news-a.org/flood", None, "A again"),  # equal after cleaning: dropped
    ]
    kept = keep(hits, own, limit=10)
    assert [(h.page_url, h.image_url) for h in kept] == [
        ("https://news-a.org/flood", None),
        ("https://site-b.net/p", "https://img.site-b.net/b.jpg"),
    ]
