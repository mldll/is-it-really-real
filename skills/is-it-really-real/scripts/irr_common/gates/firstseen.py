"""Declarations for `irr.firstseen/1` (ADR-0015 section 3, ADR-0016 sections 2-5; M3-04).

A firstseen record dates the candidates of a match record, so `computed` items cite it with
family `firstseen`. It counts in the `irr.match/1` group: one candidate cited through its match
record and its firstseen record is one measurement (B-065). Origin resolver: a candidate at
`/result/candidates/<i>`, or the earliest copy at `/result/earliest`, has the origin `domain:`
of its `page_url` (the final URL of its page fetch item); a candidate without a fetched page,
and any other pointer, resolve to None, so an item citing it there is refused. The `NEAR_DUP`,
`LOCAL_EDIT`, `EARLIER_COPY`, `ORIGIN_TRACED` and `ORIGIN_AI` predicates arrive with M3-06.
"""

import re
from collections.abc import Mapping
from typing import Any

from irr_common.board_gates import register_families, register_origin_resolver
from irr_common.origin import domain_origin

SCHEMA = "irr.firstseen/1"
GROUP = "irr.match/1"
_POINTER = re.compile(r"^/result/(?:candidates/(?:0|[1-9][0-9]*)|earliest)$")


def page_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """`domain:` of the page of the candidate (or earliest copy) at `pointer`, or None."""
    if pointer is None or not _POINTER.fullmatch(pointer) or not isinstance(target, Mapping):
        return None
    return domain_origin(target.get("page_url"))


register_families(SCHEMA, ("firstseen",))
register_origin_resolver(SCHEMA, page_origin, group=GROUP)
