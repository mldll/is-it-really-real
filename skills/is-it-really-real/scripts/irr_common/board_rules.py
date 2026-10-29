"""Rules that derive results from the board: origins, independence, scoring, statuses, verdict.

Implements EVIDENCE-RULES sections 4-6 and 8 on a validated `Board`: origin merges are resolved
to canonical origins (union-find), items of one target, direction and canonical origin form one
group when they share a method key (`method_keys`: the family or kind, and the cited schema for
schemas that measure the subject or the cited file for other `computed` items, joined
transitively, `group_keys`), each group counts once with its maximum strength, and
detector output shares the aggregate cap (`score_targets`, and exactly as
`likelihood_ratios`). `derive_verdict` turns the ratios and the gate tags of gate items
(section 8.0) into the integrity status, claim statuses, verdict and confidence.

Every function here is pure and depends only on the board's content and the origins declared
per schema (`board_gates.origin_group`), never on the order of its lists (invariant I4). The
functions do not read cited files: whether those are unchanged
is `board.py check`'s job, and a score computed from a board with violations means nothing.
"""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from irr_common.board_gates import origin_group
from irr_common.board_model import (
    HYPOTHESIS_IDS,
    Board,
    Claim,
    Direction,
    Evidence,
    EvidenceKind,
    GateTag,
)

__all__ = [
    "DETECTOR_AGGREGATE_CAP",
    "GATE_KINDS",
    "ClaimStatus",
    "Confidence",
    "GateUse",
    "GroupContribution",
    "IntegrityStatus",
    "RankResult",
    "T",
    "TargetScore",
    "Verdict",
    "VerdictReport",
    "canonical_origins",
    "derive_verdict",
    "group_keys",
    "group_label",
    "likelihood_ratios",
    "method_keys",
    "rank_targets",
    "score_targets",
]

# Decision threshold of section 6: a score of ln(10) is a likelihood ratio of 10.
T = math.log(10)
# Section 4: all detector output for one target and direction together contributes at most this.
DETECTOR_AGGREGATE_CAP = math.log(5)
# Kinds whose items carry a method family (section 3 requires it), one of their method keys.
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

    `origin` is the canonical origin, `family_or_kind` the group's label (`group_keys`: the
    `group_label`s of its items, sorted and joined by `, `),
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
    A score alone is not a status: section 8 also needs gate tags and independent origins, and
    compares the exact likelihood ratio (`likelihood_ratios`) with its thresholds, never this
    rounded score.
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
    """Return the label an item shows for its group, and its narrowest method key (section 5).

    One measurement counts once, however it is cited (ADR-0011 decision 5):

    - an item of any kind citing an envelope whose schema declares an origin (a schema that
      measures the subject, `board_gates.origin_group`) is labelled `schema:<group>`, whatever
      its kind, family, pointer or file: a `computed` and a `read` item on one `intake.json`,
      or two intake outputs at two paths, are one group;
    - any other `computed` item is labelled `file:<cited file>`, whatever its family or pointer;
    - `detector` items are labelled by their method family, and `read`, `observed` and
      `inferred` items by their kind, even when intake stored a family on them, so a
      free-form family cannot split one origin into several groups.

    The prefixes keep the three forms apart (families and kinds never contain `:` outside
    `ai-detector:`). A label says which items are not independent, not what they show.
    """
    group = origin_group(item.cited_schema) if item.cited_schema is not None else None
    if group is not None:
        return f"schema:{group}"
    if item.kind == "computed":
        return f"file:{item.file}"
    return _method(item)


def _method(item: Evidence) -> str:
    """The family of a `computed` or `detector` item, the kind of any other (section 5)."""
    if item.kind in FAMILY_KINDS and item.family is not None:
        return item.family
    return item.kind


def method_keys(item: Evidence) -> frozenset[str]:
    """The method keys of an item: its family or kind, and its `group_label`.

    Items of one target, direction and canonical origin that share a key are one group
    (`group_keys`). Both keys count, so grouping is never looser than either: one origin counts
    once per method (family or kind, walkthrough Q4), and once per cited output of a subject
    schema or per cited file of a `computed` item, whatever family the agent names (ADR-0011).
    """
    return frozenset({_method(item), group_label(item)})


