"""Rules that derive results from the board: origins, independence and scoring.

Implements EVIDENCE-RULES sections 4-6 on a validated `Board`: origin merges are resolved to
canonical origins (union-find), items are grouped by `(target, direction, canonical origin,
kind, family-or-kind)`, each group counts once with its maximum strength, and detector groups share
the aggregate cap. Statuses and the verdict (section 8) build on these scores (M1-05).

Every function here is pure and depends only on the board's content, never on the order of
its lists (invariant I4). The functions do not read cited files: whether those are unchanged
is `board.py check`'s job, and a score computed from a board with violations means nothing.
"""

import math
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from irr_common.board_model import HYPOTHESIS_IDS, Board, Direction, Evidence, EvidenceKind

__all__ = [
    "DETECTOR_AGGREGATE_CAP",
    "GroupContribution",
    "T",
    "TargetScore",
    "canonical_origins",
    "group_label",
    "score_targets",
]

# Decision threshold of section 6: a score of ln(10) is a likelihood ratio of 10.
T = math.log(10)
# Section 4: all detector groups of one target and direction together contribute at most this.
DETECTOR_AGGREGATE_CAP = math.log(5)
# Kinds whose items carry a method family that separates groups (section 3 requires it).
FAMILY_KINDS: frozenset[str] = frozenset({"computed", "detector"})


class GroupContribution(BaseModel):
    """One group of items that are not independent of each other, and what it adds.

    `origin` is the canonical origin, `kind` the kind of all its items (a group never mixes
    kinds, so the detector cap applies to detector items only), `family_or_kind` the grouping
    label (`group_label`), `strength` the group's maximum strength after kind caps, and
    `contribution` the signed natural log of that strength (negative for `contradicts`),
    scaled down when the detector cap applies. A group is one piece of evidence, however many
    items it holds; it says nothing about whether the evidence is right.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    target: str
    direction: Direction
    origin: str
    family_or_kind: str
    kind: EvidenceKind
    evidence_ids: list[str]
    strength: float
    contribution: float


class TargetScore(BaseModel):
    """The score of one target (section 6) and the groups it is made of.

    `score` is the sum of the group contributions: positive means the evidence, as weighed by
    the rules, favours the target. A score alone is not a status: section 8 also needs gate
    tags and independent origins (M1-05).
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    target: str
    score: float
    groups: Annotated[list[GroupContribution], Field(default_factory=list)]


def canonical_origins(board: Board) -> dict[str, str]:
    """Map every origin on the board (evidence and merges) to its canonical origin.

    Merges join origins into one set, transitively; the canonical origin of a set is its
    lexicographically smallest member, so the result does not depend on the order of the
    merges or on which side of a merge an origin was named. An origin in no merge maps to
    itself. Keys are sorted. A shared canonical origin means "not independent", not "the same
    publisher".
    """
    parent: dict[str, str] = {}

    def find(origin: str) -> str:
        root = parent.setdefault(origin, origin)
        while root != parent[root]:
            root = parent[root]
        while parent[origin] != root:  # path compression
            parent[origin], origin = root, parent[origin]
        return root

    for item in board.evidence:
        find(item.origin)
    for merge in board.merges:
        a, b = find(merge.into), find(merge.from_)
        if a != b:
            # Union by smallest root: every root is the smallest member of its set.
            parent[max(a, b)] = min(a, b)
    return {origin: find(origin) for origin in sorted(parent)}


def group_label(item: Evidence) -> str:
    """Return the family-or-kind part of an item's group key (section 5).

    `computed` and `detector` items group by their method family; `read`, `observed` and
    `inferred` items by their kind, even when intake stored a family on them, so a free-form
    family cannot split one origin into several groups. The kind is always part of the key as
    well (`score_targets`): a `computed` and a `detector` item with one family are two groups,
    so the detector cap of section 4 covers exactly the detector items, and adding an item
    never shrinks the magnitude of its direction (adding detector output to a computed
    group would otherwise pull that group under the detector cap).
    """
    if item.kind in FAMILY_KINDS and item.family is not None:
        return item.family
    return item.kind


def _id_number(evidence_id: str) -> int:
    return int(evidence_id[1:])


def _targets(board: Board) -> list[str]:
    """Claims (by number), the integrity hypotheses, then any other evidence target, sorted.

    A target that is not on the board is a `check` violation; it is still scored so that no
    evidence disappears from the output.
    """
    claims = sorted((c.id for c in board.claims), key=_id_number)
    known = {*claims, *HYPOTHESIS_IDS}
    extra = sorted({e.target for e in board.evidence} - known)
    return [*claims, *HYPOTHESIS_IDS, *extra]


def _make_group(
    target: str, direction: Direction, origin: str, label: str, items: list[Evidence]
) -> GroupContribution:
    strength = max(e.strength for e in items)
    magnitude = math.log(strength)
    return GroupContribution(
        target=target,
        direction=direction,
        origin=origin,
        family_or_kind=label,
        kind=items[0].kind,
        evidence_ids=sorted((e.id for e in items), key=_id_number),
        strength=strength,
        contribution=magnitude if direction == "supports" else -magnitude,
    )


def _apply_detector_cap(groups: list[GroupContribution]) -> list[GroupContribution]:
    """Scale the detector groups of each direction so their total magnitude is at most
    `DETECTOR_AGGREGATE_CAP`, keeping their proportions (section 4)."""
    capped: list[GroupContribution] = []
    for direction in ("contradicts", "supports"):
        in_direction = [g for g in groups if g.direction == direction]
        detectors = [g for g in in_direction if g.kind == "detector"]
        total = math.fsum(abs(g.contribution) for g in detectors)
        factor = DETECTOR_AGGREGATE_CAP / total if total > DETECTOR_AGGREGATE_CAP else 1.0
        for group in in_direction:
            if group.kind == "detector" and factor != 1.0:
                group = group.model_copy(update={"contribution": group.contribution * factor})
            capped.append(group)
    return capped


def score_targets(board: Board) -> dict[str, TargetScore]:
    """Score every target of the board (section 6), in `_targets` order.

    Items are grouped by `(target, direction, canonical origin, kind, group_label)`; a group
    counts once with its maximum strength (already capped by kind at intake), as
    `ln(strength)` for `supports` and `-ln(strength)` for `contradicts`; detector groups share
    the aggregate cap per target and direction. Groups are sorted by direction, origin, label
    and kind, and the score is their exact (`math.fsum`) sum, so the result is the same for
    every order of the board's evidence and merges. A target without evidence scores 0.

    The score weighs only what the agent cited and how the rules count it: it is not a
    probability, and a score at or above `T` is not a verdict on its own (section 8).
    """
    canon = canonical_origins(board)
    buckets: dict[tuple[str, Direction, str, EvidenceKind, str], list[Evidence]] = {}
    for item in board.evidence:
        key = (item.target, item.direction, canon[item.origin], item.kind, group_label(item))
        buckets.setdefault(key, []).append(item)
    grouped: dict[str, list[GroupContribution]] = {}
    for (target, direction, origin, _kind, label), items in buckets.items():
        grouped.setdefault(target, []).append(_make_group(target, direction, origin, label, items))
    scores: dict[str, TargetScore] = {}
    for target in _targets(board):
        groups = _apply_detector_cap(grouped.get(target, []))
        groups.sort(key=lambda g: (g.direction, g.origin, g.family_or_kind, g.kind))
        score = math.fsum(g.contribution for g in groups)
        scores[target] = TargetScore(target=target, score=score, groups=groups)
    return scores
