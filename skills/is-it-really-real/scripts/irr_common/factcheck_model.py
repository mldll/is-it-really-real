"""Result models of `factcheck.py` (`irr.factcheck/1`, task M5-03; ADR-0026 section 7, as amended
by M8-07).

Pydantic and the pydantic-only `irr_common.envelope` and `revsearch_model` only, so `board.py`
and `fetch.py` can load them. A record is discovery only: it lists where to look for existing
fact-checks (search links), what Google's ClaimReview index reports (API mode), or the review
pages an agent or a person found by text (import mode, M8-07). It is not
evidence that a review exists, that it is about this picture, or that its rating is right;
`fetch.py` reads the review page and `match.py` compares its pictures, and only their records
can give a gate tag (M5-04). A record carries no gate tag and cannot be quoted.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from irr_common.envelope import Sha256Hex, UntrustedText
from irr_common.revsearch_model import Url

MAX_REVIEWS = 50  # reviews kept per call (`--limit` at most)
MAX_LINKS = 100
QUERY_CHARS = 300  # characters kept of a query (untrusted when it comes from the context)
TEXT_CHARS = 500  # claim text and review titles
SHORT_CHARS = 200  # claimant, publisher name and site, textual rating
DATE_RE = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$"
LANGUAGE_RE = r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}$"

Date = Annotated[str, Field(pattern=DATE_RE)]
Language = Annotated[str, Field(pattern=LANGUAGE_RE)]


class FactcheckLink(BaseModel):
    """Where to search by hand: the Fact Check Explorer, or a `site:` web search of one listed
    fact-checker (`publisher` and `domain` then name it)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["explorer", "site"]
    publisher: str | None  # a name of `data/factcheck-sites.json`, never external text
    domain: str | None
    url: str


class Review(BaseModel):
    """One review the Fact Check Tools API reported, in the API's order, or one review page URL
    of an imported list, in the list's order, with every index field null (`id` is `K<n>`, the
    candidate id `fetch.py --candidates` gives its page).

    Every text is what the index holds, which any site owner can publish: untrusted, cleaned of
    invisible characters and cut. Dates are RFC 3339 UTC when the API's value parses, else
    null. `listed_publisher` is the name of the listed fact-checker whose domain the review URL
    is on (`data/factcheckers.json`), for display only: the tag of M5-04 is decided on the
    fetched page, never here.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^K[1-9][0-9]{0,3}$")]
    claim_text: UntrustedText | None
    claimant: UntrustedText | None
    claim_date: Date | None
    publisher_name: UntrustedText | None
    publisher_site: UntrustedText | None
    url: Url
    title: UntrustedText | None
    textual_rating: UntrustedText | None
    review_date: Date | None
    language: Language | None
    listed_publisher: str | None


class FactcheckResult(BaseModel):
    """What one `factcheck.py` call found or built. `links` mode: `links`, no reviews, no
    network. `api` mode: `reviews`, no links; `query` is the text searched, or `image_url` the
    public picture URL sent. An empty `reviews` says the index reported nothing for this
    request, not that no fact-check exists. `import` mode (M8-07): `reviews` holds the review
    page URLs of a results file, found by text, no links, no network; `query` is the text they
    were found with, when given. An import record is neither an index's answer nor a reverse
    search.
    """

    model_config = ConfigDict(extra="forbid")

    mode: Literal["links", "api", "import"]
    query: UntrustedText | None
    image_url: Url | None
    language: Language | None
    links: Annotated[list[FactcheckLink], Field(max_length=MAX_LINKS)]
    reviews: Annotated[list[Review], Field(max_length=MAX_REVIEWS)]
    tools: dict[str, Sha256Hex]  # `factcheckers_sha256`: the publisher table used
