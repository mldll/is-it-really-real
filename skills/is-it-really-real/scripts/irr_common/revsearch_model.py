"""Result models of `revsearch.py` (`irr.revsearch/1`, task M3-01; ADR-0014 decision 5).

Pydantic and the pydantic-only `irr_common.envelope` only, so `board.py` can load them. A
candidate is a lead: an engine (or a person) reported that a similar picture appears on a page.
It is not evidence that the page shows the picture, nor of when it appeared there; `fetch.py`,
`match.py` and `firstseen.py` check that, and only their outputs carry gate tags.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from irr_common.envelope import InputRef, UntrustedText

Engine = Literal["google-lens", "bing", "yandex", "tineye"]
MAX_URL_CHARS = 2048
MAX_CANDIDATES = 200  # result lines kept per import
Url = Annotated[str, Field(min_length=1, max_length=MAX_URL_CHARS, pattern=r"^https?://\S+$")]


class SearchLink(BaseModel):
    """Where to search: a search-by-URL link, or the engine's upload page."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engine: Engine
    url: str
    mode: Literal["by_url", "upload_page"]


class Candidate(BaseModel):
    """One reported result. `page_domain` is for people to read and is never an origin:
    origins come from the final URLs of fetched pages (ADR-0015 section 3)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^K[1-9][0-9]{0,3}$")]  # "K1", "K2", ... in rank order
    engine: str  # an `Engine`, "vision" (API mode), or "manual" for an import of unknown source
    rank: Annotated[int, Field(ge=1)]
    page_url: Url | None  # scheme and host lowercased, fragment removed
    image_url: Url | None
    page_domain: str  # registrable domain of the page, else of the image URL (display only)
    title: UntrustedText | None  # engine-reported page title (API mode, M3-05)
    crawl_date: str | None  # engine-reported crawl date (API mode only)
    imported: bool  # True for `revsearch.py import`


BrowserOutcome = Literal[
    "ok",
    "no_results",
    "blocked",
    "consent",
    "timeout",
    "parse_failed",
    "unavailable",
    "text_search",  # M8-08: Bing answered every search with a text search for its own label
]
MAX_BROWSER_SEARCHES = 3  # uploads one browsersearch.py call makes at most (M8-08)


class BrowserSearch(BaseModel):
    """How a browser-mode search went (`browsersearch.py`, ADR-0019 section 6).

    `browser`, `browser_version` and `headless` are None for `--from-page` (no browser ran).
    `page` and `screenshot` are the saved result page and its screenshot, where a page existed;
    both are untrusted third-party content. `no_results` is not evidence that no copy exists;
    `blocked`, `consent`, `timeout`, `parse_failed`, `unavailable` and `text_search` say nothing
    about the picture (`text_search`: the engine showed images for a text query of its own
    label, not visual matches, on every search of the call). `searches` is the number of
    uploads the call made (more than one only after a `text_search` answer, M8-08): None for
    `--from-page` (no upload) and for records written before the field existed.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    parser: str  # parser version, e.g. "bing-web/1"
    browser: Literal["chrome", "msedge", "chromium"] | None
    browser_version: str | None
    headless: bool | None
    outcome: BrowserOutcome
    page: InputRef | None
    screenshot: InputRef | None
    searches: Annotated[int, Field(ge=1, le=MAX_BROWSER_SEARCHES)] | None = None


class RevsearchResult(BaseModel):
    """Links to search with, and candidates reported for one subject file.

    `upload` is the metadata-free copy to search with (`links`), or the copy that was sent (`api`,
    `browser`), when one was written. An empty `candidates` list says nothing was imported or
    found, not that no copy exists.
    """

    model_config = ConfigDict(extra="forbid")

    subject: InputRef
    upload: InputRef | None
    links: list[SearchLink]
    candidates: Annotated[list[Candidate], Field(max_length=MAX_CANDIDATES)]
    engine: str | None
    # How the record was made (M3-15); None in records written before the field existed.
    mode: Literal["links", "import", "api", "browser"] | None = None
    browser: BrowserSearch | None = None  # mode "browser" only
