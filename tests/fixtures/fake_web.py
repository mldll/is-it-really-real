"""A fake engine adapter for `browsersearch.py` tests (M3-15): the interface of
`irr_common/engines/bing_web.py`, reading simple marker pages instead of an engine's markup.

A page states itself with `<meta name="fake-state" content="results">` (or `no_results`,
`blocked`, `consent`, `text_search`); any other page is `unknown`. Each result is
`<a class="hit" href="PAGE" data-image="IMAGE">TITLE</a>`, links resolved against BASE_URL and
filtered by `web_common.keep` as a real parser would. `page(...)` builds such pages.
"""

from collections.abc import Sequence
from html import escape
from typing import Literal

from irr_common.engines import Hit
from irr_common.engines.web_common import collect, keep, resolve

PARSER = "fake-web/1"
UPLOAD_URL = "https://search.example.com/upload"
BASE_URL = "https://search.example.com/"
OWN_DOMAINS = frozenset({"example.com"})
FILE_INPUT = "input[type=file]"
CONSENT_LABELS: tuple[str, ...] = ("Reject all",)

PageState = Literal["results", "no_results", "blocked", "consent", "text_search", "unknown"]
STATES = ("results", "no_results", "blocked", "consent", "text_search")


def page_state(html: str) -> PageState:
    for element in collect(html, lambda tag, attrs: tag == "meta"):
        if element.attrs.get("name") == "fake-state":
            value = element.attrs.get("content", "")
            if value == "results":
                return "results"
            if value == "no_results":
                return "no_results"
            if value == "blocked":
                return "blocked"
            if value == "consent":
                return "consent"
            if value == "text_search":
                return "text_search"
    return "unknown"


def parse(html: str, limit: int) -> list[Hit]:
    hits = [
        Hit(
            page_url=resolve(BASE_URL, e.attrs.get("href", "")),
            image_url=resolve(BASE_URL, e.attrs["data-image"])
            if e.attrs.get("data-image")
            else None,
            crawl_date=None,
            title=e.text or None,
        )
        for e in collect(html, lambda tag, attrs: tag == "a" and attrs.get("class") == "hit")
    ]
    return keep(hits, OWN_DOMAINS, limit)


def page(
    state: str | None,
    hits: Sequence[tuple[str, str | None, str]] = (),
    buttons: tuple[str, ...] = (),
    filler: str = "",
) -> str:
    """A marker page: its state, its results (page, image, title) and its buttons."""
    meta = f'<meta name="fake-state" content="{state}">' if state else ""
    links = "".join(
        f'<a class="hit" href="{escape(p)}"'
        + (f' data-image="{escape(i)}"' if i else "")
        + f">{escape(t)}</a>"
        for p, i, t in hits
    )
    knobs = "".join(f"<button>{escape(b)}</button>" for b in buttons)
    return f"<!doctype html><html><head>{meta}</head><body>{links}{knobs}{filler}</body></html>"
