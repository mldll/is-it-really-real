"""Rules that derive results from the board: origins, independence and scoring.

Implements EVIDENCE-RULES sections 4-6 on a validated `Board`: origin merges are resolved to
canonical origins (union-find), items are grouped by `(target, direction, canonical origin,
family-or-kind)`, each group counts once with its maximum strength, and detector output shares
the aggregate cap. Statuses and the verdict (section 8) build on these scores (M1-05).

Every function here is pure and depends only on the board's content, never on the order of
its lists (invariant I4). The functions do not read cited files: whether those are unchanged
is `board.py check`'s job, and a score computed from a board with violations means nothing.
"""

import math
from fractions import Fraction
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
# Section 4: all detector output for one target and direction together contributes at most this.
DETECTOR_AGGREGATE_CAP = math.log(5)
# Kinds whose items carry a method family that separates groups (section 3 requires it).
FAMILY_KINDS: frozenset[str] = frozenset({"computed", "detector"})
# Tie-break when items of different kinds share a group's maximum. In a tie the weight lies in
# the non-detector part (`_split`), so a non-detector kind names the group; among those the
# weaker kind (by cap), so `kind` never overstates what a group rests on.
_KIND_ORDER: dict[str, int] = {
    "inferred": 0,
    "observed": 1,
    "read": 2,
    "computed": 3,
    "detector": 4,
}


class GroupContribution(BaseModel):
    """One group of items that are not independent of each other, and what it adds.

    `origin` is the canonical origin, `family_or_kind` the grouping label (`group_label`),
    `kind` the kind of the group's strongest item (`_KIND_ORDER` breaks ties), `strength` the
    group's maximum strength after kind caps. `contribution` is the signed natural log of that
    strength (negative for `contradicts`), except that its detector part is scaled down when
    the detector cap applies; `detector_contribution` is that detector part after scaling
    (the amount by which the group's strongest detector item exceeds its strongest other item,
    0 when there is none). A group is one piece of evidence, however many items it holds; it
    says nothing about whether the evidence is right.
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
    detector_contribution: float


class TargetScore(BaseModel):
    """The score of one target (section 6) and the groups it is made of.

    `score` is the exact sum of the groups' parts (their non-detector parts and their capped
    detector parts), rounded once; the rounded group contributions may differ from it in the
    last digit. Positive means the evidence, as weighed by the rules, favours the target.
    A score alone is not a status: section 8 also needs gate tags and independent origins
    (M1-05).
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
    family cannot split one origin into several groups. A `computed` and a `detector` item
    with one family and origin are one group (section 5); `_split` decides which part of its
    weight is detector output.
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


class _Parts:
    """A group before the detector cap: its exact unsigned non-detector and detector parts."""

    def __init__(self, key: tuple[str, Direction, str, str], items: list[Evidence]) -> None:
        self.target, self.direction, self.origin, self.label = key
        self.items = items
        self.strength = max(e.strength for e in items)
        self.kind = min(items, key=lambda e: (-e.strength, _KIND_ORDER[e.kind])).kind
        self.other, self.detector = _split(items)

    def sort_key(self) -> tuple[str, str, str]:
        return (self.direction, self.origin, self.label)


def _split(items: list[Evidence]) -> tuple[Fraction, Fraction]:
    """Return (other, detector): ln of the strongest non-detector item, and how far ln of the
    strongest item exceeds it when that item is detector output.

    Together they are exactly ln(group maximum) (as a float), so a group counts once
    (section 5, I3). Only the excess over the other evidence of the group is detector output
    and shares the aggregate cap (section 4): detector items never pull other evidence under
    the cap, and adding an item never shrinks its direction's total. The parts are exact
    fractions so that no rounding enters before the score is rounded once.
    """
    whole = Fraction(math.log(max(e.strength for e in items)))
    others = [e.strength for e in items if e.kind != "detector"]
    other = Fraction(math.log(max(others))) if others else Fraction(0)
    return other, max(Fraction(0), whole - other)


def _scale_detectors(parts: list[_Parts]) -> list[Fraction]:
    """Return the detector parts of `parts` (one direction) after the aggregate cap.

    If their exact sum exceeds `DETECTOR_AGGREGATE_CAP`, they are scaled proportionally so
    that it equals the cap exactly (exact rational arithmetic, no rounding).
    """
    raw = [p.detector for p in parts]
    total = sum(raw, Fraction(0))
    cap = Fraction(DETECTOR_AGGREGATE_CAP)
    if total <= cap:
        return raw
    return [d * cap / total for d in raw]


def score_targets(board: Board) -> dict[str, TargetScore]:
    """Score every target of the board (section 6), in `_targets` order.

    Items are grouped by `(target, direction, canonical origin, group_label)`; a group counts
    once with its maximum strength (already capped by kind at intake), as `ln(strength)` for
    `supports` and `-ln(strength)` for `contradicts`. The detector parts of the groups
    (`_split`) share the aggregate cap per target and direction. Sums and the cap are computed
    exactly and rounded once, so the score does not depend on the order of the board's
    evidence and merges, adding a supporting item never lowers it and adding a contradicting
    item never raises it. Groups are sorted by direction, origin and label. A target without
    evidence scores 0.

    The score weighs only what the agent cited and how the rules count it: it is not a
    probability, and a score at or above `T` is not a verdict on its own (section 8).
    """
    canon = canonical_origins(board)
    buckets: dict[tuple[str, Direction, str, str], list[Evidence]] = {}
    for item in board.evidence:
        key = (item.target, item.direction, canon[item.origin], group_label(item))
        buckets.setdefault(key, []).append(item)
    by_target: dict[str, list[_Parts]] = {}
    for key, items in buckets.items():
        by_target.setdefault(key[0], []).append(_Parts(key, items))
    scores: dict[str, TargetScore] = {}
    for target in _targets(board):
        parts = sorted(by_target.get(target, []), key=_Parts.sort_key)
        groups: list[GroupContribution] = []
        total = Fraction(0)
        for direction in ("contradicts", "supports"):
            in_direction = [p for p in parts if p.direction == direction]
            sign = 1 if direction == "supports" else -1
            for part, detector in zip(in_direction, _scale_detectors(in_direction), strict=True):
                contribution = sign * (part.other + detector)
                total += contribution
                groups.append(
                    GroupContribution(
                        target=target,
                        direction=part.direction,
                        origin=part.origin,
                        family_or_kind=part.label,
                        kind=part.kind,
                        evidence_ids=sorted((e.id for e in part.items), key=_id_number),
                        strength=part.strength,
                        contribution=float(contribution),
                        detector_contribution=float(sign * detector),
                    )
                )
        scores[target] = TargetScore(target=target, score=float(total), groups=groups)
    return scores
