"""Result models of `fetch.py` (`irr.fetch/1`, task M3-02; ADR-0015 section 1).

Pydantic and the pydantic-only `irr_common.envelope` only, so `board.py` can load them (M3-09
reads which files a fetch output lists). A fetch item records what a server returned for one
URL and which files the run keeps of it; it says nothing about whether the page's statements
are true, and the final URL names the source of the copy, not the original author.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.envelope import RunRelativePath, Sha256Hex, UntrustedText

# 100 first-phase items (50 URLs, each page or image listed once per candidate) plus at most 200
# page-picture items (ADR-0020 section 1).
MAX_ITEMS = 300
MAX_STATEMENTS = 20
MAX_DATES = 50
MAX_IMAGE_URLS = 50
MAX_TEXT_CHARS = 1_000_000
EXCERPT_CHARS = 300
DATE_RAW_CHARS = 100
TITLE_CHARS = 300
MAX_CLAIM_REVIEWS = 5  # ClaimReview objects kept per page (ADR-0026 section 6)
MAX_REVIEW_IMAGE_URLS = 10  # picture URLs kept per ClaimReview, and lead pictures per page
# Redirect hops kept per item (M5-06); `irr_common.http` follows at most 5.
MAX_REDIRECT_HOPS = 10
CLAIM_REVIEWED_CHARS = 500
RATING_CHARS = 300
RATING_VALUE_CHARS = 50
# An ISO 8601 date, or date-time with an optional zone, as a ClaimReview may write it.
REVIEW_DATE_RE = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}"
    r"(T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,9})?)?(Z|[+-][0-9]{2}:?[0-9]{2})?)?$"
)

Outcome = Literal[
    "fetched",
    "http_error",
    "robots_disallowed",  # a robots.txt rule that was read; before M11-09 also the next
    "robots_unreadable",  # robots.txt gave no usable answer: page not requested, not a refusal
    "refused",
    "unavailable",
    "too_large",
    "unsupported_type",
    "too_small",  # a page picture under the size floor (ADR-0020 section 1); no body kept here
]
DateSource = Literal[
    "jsonld_date_published",
    "jsonld_date_modified",
    "og_published_time",
    "og_modified_time",
    "time_element",
    "http_last_modified",
]
RequestedAs = Literal["page", "image"]
PageOriginBasis = Literal["engine", "listed", "same_domain"]
# ADR-0025 section 6 (B-163): the bases with which a page lends its credits to a picture. With
# `same_domain` it lends its origin only (a shared host: Wikimedia, github.io, wordpress.com).
CREDIT_BASES: frozenset[str] = frozenset({"engine", "listed"})


def lends_credit(basis: str | None) -> bool:
    """Whether a page with `page_origin_basis` `basis` may lend its credits (creator, author)
    to the picture (ADR-0025 section 6): only `engine` or `listed`. False says the page's
    credits do not name the picture's author, not that the page is unrelated."""
    return basis in CREDIT_BASES


# Fixed messages fetch.py may attach to an item; never text from the page.
FetchNote = Literal[
    "visible text cut at 1,000,000 characters",
    "page charset unknown: decoded as UTF-8 with replacements",
    "image over the pixel limit: metadata not read",
    "image header unreadable: metadata not read",
    "more image URLs on the page than are listed",
    "more statements on the page than are listed",
    "page pictures not requested: the call's budget is spent",
    "malformed JSON-LD block ignored",
    "more ClaimReview objects on the page than are listed",
    "ClaimReview object not read: a value breaks its limits",
    "ClaimReview rating not read: not a single object of text",
    "JSON-LD read in part: too many or too deeply nested objects",
    "page pictures skipped: analytics beacons are not requested",  # M5-08 (N-5)
    # M11-02, a PDF's text in a claims run (`irr_common.pdf_text`):
    "pdf_letters_unknown",  # pages left out: their fonts do not name the letters (M11-10)
    "pdf_no_visible_text",  # a scan, an empty file, or hidden text only
    "pdf_page_limit",  # only the first 300 pages were read
    "pdf_unreadable",  # damaged, protected by a password, or over the reader's limits
]
# M5-04: notes that say the page holds reviews its item does not list, so a rule that reads
# every review of the page (FACTCHECK_MATCH's excluding classes) cannot hold.
INCOMPLETE_REVIEW_NOTES: frozenset[str] = frozenset(
    {
        "malformed JSON-LD block ignored",
        "more ClaimReview objects on the page than are listed",
        "ClaimReview object not read: a value breaks its limits",
        "ClaimReview rating not read: not a single object of text",
        "JSON-LD read in part: too many or too deeply nested objects",
    }
)