def group_keys(board: Board) -> dict[str, tuple[str, Direction, str, str]]:
    """Map every evidence ID to its group key `(target, direction, canonical origin, label)`.

    Items with the same target, direction and canonical origin are one group when they share a
    method key (`method_keys`), directly or through other items of the group (union-find). The
    label is the sorted, distinct `group_label`s of the group's items joined by `, `; two
    groups never share a label (a shared label would be a shared key). The result does not
    depend on the order of the board's lists.
    """
    canon = canonical_origins(board)
    parent: dict[str, str] = {}

    def find(node: str) -> str:
        root = parent.setdefault(node, node)
        while root != parent[root]:
            root = parent[root]
        return root

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    def side(item: Evidence) -> str:
        # Nodes: one per item and one per (target, direction, origin, key); \x00 cannot occur
        # in IDs, targets, origins or keys.
        return "\x00".join((item.target, item.direction, canon[item.origin]))

    for item in board.evidence:
        for key in method_keys(item):
            union(f"item\x00{item.id}", f"key\x00{side(item)}\x00{key}")
    labels: dict[str, set[str]] = {}
    for item in board.evidence:
        labels.setdefault(find(f"item\x00{item.id}"), set()).add(group_label(item))
    return {
        item.id: (
            item.target,
            item.direction,
            canon[item.origin],
            ", ".join(sorted(labels[find(f"item\x00{item.id}")])),
        )
        for item in board.evidence
    }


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
        # The same split as likelihood ratios, exactly (`likelihood_ratios`).
        others = [e.strength for e in items if e.kind != "detector"]
        self.other_ratio = Fraction(max(others)) if others else Fraction(1)
        self.detector_ratio = max(Fraction(1), Fraction(self.strength) / self.other_ratio)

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


def _parts_by_target(board: Board) -> dict[str, list[_Parts]]:
    """The groups of section 5, by target, in no particular order."""
    keys = group_keys(board)
    buckets: dict[tuple[str, Direction, str, str], list[Evidence]] = {}
    for item in board.evidence:
        buckets.setdefault(keys[item.id], []).append(item)
    by_target: dict[str, list[_Parts]] = {}
    for key, items in buckets.items():
        by_target.setdefault(key[0], []).append(_Parts(key, items))
    return by_target


def likelihood_ratios(board: Board) -> dict[str, Fraction]:
    """The exact likelihood ratio of every target, `exp(score)` without rounding (sections 4-6).

    Per direction, the product of each group's strongest non-detector strength times the
    product of the groups' detector excesses (`_split`), the latter capped at 5; the supporting
    product divided by the contradicting one. Strengths are taken as the exact values of the
    stored floats. Section 8 compares these with 10 (`T`) and 100 (`2T`): a sum of rounded
    logarithms can miss a ratio of exactly 10 (strengths 2 and 5) by one ulp, or reach it with
    a ratio just below 10. Same targets and order as `score_targets`; 1 without evidence.
    """
    by_target = _parts_by_target(board)
    cap = Fraction(5)
    ratios: dict[str, Fraction] = {}
    for target in _targets(board):
        ratio = Fraction(1)
        for part_list, sign in (
            ([p for p in by_target.get(target, []) if p.direction == "supports"], 1),
            ([p for p in by_target.get(target, []) if p.direction == "contradicts"], -1),
        ):
            product, detectors = Fraction(1), Fraction(1)
            for part in part_list:
                product *= part.other_ratio
                detectors *= part.detector_ratio
            ratio *= (product * min(cap, detectors)) ** sign
        ratios[target] = ratio
    return ratios


def score_targets(board: Board) -> dict[str, TargetScore]:
    """Score every target of the board (section 6), in `_targets` order.

    Items are grouped by `group_keys` (shared method keys within one target, direction and
    canonical origin); a group counts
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
    by_target = _parts_by_target(board)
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


class RankResult(BaseModel):
    """Every target's score with its groups, ordered by |score|, largest first (`board.py rank`).

    Ties keep the order of `score_targets` (claims by number, then the integrity hypotheses).
    A rank shows where the cited evidence weighs most, not a status or a verdict: section 8
    also needs gate tags and independent origins, and the scores do not check cited files.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    targets: list[TargetScore]


def rank_targets(board: Board) -> RankResult:
    """Return `score_targets(board)` ordered by |score| descending (stable: ties keep target
    order). Pure; see `RankResult` for what the order does and does not mean."""
    scores = list(score_targets(board).values())
    return RankResult(targets=sorted(scores, key=lambda s: -abs(s.score)))


# --- Statuses and verdict (section 8) ----------------------------------------------------------

