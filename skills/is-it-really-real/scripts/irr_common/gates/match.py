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
    thaw,
)
from irr_common.match_model import NEAR_DUP_CLASSES, MatchCandidate
from irr_common.origin import domain_origin

__all__ = ["SCHEMA", "copy_links", "match_tags", "page_origin", "row_origin"]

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


def match_tags(ctx: GateContext) -> frozenset[GateTag]:
    """`NEAR_DUP` for a candidate of a near-duplicate class (see the module docstring).

    Empty at any pointer other than `/result/candidates/<i>`. Raises when the candidate does not
    validate (a predicate error). A tag says the pictures are copies by the fixed rules, not
    which is older.
    """
    if ctx.pointer is None or not _CANDIDATE_POINTER.fullmatch(ctx.pointer):
        return frozenset()
    candidate = MatchCandidate.model_validate(thaw(ctx.target_object))
    if candidate.near_threshold:  # B-106: another OpenCV build can decide the class otherwise
        return frozenset()
    return frozenset({GateTag.NEAR_DUP}) if candidate.cls in NEAR_DUP_CLASSES else frozenset()


register_gate(SCHEMA, match_tags)
register_families(SCHEMA, ("match",))
register_origin_resolver(SCHEMA, page_origin, group=SCHEMA)
register_merge_links(SCHEMA, copy_links)
