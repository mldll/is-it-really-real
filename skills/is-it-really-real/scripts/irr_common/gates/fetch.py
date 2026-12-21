"""Declarations for `irr.fetch/1` (ADR-0015 sections 1, 3 and 5; M3-02, M3-09).

A fetch output lists what servers returned and the files written from it; it is not a
measurement of the subject: the schema declares no families, so it cannot be cited as
`computed`, and in media mode it gives no gate tag and `read` items never quote it
(`board_gates.READ_REFUSED_SCHEMAS`).

- `FACTCHECK_RATED` (claims mode only, EVIDENCE-RULES section 7, M9-07; `rated_review`): the
  ClaimReview object at `/result/items/<i>/claim_reviews/<j>` of a fetched page whose final URL
  is a listed fact-checker's and whose rating falls in a false class or in `true`. A claims-mode
  `read` item may cite that pointer and quotes the review's `claimReviewed`
  (`claimed_text_pointer`). The tag says a listed fact-checker's page carries this rating for
  the claim it names, not that the rating is right or that the claim is the board's.

- Origin resolver: a ClaimReview at the pointer above has its page's origin, `domain:` of the
  final URL. An item at `/result/items/<i>` has the origin `domain:` of its final URL
  (the site that served the copy, not the original author); any other pointer, or an item
  without a final URL, resolves to None, so an item citing it there is refused. An image item
  of a candidate whose own page (`requested_as: page`, B-151) was fetched in the same output
  has the origin of that page when its `page_origin_basis` is not null (ADR-0018, B-097;
  ADR-0023 section 2.1, B-096), as its match and firstseen rows have. Items count in the
  `irr.match/1` group, so one candidate cited through its fetch item and its match or
  firstseen row counts once.
- Merge links: an item whose requested and final URLs have different registrable domains links
  those two `domain:` origins (one site serves the other's page through a redirect).
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from irr_common.board_gates import (
    GateContext,
    GateTag,
    register_claims_gate,
    register_families,
    register_gate_note,
    register_merge_links,
    register_origin_resolver,
    thaw,
)
from irr_common.factcheck_rules import (
    AI_GENERATED,
    ALTERED,
    FALSE_CONTEXT,
    Publisher,
    classify_rating,
    denies,
    publisher_for,
    states_true,
)
from irr_common.fetch_model import RATING_CHARS, ClaimReview, FetchItem, FetchNote, ReviewRating
from irr_common.gates.match import NOTE_CLAIM_CHARS, NOTE_RATING_CHARS, NOTE_URL_CHARS, _cut
from irr_common.origin import domain_origin

SCHEMA = "irr.fetch/1"
_ITEM_POINTER = re.compile(r"^/result/items/(?:0|[1-9][0-9]*)$")
_REVIEW_POINTER = re.compile(
    r"^/result/items/(0|[1-9][0-9]*)/claim_reviews/(0|[1-9][0-9]*)$", re.ASCII
)
# The rating classes of `factcheck-ratings.json` as a text claim reads them (M9-07): the three
# that count against a claim, and the one that counts for it. The others give no tag.
FALSE_CLASSES = frozenset({FALSE_CONTEXT, ALTERED, AI_GENERATED})
TRUE_CLASS = "true"
# The page's markup states a rating the reader dropped: which review it belongs to is unknown.
_UNREAD_RATING: FetchNote = "ClaimReview rating not read: not a single object of text"


@dataclass(frozen=True)
class RatedReview:
    """A ClaimReview that gives `FACTCHECK_RATED`: the listed publisher of its page, the review,
    its rating text and class, and the page's final URL."""

    publisher: Publisher
    review: ClaimReview
    rating: str
    rating_class: str
    page_url: str


def is_review_pointer(pointer: str | None) -> bool:
    """Whether `pointer` names one ClaimReview object of a fetch item."""
    return pointer is not None and _REVIEW_POINTER.fullmatch(pointer) is not None


def claimed_text_pointer(pointer: str) -> str:
    """Where a `read` item citing the ClaimReview at `pointer` must find its quote: the review's
    `claimReviewed`, never its rating, author or addresses."""
    return f"{pointer}/claim_reviewed/text"


def _review_item(document: Mapping[str, Any], pointer: str | None) -> Any:
    """The fetch item whose ClaimReview `pointer` names, as recorded, or None."""
    found = _REVIEW_POINTER.fullmatch(pointer or "")
    result = document.get("result")
    items = result.get("items") if isinstance(result, Mapping) else None
    if found is None or not isinstance(items, (list, tuple)):
        return None
    index = int(found.group(1))
    return items[index] if index < len(items) else None


def _polarity(text: str) -> str | None:
    """The class of one rating text as a text claim reads it: `true` when the text says that
    and nothing else (`states_true`), a false class when no word denies it (`denies`), else
    None."""
    if states_true(text):
        return TRUE_CLASS
    found = classify_rating(text)
    return found if found in FALSE_CLASSES and not denies(text) else None


def _stated_class(rating: ReviewRating) -> tuple[str, str] | None:
    """The rating's text (`alternateName`, else `name`) and its class; None when it has no text
    or no class for a text claim, or when the other field does not agree: beside a true
    rating anything but another true one, beside a false rating a denial or a text of another
    class (a text without a class, such as "Rating", says nothing against it)."""
    stated = [field.text for field in (rating.alternate_name, rating.name) if field is not None]
    if not stated or any(len(text) >= RATING_CHARS for text in stated):
        return None
    found = _polarity(stated[0])
    if found is None:
        return None
    for other in stated[1:]:
        if found == TRUE_CLASS:
            agrees = states_true(other)
        else:
            says_nothing = classify_rating(other) is None and not denies(other)
            agrees = says_nothing or _polarity(other) in FALSE_CLASSES
        if not agrees:
            return None
    return stated[0], found