IntegrityStatus = Literal["CONFLICT", "AI_GENERATED", "MANIPULATED", "AUTHENTIC_CAPTURE", "UNKNOWN"]
ClaimStatus = Literal["SUPPORTED", "CONTRADICTED", "UNVERIFIED"]
Verdict = Literal["AUTHENTIC", "OUT_OF_CONTEXT", "MANIPULATED", "AI_GENERATED", "UNVERIFIED"]
Confidence = Literal["high", "medium", "none"]

# Section 8.0: only items of these kinds can satisfy a gate (or count for the conflict check).
GATE_KINDS: frozenset[EvidenceKind] = frozenset({"computed", "read"})
_CONTRA_TAGS = (GateTag.EARLIER_COPY, GateTag.CONTEXT_CONTRA, GateTag.FACTCHECK_MATCH)
_AI_STRONG_TAGS = (GateTag.C2PA_AI, GateTag.ORIGIN_AI)
# 8.1 step 1: tags that conflict with C2PA_CAPTURE (unsigned META_AI too, ADR-0008).
_CONFLICT_AI_TAGS = (*_AI_STRONG_TAGS, GateTag.META_AI)
_AUTH_TAGS = (GateTag.C2PA_CAPTURE, GateTag.ORIGIN_TRACED)
_C2PA_TAGS = frozenset({GateTag.C2PA_CAPTURE, GateTag.C2PA_AI})
_CONFLICT_TAGS = frozenset({GateTag.C2PA_CAPTURE, *_CONFLICT_AI_TAGS})
# Claims that `AUTHENTIC` needs SUPPORTED (8.3 step 5, I10); claims C2PA_CAPTURE can support.
_AUTHENTIC_CLAIM_KINDS = frozenset({"time", "place", "event"})
_C2PA_CLAIM_KINDS = frozenset({"time", "place"})
# Where each tag can satisfy a gate (`_counts_at`), as `not counted:` notes describe it.
# NEAR_DUP is in none: it feeds predicates of other tags and decides no status by itself.
_GATE_PLACES: dict[GateTag, str] = {
    GateTag.C2PA_CAPTURE: "supporting H:authentic or a time or place claim",
    GateTag.C2PA_AI: "supporting H:ai_generated",
    GateTag.ORIGIN_AI: "supporting H:ai_generated",
    GateTag.META_AI: "supporting H:ai_generated",
    GateTag.LOCAL_EDIT: "supporting H:manipulated",
    GateTag.ORIGIN_TRACED: "supporting H:authentic",
    GateTag.EARLIER_COPY: "contradicting a claim",
    GateTag.CONTEXT_CONTRA: "contradicting a claim",
    GateTag.FACTCHECK_MATCH: "contradicting a claim",
}
_T_TEXT = f"{T:.3f}"
# Section 8 thresholds as likelihood ratios: score >= T is a ratio >= 10, |score| >= 2T is a
# ratio >= 100 or <= 1/100. Compared exactly (`likelihood_ratios`).
_TEN = Fraction(10)
_HUNDRED = Fraction(100)


class GateUse(BaseModel):
    """A gate tag that satisfied a gate of the verdict, and the gate items carrying it.

    `target` is the status's target and `evidence_ids` the gate items (`computed` or `read`,
    strength above 1) for that target, in the gate's direction, that carry `tag` (section 8.0);
    `origins` are their canonical origins. `corroborated_by` is used by `META_AI` only: the
    other supporting gate items for `H:ai_generated` in a group other than a `META_AI` item's
    (8.1 step 2). A gate use says which files the rules relied on, not that they are right.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    target: str
    tag: GateTag
    evidence_ids: list[str]
    origins: list[str]
    corroborated_by: Annotated[list[str], Field(default_factory=list)]


class VerdictReport(BaseModel):
    """Statuses, verdict and confidence derived from a board (EVIDENCE-RULES section 8).

    `claims` holds every claim's status (by claim number), `scores` every target's score
    (`score_targets` order), for display: thresholds were decided on exact likelihood ratios,
    so a score shown as T to the last digit may still be below it. `deciding_gates` are the
    gate uses that justify the verdict (empty for `UNVERIFIED`). `secondary_findings` are
    statuses that hold but did not decide, e.g. a contradicted claim under an `AI_GENERATED`
    verdict. `notes` start with `conflict:`, `not counted:` (a tag whose item cannot satisfy a
    gate, and why) or `missing:` (for `UNVERIFIED`: what the closest verdicts lack). The report
    weighs only the cited evidence by the rules: `UNVERIFIED` means the evidence does not
    decide, not that the media is fake, and any other verdict (also with `high` confidence)
    means the cited evidence meets the rules, not that it proves the media or its context
    genuine or false.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    verdict: Verdict
    confidence: Confidence
    integrity: IntegrityStatus
    claims: dict[str, ClaimStatus]
    scores: dict[str, float]
    deciding_gates: list[GateUse]
    secondary_findings: list[str]
    notes: list[str]


