"""Helpers for the engines' web result pages (browser mode, ADR-0019 section 5; M3-15).

Standard library and `irr_common.origin` only: no Playwright, no Pillow. The parsers
(`bing_web.py`, `lens_web.py`, M3-17) read saved HTML with `ElementCollector`, resolve links
against the engine's fixed `BASE_URL`, unwrap the engine's own redirect links and drop results
on the engine's own domains with `keep`. Page text is untrusted data: these helpers only move
it, they never follow it.
"""

import base64
import binascii
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qs, urljoin, urlsplit

from irr_common.engines import Hit
from irr_common.origin import domain_origin

_VOID = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "source",
        "track",
        "wbr",
    }
)


def _registrable(url: str) -> str | None:
    origin = domain_origin(url)
    return origin.removeprefix("domain:") if origin else None


def _is_web_url(value: str) -> bool:
    return urlsplit(value).scheme in ("http", "https") and bool(urlsplit(value).netloc)


def _bing_target(encoded: str) -> str | None:
    """Bing's `u=a1<base64url>` value decoded, when it holds a web URL."""
    if not encoded.startswith("a1"):
        return None
    data = encoded[2:]
    try:
        text = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    return text if _is_web_url(text) else None


def unwrap_redirect(url: str) -> str:
    """The target of an engine's redirect link, else `url` unchanged.

    Bing: `https://www.bing.com/ck/a?...&u=a1<base64url of the target>`. Google:
    `https://www.google.<tld>/url?q=<target>` (or `url=`). A redirect whose target is not an
    http(s) URL is returned unchanged.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    query = parse_qs(parts.query)
    domain = _registrable(url) or ""
    if domain == "bing.com" and parts.path == "/ck/a":
        target = _bing_target(query.get("u", [""])[0])
        return target or url
    if domain.split(".", 1)[0] == "google" and parts.path == "/url":
        for name in ("q", "url"):
            for value in query.get(name, []):
                if _is_web_url(value):
                    return value
    return url


def resolve(base_url: str, href: str) -> str:
    """`href` made absolute against `base_url` (a relative link on a saved page), with spaces
    written as `%20`: an engine's embedded data can hold a picture address with literal
    spaces, which no domain check could read, so an engine-hosted picture would pass `keep`
    (M3-17)."""
    return urljoin(base_url, href.strip()).replace(" ", "%20")


def keep(hits: list[Hit], own_domains: frozenset[str], limit: int) -> list[Hit]:
    """`hits` with redirect links unwrapped, cleaned and deduplicated, page order kept, at most
    `limit`.

    A result whose page is on one of the engine's own registrable domains is dropped. An image
    URL on one of them (the engine's thumbnail) becomes null and the hit keeps its page URL
    (ADR-0020 section 4): a thumbnail is small, hosted under the engine and never archived as
    the page's picture, so it could give no `EARLIER_COPY`, and with it the page's own pictures
    would not be fetched. A hit left with neither URL is dropped. Duplicates of (page URL,
    image URL) are dropped after cleaning.
    """
    kept: list[Hit] = []
    seen: set[tuple[str | None, str | None]] = set()
    for hit in hits:
        page = unwrap_redirect(hit.page_url) if hit.page_url else None
        image = unwrap_redirect(hit.image_url) if hit.image_url else None
        if page is not None and _registrable(page) in own_domains:
            continue
        if image is not None and _registrable(image) in own_domains:
            image = None
        if page is None and image is None:
            continue
        if (page, image) in seen:
            continue
        seen.add((page, image))
        kept.append(Hit(page_url=page, image_url=image, crawl_date=hit.crawl_date, title=hit.title))
        if len(kept) == limit:
            break
    return kept


@dataclass
class Element:
    """A collected element: its tag, attributes and the text inside it (whitespace joined)."""

    tag: str
    attrs: dict[str, str]
    text_parts: list[str] = field(default_factory=list)
    children: list["Element"] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.text_parts).split())


Matcher = Callable[[str, Mapping[str, str]], bool]


class ElementCollector(HTMLParser):
    """Collects the elements `match(tag, attrs)` accepts, with their text and the elements
    nested in them (also collected when they match). Unclosed tags close with their parent;
    `script`, `style` and `template` text is never collected."""

    def __init__(self, match: Matcher) -> None:
        super().__init__(convert_charrefs=True)
        self._match = match
        self.found: list[Element] = []
        self._open: list[tuple[str, Element | None]] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        element = Element(tag, values) if self._match(tag, values) else None
        if element is not None:
            for _, parent in reversed(self._open):
                if parent is not None:
                    parent.children.append(element)
                    break
            self.found.append(element)
        if tag in ("script", "style", "template"):
            self._skip += 1
        if tag not in _VOID:
            self._open.append((tag, element))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        if self._match(tag, values):
            element = Element(tag, values)
            for _, parent in reversed(self._open):
                if parent is not None:
                    parent.children.append(element)
                    break
            self.found.append(element)

    def handle_endtag(self, tag: str) -> None:
        for i in range(len(self._open) - 1, -1, -1):
            if self._open[i][0] == tag:
                del self._open[i:]
                break
        if tag in ("script", "style", "template") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if self._skip:
            return
        for _, element in self._open:
            if element is not None:
                element.text_parts.append(data)


def collect(html: str, match: Matcher) -> list[Element]:
    """The elements of `html` that `match` accepts, in document order."""
    collector = ElementCollector(match)
    collector.feed(html)
    collector.close()
    return collector.found
