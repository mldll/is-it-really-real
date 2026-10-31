"""Declarations for `irr.revsearch/1` (ADR-0014 decision 5, ADR-0015 section 3; M3-01, M3-09).

Candidates are leads reported by an engine or a person, not measurements: the schema declares
no predicates and no families, so it cannot be cited as `computed`, and `read` items never
quote it (`board_gates.READ_REFUSED_SCHEMAS`).

Origin resolver: a candidate at `/result/candidates/<i>` has the origin of whoever reported it,
`service:<engine>` for an engine's result (`service:tineye`, `service:vision`) and `agent` for
an imported list (a person pasted it); the page URL is never its origin (that comes from the
page's own fetch). Any other pointer resolves to None, so an item citing it there is refused.
"""

import re
from collections.abc import Mapping
from typing import Any, get_args

from irr_common.board_gates import register_families, register_origin_resolver
from irr_common.revsearch_model import Engine

SCHEMA = "irr.revsearch/1"
_CANDIDATE_POINTER = re.compile(r"^/result/candidates/(?:0|[1-9][0-9]*)$")
# Search-link engines and the API-only engine `vision` (M3-05).
_ENGINES = frozenset(get_args(Engine)) | {"vision"}


def reporter_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """`agent` for an imported candidate, `service:<engine>` for an engine's, else None."""
    if pointer is None or not _CANDIDATE_POINTER.fullmatch(pointer):
        return None
    if not isinstance(target, Mapping):
        return None
    if target.get("imported") is True:
        return "agent"
    engine = target.get("engine")
    if target.get("imported") is False and engine in _ENGINES:
        return f"service:{engine}"
    return None


register_families(SCHEMA, ())
register_origin_resolver(SCHEMA, reporter_origin)
