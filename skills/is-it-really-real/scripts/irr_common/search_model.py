"""Result models of `search.py` (`irr.search/1`, task M9-07; ADR-0036 section 6).

Pydantic only, so `fetch.py` and the board can load them. A record is discovery only: where to
search for a claim's text (`links`), or the result addresses the agent recorded from its own web
search (`import`). It is not evidence that a page exists, that it is about the claim or that it
is right: `fetch.py --candidates` fetches the pages, and only a quote of a fetched page counts. A
record gives no gate tag and cannot be quoted.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from irr_common.envelope import UntrustedText
from irr_common.factcheck_model import Language
from irr_common.revsearch_model import Url

__all__ = ["ENGINE_RE", "MAX_CANDIDATES", "SearchCandidate", "SearchLink", "SearchResult"]

MAX_CANDIDATES = 50  # one fetch.py call takes 50 URLs
MAX_LINKS = 100
ENGINE_RE = r"^[A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$"


class SearchLink(BaseModel):
    """One search to open by hand: `engine` is a text engine or database of
    `data/search-engines.json`, or `site:<domain>` for a listed fact-checker."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    engine: str
    url: str


class SearchCandidate(BaseModel):
    """One result address of an imported list, in the list's order (`S1`, `S2`, ...): the
    candidate id `fetch.py --candidates` gives its page."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^S[1-9][0-9]?$")]
    url: Url


class SearchResult(BaseModel):
    """What one `search.py` call built or recorded. `links`: `links`, no candidates. `import`:
    `candidates`, no links, and the `engine` the agent says it searched with, when given.
    `query` is the agent's search text (a neutral wording of the claim), kept as untrusted text
    because it may repeat the input's words. Nothing here says what a search found or missed."""

    model_config = ConfigDict(extra="forbid")

    query: UntrustedText
    language: Language | None
    engine: Annotated[str, Field(pattern=ENGINE_RE)] | None
    links: Annotated[list[SearchLink], Field(max_length=MAX_LINKS)]
    candidates: Annotated[list[SearchCandidate], Field(max_length=MAX_CANDIDATES)]