@dataclass(frozen=True)
class _Check:
    """One status condition: whether it holds, the gate uses it found, what it lacks."""

    holds: bool
    uses: tuple[GateUse, ...] = ()
    missing: tuple[str, ...] = ()


def _ids(items: Iterable[Evidence]) -> list[str]:
    return sorted({e.id for e in items}, key=_id_number)


def _plural(ids: Sequence[str], one: str, many: str) -> str:
    return f"{', '.join(ids)} {one if len(ids) == 1 else many}"


def _uses_text(uses: Iterable[GateUse]) -> str:
    parts: list[str] = []
    for use in uses:
        extra = f"; corroborated by {', '.join(use.corroborated_by)}" if use.corroborated_by else ""
        parts.append(f"{use.tag} ({', '.join(use.evidence_ids)}{extra})")
    return ", ".join(parts)


@dataclass(frozen=True)
class _View:
    """The board as section 8 reads it: evidence by ID number, recomputed tags, scores."""

    evidence: tuple[Evidence, ...]
    tags: Mapping[str, frozenset[GateTag]]
    canon: Mapping[str, str]
    scores: Mapping[str, float]
    ratios: Mapping[str, Fraction]
    claims: Mapping[str, Claim]
    groups: Mapping[str, tuple[str, Direction, str, str]]

    def score(self, target: str) -> float:
        return self.scores.get(target, 0.0)

    def ratio(self, target: str) -> Fraction:
        return self.ratios.get(target, Fraction(1))

    def tags_of(self, item: Evidence) -> frozenset[GateTag]:
        return self.tags.get(item.id, frozenset())

    def gate_items(self, target: str, direction: Direction) -> list[Evidence]:
        """Section 8.0: the `computed` or `read` items for `target` in `direction` with a
        strength above 1 (an item of strength 1 adds no weight, ADR-0008)."""
        return [
            e
            for e in self.evidence
            if e.kind in GATE_KINDS
            and e.strength > 1.0
            and e.target == target
            and e.direction == direction
        ]

    def carrying(self, items: Iterable[Evidence], tag: GateTag) -> list[Evidence]:
        return [e for e in items if tag in self.tags_of(e)]

    def origins(self, items: Iterable[Evidence]) -> list[str]:
        return sorted({self.canon[e.origin] for e in items})

    def group_key(self, item: Evidence) -> tuple[str, str]:
        """The part of the section 5 group key that differs among one target's gate items."""
        _, _, origin, label = self.groups[item.id]
        return (origin, label)

    def use(
        self,
        target: str,
        tag: GateTag,
        items: Sequence[Evidence],
        corroborated_by: Sequence[Evidence] = (),
    ) -> GateUse:
        return GateUse(
            target=target,
            tag=tag,
            evidence_ids=_ids(items),
            origins=self.origins(items),
            corroborated_by=_ids(corroborated_by),
        )

    def tag_uses(self, target: str, direction: Direction, tags: Iterable[GateTag]) -> list[GateUse]:
        items = self.gate_items(target, direction)
        return [self.use(target, tag, c) for tag in tags if (c := self.carrying(items, tag))]


_RATIO_MARKS = ((_TEN, "10"), (1 / _TEN, "1/10"), (_HUNDRED, "100"), (1 / _HUNDRED, "1/100"))


def _ratio_text(ratio: Fraction) -> str:
    """The ratio to 10 digits; never rounded onto a threshold it does not meet, never 0."""
    try:
        value = float(ratio)
    except OverflowError:  # a ratio beyond the float range
        return "above 1e308"
    if value == 0.0:
        return "below 1e-308"
    text = f"{value:.10g}"
    for mark, name in _RATIO_MARKS:
        if Fraction(text) == mark and ratio != mark:
            return f"just {'below' if ratio < mark else 'above'} {name}"
    return text


def _is_text(view: _View, target: str) -> str:
    """`it is <score> (ratio <r>)`: the rounded score and the ratio that decided."""
    return f"it is {view.score(target):.3f} (ratio {_ratio_text(view.ratio(target))})"


