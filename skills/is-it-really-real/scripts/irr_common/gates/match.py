"""Declarations for `irr.match/1` (ADR-0015 sections 3 and 5, ADR-0016 section 5; M3-03).

A match record measures how fetched pictures relate to the subject, so `computed` items cite
it with family `match`. Its objects name their source, so the schema has an origin resolver
instead of a declared origin, in the group `irr.match/1` (`irr.firstseen/1` joins it, B-065):

- Origin resolver (`row_origin`): a candidate at `/result/candidates/<i>` has the origin
  `domain:` of its `page_url` (the final URL of the candidate's page fetch item, set by
  `match.py`) only with a non-null `page_origin_basis` (ADR-0023 section 2.1, B-096); without
  one, and for a candidate whose page was not fetched, `domain:` of the picture's final URL
  (`image_final_url`, or `image_url` in records written before M4-11; section 2.3, B-112). Any
  other pointer resolves to None, so an item citing it there is refused.
- Merge links (at `/result`): every pair of distinct resolved origins of two candidates of a
  `NEAR_DUP` class (`match_model.NEAR_DUP_CLASSES`) of the same keyframe, two `crop`
  candidates only when their overlap boxes on the subject intersect (ADR-0023 section 1.8,
  B-098): both sites carry a copy of the same picture. A link shows shared pictures, not that
  the sites copied each other's statements; merges join supporting items only.

Predicate (M3-06): `NEAR_DUP` at `/result/candidates/<i>` when the candidate's class is in
`match_model.NEAR_DUP_CLASSES` and the row is not `near_threshold` (B-106, ADR-0023 section 4.3
as amended on 2026-11-12: a class another OpenCV build can decide otherwise gives no tag). A
match record never gives `LOCAL_EDIT`: a local difference alone does not say which picture was
changed (ADR-0016 section 3; `irr.firstseen/1` does). A candidate that does not validate is a
predicate error (ADR-0012).

Predicate (M5-04, ADR-0026 section 6): `FACTCHECK_MATCH` at the same pointer when the row gives
`NEAR_DUP`, carries its page's reviews (`page_claim_reviews`: its picture came from the page
with basis `listed` or `engine`), all of them (`page_claim_reviews_complete`; no rating cut at
300 characters), the record's `tools.factcheckers_sha256` and
`tools.factcheck_ratings_sha256` are the installed tables' hashes, no review of the page falls
in an excluding rating class, and one review R of the page is the picture's own false-context
review: the row's requested or final image URL (`firstseen_model.tie_url`) is among the
pictures R names, or among the page's lead pictures when R names none; R's rating
(`alternateName`, else `name`) is `false_context`; the page's final URL is a listed
fact-checker's (`factcheck_rules.publisher_for`) and R's own URL is on the same table entry.
A picture that only the page's ClaimReview markup names (`named_by` `claim_review`, ADR-0028
Q13: a review page that does not show the reviewed picture) is held to every condition above,
and only the review that names it (`claim_review_index`) is read for the rating: a picture one
review names never takes another review's rating on the same page.
Which claim the tag may contradict (time, place, event) is EVIDENCE-RULES 8.2's, not the
predicate's (it does not see a claim's kind).
"""

import itertools
import re
from collections.abc import Mapping, Sequence
from typing import Any

from irr_common.board_gates import (
    GateContext,
    GateTag,
    register_families,
    register_gate,
    register_gate_note,
    register_merge_links,
    register_origin_resolver,
    thaw,
)
from irr_common.factcheck_rules import (
    FALSE_CONTEXT,
    Publisher,
    classify_rating,
    factcheckers_sha256,
    publisher_for,
    ratings_sha256,
)
from irr_common.fetch_model import RATING_CHARS
from irr_common.firstseen_model import tie_url
from irr_common.match_model import NEAR_DUP_CLASSES, MatchCandidate, PageClaimReview
from irr_common.origin import domain_origin
from irr_common.untrusted import strip_invisible

__all__ = [
    "SCHEMA",
    "copy_links",
    "factcheck_review",
    "match_tags",
    "page_origin",
    "row_origin",
]

SCHEMA = "irr.match/1"
_CANDIDATE_POINTER = re.compile(r"^/result/candidates/(?:0|[1-9][0-9]*)$")


