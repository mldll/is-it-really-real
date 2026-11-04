"""Bing Visual Search in a local browser (`browsersearch.py --engine bing`, ADR-0019).

Reads only "pages including this image" (the same picture on a page), never visually similar
pictures. The parser is added in M3-17 on recorded result pages: until then `page_state` is
always `unknown` and `parse` finds nothing, so a live search ends `parse_failed`.
"""

from typing import Literal

from irr_common.engines import Hit

PARSER = "bing-web/1"
UPLOAD_URL = "https://www.bing.com/visualsearch"
BASE_URL = "https://www.bing.com/"
OWN_DOMAINS = frozenset({"bing.com", "bing.net", "microsoft.com", "msn.com"})
CONSENT_LABELS: tuple[str, ...] = ("Reject", "Reject all")
MATCHES_VIEW: str | None = None  # the results page lists the pages including this image

PageState = Literal["results", "no_results", "blocked", "consent", "unknown"]


def page_state(html: str) -> PageState:
    """The state of a Bing page from its HTML alone. Parser added in M3-17: always `unknown`."""
    return "unknown"


def parse(html: str, limit: int) -> list[Hit]:
    """Hits from a Bing results page, in page order. Parser added in M3-17: always `[]`."""
    return []