def _below(status: str, view: _View, target: str) -> str:
    return (
        f"missing: {status} needs score({target}) >= {_T_TEXT} (likelihood ratio >= 10); "
        + _is_text(view, target)
    )


def _conflict(view: _View) -> tuple[bool, str]:
    """8.1 step 1: C2PA_CAPTURE and C2PA_AI/ORIGIN_AI/META_AI on any `computed` or `read`
    items, whatever their target, direction and strength (8.0, exception)."""
    strong = [e for e in view.evidence if e.kind in GATE_KINDS]
    capture = view.carrying(strong, GateTag.C2PA_CAPTURE)
    ai = [(tag, c) for tag in _CONFLICT_AI_TAGS if (c := view.carrying(strong, tag))]
    if not capture or not ai:
        return False, ""
    shown = ", ".join(f"{tag} ({', '.join(_ids(c))})" for tag, c in ai)
    return True, (
        f"conflict: C2PA_CAPTURE ({', '.join(_ids(capture))}) and {shown} are shown by computed "
        "or read evidence; the media cannot be both a signed capture and AI-generated, so no "
        "verdict is given"
    )


def _ai_generated(view: _View) -> _Check:
    """8.1 step 2: score(H:ai_generated) >= T and an AI gate on a supporting gate item."""
    target = "H:ai_generated"
    items = view.gate_items(target, "supports")
    uses = view.tag_uses(target, "supports", _AI_STRONG_TAGS)
    meta = view.carrying(items, GateTag.META_AI)
    # Corroboration: another supporting gate group (different canonical origin or family).
    corroborated = bool(meta) and len({view.group_key(e) for e in items}) >= 2
    if corroborated:
        meta_keys = [view.group_key(m) for m in meta]
        # Any group but its own corroborates a META_AI item, another META_AI group included.
        others = [
            e for e in items if e not in meta and any(view.group_key(e) != key for key in meta_keys)
        ]
        uses.append(view.use(target, GateTag.META_AI, meta, others))
    missing: list[str] = []
    if not uses:
        text = (
            "missing: AI_GENERATED needs a supporting gate item (computed or read, strength above "
            "1) for H:ai_generated carrying C2PA_AI or ORIGIN_AI, or carrying META_AI with another "
            "supporting gate item in a group of a different origin or family"
        )
        if meta:
            text += f" (META_AI on {', '.join(_ids(meta))} has no such group)"
        missing.append(text)
    if view.ratio(target) < _TEN:
        missing.append(_below("AI_GENERATED", view, target))
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _manipulated(view: _View) -> _Check:
    """8.1 step 3: score(H:manipulated) >= T and LOCAL_EDIT on a supporting gate item."""
    target = "H:manipulated"
    uses = view.tag_uses(target, "supports", (GateTag.LOCAL_EDIT,))
    missing: list[str] = []
    if not uses:
        missing.append(
            "missing: MANIPULATED needs a supporting gate item (computed or read, strength above "
            "1) for H:manipulated carrying LOCAL_EDIT"
        )
    if view.ratio(target) < _TEN:
        missing.append(_below("MANIPULATED", view, target))
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _authentic_capture(view: _View) -> _Check:
    """8.1 step 4: score(H:authentic) >= T, C2PA_CAPTURE or ORIGIN_TRACED on a supporting gate
    item, and both other hypotheses below T. Missing texts name `AUTHENTIC`, the verdict this
    status leads to."""
    target = "H:authentic"
    uses = view.tag_uses(target, "supports", _AUTH_TAGS)
    missing: list[str] = []
    if not uses:
        missing.append(
            "missing: AUTHENTIC needs a supporting gate item (computed or read, strength above 1) "
            "for H:authentic carrying C2PA_CAPTURE or ORIGIN_TRACED"
        )
    if view.ratio(target) < _TEN:
        missing.append(_below("AUTHENTIC", view, target))
    for other in ("H:manipulated", "H:ai_generated"):
        if view.ratio(other) >= _TEN:
            missing.append(
                f"missing: AUTHENTIC needs score({other}) < {_T_TEXT} (likelihood ratio < 10); "
                + _is_text(view, other)
            )
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _contradicted(view: _View, claim: Claim) -> _Check:
    """8.2: score(C) <= -T and EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH on a
    contradicting gate item for C."""
    uses = view.tag_uses(claim.id, "contradicts", _CONTRA_TAGS)
    missing: list[str] = []
    if not uses:
        missing.append(
            "missing: OUT_OF_CONTEXT needs a contradicting gate item (computed or read, strength "
            f"above 1) with EARLIER_COPY, CONTEXT_CONTRA or FACTCHECK_MATCH for claim {claim.id}"
        )
    if view.ratio(claim.id) > 1 / _TEN:
        missing.append(
            f"missing: OUT_OF_CONTEXT needs score({claim.id}) <= -{_T_TEXT} "
            f"(likelihood ratio <= 1/10); {_is_text(view, claim.id)}"
        )
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _supported(view: _View, claim: Claim) -> _Check:
    """8.2: score(C) >= T and supporting gate items from two distinct canonical origins, or
    C2PA_CAPTURE on a supporting gate item for a time or place claim. Missing texts are
    fragments for the `AUTHENTIC` note.
    """
    origins = view.origins(view.gate_items(claim.id, "supports"))
    uses = (
        view.tag_uses(claim.id, "supports", (GateTag.C2PA_CAPTURE,))
        if claim.kind in _C2PA_CLAIM_KINDS
        else []
    )
    missing: list[str] = []
    if view.ratio(claim.id) < _TEN:
        missing.append(
            f"score({claim.id}) >= {_T_TEXT}, likelihood ratio >= 10 ({_is_text(view, claim.id)})"
        )
    if len(origins) < 2 and not uses:
        text = (
            "supporting gate items (computed or read, strength above 1) from two distinct "
            f"canonical origins (it has {len(origins)})"
        )
        if claim.kind in _C2PA_CLAIM_KINDS:
            text += ", or a supporting gate item carrying C2PA_CAPTURE"
        missing.append(text)
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _confidence(view: _View, uses: Sequence[GateUse], ratio: Fraction) -> Confidence:
    """8.4 for a satisfied gate: `high` with two canonical origins among the gate items that
    satisfy it (or a C2PA tag) and |score| >= 2T (`ratio`, the deciding likelihood ratio,
    at least 100 or at most 1/100), else `medium`.

    The items that satisfy a `META_AI` gate include its corroborating group (8.1 step 2).
    """
    ids = {i for use in uses for i in (*use.evidence_ids, *use.corroborated_by)}
    origins = view.origins(e for e in view.evidence if e.id in ids)
    wide = len(origins) >= 2 or any(use.tag in _C2PA_TAGS for use in uses)
    strong = ratio >= _HUNDRED or ratio <= 1 / _HUNDRED  # |score| >= 2T, exactly
    return "high" if wide and strong else "medium"


