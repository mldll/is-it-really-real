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

ADR-0030 section 2 (M6-18): when R names no picture, the row's picture qualifies as a lead
picture of the page or as any other picture the page shows (every row carrying page reviews
came from the page with basis `listed` or `engine`), the latter only when the page carries
exactly one review or all its reviews fall in one rating class (a picture ClaimReview markup
only names, `named_by`, is not one the page shows), and only when R's own `url` names the page:
its `page_key` is the page's final URL's (ADR-0030 section 11: a review of another article of
the same fact-checker lends its rating to no body picture), or, for a record made with the
installed slug table (`tools.factcheck_slugs_sha256`), the two URLs name one article by the
slug path (`same_article`, ADR-0031 section 2: one table entry, the query exact, the same last
path segment, an article slug). A record without that hash, or with another one, keeps the
exact comparison only.

ADR-0030 section 3 (M6-18): `FACTCHECK_AI` and `FACTCHECK_EDIT` under every condition of
`FACTCHECK_MATCH`, with R's rating in the class `ai_generated` (`FACTCHECK_AI`) or `altered`
(`FACTCHECK_EDIT`) instead of `false_context`; each tag's excluding classes are every other
class of the table (`factcheck_rules.RATING_CLASSES`), so the three tags never meet on one row.

ADR-0038 section 3 (M10-02): a review rated `false_context` whose `claimReviewed` says that the
picture is fake, AI-made, edited or staged (`factcheck_rules.claims_fakery`) is read as
`ambiguous` (`review_class`): "false" then says that the picture is genuine. It gives no tag and
withholds those of the page's other reviews, so the rule only ever removes a tag.

A border overlay row (`overlay: true`, ADR-0030 section 1) is `near_duplicate` and counts as
any `NEAR_DUP` class.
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
    AI_GENERATED,
    ALTERED,
    FALSE_CONTEXT,
    RATING_CLASSES,
    Publisher,
    claims_fakery,
    classify_rating,
    factcheckers_sha256,
    generic_slugs_sha256,
    is_article_slug,
    publisher_for,
    ratings_sha256,
)
from irr_common.fetch_model import RATING_CHARS
from irr_common.firstseen_model import tie_url
from irr_common.match_model import NEAR_DUP_CLASSES, MatchCandidate, PageClaimReview
from irr_common.origin import domain_origin
from irr_common.untrusted import strip_invisible