class FetchedFile(BaseModel):
    """A file the run keeps from a response, by run-relative path and sha256."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    path: RunRelativePath
    sha256: Sha256Hex
    bytes: Annotated[int, Field(ge=0)]


class PageDate(BaseModel):
    """A date the page or the server states. `value` is RFC 3339 UTC when `raw` parses with a
    time zone, else None. It is what the page says, not when the picture was taken or posted."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source: DateSource
    value: (
        Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")]
        | None
    )
    raw: UntrustedText


class Statement(BaseModel):
    """A credit or an AI statement found by a fixed rule (ADR-0016 section 3), with an excerpt.

    `rule` is a rule ID of `data/ai-statements.json` or `data/attribution-rules.json`, a page
    field (`meta:author`, `jsonld:author`) or a metadata field (`XMP-dc:Creator`). A rule match
    says the text is there; rules cannot read context, so it is not proof of who made the
    picture or how.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: Annotated[str, Field(min_length=1, max_length=100)]
    excerpt: UntrustedText


def unique_excerpts(statements: list[Statement]) -> list[Statement]:
    """`statements` in their order, without empty excerpts and without an excerpt already
    listed (the first statement with a given excerpt text is kept)."""
    seen: set[str] = set()
    kept = []
    for statement in statements:
        text = statement.excerpt.text
        if text and text not in seen:
            seen.add(text)
            kept.append(statement)
    return kept


class CandidateRef(BaseModel):
    """The candidate a URL came from: unique across imports and fetches. A reverse-search
    candidate of an `irr.revsearch/1` record, (M5-03) a review of an `irr.factcheck/1` record,
    whose reviews are numbered `K1`, `K2`, ... in the record's order, or (M9-07) a result page of
    an `irr.search/1` record (`S1`, `S2`, ...)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    revsearch_sha256: Sha256Hex  # the envelope it comes from (one of the three schemas)
    id: Annotated[str, Field(pattern=r"^[KS][1-9][0-9]{0,3}$")]  # unique only within that envelope


class ReviewRating(BaseModel):
    """The `reviewRating` of a ClaimReview as the page's markup states it: free text
    (`alternate_name`, `name`) and the numeric scale as written (numbers kept as text). Every
    field is untrusted, cleaned of invisible characters and cut."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    alternate_name: UntrustedText | None
    name: UntrustedText | None
    rating_value: UntrustedText | None
    best_rating: UntrustedText | None
    worst_rating: UntrustedText | None


class ReviewAuthor(BaseModel):
    """Who the ClaimReview markup names as its author (`author.name`, `author.url`): what the
    page says about itself, not a checked identity. The listed publisher is decided from the
    page's own address (`irr_common.factcheck_rules.publisher_for`), never from this."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: UntrustedText | None
    url: str | None