def _not_counted(view: _View) -> list[str]:
    """`not counted:` notes for tags that cannot satisfy a gate where they are (section 8.0):
    on a weak kind, at strength 1, for a target not on the board, or at a target or direction
    where the tag decides nothing.

    Items with the same tag, target, direction and reason share one note. NEAR_DUP gets none:
    no gate uses it anywhere (it feeds the predicates of other tags).
    """
    groups: dict[str, list[str]] = {}
    for item in view.evidence:
        for tag in sorted(view.tags_of(item)):
            place = _GATE_PLACES.get(tag)
            if place is None:
                continue
            where = f"{tag} for {item.target} ({item.direction})"
            counts = _counts_at(tag, item, view.claims)
            if item.kind not in GATE_KINDS:
                conflict = " or the conflict check" if tag in _CONFLICT_TAGS else ""
                advice = (
                    "cite the file as computed or read evidence"
                    if counts
                    else f"{tag} counts only on computed or read items {place}"
                )
                reason = (
                    f"{where} as {item.kind} evidence, which counts for no gate{conflict}; {advice}"
                )
            elif item.target.startswith("C") and item.target not in view.claims:
                reason = f"{where}, which is not a claim on the board"
            elif counts and item.strength <= 1.0:
                extra = " (it still counts for the conflict check)" if tag in _CONFLICT_TAGS else ""
                reason = (
                    f"{where} at strength 1, which adds no weight and counts for no gate{extra}"
                )
            elif not counts:
                extra = " (it still counts for the conflict check)" if tag in _CONFLICT_TAGS else ""
                reason = f"{where}; {tag} counts only on items {place}{extra}"
            else:
                continue
            groups.setdefault(reason, []).append(item.id)
    return [
        f"not counted: {_plural(ids, 'carries', 'carry')} {reason}"
        for reason, ids in groups.items()
    ]


