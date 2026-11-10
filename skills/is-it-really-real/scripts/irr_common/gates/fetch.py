"""Declarations for `irr.fetch/1` (ADR-0015 sections 1, 3 and 5; M3-02, M3-09).

A fetch output lists what servers returned and the files written from it; it is not a
measurement of the subject: the schema declares no predicates and no families, so it cannot be
cited as `computed`, and `read` items never quote it (`board_gates.READ_REFUSED_SCHEMAS`).

- Origin resolver: an item at `/result/items/<i>` has the origin `domain:` of its final URL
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
from typing import Any

from irr_common.board_gates import register_families, register_merge_links, register_origin_resolver
from irr_common.origin import domain_origin

SCHEMA = "irr.fetch/1"
_ITEM_POINTER = re.compile(r"^/result/items/(?:0|[1-9][0-9]*)$")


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
    or None."""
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


register_families(SCHEMA, ())
register_origin_resolver(SCHEMA, final_origin, group="irr.match/1")  # ADR-0018, B-097
register_merge_links(SCHEMA, redirect_links)
