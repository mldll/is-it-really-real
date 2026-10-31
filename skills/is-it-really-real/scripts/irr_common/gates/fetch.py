"""Declarations for `irr.fetch/1` (ADR-0015 sections 1, 3 and 5; M3-02, M3-09).

A fetch output lists what servers returned and the files written from it; it is not a
measurement of the subject: the schema declares no predicates and no families, so it cannot be
cited as `computed`, and `read` items never quote it (`board_gates.READ_REFUSED_SCHEMAS`).

- Origin resolver: an item at `/result/items/<i>` has the origin `domain:` of its final URL
  (the site that served the copy, not the original author); any other pointer, or an item
  without a final URL, resolves to None, so an item citing it there is refused.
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


def final_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """`domain:` of the final URL of the fetch item at `pointer`, or None."""
    item = _item(target, pointer)
    return None if item is None else domain_origin(item.get("final_url"))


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
register_origin_resolver(SCHEMA, final_origin)
register_merge_links(SCHEMA, redirect_links)
