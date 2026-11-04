"""Google Lens in a local browser (`browsersearch.py --engine google-lens`, ADR-0019).

Reads only the "Exact matches" view (the same picture on a page), never visually similar
pictures. The parser is added in M3-17 on recorded result pages: until then `page_state` is
always `unknown` and `parse` finds nothing, so a live search ends `parse_failed`.
"""

from typing import Literal

from irr_common.engines import Hit

PARSER = "lens-web/1"
UPLOAD_URL = "https://lens.google.com/"
BASE_URL = "https://www.google.com/"
OWN_DOMAINS = frozenset({"google.com", "gstatic.com", "googleusercontent.com"})
CONSENT_LABELS: tuple[str, ...] = ("Reject all",)
MATCHES_VIEW: str | None = "Exact matches"

PageState = Literal["results", "no_results", "blocked", "consent", "unknown"]


def page_state(html: str) -> PageState:
    """The state of a Lens page from its HTML alone. Parser added in M3-17: always `unknown`."""
    return "unknown"


def parse(html: str, limit: int) -> list[Hit]:
    """Hits from a Lens "Exact matches" page, in page order. Parser added in M3-17: always `[]`."""
    return []
