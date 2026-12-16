"""Declarations for `irr.factcheck/1` (ADR-0026 section 7; M5-03).

A factcheck record is discovery only: search links, the reviews Google's ClaimReview index
reports for a text or a public picture URL, or the review page URLs an agent or a person found
by text (`import`, M8-07; every index field null). Any site owner can publish such markup, and a row
says nothing about the subject, so the schema declares no predicates and no families: it gives
no gate tag, cannot be cited as `computed`, and `read` items never quote it
(`board_gates.READ_REFUSED_SCHEMAS`); the agent fetches the review page and quotes that.

Origin resolver: a review at `/result/reviews/<i>` has the origin `domain:` of its review URL
(the site of the review URL: for an `api` record the site the index says published the review;
for an `import` record no index said so). No item can carry it today (`read` refuses the
schema, it has no families, `observed` and `inferred` items get `agent`). Any other pointer
(the whole result, a link, a field of a review) resolves to None, so an item citing it there
is refused. Reviews count in
the `irr.match/1` group, with the fetch item and the match rows of the same site, so a review
cited from the index and from its fetched page counts once per target and direction.
"""

import re
from collections.abc import Mapping
from typing import Any

from irr_common.board_gates import register_families, register_origin_resolver
from irr_common.origin import domain_origin

SCHEMA = "irr.factcheck/1"
GROUP = "irr.match/1"
_REVIEW_POINTER = re.compile(r"^/result/reviews/(?:0|[1-9][0-9]*)$")


def review_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """`domain:` of the review URL of the review at `pointer` (in every mode), else None."""
    if pointer is None or not _REVIEW_POINTER.fullmatch(pointer):
        return None
    if not isinstance(target, Mapping):
        return None
    return domain_origin(target.get("url"))


register_families(SCHEMA, ())
register_origin_resolver(SCHEMA, review_origin, group=GROUP)