def row_origin(row: Mapping[str, Any]) -> str | None:
    """The origin of a match or firstseen row (ADR-0023 sections 2.1 and 2.3): `domain:` of its
    page with a non-null `page_origin_basis`, else of the picture's final URL
    (`image_final_url`, `image_url` in records written before M4-11); None without a registrable
    domain. It names who served the picture, not who made it."""
    page = row.get("page_url")
    if page is not None and row.get("page_origin_basis") is not None:
        return domain_origin(page)
    final = row.get("image_final_url")
    return domain_origin(final if final is not None else row.get("image_url"))


def page_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """The origin of the candidate at `pointer` (`row_origin`), or None."""
    if pointer is None or not _CANDIDATE_POINTER.fullmatch(pointer):
        return None
    if not isinstance(target, Mapping):
        return None
    return row_origin(target)


def _box(row: Mapping[str, Any]) -> tuple[int, int, int, int] | None:
    alignment = row.get("alignment")
    box = alignment.get("overlap_box") if isinstance(alignment, Mapping) else None
    if not isinstance(box, Sequence) or len(box) != 4:
        return None
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in box):
        return None
    return (box[0], box[1], box[2], box[3])


def _intersect(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _same_picture(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    """B-098: two near-duplicate rows show one picture only for the same keyframe, and two crops
    only when their overlap boxes on the subject intersect (a missing box links nothing)."""
    if a.get("keyframe") != b.get("keyframe"):
        return False
    if a.get("class") == "crop" and b.get("class") == "crop":
        box_a, box_b = _box(a), _box(b)
        return box_a is not None and box_b is not None and _intersect(box_a, box_b)
    return True


def copy_links(
    document: Mapping[str, Any], target: Any, pointer: str | None
) -> frozenset[frozenset[str]]:
    """Pairs of distinct origins of `NEAR_DUP`-class candidates that show the same picture
    (`_same_picture`), cited at `/result`."""
    if pointer != "/result" or not isinstance(target, Mapping):
        return frozenset()
    candidates = target.get("candidates")
    if not isinstance(candidates, Sequence):
        return frozenset()
    rows = [
        (c, origin)
        for c in candidates
        if isinstance(c, Mapping)
        and c.get("class") in NEAR_DUP_CLASSES
        and (origin := row_origin(c)) is not None
    ]
    links: set[frozenset[str]] = set()
    for (a, origin_a), (b, origin_b) in itertools.combinations(rows, 2):
        if origin_a != origin_b and _same_picture(a, b):
            links.add(frozenset({origin_a, origin_b}))
    return frozenset(links)


NOTE_CLAIM_CHARS = 200
NOTE_RATING_CHARS = 120
NOTE_URL_CHARS = 300


def _rating(review: PageClaimReview) -> str | None:
    """The review's rating text: `alternateName`, else `name` (ADR-0026 section 6)."""
    found = review.rating_alternate_name or review.rating_name
    return found.text if found is not None else None


def _tables_installed(document: Mapping[str, Any]) -> bool:
    result = document.get("result")
    tools = result.get("tools") if isinstance(result, Mapping) else None
    if not isinstance(tools, Mapping):
        return False
    return (
        tools.get("factcheckers_sha256") == factcheckers_sha256()
        and tools.get("factcheck_ratings_sha256") == ratings_sha256()
    )


def factcheck_review(
    candidate: MatchCandidate, document: Mapping[str, Any]
) -> tuple[Publisher, PageClaimReview] | None:
    """The listed publisher and the first review (page order) that give the row
    `FACTCHECK_MATCH` (see the module docstring), or None. The row's own class and limit flag
    are checked by `match_tags`.

    A result says a listed fact-checker's page shows this picture as its own and its markup
    rates the context false. It does not say the rating is right, nor that the review is about
    the board's claim: the note shows what was rated.
    """
    reviews = candidate.page_claim_reviews
    if reviews is None or candidate.page_lead_image_urls is None:
        return None
    if candidate.page_origin_basis not in ("listed", "engine"):
        return None  # ADR-0025 section 6: a `same_domain` picture never borrows a page's review
    if candidate.page_final_url is None or candidate.page_final_url != candidate.page_url:
        return None
    if candidate.page_claim_reviews_complete is not True:
        return None  # the page holds reviews the row does not list: one could exclude
    if not _tables_installed(document):
        return None
    if any(len(_rating(r) or "") >= RATING_CHARS for r in reviews):
        return None  # a rating cut by fetch.py: an excluding word may have been cut off
    classes = [classify_rating(_rating(r)) for r in reviews]
    if any(c is not None and c != FALSE_CONTEXT for c in classes):
        return None  # a page that also rates the picture otherwise is no clear verdict
    publisher = publisher_for(candidate.page_final_url)
    if publisher is None:
        return None
    picture = {
        tie_url(u)
        for u in (candidate.image_requested_url, candidate.image_final_url, candidate.image_url)
        if u is not None
    }
    lead = {tie_url(u) for u in candidate.page_lead_image_urls}
    for number, (review, cls) in enumerate(zip(reviews, classes, strict=True)):
        if candidate.named_by is not None and number != candidate.claim_review_index:
            continue  # ADR-0028 Q13 (5): a named picture takes its own review's rating only
        if cls != FALSE_CONTEXT or review.url is None:
            continue
        own = publisher_for(review.url)
        if own is None or own.domain != publisher.domain:
            continue
        named = {tie_url(u) for u in review.image_urls} if review.image_urls else lead
        if picture & named:
            return publisher, review
    return None


def match_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`NEAR_DUP` for a candidate of a near-duplicate class, and `FACTCHECK_MATCH` for one that
    is a listed fact-checker's own false-context reviewed picture (see the module docstring).

    Empty at any pointer other than `/result/candidates/<i>`. Raises when the candidate does not
    validate (a predicate error). `NEAR_DUP` says the pictures are copies by the fixed rules,
    not which is older; `FACTCHECK_MATCH` says what a publisher's page states about this
    picture, not that the statement is right.
    """
    if ctx.pointer is None or not _CANDIDATE_POINTER.fullmatch(ctx.pointer):
        return frozenset()
    candidate = MatchCandidate.model_validate(thaw(ctx.target_object))
    if candidate.near_threshold:  # B-106: another OpenCV build can decide the class otherwise
        return frozenset()
    if candidate.cls not in NEAR_DUP_CLASSES:
        return frozenset()
    if factcheck_review(candidate, ctx.document) is not None:
        return frozenset({GateTag.NEAR_DUP, GateTag.FACTCHECK_MATCH})
    return frozenset({GateTag.NEAR_DUP})


_QUOTES = str.maketrans(dict.fromkeys('"\u201c\u201d\u201e\u201f\u00ab\u00bb\u2033\uff02', "'"))


def _cut(text: str, limit: int) -> str:
    """`text` on one line: whitespace runs as one space, invisible characters removed, double
    quotes made single (so page text cannot close the note's quotes), cut."""
    line = " ".join(strip_invisible(" ".join(text.split())).split())
    return line.translate(_QUOTES)[:limit]


def factcheck_note(ctx: GateContext) -> str:
    """The verdict note of a `FACTCHECK_MATCH` item: the publisher (from the table), the claim
    it rated and its rating (the page's words, cleaned and cut), and the page's URL."""
    candidate = MatchCandidate.model_validate(thaw(ctx.target_object))
    found = factcheck_review(candidate, ctx.document)
    if found is None:  # pragma: no cover - called only for an item carrying the tag
        raise ValueError("no FACTCHECK_MATCH at this pointer")
    publisher, review = found
    claim = _cut(review.claim_reviewed.text, NOTE_CLAIM_CHARS) if review.claim_reviewed else ""
    rating = _cut(_rating(review) or "", NOTE_RATING_CHARS)
    page = _cut(candidate.page_final_url or "", NOTE_URL_CHARS)
    return (
        f'{publisher.name} rates "{claim}" as "{rating}" on a page whose own picture is this '
        f"one ({page})"
    )


register_gate(SCHEMA, match_tags)
register_gate_note(SCHEMA, GateTag.FACTCHECK_MATCH, factcheck_note)
register_families(SCHEMA, ("match",))
register_origin_resolver(SCHEMA, page_origin, group=SCHEMA)
register_merge_links(SCHEMA, copy_links)