def rated_review(document: Mapping[str, Any], pointer: str | None) -> RatedReview | None:
    """The review at `pointer` when it gives `FACTCHECK_RATED`, else None: a fetched page whose
    final URL is a listed fact-checker's (`publisher_for`; an archived copy's address is the
    archive's, so it gives none), and a review with a `claimReviewed` whose rating
    (`alternateName`, else `name`) is not cut at RATING_CHARS (an excluding word could be lost)
    and is false or clearly true (`_stated_class`). A page with a rating that could not be read
    gives none (`FACTCHECK_MATCH` reads such a page the same way). The review's own `url` and
    `author` are the markup's words and are not read. Raises for a record that does not
    validate (a predicate error)."""
    raw = _review_item(document, pointer)
    if raw is None:
        return None
    item = FetchItem.model_validate(thaw(raw))
    index = int((pointer or "").rsplit("/", 1)[1])
    if item.outcome != "fetched" or item.kind != "page" or index >= len(item.claim_reviews):
        return None
    review = item.claim_reviews[index]
    publisher = publisher_for(item.final_url)
    if publisher is None or item.final_url is None or _UNREAD_RATING in item.notes:
        return None
    if review.claim_reviewed is None or review.rating is None:
        return None
    stated = _stated_class(review.rating)
    if stated is None:
        return None
    return RatedReview(publisher, review, *stated, item.final_url)


def fetch_claims_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`FACTCHECK_RATED` for a ClaimReview that `rated_review` accepts (claims mode only)."""
    rated = rated_review(ctx.document, ctx.pointer)
    return frozenset() if rated is None else frozenset({GateTag.FACTCHECK_RATED})


def factcheck_rated_note(ctx: GateContext) -> str:
    """`<publisher> rates "<claim>" as "<rating>" (rating class <class>) on <page URL>`: the
    page's words cleaned and cut."""
    rated = rated_review(ctx.document, ctx.pointer)
    if rated is None or rated.review.claim_reviewed is None:  # pragma: no cover - tag carriers
        raise ValueError("no FACTCHECK_RATED at this pointer")
    claim = _cut(rated.review.claim_reviewed.text, NOTE_CLAIM_CHARS)
    rating = _cut(rated.rating, NOTE_RATING_CHARS)
    page = _cut(rated.page_url, NOTE_URL_CHARS)
    return (
        f'{rated.publisher.name} rates "{claim}" as "{rating}" '
        f"(rating class {rated.rating_class}) on {page}"
    )


def _item(target: Any, pointer: str | None) -> Mapping[str, Any] | None:
    if pointer is None or not _ITEM_POINTER.fullmatch(pointer) or not isinstance(target, Mapping):
        return None
    return target


def _candidate_page(document: Mapping[str, Any], candidate: Any) -> Mapping[str, Any] | None:
    """The candidate's own page item, found as `match.py` finds it (`_page_urls`: a fetched
    page item of the same candidate requested as its page, B-151; first item wins)."""
    result = document.get("result")
    items = result.get("items") if isinstance(result, Mapping) else None
    for item in items if isinstance(items, (list, tuple)) else ():
        if (
            isinstance(item, Mapping)
            and item.get("kind") == "page"
            and item.get("requested_as") == "page"
            and item.get("outcome") == "fetched"
            and item.get("candidate") == candidate
            and item.get("final_url") is not None
        ):
            return item
    return None


def final_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """`domain:` of the final URL of the fetch item at `pointer` (for an image of a candidate
    whose page was fetched in this output, with a page origin basis, of that page's final URL),
    for a ClaimReview pointer that of the page carrying it, or None."""
    if is_review_pointer(pointer):
        page = _review_item(document, pointer)
        if not isinstance(page, Mapping) or page.get("kind") != "page":
            return None
        return domain_origin(page.get("final_url"))
    item = _item(target, pointer)
    if item is None:
        return None
    if (
        item.get("kind") == "image"
        and item.get("candidate") is not None
        and item.get("page_origin_basis") is not None  # B-096
    ):
        page = _candidate_page(document, item.get("candidate"))
        if page is not None and (origin := domain_origin(page.get("final_url"))) is not None:
            return origin
    return domain_origin(item.get("final_url"))


def redirect_links(
    document: Mapping[str, Any], target: Any, pointer: str | None
) -> frozenset[frozenset[str]]:
    """The pair {requested domain, final domain} of a fetch item that crossed sites, or none."""
    item = _item(target, pointer)
    if item is None:
        return frozenset()
    requested = domain_origin(item.get("requested_url"))
    final = domain_origin(item.get("final_url"))
    if requested is None or final is None or requested == final:
        return frozenset()
    return frozenset({frozenset({requested, final})})


register_claims_gate(SCHEMA, fetch_claims_tags)
register_gate_note(SCHEMA, GateTag.FACTCHECK_RATED, factcheck_rated_note)
register_families(SCHEMA, ())
register_origin_resolver(SCHEMA, final_origin, group="irr.match/1")  # ADR-0018, B-097
register_merge_links(SCHEMA, redirect_links)