__all__ = [
    "FACTCHECK_TAGS",
    "SCHEMA",
    "copy_links",
    "factcheck_review",
    "match_tags",
    "names_page",
    "page_origin",
    "review_class",
    "row_origin",
    "same_article",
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
    """B-098: two near-duplicate rows show one picture only for the same keyframe (or the same
    frame sampled near one, ADR-0030 section 4: the same `frame_time_s`, whichever keyframe each
    row was sampled near), and two crops only when their overlap boxes on the subject intersect
    (a missing box links nothing)."""
    for key in ("keyframe", "frame_time_s"):
        if a.get(key) != b.get(key):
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


# The rating class each fact-check tag reads (ADR-0026 section 6, ADR-0030 section 3).
FACTCHECK_TAGS: Mapping[GateTag, str] = {
    GateTag.FACTCHECK_MATCH: FALSE_CONTEXT,
    GateTag.FACTCHECK_AI: AI_GENERATED,
    GateTag.FACTCHECK_EDIT: ALTERED,
}
NOTE_CLAIM_CHARS = 200
NOTE_RATING_CHARS = 120
NOTE_URL_CHARS = 300


def _rating(review: PageClaimReview) -> str | None:
    """The review's rating text: `alternateName`, else `name` (ADR-0026 section 6)."""
    found = review.rating_alternate_name or review.rating_name
    return found.text if found is not None else None


def review_class(review: PageClaimReview) -> str | None:
    """The class the fact-check tags read for one review of a row: its rating's
    (`classify_rating`), except that a `false_context` rating of a claim of fakery
    (`claims_fakery`) is `ambiguous` (ADR-0038 section 3). Only the claim's stored characters are
    read; a review without `claimReviewed` keeps its rating's class."""
    found = classify_rating(_rating(review))
    claim = review.claim_reviewed
    if found == FALSE_CONTEXT and claim is not None and claims_fakery(claim.text):
        return "ambiguous"
    return found


def _tables_installed(document: Mapping[str, Any]) -> bool:
    result = document.get("result")
    tools = result.get("tools") if isinstance(result, Mapping) else None
    if not isinstance(tools, Mapping):
        return False
    return (
        tools.get("factcheckers_sha256") == factcheckers_sha256()
        and tools.get("factcheck_ratings_sha256") == ratings_sha256()
    )


def page_key(url: str | None) -> str | None:
    """`url` as ADR-0030 section 11 (3) compares a review's own URL with its page's: as
    `tie_url` spells it, with the `#fragment` dropped, repeated slashes in the path merged into
    one and a trailing slash dropped (Snopes' markup writes `https://www.snopes.com//fact-check/
    ...` for its page `/fact-check/...`). The host and the query stay as written: a query can
    name another article (`?p=123`). Two URLs with one key are taken as one page; it does not
    say they serve the same bytes."""
    tied = tie_url(url)
    if tied is None:
        return None
    tied = tied.split("#", 1)[0]
    scheme, sep, rest = tied.partition("://")
    if not sep:
        return tied
    location, mark, query = rest.partition("?")
    host, slash, path = location.partition("/")
    path = re.sub(r"/{2,}", "/", "/" + path).rstrip("/") if slash else ""
    return f"{scheme}://{host}{path}" + (mark + query if mark else "")


def _slugs_installed(document: Mapping[str, Any]) -> bool:
    """The record was made with the installed slug table (ADR-0031 section 2)."""
    result = document.get("result")
    tools = result.get("tools") if isinstance(result, Mapping) else None
    return isinstance(tools, Mapping) and (
        tools.get("factcheck_slugs_sha256") == generic_slugs_sha256()
    )


# A plain lower-case host name: no userinfo, port, upper case or trailing dot (M6-27 decision 3).
_PLAIN_HOST = re.compile(r"^[a-z0-9-]+(?:\.[a-z0-9-]+)+$")


def _article(url: str | None) -> tuple[str, str, str] | None:
    """`(host, query, slug)` of `url` after `tie_url` with the fragment dropped: the host only
    when the authority is a plain lower-case host name, the query with its `?` as written
    (empty without one), the last non-empty path segment as written. None for any other URL,
    or one without a path segment."""
    tied = tie_url(url)
    if tied is None or not tied.startswith("https://"):
        return None
    location, mark, query = tied.removeprefix("https://").split("#", 1)[0].partition("?")
    host, _, path = location.partition("/")
    segments = [s for s in path.split("/") if s]
    if not _PLAIN_HOST.fullmatch(host) or not segments:
        return None
    return host, mark + query, segments[-1]


def same_article(a: str | None, b: str | None) -> bool:
    """Whether URLs `a` and `b` name one article by the slug path of ADR-0031 section 2: both
    hosts fall under one fact-checker table entry (`publisher_for`), the queries are equal as
    written, and the last non-empty path segment (after `tie_url`, the fragment dropped) is the
    same string as written, and an article slug (`factcheck_rules.is_article_slug`: decoded, at
    least `min_slug_chars` characters long and not generic by
    `data/factcheck-generic-slugs.json`). A URL whose authority is not a plain lower-case host
    (a port, userinfo, a trailing dot) never matches.

    True says the two URLs are taken as one article of one listed fact-checker. It does not say
    they serve the same bytes, nor that the article is a review: two articles of one site with
    one slug under different paths (`/2025/<slug>`, `/2026/<slug>`) are taken as one (the
    stated cost of ADR-0031 section 2)."""
    left, right = _article(a), _article(b)
    if left is None or right is None:
        return False
    if left[1:] != right[1:]:
        return False
    if not is_article_slug(left[2]):
        return False
    first, second = publisher_for(a), publisher_for(b)
    return first is not None and second is not None and first.domain == second.domain


def names_page(
    review_url: str | None, page_final_url: str | None, document: Mapping[str, Any]
) -> bool:
    """Whether a review's own `url` names the page at `page_final_url` (ADR-0030 section 11 (3)
    as amended by ADR-0031 section 2): the same `page_key`, or, for a record `document` made
    with the installed slug table, the same article by `same_article`. True says the review is
    taken as the page's own; it does not say the two URLs serve the same bytes."""
    if review_url is None or page_final_url is None:
        return False
    if page_key(review_url) == page_key(page_final_url):
        return True
    return _slugs_installed(document) and same_article(review_url, page_final_url)


def factcheck_review(
    candidate: MatchCandidate, document: Mapping[str, Any], wanted: str = FALSE_CONTEXT
) -> tuple[Publisher, PageClaimReview] | None:
    """The listed publisher and the first review (page order) that give the row the fact-check
    tag of rating class `wanted` (`FACTCHECK_TAGS`: `false_context` for `FACTCHECK_MATCH`,
    `ai_generated` for `FACTCHECK_AI`, `altered` for `FACTCHECK_EDIT`; see the module
    docstring), or None. The row's own class and limit flag are checked by `match_tags`.

    A result says a listed fact-checker's page shows this picture and its markup rates it in
    that class (the context false, AI-made, altered). It does not say the rating is right, nor
    that the review is about the board's claim: the note shows what was rated.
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
    classes = [review_class(r) for r in reviews]
    if any(c in RATING_CLASSES - {wanted} for c in classes):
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
    # ADR-0030 section 2: any picture the page shows, with one review or one rating class.
    shown = candidate.named_by is None and (len(reviews) == 1 or len(set(classes)) == 1)
    # ADR-0030 section 11 (3), ADR-0031 section 2: only a review naming this page (`names_page`)
    # lends its rating to a body picture.
    for number, (review, cls) in enumerate(zip(reviews, classes, strict=True)):
        if candidate.named_by is not None and number != candidate.claim_review_index:
            continue  # ADR-0028 Q13 (5): a named picture takes its own review's rating only
        if cls != wanted or review.url is None:
            continue
        own = publisher_for(review.url)
        if own is None or own.domain != publisher.domain:
            continue
        if review.image_urls:
            if picture & {tie_url(u) for u in review.image_urls}:
                return publisher, review
        elif picture & lead or (
            shown and names_page(review.url, candidate.page_final_url, document)
        ):
            return publisher, review
    return None


def match_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`NEAR_DUP` for a candidate of a near-duplicate class (a border overlay row included), and
    `FACTCHECK_MATCH`, `FACTCHECK_AI` or `FACTCHECK_EDIT` for one that a listed fact-checker's
    review on the page rates false in context, AI-made or altered (see the module docstring).

    Empty at any pointer other than `/result/candidates/<i>`. Raises when the candidate does not
    validate (a predicate error). `NEAR_DUP` says the pictures are copies by the fixed rules,
    not which is older; a fact-check tag says what a publisher's page states about this
    picture, not that the statement is right.
    """
    if ctx.pointer is None or not _CANDIDATE_POINTER.fullmatch(ctx.pointer):
        return frozenset()
    candidate = MatchCandidate.model_validate(thaw(ctx.target_object))
    if candidate.near_threshold:  # B-106: another OpenCV build can decide the class otherwise
        return frozenset()
    if candidate.cls not in NEAR_DUP_CLASSES:
        return frozenset()
    tags = {GateTag.NEAR_DUP}
    for tag, wanted in FACTCHECK_TAGS.items():
        if factcheck_review(candidate, ctx.document, wanted) is not None:
            tags.add(tag)
    return frozenset(tags)


_QUOTES = str.maketrans(dict.fromkeys('"\u201c\u201d\u201e\u201f\u00ab\u00bb\u2033\uff02', "'"))


def _cut(text: str, limit: int) -> str:
    """`text` on one line: whitespace runs as one space, invisible characters removed, double
    quotes made single (so page text cannot close the note's quotes), cut."""
    line = " ".join(strip_invisible(" ".join(text.split())).split())
    return line.translate(_QUOTES)[:limit]


def _note(ctx: GateContext, tag: GateTag, where: str) -> str:
    """`<publisher> rates "<claim>" as "<rating>" on a page <where> (<page URL>)`: the
    publisher (from the table), the claim it rated and its rating (the page's words, cleaned
    and cut), and the page's URL."""
    candidate = MatchCandidate.model_validate(thaw(ctx.target_object))
    found = factcheck_review(candidate, ctx.document, FACTCHECK_TAGS[tag])
    if found is None:  # pragma: no cover - called only for an item carrying the tag
        raise ValueError(f"no {tag} at this pointer")
    publisher, review = found
    claim = _cut(review.claim_reviewed.text, NOTE_CLAIM_CHARS) if review.claim_reviewed else ""
    rating = _cut(_rating(review) or "", NOTE_RATING_CHARS)
    page = _cut(candidate.page_final_url or "", NOTE_URL_CHARS)
    return f'{publisher.name} rates "{claim}" as "{rating}" on a page {where} ({page})'


def factcheck_note(ctx: GateContext) -> str:
    """The verdict note of a `FACTCHECK_MATCH` item (`_note`)."""
    return _note(ctx, GateTag.FACTCHECK_MATCH, "whose own picture is this one")


def factcheck_ai_note(ctx: GateContext) -> str:
    """The verdict note of a `FACTCHECK_AI` item (`_note`, ADR-0030 section 3)."""
    return _note(ctx, GateTag.FACTCHECK_AI, "that shows this picture")


def factcheck_edit_note(ctx: GateContext) -> str:
    """The verdict note of a `FACTCHECK_EDIT` item (`_note`, ADR-0030 section 3)."""
    return _note(ctx, GateTag.FACTCHECK_EDIT, "that shows this picture")


register_gate(SCHEMA, match_tags)
register_gate_note(SCHEMA, GateTag.FACTCHECK_MATCH, factcheck_note)
register_gate_note(SCHEMA, GateTag.FACTCHECK_AI, factcheck_ai_note)
register_gate_note(SCHEMA, GateTag.FACTCHECK_EDIT, factcheck_edit_note)
register_families(SCHEMA, ("match",))
register_origin_resolver(SCHEMA, page_origin, group=SCHEMA)
register_merge_links(SCHEMA, copy_links)