class ClaimReview(BaseModel):
    """One schema.org ClaimReview object of a page's JSON-LD (ADR-0026 section 6, M5-03).

    `url` is the review's own address as the markup gives it (resolved; null when absent or
    not http/https). `date_published` is the markup's `datePublished` when it is an ISO 8601
    date or date-time, as written. `image_urls` are the pictures the review itself names:
    `image` and `itemReviewed.appearance` (only an `ImageObject`), resolved like `<img src>`.
    `claim_texts` (M10-02) holds the texts of a `claimReviewed` that is a list or an object, joined
    with ` | ` and cut like `claim_reviewed`, which is null then; only the match row reads it, and
    `FACTCHECK_RATED` does not. Null in records written before M10-02.

    It records what the page's markup states. Any site can publish such markup: it is not
    evidence that the publisher is a fact-checker, that the claim was made, that the rating is
    right, or that a picture on the page is the one that was reviewed.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    url: str | None
    date_published: Annotated[str, Field(pattern=REVIEW_DATE_RE)] | None
    claim_reviewed: UntrustedText | None
    claim_texts: UntrustedText | None = None
    rating: ReviewRating | None
    author: ReviewAuthor | None
    image_urls: Annotated[list[str], Field(max_length=MAX_REVIEW_IMAGE_URLS)]


class FetchItem(BaseModel):
    """One requested URL and what came of it. `final_url` is the URL after redirects (the
    origin of everything derived from the item, ADR-0015 section 3); `found_on` is a URL typed
    in an import list, or the final URL of the candidate's page for a page picture, for display
    only and never an origin.

    `page_image_index` is the position of this URL in the `image_urls` of the candidate's page
    item: the item is a page picture (ADR-0020), a picture the page names. It says this page
    carries the file, not that it is the picture the engine matched. It is null for a URL the
    candidate names, and for every item written before ADR-0020.

    `requested_as` says what the URL was requested as (ADR-0023 section 2.2, B-151): `page` for
    the candidate's page, `image` for its picture or a page picture, null for a `--url` item and
    for every item written before M4-11. Only an item requested as the page is the candidate's
    page, whatever the server answered. `page_origin_basis` says why an image item of a
    candidate may carry its fetched page's origin (ADR-0023 section 2.1, B-096): `engine` (the
    candidate comes from a search engine), `listed` (the page's `image_urls` lists the picture's
    requested or final URL) or `same_domain` (the picture's final URL has the page's registrable
    domain); null when none applies, when the page was not fetched, for pages, and for items
    written before M4-11. A basis says the page may stand for the picture, not that the page
    published it first.

    `claim_reviews` (pages only; M5-03, ADR-0026 section 6) are the ClaimReview objects of the
    page's JSON-LD, at most 5 in document order, and `lead_image_urls` the page's `og:image`
    then `twitter:image` URLs, resolved: the pictures the page presents as its own. Both are
    empty for images and for items written before M5-03. They record what the page states.

    `named_by` `claim_review` and `claim_review_index` (ADR-0028 Q13, M6-06) mark a page picture
    that the page's own markup names in its ClaimReview `claim_review_index` and the page does
    not list among its `image_urls` (a review page that does not show the reviewed picture,
    B-198): fetched after the page's own pictures, within the same budget, with basis `listed`.
    It says the review's markup names this file, not that the review is about the subject.

    A PDF of a claims run (M11-02, ADR-0039 section 2) is a `page` whose `body` ends in `.pdf`,
    with its visible text and metadata title and nothing else read from it. `text` is null when it
    could not be read or shows no text (`notes` says which), so there is nothing to quote.

    `redirects` (M5-06, ADR-0025 section 3) are the URLs the request was redirected to, in
    order, secrets redacted as in `final_url`: the last is the final URL; empty when the server
    did not redirect, when nothing was fetched, when the response was replayed from a cache
    entry written before M5-06, and for items written before M5-06 (whose checks read the
    requested and final URL only). A hop says where the server sent the
    request, not who published what the final URL serves.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    requested_url: str  # as given, secrets redacted
    final_url: str | None
    outcome: Outcome
    status: int | None
    content_type: str | None
    kind: Literal["page", "image"] | None
    body: FetchedFile | None
    text: FetchedFile | None  # pages only: the visible text (`.txt`)
    text_truncated: bool
    sha1_base32: Annotated[str, Field(pattern=r"^[A-Z2-7]{32}$")] | None  # Wayback CDX digest form
    title: UntrustedText | None
    dates: Annotated[list[PageDate], Field(max_length=MAX_DATES)]
    attributions: Annotated[list[Statement], Field(max_length=MAX_STATEMENTS)]
    ai_statements: Annotated[list[Statement], Field(max_length=MAX_STATEMENTS)]
    image_urls: Annotated[list[str], Field(max_length=MAX_IMAGE_URLS)]
    candidate: CandidateRef | None
    found_on: str | None
    notes: list[FetchNote]
    page_image_index: Annotated[int, Field(ge=0, lt=MAX_IMAGE_URLS)] | None = None
    requested_as: RequestedAs | None = None
    page_origin_basis: PageOriginBasis | None = None
    claim_reviews: Annotated[list[ClaimReview], Field(max_length=MAX_CLAIM_REVIEWS)] = []
    lead_image_urls: Annotated[list[str], Field(max_length=MAX_REVIEW_IMAGE_URLS)] = []
    redirects: Annotated[list[str], Field(max_length=MAX_REDIRECT_HOPS)] = []
    named_by: Literal["claim_review"] | None = None
    claim_review_index: Annotated[int, Field(ge=0, lt=MAX_CLAIM_REVIEWS)] | None = None

    @model_validator(mode="after")
    def _named_together(self) -> FetchItem:
        """A picture a page's ClaimReview names (ADR-0028 Q13) has both fields and is no
        position of the page's own `image_urls`."""
        if (self.named_by is None) != (self.claim_review_index is None):
            raise ValueError("named_by and claim_review_index are set together")
        if self.named_by is not None and self.page_image_index is not None:
            raise ValueError("a picture named by a ClaimReview has no page_image_index")
        return self


class FetchResult(BaseModel):
    """Every item of one `fetch.py` call, sorted by requested URL and candidate.

    `rules_sha256` names the rule files the statements were found with (a change of them under
    a run changes the provenance tags of M3-06). An item that was not fetched says why
    (`outcome`); it is not evidence that the page does not exist.
    """

    model_config = ConfigDict(extra="forbid")

    items: Annotated[list[FetchItem], Field(max_length=MAX_ITEMS)]
    rules_sha256: Sha256Hex
    user_agent: str