def _counts_at(tag: GateTag, item: Evidence, claims: Mapping[str, Claim]) -> bool:
    """Whether `tag` on a gate item for `item.target` in `item.direction` can satisfy a gate."""
    target, direction = item.target, item.direction
    if direction == "contradicts":
        return target in claims and tag in _CONTRA_TAGS
    if target == "H:ai_generated":
        return tag in (*_AI_STRONG_TAGS, GateTag.META_AI)
    if target == "H:manipulated":
        return tag == GateTag.LOCAL_EDIT
    if target == "H:authentic":
        return tag in _AUTH_TAGS
    claim = claims.get(target)
    return claim is not None and tag == GateTag.C2PA_CAPTURE and claim.kind in _C2PA_CLAIM_KINDS


def _missing(
    view: _View,
    conflict: bool,
    ai: _Check,
    manipulated: _Check,
    authentic: _Check,
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
) -> list[str]:
    """`missing:` notes for an `UNVERIFIED` verdict: what the closest verdicts lack.

    Each verdict other than `UNVERIFIED` has a relevant score: score(H:ai_generated),
    score(H:manipulated), the most negative claim score negated (`OUT_OF_CONTEXT`), and the
    lowest of score(H:authentic) and the scores of the time, place and event claims
    (`AUTHENTIC`). The verdicts with the highest relevant score (all of them on a tie) report
    every condition they miss, in precedence order. A conflict, and a board without a time,
    place or event claim, are always reported as missing.
    The list is never empty.
    """
    notes: list[str] = []
    if conflict:
        notes.append(
            "missing: every verdict needs the conflict resolved: C2PA_CAPTURE cannot hold "
            "together with C2PA_AI, ORIGIN_AI or META_AI; check which cited file is wrong"
        )
    claims = list(view.claims.values())
    # Relevant scores as exact likelihood ratios (the order of ratios is the order of scores).
    candidates: list[tuple[Fraction | None, list[str]]] = [
        (view.ratio("H:ai_generated"), list(ai.missing)),
        (view.ratio("H:manipulated"), list(manipulated.missing)),
    ]
    if claims:
        closest = max(1 / view.ratio(c.id) for c in claims)
        candidates.append(
            (
                closest,
                [
                    text
                    for c in claims
                    if 1 / view.ratio(c.id) == closest
                    for text in contradicted[c.id].missing
                ],
            )
        )
    else:
        candidates.append((None, ["missing: OUT_OF_CONTEXT needs a claim to contradict"]))
    required = [c for c in claims if c.kind in _AUTHENTIC_CLAIM_KINDS]
    authentic_missing = list(authentic.missing)
    for claim in required:
        if supported[claim.id].missing:
            authentic_missing.append(
                f"missing: AUTHENTIC needs claim {claim.id} ({claim.kind}) SUPPORTED: "
                + "; ".join(supported[claim.id].missing)
            )
    candidates.append(
        (min([view.ratio("H:authentic"), *(view.ratio(c.id) for c in required)]), authentic_missing)
    )
    best = max(r for r, _ in candidates if r is not None)
    for ratio, missing in candidates:
        if ratio == best:
            notes.extend(missing)
    if not required:  # always, closest or not: no verdict tested the claimed context (ADR-0008)
        notes.append(
            "missing: AUTHENTIC needs at least one time, place or event claim; the claimed "
            "context was not tested"
        )
    if not notes:  # pragma: no cover - an UNVERIFIED verdict always misses a condition
        notes.append("missing: no verdict's conditions are met")
    return notes


def _finding(target: str, status: str, uses: Iterable[GateUse]) -> str:
    return f"{target} {status} by {_uses_text(uses)}"


