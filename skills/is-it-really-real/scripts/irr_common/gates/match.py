"""Declarations for `irr.match/1` (ADR-0015 sections 3 and 5, ADR-0016 section 5; M3-03).

A match record measures how fetched pictures relate to the subject, so `computed` items cite
it with family `match`. Its objects name their source, so the schema has an origin resolver
instead of a declared origin, in the group `irr.match/1` (`irr.firstseen/1` joins it, B-065):

- Origin resolver: a candidate at `/result/candidates/<i>` has the origin `domain:` of its
  `page_url` (the final URL of the candidate's page fetch item, set by `match.py`); a
  candidate whose page was not fetched, and any other pointer, resolve to None, so an item
  citing it there is refused.
- Merge links (at `/result`): every pair of distinct resolved origins of two candidates of a
  `NEAR_DUP` class (`match_model.NEAR_DUP_CLASSES`): both sites carry a copy of the same
  picture. A link shows shared pictures, not that the sites copied each other's statements;
  merges join supporting items only.

Predicate (M3-06): `NEAR_DUP` at `/result/candidates/<i>` when the candidate's class is in
`match_model.NEAR_DUP_CLASSES`. A match record never gives `LOCAL_EDIT`: a local difference
alone does not say which picture was changed (ADR-0016 section 3; `irr.firstseen/1` does). A
candidate that does not validate is a predicate error (ADR-0012).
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
    register_merge_links,
    register_origin_resolver,
)
from irr_common.match_model import NEAR_DUP_CLASSES, MatchCandidate
from irr_common.origin import domain_origin

SCHEMA = "irr.match/1"
_CANDIDATE_POINTER = re.compile(r"^/result/candidates/(?:0|[1-9][0-9]*)$")


def page_origin(document: Mapping[str, Any], target: Any, pointer: str | None) -> str | None:
    """`domain:` of the candidate's fetched page at `pointer`, or None."""
    if pointer is None or not _CANDIDATE_POINTER.fullmatch(pointer):
        return None
    if not isinstance(target, Mapping):
        return None
    return domain_origin(target.get("page_url"))


def copy_links(
    document: Mapping[str, Any], target: Any, pointer: str | None
) -> frozenset[frozenset[str]]:
    """Pairs of distinct page origins of `NEAR_DUP`-class candidates, cited at `/result`."""
    if pointer != "/result" or not isinstance(target, Mapping):
        return frozenset()
    candidates = target.get("candidates")
    if not isinstance(candidates, Sequence):
        return frozenset()
    origins = sorted(
        {
            origin
            for c in candidates
            if isinstance(c, Mapping)
            and c.get("class") in NEAR_DUP_CLASSES
            and (origin := domain_origin(c.get("page_url"))) is not None
        }
    )
    return frozenset(frozenset(pair) for pair in itertools.combinations(origins, 2))


def thaw(value: Any) -> Any:
    """A read-only view (`board_gates._freeze`) back as plain dicts and lists."""
    if isinstance(value, Mapping):
        return {key: thaw(item) for key, item in value.items()}
    if isinstance(value, tuple | list):
        return [thaw(item) for item in value]
    return value


def match_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`NEAR_DUP` for a candidate of a near-duplicate class (see the module docstring).

    Empty at any pointer other than `/result/candidates/<i>`. Raises when the candidate does not
    validate (a predicate error). A tag says the pictures are copies by the fixed rules, not
    which is older.
    """
    if ctx.pointer is None or not _CANDIDATE_POINTER.fullmatch(ctx.pointer):
        return frozenset()
    candidate = MatchCandidate.model_validate(thaw(ctx.target_object))
    return frozenset({GateTag.NEAR_DUP}) if candidate.cls in NEAR_DUP_CLASSES else frozenset()


register_gate(SCHEMA, match_tags)
register_families(SCHEMA, ("match",))
register_origin_resolver(SCHEMA, page_origin, group=SCHEMA)
register_merge_links(SCHEMA, copy_links)