def derive_verdict(board: Board, tags: Mapping[str, frozenset[GateTag]]) -> VerdictReport:
    """Derive integrity, claim statuses, verdict, confidence and justification (section 8).

    `tags` maps evidence IDs to their gate tags recomputed from the cited files
    (`board_gates.evaluate_gates`); an item missing from it has no tags, and the tags stored
    on the board are ignored, so stale or hand-written tags decide nothing. IDs not on the
    board are ignored. Thresholds compare the exact `likelihood_ratios` (score >= T is a
    ratio >= 10); the reported scores come from `score_targets`. A gate counts only on gate items
    (section 8.0); the conflict check considers every `computed` or `read` item. The function
    performs no I/O, does not check cited files (`board.py check` does, and a verdict of a
    board with violations means nothing) and gives the same report for the same board and
    tags, whatever the order of the board's lists.
    """
    target_scores = score_targets(board)
    claims = sorted(board.claims, key=lambda c: _id_number(c.id))
    view = _View(
        evidence=tuple(sorted(board.evidence, key=lambda e: _id_number(e.id))),
        tags={e.id: frozenset(tags.get(e.id, frozenset())) for e in board.evidence},
        canon=canonical_origins(board),
        scores={t: s.score for t, s in target_scores.items()},
        ratios=likelihood_ratios(board),
        claims={c.id: c for c in claims},
        groups=group_keys(board),
    )
    conflict, conflict_note = _conflict(view)
    ai, manipulated, authentic = _ai_generated(view), _manipulated(view), _authentic_capture(view)
    contradicted = {c.id: _contradicted(view, c) for c in claims}
    supported = {c.id: _supported(view, c) for c in claims}

    integrity: IntegrityStatus = "UNKNOWN"
    if conflict:
        integrity = "CONFLICT"
    elif ai.holds:
        integrity = "AI_GENERATED"
    elif manipulated.holds:
        integrity = "MANIPULATED"
    elif authentic.holds:
        integrity = "AUTHENTIC_CAPTURE"
    statuses: dict[str, ClaimStatus] = {}
    for claim in claims:
        if contradicted[claim.id].holds:
            statuses[claim.id] = "CONTRADICTED"
        elif supported[claim.id].holds:
            statuses[claim.id] = "SUPPORTED"
        else:
            statuses[claim.id] = "UNVERIFIED"
    required = [c for c in claims if c.kind in _AUTHENTIC_CLAIM_KINDS]
    contradicted_ids = [c.id for c in claims if statuses[c.id] == "CONTRADICTED"]

    verdict: Verdict = "UNVERIFIED"
    confidence: Confidence = "none"
    deciding: list[GateUse] = []
    if conflict:
        pass  # 8.3 step 1: UNVERIFIED, explained by the conflict note
    elif integrity == "AI_GENERATED":
        verdict, deciding = "AI_GENERATED", list(ai.uses)
        confidence = _confidence(view, deciding, view.ratio("H:ai_generated"))
    elif integrity == "MANIPULATED":
        verdict, deciding = "MANIPULATED", list(manipulated.uses)
        confidence = _confidence(view, deciding, view.ratio("H:manipulated"))
    elif contradicted_ids:
        verdict = "OUT_OF_CONTEXT"
        levels: list[Confidence] = []
        for cid in contradicted_ids:
            uses = list(contradicted[cid].uses)
            deciding.extend(uses)
            levels.append(_confidence(view, uses, view.ratio(cid)))
        # One contradicted claim decides; the verdict holds as well as its best justification.
        confidence = "high" if "high" in levels else "medium"
    elif (
        integrity == "AUTHENTIC_CAPTURE"
        and required  # without a context claim the context was never tested (ADR-0008)
        and all(statuses[c.id] == "SUPPORTED" for c in required)
    ):
        verdict = "AUTHENTIC"
        deciding = list(authentic.uses)
        for claim in required:
            deciding.extend(supported[claim.id].uses)
        # Every part must hold: the deciding score is the weakest of them.
        ratio = min([view.ratio("H:authentic"), *(view.ratio(c.id) for c in required)])
        confidence = _confidence(view, deciding, ratio)

    secondary: list[str] = []
    if ai.holds and verdict != "AI_GENERATED":
        secondary.append(_finding("H:ai_generated", "meets AI_GENERATED", ai.uses))
    if manipulated.holds and verdict != "MANIPULATED":
        secondary.append(_finding("H:manipulated", "meets MANIPULATED", manipulated.uses))
    if authentic.holds and verdict != "AUTHENTIC":
        secondary.append(_finding("H:authentic", "meets AUTHENTIC_CAPTURE", authentic.uses))
    if verdict != "OUT_OF_CONTEXT":
        for cid in contradicted_ids:
            secondary.append(_finding(cid, "CONTRADICTED", contradicted[cid].uses))

    notes: list[str] = [conflict_note] if conflict else []
    notes.extend(_not_counted(view))
    if verdict == "UNVERIFIED":
        notes.extend(_missing(view, conflict, ai, manipulated, authentic, contradicted, supported))
    return VerdictReport(
        verdict=verdict,
        confidence=confidence,
        integrity=integrity,
        claims=statuses,
        scores=dict(view.scores),
        deciding_gates=deciding,
        secondary_findings=secondary,
        notes=notes,
    )
