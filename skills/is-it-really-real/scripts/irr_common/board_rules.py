"""Rules that derive results from the board: origins, independence, scoring, statuses, verdict.

Implements EVIDENCE-RULES sections 4-6 and 8 on a validated `Board`: origin merges are resolved to
canonical origins (union-find) for supporting items only (in claims mode for contradicting items
too, section 11.5), items are grouped by `(target, direction,
counted origin, group_label)` (the cited schema for schemas that measure the subject or resolve an
origin, else family-or-kind, `group_keys`), each group counts once with its maximum strength, and
detector output shares the aggregate cap (`score_targets`, and exactly as `likelihood_ratios`).
`derive_verdict` turns the ratios and the gate tags of gate items (section 8.0) into the integrity
status, claim statuses, verdict and confidence; while any item has a predicate error (its tags are
unknown) the verdict is `UNVERIFIED` (8.3 step 0, ADR-0012). Two rules read facts of the run that
no predicate sees (I9; ADR-0023 sections 3.1 and 3.8): `check` computes them and passes them in
as `RunFacts` (a timeline that does not cover every fetch output of the run, B-099; the dated
copies of every cited timeline, B-100; the conflict-side tags of every latest timeline of the
run, cited or not, and the timelines whose tags are unknown, ADR-0025 section 7, B-183).

Every function here is pure and depends only on the board's content and the origins declared
per schema (`board_gates.origin_group`), never on the order of its lists (invariant I4). The
functions do not read cited files: whether those are unchanged
is `board.py check`'s job, and a score computed from a board with violations means nothing.
"""

import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from fractions import Fraction
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from irr_common.board_gates import origin_group, subject_side_group
from irr_common.board_model import (
    GATE_FLOOR,
    HYPOTHESIS_IDS,
    Board,
    Claim,
    Direction,
    Evidence,
    EvidenceKind,
    GateTag,
    Mode,
    TimeValue,
    active_evidence,
)
from irr_common.firstseen_model import EARLIER_COPY_MARGIN, UtcTimestamp
from irr_common.networks_model import NetworkSource
from irr_common.textmatch_model import TextFacts

__all__ = [
    "DETECTOR_AGGREGATE_CAP",
    "GATE_KINDS",
    "TIMELINE_TAGS",
    "UNCITED_CONFLICT_TAGS",
    "ClaimStatus",
    "ClaimsVerdict",
    "Confidence",
    "GateUse",
    "GroupContribution",
    "IntegrityStatus",
    "RankResult",
    "RunFacts",
    "T",
    "TargetScore",
    "TimelineCopy",
    "TimelineError",
    "UncitedTag",
    "UndecidedReason",
    "UntimedCopy",
    "Verdict",
    "VerdictReport",
    "canonical_origins",
    "counted_origin",
    "derive_verdict",
    "describe_run_error",
    "group_keys",
    "group_label",
    "likelihood_ratios",
    "rank_targets",
    "score_targets",
    "supporting_ratios",
]

# Decision threshold of section 6: a score of ln(10) is a likelihood ratio of 10.
T = math.log(10)
# Section 4: all detector output for one target and direction together contributes at most this.
DETECTOR_AGGREGATE_CAP = math.log(5)
# Kinds whose items carry a method family that separates groups (section 3 requires it).
FAMILY_KINDS: frozenset[str] = frozenset({"computed", "detector"})
FETCHED_IMAGES = "pages/images/"  # fetch.py writes fetched pictures here (M3-02)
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

    `origin` is the counted origin (canonical for supporting items, `counted_origin`),
    `family_or_kind` the grouping label (`group_label`),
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
    """Return the part of an item's group key after its target, direction and origin (section 5).

    - An item of any kind citing an envelope whose schema declares an origin (a schema that
      measures the subject, `board_gates.origin_group`) is labelled `schema:<group>`, whatever
      its kind, family, pointer or file: a `computed` and a `read` item on one `intake.json`,
      or two intake outputs at two paths, are one group (ADR-0011 decision 5). A `detector`
      item citing a file that is not an envelope under one of the subject paths
      (`board_gates.SUBJECT_SIDE_PATHS`) is labelled with that path's schema group: a map counts
      in its record's group (ADR-0021 section 2). A `detector` item citing a fetched picture
      (`pages/images/`) counts in the `irr.match/1` group, with its candidate's match row
      (ADR-0023 section 1.3, B-133).
    - Any other `computed` or `detector` item is labelled by its method family, so one origin
      counts once per method (walkthrough Q4), and a `computed` and a `detector` item of one
      family are one group. One output cannot count once per invented family: `computed` items
      citing the same output must name one family (`board_evidence.check_one_family`).
    - A `read` item citing an `irr.fetch/1` output (a ClaimReview's `claimReviewed`, claims mode
      only, M9-07) is labelled `read`, like the quotes of that page's `.txt`: one page quoted
      both ways counts once.
    - `read`, `observed` and `inferred` items are labelled by their kind, even when intake
      stored a family on them, so a free-form family cannot split one origin into several
      groups.

    The `schema:` prefix keeps the forms apart (families and kinds never contain `:` outside
    `ai-detector:`). A label depends on the item alone, so adding an item never joins or splits
    existing groups. It says which items are not independent, not what they show.
    """
    if item.kind == "read" and item.cited_schema == "irr.fetch/1":
        return item.kind
    group = origin_group(item.cited_schema) if item.cited_schema is not None else None
    if group is None and item.cited_schema is None and item.kind == "detector":
        group = subject_side_group(item.file)  # a file about the subject (ADR-0021 section 2)
        if group is None and item.file.casefold().startswith(FETCHED_IMAGES):
            group = "irr.match/1"  # a fetched picture counts with its match row (B-133)
    if group is not None:
        return f"schema:{group}"
    if item.kind in FAMILY_KINDS and item.family is not None:
        return item.family
    return item.kind


def counted_origin(
    item: Evidence,
    canon: Mapping[str, str],
    mode: Mode = "media",
    contra: Mapping[str, str] | None = None,
) -> str:
    """The origin an item counts under: its canonical origin (`canonical_origins`) when it
    supports its target, its own origin when it contradicts it in media mode. In media mode
    merges apply to supporting items only (ADR-0015 section 5): a copy of the same picture does
    not show that two sites copied each other's statement, so a merge never weakens a
    contradiction there. In claims mode a merge joins pages that carry one statement (a
    redirect, a near-identical text), so contradicting items count under their canonical origin
    too (EVIDENCE-RULES 11.5, decided by the maintainer on 2026-12-21): copies of one denial are
    one origin against a claim, as copies of one report are one origin for it. `contra`, when
    given, is the canonical map for contradicting items (the claims verdict's narrower text
    merges, `board_rules_claims`); else `canon` serves both directions."""
    if item.direction == "supports":
        return canon.get(item.origin, item.origin)
    if mode == "claims":
        chosen = canon if contra is None else contra
        return chosen.get(item.origin, item.origin)
    return item.origin


def group_keys(
    board: Board, contra: Mapping[str, str] | None = None
) -> dict[str, tuple[str, Direction, str, str]]:
    """Map every evidence ID to its group key `(target, direction, counted origin,
    group_label)` (section 5, `counted_origin`, `contra` as there); items with the same key are
    one group."""
    canon = canonical_origins(board)
    return {
        item.id: (
            item.target,
            item.direction,
            counted_origin(item, canon, board.mode, contra),
            group_label(item),
        )
        for item in board.evidence
    }


def _id_number(evidence_id: str) -> int:
    return int(evidence_id[1:])


def _targets(board: Board) -> list[str]:
    """Claims (by number), the integrity hypotheses (media mode only: a claims board has no
    integrity, ADR-0036 section 2), then any other evidence target, sorted.

    A target that is not on the board is a `check` violation; it is still scored so that no
    evidence disappears from the output.
    """
    claims = sorted((c.id for c in board.claims), key=_id_number)
    hypotheses = HYPOTHESIS_IDS if board.mode == "media" else ()
    known = {*claims, *hypotheses}
    extra = sorted({e.target for e in board.evidence} - known)
    return [*claims, *hypotheses, *extra]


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


def _parts_by_target(
    board: Board, contra: Mapping[str, str] | None = None
) -> dict[str, list[_Parts]]:
    """The groups of section 5, by target, in no particular order. A withdrawn item adds no
    score (ADR-0030 section 8): only `active_evidence` is grouped."""
    keys = group_keys(board, contra)
    buckets: dict[tuple[str, Direction, str, str], list[Evidence]] = {}
    for item in active_evidence(board):
        buckets.setdefault(keys[item.id], []).append(item)
    by_target: dict[str, list[_Parts]] = {}
    for key, items in buckets.items():
        by_target.setdefault(key[0], []).append(_Parts(key, items))
    return by_target


def _direction_ratio(parts: Sequence[_Parts], direction: str) -> Fraction:
    """The product of one direction's groups (non-detector parts times the capped detector
    excess), as a ratio of at least 1."""
    product, detectors = Fraction(1), Fraction(1)
    for part in parts:
        if part.direction == direction:
            product *= part.other_ratio
            detectors *= part.detector_ratio
    return product * min(Fraction(5), detectors)


def supporting_ratios(board: Board) -> dict[str, Fraction]:
    """The exact likelihood ratio of the supporting evidence alone of every target, contradicting
    evidence left out (at least 1). 8.1 step 4 compares it for `H:manipulated` and
    `H:ai_generated` (ADR-0025 amendment A4, B-193, B-194): a doubt the evidence raises is not
    lifted by evidence against it. Same targets and order as `likelihood_ratios`."""
    by_target = _parts_by_target(board)
    return {t: _direction_ratio(by_target.get(t, []), "supports") for t in _targets(board)}


def likelihood_ratios(board: Board, contra: Mapping[str, str] | None = None) -> dict[str, Fraction]:
    """The exact likelihood ratio of every target, `exp(score)` without rounding (sections 4-6).

    Per direction, the product of each group's strongest non-detector strength times the
    product of the groups' detector excesses (`_split`), the latter capped at 5; the supporting
    product divided by the contradicting one. Strengths are taken as the exact values of the
    stored floats. Section 8 compares these with 10 (`T`) and 100 (`2T`): a sum of rounded
    logarithms can miss a ratio of exactly 10 (strengths 2 and 5) by one ulp, or reach it with
    a ratio just below 10. Same targets and order as `score_targets`; 1 without evidence.
    `contra` as in `counted_origin`.
    """
    by_target = _parts_by_target(board, contra)
    ratios: dict[str, Fraction] = {}
    for target in _targets(board):
        parts = by_target.get(target, [])
        ratios[target] = _direction_ratio(parts, "supports") / _direction_ratio(
            parts, "contradicts"
        )
    return ratios


def score_targets(board: Board, contra: Mapping[str, str] | None = None) -> dict[str, TargetScore]:
    """Score every target of the board (section 6), in `_targets` order.

    Items are grouped by `(target, direction, counted origin, group_label)` (merges apply to
    supporting items only, in claims mode to contradicting items too, `counted_origin`); a
    group counts
    once with its maximum strength (already capped by kind at intake), as `ln(strength)` for
    `supports` and `-ln(strength)` for `contradicts`. The detector parts of the groups
    (`_split`) share the aggregate cap per target and direction. Sums and the cap are computed
    exactly and rounded once, so the score does not depend on the order of the board's
    evidence and merges, adding a supporting item never lowers it and adding a contradicting
    item never raises it. Groups are sorted by direction, origin and label. A target without
    evidence scores 0.

    The score weighs only what the agent cited and how the rules count it: it is not a
    probability, and a score at or above `T` is not a verdict on its own (section 8). `contra`
    as in `counted_origin`.
    """
    by_target = _parts_by_target(board, contra)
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
    """Return `score_targets(board)` ordered by |score| descending (`order_scores`). Pure; see
    `RankResult` for what the order does and does not mean. A claims-mode board is ranked by
    `board_rules_claims.claims_counts`, which applies the weights of section 11.5."""
    return order_scores(score_targets(board))


def order_scores(scores: Mapping[str, TargetScore]) -> RankResult:
    """`scores` ordered by |score| descending (stable: ties keep the given order)."""
    return RankResult(targets=sorted(scores.values(), key=lambda s: -abs(s.score)))


# --- Statuses and verdict (section 8) ----------------------------------------------------------

IntegrityStatus = Literal["CONFLICT", "AI_GENERATED", "MANIPULATED", "AUTHENTIC_CAPTURE", "UNKNOWN"]
ClaimStatus = Literal["SUPPORTED", "CONTRADICTED", "UNVERIFIED"]
# Which condition keeps a claims-mode claim `UNVERIFIED` (`board_rules_claims.Undecided`, M11-05).
UndecidedReason = Literal[
    "unknown_tags",  # a predicate error: what an item shows is unknown (11.6, step 0 of 8.3)
    "no_source",  # nothing the rules count stands for the claim or against it
    "weight",  # the score does not reach T, or -T
    "one_source",  # one canonical origin where two are needed
    "no_comparison",  # no readable text comparison holds every page counted (`comparison_gap`)
    "against",  # without the gate items against the claim it would be `SUPPORTED`
]
Verdict = Literal["AUTHENTIC", "OUT_OF_CONTEXT", "MANIPULATED", "AI_GENERATED", "UNVERIFIED"]
# The verdicts of claims mode (ADR-0036 section 3, EVIDENCE-RULES 11.6).
ClaimsVerdict = Literal["SUPPORTED", "CONTRADICTED", "UNVERIFIED"]
Confidence = Literal["high", "medium", "none"]

# Section 8.0: only items of these kinds can satisfy a gate (the conflict check reads every kind).
GATE_KINDS: frozenset[EvidenceKind] = frozenset({"computed", "read"})
_CONTRA_TAGS = (GateTag.EARLIER_COPY, GateTag.CONTEXT_CONTRA, GateTag.FACTCHECK_MATCH)
# 8.1 step 2: C2PA_AI decides alone; META_AI, ORIGIN_AI and WATERMARK_AI need an outside
# corroboration (ADR-0013 section 7, ADR-0016 section 3, ADR-0021 section 6): a phrase on a page,
# unsigned metadata or an unsigned watermark can be negated, quoted, copied or wrong, and rules
# cannot read context.
# ADR-0030 section 3: a listed fact-checker's AI rating of its own picture decides alone too.
_AI_STRONG_TAGS = (GateTag.C2PA_AI, GateTag.FACTCHECK_AI)
_AI_CORROBORATED_TAGS = (GateTag.META_AI, GateTag.ORIGIN_AI, GateTag.WATERMARK_AI)
# ADR-0032 Q5: the tags that make a supporting gate item an origin that says it is AI-made.
_AI_TAGS = frozenset({*_AI_STRONG_TAGS, *_AI_CORROBORATED_TAGS})
# 8.1 step 2: origins of outside sources, the only ones that corroborate (ADR-0015 section 6).
_OUTSIDE = ("domain:", "account:", "service:")
# 8.1 step 3: the edit gates (ADR-0017 section 4; FACTCHECK_EDIT, ADR-0030 section 3).
_EDIT_TAGS = (GateTag.LOCAL_EDIT, GateTag.C2PA_AI_EDIT, GateTag.FACTCHECK_EDIT)
# 8.1 step 1: tags that conflict with C2PA_CAPTURE and ORIGIN_TRACED (ADR-0008, ADR-0016 s4;
# FACTCHECK_AI as ORIGIN_AI, ADR-0030 section 3).
_CONFLICT_AI_TAGS = (
    GateTag.C2PA_AI,
    GateTag.ORIGIN_AI,
    GateTag.META_AI,
    GateTag.WATERMARK_AI,
    GateTag.FACTCHECK_AI,
)
# ADR-0030 section 13 (B-251): why a credit pairs with a held tag, which may stand for a withheld
# AI tag or a withheld edit, so "an AI tag says" would not be true of it.
_HOLD_REASON = (
    "NEAR_LIMIT_HOLD marks an AI or edit tag withheld by a row near a limit, a copy of unknown "
    "order or a failed archive lookup: this run cannot rule out an AI-labelled copy or a later "
    "edit"
)
# 8.1 step 1: the conflict pairs (capture side, tags against it, why both cannot hold).
_CONFLICT_PAIRS: tuple[tuple[GateTag, tuple[GateTag, ...], str], ...] = (
    (
        GateTag.C2PA_CAPTURE,
        (*_CONFLICT_AI_TAGS, GateTag.NEAR_LIMIT_HOLD),
        "the media cannot be both a signed capture and AI-generated",
    ),
    (
        GateTag.C2PA_CAPTURE,
        (GateTag.LOCAL_EDIT, GateTag.FACTCHECK_EDIT, GateTag.NEAR_LIMIT_HOLD),
        # FACTCHECK_EDIT as LOCAL_EDIT (ADR-0030 section 3).
        "the media cannot be both an unaltered signed capture and the later, edited variant of "
        "an archived copy or a picture a fact-checker rates altered",
    ),
    (
        GateTag.ORIGIN_TRACED,
        (*_CONFLICT_AI_TAGS, GateTag.NEAR_LIMIT_HOLD),
        # B-142 (M6-02): the predicate checks that the earliest copy carries a credit, not that
        # the credit names a capture (a credit can name the person who generated an AI work).
        "the earliest copy carries a credit, an AI tag says the media is AI-generated",
    ),
    (
        # ADR-0030 section 13: a withheld ORIGIN_TRACED keeps its pairs (and pairs with a
        # withheld ORIGIN_AI), so an archive outage never removes the capture side.
        GateTag.TRACED_HOLD,
        (*_CONFLICT_AI_TAGS, GateTag.NEAR_LIMIT_HOLD),
        "a credited copy whose archive lookup failed may be the first publication, an AI tag "
        "says the media is AI-generated",
    ),
)
_AUTH_TAGS = (GateTag.C2PA_CAPTURE, GateTag.ORIGIN_TRACED)
_C2PA_TAGS = frozenset({GateTag.C2PA_CAPTURE, GateTag.C2PA_AI, GateTag.C2PA_AI_EDIT})
_CONFLICT_TAGS = frozenset(
    {tag for capture, against, _ in _CONFLICT_PAIRS for tag in (capture, *against)}
)
# Claims that `AUTHENTIC` needs SUPPORTED (8.3 step 5, I10); claims C2PA_CAPTURE can support.
_AUTHENTIC_CLAIM_KINDS = frozenset({"time", "place", "event"})
_C2PA_CLAIM_KINDS = frozenset({"time", "place"})
# 8.2 (ADR-0026 section 6): a fact-check rates a picture's stated context, so FACTCHECK_MATCH
# counts only against a time, place or event claim, as C2PA_CAPTURE supports only time and
# place claims.
_FACTCHECK_CLAIM_KINDS = _AUTHENTIC_CLAIM_KINDS
# Where each tag can satisfy a gate (`_counts_at`), as `not counted:` notes describe it.
# NEAR_DUP is in none: it feeds predicates of other tags and decides no status by itself.
_GATE_PLACES: dict[GateTag, str] = {
    GateTag.C2PA_CAPTURE: "supporting H:authentic or a time or place claim",
    GateTag.C2PA_AI: "supporting H:ai_generated",
    GateTag.ORIGIN_AI: "supporting H:ai_generated",
    GateTag.META_AI: "supporting H:ai_generated",
    GateTag.WATERMARK_AI: "supporting H:ai_generated",
    GateTag.LOCAL_EDIT: "supporting H:manipulated",
    GateTag.C2PA_AI_EDIT: "supporting H:manipulated",
    GateTag.FACTCHECK_AI: "supporting H:ai_generated",
    GateTag.FACTCHECK_EDIT: "supporting H:manipulated",
    GateTag.ORIGIN_TRACED: "supporting H:authentic",
    GateTag.EARLIER_COPY: "contradicting a claim",
    GateTag.CONTEXT_CONTRA: "contradicting a claim",
    GateTag.FACTCHECK_MATCH: "contradicting a time, place or event claim",
}
_T_TEXT = f"{T:.3f}"
# Section 8 thresholds as likelihood ratios: score >= T is a ratio >= 10, |score| >= 2T is a
# ratio >= 100 or <= 1/100. Compared exactly (`likelihood_ratios`).
_TEN = Fraction(10)
_HUNDRED = Fraction(100)
# ADR-0023 section 3.1 (B-099): the tags that rest on "the earliest copy" of a timeline; they
# satisfy a gate only from a timeline that covers every fetch output of the run.
TIMELINE_TAGS = frozenset({GateTag.ORIGIN_TRACED, GateTag.ORIGIN_AI, GateTag.LOCAL_EDIT})
# ADR-0025 section 7 (B-183): the conflict-side tags a timeline can show; those of every latest
# timeline of the run count in the conflict check, cited or not.
UNCITED_CONFLICT_TAGS = frozenset(
    {
        GateTag.ORIGIN_AI,
        GateTag.LOCAL_EDIT,
        GateTag.NEAR_LIMIT_HOLD,
        # ADR-0028 Q2 (b), Q3 (b): every subject file's intake and watermark records too;
        # C2PA_AI_EDIT forms no pair, it withholds AUTHENTIC (8.3 step 5).
        GateTag.C2PA_AI,
        GateTag.META_AI,
        GateTag.WATERMARK_AI,
        GateTag.C2PA_AI_EDIT,
    }
)


class TagNote(BaseModel):
    """What gate tag `tag` of item `evidence_id` rests on, built by `check` from the cited file
    (`board_gates.gate_notes`, M5-04): for `CONTEXT_CONTRA` the sun's computed range and the
    crop, for `FACTCHECK_MATCH` the publisher, the rated claim and the review page. Display
    only: it gives, removes and weighs nothing."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str
    tag: GateTag
    text: str


class TimelineCopy(BaseModel):
    """One copy of a cited `irr.firstseen/1` record that B-100 reads: candidate `candidate` of
    `file`, of a `NEAR_DUP` class, archived at `archived_at` (RFC 3339 UTC), or with
    `archived_at` None when its archive lookup failed (`archive_status: unavailable`; ADR-0023
    section 3.8 as amended in M4-13). A date says the archive held those bytes then; a failed
    lookup says nothing about when, which is why it holds `AUTHENTIC`, not that anyone cited
    the copy."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str
    candidate: str
    archived_at: UtcTimestamp | None


class UntimedCopy(BaseModel):
    """ADR-0032 Q6: the first candidate `candidate` of the latest `irr.match/1` output `file`
    whose row is a copy (a class above `different`, or a flagged `different` row) and that no
    latest `irr.firstseen/1` output of the run covers (one whose inputs name that match record
    and whose rows include the candidate). It withholds `AUTHENTIC` (8.3 step 5): nothing dated
    the copy, so it may be older than the capture. It says no timeline was recorded, not that
    the copy is older. With `readable` false the match record itself cannot be read as recorded
    (missing, changed, not parsing; `candidate` is then empty): its copies are unknown, so it
    withholds `AUTHENTIC` too (M7-05 audit: fails closed like the other records of 8.1 step 1)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str
    candidate: str
    readable: bool = True


class UncitedTag(BaseModel):
    """A conflict-side tag (`ORIGIN_AI`, `LOCAL_EDIT` or `NEAR_LIMIT_HOLD`) that the latest
    recorded `irr.firstseen/1` output `file` shows at `pointer` and that no item of the board
    shows there (ADR-0025 section 7, B-183), evaluated with target `H:authentic` and no claim
    value. It counts in the conflict check (8.1 step 1) as if cited, and nowhere else: it adds
    no evidence, satisfies no gate and only lowers a verdict. It says what the record shows, not
    that the picture is AI-made or edited."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str
    pointer: str
    tag: GateTag


class TimelineError(BaseModel):
    """A latest recorded `irr.firstseen/1` output of the run (since M6-06 also an `irr.intake/1`
    or `irr.aigen/1` one, `output_schema`; ADR-0028 Q2, Q3) whose tags are unknown (ADR-0025
    section 7): missing, changed since recorded, reached through a link, not validating, or a
    failing predicate (`reason`). It is a predicate error (8.3 step 0): the verdict is
    `UNVERIFIED` until it is fixed, so deleting or editing a timeline never removes a
    conflict."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    file: str
    reason: str
    # The schema of the latest output (ADR-0028: also irr.intake/1 and irr.aigen/1 outputs).
    output_schema: str = "irr.firstseen/1"


@dataclass(frozen=True)
class RunFacts:
    """What the verdict needs from the run beyond the board and the gate tags, computed by
    `board_check.check_board` (`CheckResult.run_facts`), which holds the run's ledger and the
    cited files (ADR-0023 section 3).

    `partial_timelines`: IDs of items citing a timeline that does not cover every fetch output
    of the run (warning `PARTIAL_TIMELINE`); their `ORIGIN_TRACED`, `ORIGIN_AI` and
    `LOCAL_EDIT` count for the conflict check only (B-099). `timeline_copies`: the dated
    `NEAR_DUP`-class candidates of every `irr.firstseen/1` record cited by an item of the board
    (B-100), and those whose archive lookup failed (`archived_at` None). `tag_notes`: what the
    `CONTEXT_CONTRA` and `FACTCHECK_MATCH` of each item rest on (`TagNote`), shown with the
    claim statuses they decide. `uncited_tags`: the conflict-side tags of every latest
    `irr.firstseen/1` output of the run that no item shows (`UncitedTag`, B-183), read by the
    conflict check only. `timeline_errors`: the latest firstseen outputs whose tags are unknown
    (`TimelineError`), predicate errors of the run (8.3 step 0); since M6-06 also the latest
    intake and watermark records, whose uncited `C2PA_AI_EDIT` withholds `AUTHENTIC` (ADR-0028
    Q3). `no_exiftool`: items whose `C2PA_CAPTURE` comes from an intake record read without
    exiftool; it counts for the conflict check only (ADR-0028 Q2). `signed_contradictions`:
    the contradictions clamp (2) of EVIDENCE-RULES section 3 spares, which the conflict check reads
    as showing `C2PA_CAPTURE` (ADR-0030 section 12, R-11c). `withdrawn_origins`: each withdrawn
    item's derived origin (None: unknown), which its `NEAR_LIMIT_HOLD` withholds (ADR-0031 section
    1). `hold_origins`: the origins every `NEAR_LIMIT_HOLD` of the run's latest timelines (cited
    or not) and of the cited items removes from the AI corroboration, a held row's and its
    page's (ADR-0032 Q3). `ai_origins`: the page origin an item's `ORIGIN_AI` counts under in
    the AI corroboration (ADR-0032 Q4). `untimed_copies`: copies the run matched that no
    recorded timeline dates (`UntimedCopy`, ADR-0032 Q6). `lifted_holds`: outage holds of an
    older timeline that a later timeline on the same match record answered (ADR-0032 Q7 (b')),
    read nowhere. `network_sources`: the claims-mode items whose derived origin is a listed
    influence network (M9-05), with the listed domain the board found behind it.
    `rating_classes`: the class of the rating behind each `FACTCHECK_RATED` (M9-07), which
    decides the direction the tag counts in. `texts`: the
    claims run's text comparisons (M9-06, `board_textmatch.text_facts`): clusters the verdict
    merges, the pages each comparison holds and the page each item counts. The default is a run
    without any.
    """

    partial_timelines: frozenset[str] = frozenset()
    timeline_copies: tuple[TimelineCopy, ...] = field(default=())
    tag_notes: tuple[TagNote, ...] = field(default=())
    uncited_tags: tuple[UncitedTag, ...] = field(default=())
    timeline_errors: tuple[TimelineError, ...] = field(default=())
    # ADR-0028 Q2 (a): items whose C2PA_CAPTURE comes from an intake record read without
    # exiftool (warning NO_EXIFTOOL): it counts for the conflict check only.
    no_exiftool: frozenset[str] = frozenset()
    # ADR-0030 section 12 (R-11c): contradictions clamp (2) spares, which rest on a signed
    # capture: the conflict check reads them as showing C2PA_CAPTURE.
    signed_contradictions: frozenset[str] = frozenset()
    # ADR-0031 section 1 (M6-25): for each withdrawn item, the origin the rules derive for it
    # (its stored one when the agent chooses it; None when none can be derived). `check` no
    # longer compares a withdrawn item's stored origin, so its NEAR_LIMIT_HOLD withholds this one.
    withdrawn_origins: tuple[tuple[str, str | None], ...] = field(default=())
    # ADR-0032 Q3: every origin a NEAR_LIMIT_HOLD of the run removes from the AI corroboration,
    # cited or not: each held row's origin and its page's.
    hold_origins: frozenset[str] = frozenset()
    # ADR-0032 Q4: for an item whose ORIGIN_AI was read from a page, the page's origin, which
    # the AI corroboration counts instead of the row's.
    ai_origins: tuple[tuple[str, str], ...] = field(default=())
    # ADR-0032 Q6: matched copies no recorded timeline covers; each withholds AUTHENTIC.
    untimed_copies: tuple[UntimedCopy, ...] = field(default=())
    # ADR-0032 Q7 (b'): outage holds a later timeline on the same match record answered; not
    # read on the items that cite them (the uncited ones are left out of `uncited_tags`).
    lifted_holds: tuple[UncitedTag, ...] = field(default=())
    # M9-05 (ADR-0036 section 4 rule 1): claims-mode items whose derived origin is a listed
    # influence network, with the listed domain and lists, for the notes and the report.
    network_sources: tuple[NetworkSource, ...] = field(default=())
    # M9-07: (evidence ID, rating class) of the claims-mode items carrying FACTCHECK_RATED.
    rating_classes: tuple[tuple[str, str], ...] = field(default=())
    # M9-06 (ADR-0036 section 4 rule 3): the claims run's latest text comparisons.
    texts: TextFacts = field(default_factory=TextFacts)


class GateUse(BaseModel):
    """A gate tag that satisfied a gate of the verdict, and the gate items carrying it.

    `target` is the status's target and `evidence_ids` the gate items (`computed` or `read`,
    strength at least 1.5) for that target, in the gate's direction, that carry `tag` (section 8.0);
    `origins` are their counted origins (`counted_origin`). `corroborated_by` is used by
    `META_AI`, `ORIGIN_AI` and `WATERMARK_AI` only: the supporting gate items for
    `H:ai_generated` of the other counted origins (8.1 step 2, ADR-0029: two distinct canonical
    origins, one outside), which may include an item of the subject. A gate use says which
    files the rules relied on, not that they are right.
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
    verdict, or the verdict the computed tags alone would give while a predicate error holds
    the verdict at `UNVERIFIED`. `notes` start with `conflict:`, `predicate error:` (an item
    whose gate tags are unknown, 8.3 step 0), `CONTEXT_CONTRA (E<n>):` or
    `FACTCHECK_MATCH (E<n>):` (what a contradiction that decides a claim status rests on: the
    sun's range and the crop, or the publisher, the rated claim and the review page; M5-04),
    `not counted:` (a tag whose item cannot satisfy a gate, and why), `missing:` (for
    `UNVERIFIED`: what the closest verdicts lack) or `open:` (every verdict: what would decide
    each time, place or event claim left `UNVERIFIED`, and each hypothesis at T whose status
    does not hold; ADR-0029). The report
    weighs only the cited evidence by the rules: `UNVERIFIED` means the evidence does not
    decide, not that the media is fake, and any other verdict (also with `high` confidence)
    means the cited evidence meets the rules, not that it proves the media or its context
    genuine or false.

    `mode` is the board's (M9-04): a verdict written before it loads as `media`. In claims mode
    (EVIDENCE-RULES section 11) `integrity` is None, the verdict is `SUPPORTED`, `CONTRADICTED`
    or `UNVERIFIED` (`board_rules_claims`), and `SUPPORTED` means every claim meets the rules,
    not that the text is true as a whole or that its author is honest. `network_sources` (claims
    mode, M9-05) lists the items of a listed influence network, sorted by evidence ID, with who
    listed the site: never a finding about one page.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    mode: Mode = "media"
    verdict: Verdict | ClaimsVerdict
    confidence: Confidence
    integrity: IntegrityStatus | None
    claims: dict[str, ClaimStatus]
    scores: dict[str, float]
    deciding_gates: list[GateUse]
    secondary_findings: list[str]
    notes: list[str]
    network_sources: list[NetworkSource] = Field(default_factory=list)

    @model_validator(mode="after")
    def _fits_mode(self) -> VerdictReport:
        allowed = get_args(Verdict) if self.mode == "media" else get_args(ClaimsVerdict)
        if self.verdict not in allowed:
            raise ValueError(f"{self.verdict} is not a verdict of {self.mode} mode")
        if (self.integrity is None) != (self.mode == "claims"):
            raise ValueError("integrity is given in media mode only")
        if self.network_sources and self.mode != "claims":
            raise ValueError("network sources are given in claims mode only")
        return self

    def media_verdict(self) -> Verdict:
        """The verdict of a media-mode report; ValueError for a claims-mode one (a reader of
        media verdicts refuses or handles those first)."""
        if self.mode != "media" or self.verdict in ("SUPPORTED", "CONTRADICTED"):
            raise ValueError("a claims-mode verdict is not a media verdict")
        return self.verdict  # type: ignore[return-value]

    def media_integrity(self) -> IntegrityStatus:
        """The integrity status of a media-mode report; ValueError for a claims-mode one."""
        if self.integrity is None:
            raise ValueError("a claims-mode verdict has no integrity status")
        return self.integrity


@dataclass(frozen=True)
class _Check:
    """One status condition: whether it holds, the gate uses it found, what it lacks."""

    holds: bool
    uses: tuple[GateUse, ...] = ()
    missing: tuple[str, ...] = ()
    # Claims mode: the condition each entry of `missing` is about (`board_rules_claims.Condition`).
    failed: tuple[str, ...] = ()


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
    """The board as section 8 reads it: evidence by ID number, recomputed tags, scores.

    `evidence` holds the items that are not withdrawn: only they satisfy a gate, count as an
    origin or corroborate. `everything` holds every item, withdrawn ones too: what only
    withholds or lowers a verdict reads it (the conflict check, `NEAR_LIMIT_HOLD`, a shown
    `C2PA_AI_EDIT`; ADR-0030 section 8: withdrawing never hides a conflict)."""

    evidence: tuple[Evidence, ...]
    tags: Mapping[str, frozenset[GateTag]]
    canon: Mapping[str, str]
    scores: Mapping[str, float]
    ratios: Mapping[str, Fraction]
    claims: Mapping[str, Claim]
    partial: frozenset[str] = frozenset()
    support: Mapping[str, Fraction] = field(default_factory=dict)
    no_exiftool: frozenset[str] = frozenset()
    everything: tuple[Evidence, ...] = ()
    signed_contradictions: frozenset[str] = frozenset()
    withdrawn_origins: Mapping[str, str | None] = field(default_factory=dict)
    hold_origins: frozenset[str] = frozenset()
    ai_origins: Mapping[str, str] = field(default_factory=dict)
    mode: Mode = "media"
    contra_canon: Mapping[str, str] | None = None

    def ai_origin(self, item: Evidence) -> str:
        """The origin `item` counts under in the AI corroboration (8.1 step 2): the canonical
        origin of the page its `ORIGIN_AI` statement was read from (ADR-0032 Q4), else its
        counted origin."""
        page = self.ai_origins.get(item.id)
        if page is not None and GateTag.ORIGIN_AI in self.tags_of(item):
            return self.canon.get(page, page)
        return self.origin_of(item)

    def hold_origin(self, item: Evidence) -> str | None:
        """The origin an item's `NEAR_LIMIT_HOLD` withholds: the stored one of an active item
        (checked by `ORIGIN_MISMATCH`), the derived one of a withdrawn item when `check` gave it
        (ADR-0031 section 1), None when it is unknown."""
        if item.withdrawn is not None and item.id in self.withdrawn_origins:
            return self.withdrawn_origins[item.id]
        return item.origin

    def score(self, target: str) -> float:
        return self.scores.get(target, 0.0)

    def ratio(self, target: str) -> Fraction:
        return self.ratios.get(target, Fraction(1))

    def shown_tags_of(self, item: Evidence) -> frozenset[GateTag]:
        """Every tag the item's cited file shows: what the conflict check reads (8.0)."""
        return self.tags.get(item.id, frozenset())

    def tags_of(self, item: Evidence) -> frozenset[GateTag]:
        """The tags that may satisfy a gate: those shown, less the timeline tags of an item
        citing a partial timeline (B-099) and the `C2PA_CAPTURE` of an intake record read
        without exiftool (ADR-0028 Q2)."""
        shown = self.shown_tags_of(item)
        if item.id in self.partial:
            shown = shown - TIMELINE_TAGS
        if item.id in self.no_exiftool:
            shown = shown - {GateTag.C2PA_CAPTURE}
        return shown

    def showing(self, items: Iterable[Evidence], tag: GateTag) -> list[Evidence]:
        return [e for e in items if tag in self.shown_tags_of(e)]

    def gate_items(self, target: str, direction: Direction) -> list[Evidence]:
        """Section 8.0: the `computed` or `read` items for `target` in `direction` with a
        strength of at least `GATE_FLOOR` (1.5; ADR-0030 section 7: a weaker item is neither a
        gate, nor an independent origin, nor corroboration)."""
        return [
            e
            for e in self.evidence
            if e.kind in GATE_KINDS
            and e.strength >= GATE_FLOOR
            and e.target == target
            and e.direction == direction
        ]

    def carrying(self, items: Iterable[Evidence], tag: GateTag) -> list[Evidence]:
        return [e for e in items if tag in self.tags_of(e)]

    def origin_of(self, item: Evidence) -> str:
        return counted_origin(item, self.canon, self.mode, self.contra_canon)

    def origins(self, items: Iterable[Evidence]) -> list[str]:
        return sorted({self.origin_of(e) for e in items})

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


def _conflict(view: _View, uncited: Sequence[UncitedTag] = ()) -> tuple[bool, str]:
    """8.1 step 1: a conflict pair (`_CONFLICT_PAIRS`: C2PA_CAPTURE, ORIGIN_TRACED or TRACED_HOLD
    (an ORIGIN_TRACED withheld by a failed lookup, ADR-0030 section 13) with C2PA_AI, ORIGIN_AI,
    META_AI, WATERMARK_AI, FACTCHECK_AI or NEAR_LIMIT_HOLD; C2PA_CAPTURE with LOCAL_EDIT or
    FACTCHECK_EDIT) on any items,
    whatever their
    kind, target, direction and strength (8.0, exception; ADR-0013 section 6, ADR-0016 section
    4): tags come from the cited files, so the kind the agent chose never hides a conflict.
    `uncited` are the conflict-side tags of the run's latest timelines that no item shows
    (ADR-0025 section 7, B-183): they pair with a cited capture-side tag as if cited, so not
    citing a record never hides a conflict either. The note names every pair that holds, and
    the file and pointer of each uncited tag. A contradiction that clamp (2) of section 3
    spares (`view.signed_contradictions`) counts as showing `C2PA_CAPTURE` (ADR-0030 section 12,
    wording R-11c): it rests on a signed capture, and the note ends with why it counts (ADR-0030
    section 14.3, B-249). A pair of `ORIGIN_TRACED` or `TRACED_HOLD` against `NEAR_LIMIT_HOLD`
    gives the hold's reason (`_HOLD_REASON`, ADR-0030 section 13, B-251), as the hold may stand
    for a withheld edit."""
    parts: list[str] = []
    ordered = sorted(uncited, key=lambda u: (u.file, u.pointer, u.tag))
    named_spared: dict[str, Evidence] = {}
    for capture_tag, against, reason in _CONFLICT_PAIRS:
        capture = view.showing(view.everything, capture_tag)
        spared: list[Evidence] = []
        if capture_tag == GateTag.C2PA_CAPTURE:  # R-11c: a spared contradiction is a capture
            spared = [e for e in view.everything if e.id in view.signed_contradictions]
            by_id = {e.id: e for e in (*capture, *spared)}
            capture = sorted(by_id.values(), key=lambda e: _id_number(e.id))
        if not capture:
            continue
        # B-251: a credit against a held tag gets the hold's reason, not "an AI tag says".
        held = capture_tag in (GateTag.ORIGIN_TRACED, GateTag.TRACED_HOLD)

        def why(tag: GateTag, reason: str = reason, held: bool = held) -> str:
            return _HOLD_REASON if held and tag == GateTag.NEAR_LIMIT_HOLD else reason

        ids = ", ".join(_ids(capture))
        other = [(tag, c) for tag in against if (c := view.showing(view.everything, tag))]
        pair_parts = [
            f"{capture_tag} ({ids}) and {_shown_tags(group)} are shown by the cited evidence; "
            f"{text}"
            for text, group in _by_reason(other, why)
        ]
        uncited_parts = [
            f"{u.tag} in {u.file} at {u.pointer} (not cited) against {capture_tag} ({ids}); "
            f"{why(GateTag(u.tag))}"
            for u in ordered
            if u.tag in against
        ]
        if pair_parts or uncited_parts:
            named_spared.update((e.id, e) for e in spared)
        parts += pair_parts + uncited_parts
    if not parts:
        return False, ""
    # B-249 (ADR-0030 section 14.3): say why a contradiction counts as the capture side.
    parts += [
        f"{e.id} contradicts {e.target} with a signed value outside it, which counts as "
        "C2PA_CAPTURE"
        for e in sorted(named_spared.values(), key=lambda e: _id_number(e.id))
    ]
    return True, "conflict: " + "; ".join(parts) + ", so no verdict is given"


def _shown_tags(group: Sequence[tuple[GateTag, Sequence[Evidence]]]) -> str:
    return ", ".join(f"{tag} ({', '.join(_ids(items))})" for tag, items in group)


def _by_reason(
    shown: Sequence[tuple[GateTag, Sequence[Evidence]]], why: Callable[[GateTag], str]
) -> list[tuple[str, list[tuple[GateTag, Sequence[Evidence]]]]]:
    """The shown tags of one pair grouped by their reason, in the pair's tag order."""
    groups: dict[str, list[tuple[GateTag, Sequence[Evidence]]]] = {}
    for tag, items in shown:
        groups.setdefault(why(tag), []).append((tag, items))
    return list(groups.items())


def _ai_generated(view: _View) -> _Check:
    """8.1 step 2: score(H:ai_generated) >= T and an AI gate on a supporting gate item.

    `C2PA_AI` and `FACTCHECK_AI` (ADR-0030 section 3) decide alone. `META_AI`, `ORIGIN_AI` and
    `WATERMARK_AI` decide when the supporting gate items for `H:ai_generated` that say it is
    AI-generated come from at least two distinct canonical origins, at least one of them outside
    (`domain:`, `account:`, `service:`), as `SUPPORTED` needs two origins (ADR-0029, decided by
    the maintainer on 2026-11-23). Since ADR-0032 Q5 only items that carry an AI tag (`C2PA_AI`,
    `META_AI`, `ORIGIN_AI`, `WATERMARK_AI`, `FACTCHECK_AI`) or are `read` items (whose quote
    passed the quote check) count; a `computed` item without one is no origin. An item's
    `ORIGIN_AI` counts under the page its statement was read from (`_View.ai_origin`,
    ADR-0032 Q4). Two readings of one file (origin `subject`) or of one site stay one origin,
    and an item of origin `agent` counts as no origin. No item whose origin a `NEAR_LIMIT_HOLD`
    removes counts: the canonical origin of an item carrying one (`_View.hold_origin`; for a
    withdrawn item the one the rules derive, ADR-0031 section 1, and when none can be derived
    no item counts), and every origin a hold of the run's latest timelines or of a cited item
    stands for, cited or not, a held row's and its page's (`RunFacts.hold_origins`, ADR-0032
    Q3). Adding a supporting gate item never removes `AI_GENERATED`, except an item carrying
    `NEAR_LIMIT_HOLD`, which removes its origins.
    """
    target = "H:ai_generated"
    items = view.gate_items(target, "supports")
    uses = view.tag_uses(target, "supports", _AI_STRONG_TAGS)
    holding = [
        view.hold_origin(e)
        for e in view.everything
        if GateTag.NEAR_LIMIT_HOLD in view.shown_tags_of(e)
    ]
    held = {view.canon.get(o, o) for o in [*holding, *view.hold_origins] if o is not None}
    # ADR-0032 Q5: an origin says it is AI-generated: an AI tag, or a read item's checked quote.
    saying = [e for e in items if e.kind == "read" or view.tags_of(e) & _AI_TAGS]
    # ADR-0031 section 1: a withdrawn hold whose origin cannot be derived withholds them all.
    counted = (
        []
        if None in holding
        else [
            e
            for e in saying
            if view.origin_of(e) not in held | {"agent"}
            and view.ai_origin(e) not in held | {"agent"}
        ]
    )
    origins = {view.ai_origin(e) for e in counted}
    two_origins = len(origins) >= 2 and any(o.startswith(_OUTSIDE) for o in origins)
    weak = {tag: view.carrying(counted, tag) for tag in _AI_CORROBORATED_TAGS}
    for tag, carriers in weak.items():
        if carriers and two_origins:
            own = {view.ai_origin(e) for e in carriers}
            others = [e for e in counted if view.ai_origin(e) not in own]
            uses.append(view.use(target, tag, carriers, others))
    missing: list[str] = []
    if not uses:
        text = (
            "missing: AI_GENERATED needs a supporting gate item (computed or read, strength at "
            "least 1.5) for H:ai_generated carrying C2PA_AI or FACTCHECK_AI, or carrying META_AI, "
            "ORIGIN_AI or WATERMARK_AI and a second origin that says it is AI-generated: "
            "supporting gate items from two distinct canonical origins, at least one of them "
            "outside (domain:, account: or service:), each carrying an AI tag or a read item "
            "with a checked quote"
        )
        shown = [f"{tag} on {', '.join(_ids(c))}" for tag, c in weak.items() if c]
        if shown:
            text += (
                f" ({'; '.join(shown)}; the items that say it is AI-generated have "
                f"{_plural(sorted(origins), 'as their only origin', 'as their origins')})"
            )
        silent = [e for e in items if e not in saying]
        if shown and silent:
            text += (
                f"; {_plural(_ids(silent), 'carries', 'carry')} no AI tag and "
                f"{'is' if len(silent) == 1 else 'are'} no such origin"
            )
        if held:
            text += (
                f"; {_plural(sorted(held), 'supplies', 'supply')} no origin (an item or a "
                "timeline row carrying NEAR_LIMIT_HOLD)"
            )
        if None in holding:
            text += (
                "; no origin counts: a withdrawn item carrying NEAR_LIMIT_HOLD has no origin "
                "the rules can derive (ADR-0031 section 1)"
            )
        missing.append(text)
    if view.ratio(target) < _TEN:
        missing.append(_below("AI_GENERATED", view, target))
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _manipulated(view: _View) -> _Check:
    """8.1 step 3: score(H:manipulated) >= T and LOCAL_EDIT, C2PA_AI_EDIT (ADR-0017 section 4)
    or FACTCHECK_EDIT (ADR-0030 section 3) on a supporting gate item."""
    target = "H:manipulated"
    uses = view.tag_uses(target, "supports", _EDIT_TAGS)
    missing: list[str] = []
    if not uses:
        missing.append(
            "missing: MANIPULATED needs a supporting gate item (computed or read, strength at "
            "least 1.5) for H:manipulated carrying LOCAL_EDIT, C2PA_AI_EDIT or FACTCHECK_EDIT"
        )
    if view.ratio(target) < _TEN:
        missing.append(_below("MANIPULATED", view, target))
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _authentic_capture(view: _View) -> _Check:
    """8.1 step 4: score(H:authentic) >= T, C2PA_CAPTURE or ORIGIN_TRACED on a supporting gate
    item, and both other hypotheses below T, counting their supporting evidence only (ADR-0025
    amendment A4: a contradiction never lifts the doubt). Missing texts name `AUTHENTIC`, the
    verdict this status leads to."""
    target = "H:authentic"
    uses = view.tag_uses(target, "supports", _AUTH_TAGS)
    missing: list[str] = []
    if not uses:
        missing.append(
            "missing: AUTHENTIC needs a supporting gate item (computed or read, strength at least "
            "1.5) for H:authentic carrying C2PA_CAPTURE or ORIGIN_TRACED"
        )
        fallback = [e for e in view.gate_items(target, "supports") if e.id in view.no_exiftool]
        if view.showing(fallback, GateTag.C2PA_CAPTURE):
            missing.append("missing: AUTHENTIC needs a C2PA_CAPTURE read with exiftool")
    if view.ratio(target) < _TEN:
        missing.append(_below("AUTHENTIC", view, target))
    for other in ("H:manipulated", "H:ai_generated"):
        if view.ratio(other) >= _TEN:
            missing.append(
                f"missing: AUTHENTIC needs score({other}) < {_T_TEXT} (likelihood ratio < 10); "
                + _is_text(view, other)
            )
        elif view.support.get(other, Fraction(1)) >= _TEN:
            missing.append(
                f"missing: AUTHENTIC needs the evidence supporting {other} below {_T_TEXT} "
                "(likelihood ratio < 10), whatever contradicts it (ADR-0025 amendment A4); "
                f"its supporting evidence alone has ratio "
                f"{_ratio_text(view.support[other])}"
            )
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _contra_tags(claim: Claim) -> tuple[GateTag, ...]:
    """The tags that can contradict `claim` (8.2): FACTCHECK_MATCH only for a time, place or
    event claim."""
    if claim.kind in _FACTCHECK_CLAIM_KINDS:
        return _CONTRA_TAGS
    return tuple(t for t in _CONTRA_TAGS if t != GateTag.FACTCHECK_MATCH)


def _contradicted(view: _View, claim: Claim) -> _Check:
    """8.2: score(C) <= -T and EARLIER_COPY, CONTEXT_CONTRA or (for a time, place or event
    claim) FACTCHECK_MATCH on a contradicting gate item for C."""
    tags = _contra_tags(claim)
    uses = view.tag_uses(claim.id, "contradicts", tags)
    missing: list[str] = []
    if not uses:
        missing.append(
            "missing: OUT_OF_CONTEXT needs a contradicting gate item (computed or read, strength "
            f"at least 1.5) with {_or_list(tags)} for claim {claim.id}"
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
            "supporting gate items (computed or read, strength at least 1.5) from two distinct "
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

    The items that satisfy a `META_AI`, `ORIGIN_AI` or `WATERMARK_AI` gate include its
    corroborating items, the supporting gate items of the other counted origins (8.1 step 2,
    ADR-0029).
    """
    ids = {i for use in uses for i in (*use.evidence_ids, *use.corroborated_by)}
    origins = view.origins(e for e in view.evidence if e.id in ids)
    wide = len(origins) >= 2 or any(use.tag in _C2PA_TAGS for use in uses)
    strong = ratio >= _HUNDRED or ratio <= 1 / _HUNDRED  # |score| >= 2T, exactly
    return "high" if wide and strong else "medium"


def _tag_notes(found: Iterable[TagNote], checks: Iterable[_Check]) -> list[str]:
    """`<tag> (E<n>): <text>` for each `CONTEXT_CONTRA` or `FACTCHECK_MATCH` that decides a
    claim status, or `FACTCHECK_AI` or `FACTCHECK_EDIT` that decides `AI_GENERATED` or
    `MANIPULATED` (deciding or secondary), in evidence order: what the contradiction rests on."""
    used = {(eid, use.tag) for check in checks if check.holds for use in check.uses
            for eid in use.evidence_ids}  # fmt: skip
    chosen = sorted(
        (n for n in set(found) if (n.evidence_id, n.tag) in used),
        key=lambda n: (_id_number(n.evidence_id), n.tag),
    )
    return [f"{n.tag} ({n.evidence_id}): {n.text}" for n in chosen]


def _not_counted(view: _View) -> list[str]:
    """`not counted:` notes for tags that cannot satisfy a gate where they are (section 8.0):
    on a weak kind, below strength 1.5 (`GATE_FLOOR`), for a target not on the board, at a
    target or direction where the tag decides nothing, or (`ORIGIN_TRACED`, `ORIGIN_AI`,
    `LOCAL_EDIT`) from a timeline that does not cover every fetch output of the run (B-099).

    Items with the same tag, target, direction and reason share one note. NEAR_DUP gets none:
    no gate uses it anywhere (it feeds the predicates of other tags).
    """
    groups: dict[str, list[str]] = {}
    for item in view.evidence:
        for tag in sorted(view.shown_tags_of(item)):
            place = _GATE_PLACES.get(tag)
            if place is None:
                continue
            where = f"{tag} for {item.target} ({item.direction})"
            counts = _counts_at(tag, item, view.claims)
            if item.kind not in GATE_KINDS:
                conflict = (
                    " (it still counts for the conflict check)" if tag in _CONFLICT_TAGS else ""
                )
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
            elif counts and item.strength < GATE_FLOOR:
                extra = " (it still counts for the conflict check)" if tag in _CONFLICT_TAGS else ""
                weight = (
                    "adds no weight"
                    if item.strength == 1.0
                    else f"is below the gate floor {GATE_FLOOR:g}"
                )
                reason = (
                    f"{where} at strength {item.strength:g}, which {weight} and counts for no "
                    f"gate{extra}"
                )
            elif not counts:
                extra = " (it still counts for the conflict check)" if tag in _CONFLICT_TAGS else ""
                reason = f"{where}; {tag} counts only on items {place}{extra}"
            elif tag == GateTag.C2PA_CAPTURE and item.id in view.no_exiftool:  # ADR-0028 Q2
                reason = (
                    f"{where} from {item.file}, an intake record read without exiftool (it "
                    "still counts for the conflict check); install exiftool and run intake.py "
                    "again"
                )
            elif tag not in view.tags_of(item):  # B-099: a partial timeline
                extra = " (it still counts for the conflict check)" if tag in _CONFLICT_TAGS else ""
                reason = (
                    f"{where} from {item.file}, a timeline that does not cover every fetch output "
                    f"of the run{extra}; run match.py (without --fetch) and firstseen.py again"
                )
            else:
                continue
            groups.setdefault(reason, []).append(item.id)
    return [
        f"not counted: {_plural(ids, 'carries', 'carry')} {reason}"
        for reason, ids in groups.items()
    ]


def _or_list(tags: Sequence[GateTag]) -> str:
    names = [str(t) for t in tags]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def _counts_at(tag: GateTag, item: Evidence, claims: Mapping[str, Claim]) -> bool:
    """Whether `tag` on a gate item for `item.target` in `item.direction` can satisfy a gate."""
    target, direction = item.target, item.direction
    if direction == "contradicts":
        claim = claims.get(target)
        return claim is not None and tag in _contra_tags(claim)
    if target == "H:ai_generated":
        return tag in (*_AI_STRONG_TAGS, *_AI_CORROBORATED_TAGS)
    if target == "H:manipulated":
        return tag in _EDIT_TAGS
    if target == "H:authentic":
        return tag in _AUTH_TAGS
    claim = claims.get(target)
    return claim is not None and tag == GateTag.C2PA_CAPTURE and claim.kind in _C2PA_CLAIM_KINDS


def _utc(value: str) -> datetime:
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _earlier_copies_shown(view: _View, copies: Iterable[TimelineCopy]) -> list[str]:
    """B-100 (ADR-0023 section 3.8, amended in M4-13): for each time claim with a value, a
    `missing:` note that withholds `AUTHENTIC` naming the earliest copy of a cited timeline
    archived more than 24 hours before the claim's `start` (`EARLIER_COPY`'s margin), or, when
    there is none, the first copy whose archive lookup failed (its date could be such a copy:
    a failed lookup is not "no capture", ADR-0018); empty when neither is. Whether any item
    cites that copy does not matter: the cited timeline shows it."""
    notes: list[str] = []
    dated = sorted(
        (c for c in copies if c.archived_at is not None),
        key=lambda c: (c.archived_at or "", c.file, int(c.candidate[1:])),
    )
    failed = sorted(
        (c for c in copies if c.archived_at is None),
        key=lambda c: (c.file, int(c.candidate[1:])),
    )
    for claim in view.claims.values():
        if claim.kind != "time" or not isinstance(claim.value, TimeValue):
            continue
        start = claim.value.start
        # Written as a difference: `start - 24 h` overflows for a claim in year 1.
        older = next(
            (c for c in dated if start - _utc(c.archived_at or "") > EARLIER_COPY_MARGIN), None
        )
        if older is not None:
            notes.append(
                "missing: AUTHENTIC needs no cited timeline showing a copy archived more than 24 "
                f"hours before a time claim: the cited timeline {older.file} shows candidate "
                f"{older.candidate} archived {older.archived_at}, before {claim.id}; cite it "
                f"against {claim.id}"
            )
        elif failed:
            first = failed[0]
            notes.append(
                "missing: AUTHENTIC needs every archive lookup of a cited timeline answered while "
                f"a time claim has a value: the lookup of candidate {first.candidate} in the "
                f"cited timeline {first.file} failed, so it may be a copy archived before "
                f"{claim.id}; run firstseen.py again and cite the new record"
            )
    return notes


def _untimed_copies_shown(copies: Iterable[UntimedCopy]) -> list[str]:
    """ADR-0032 Q6: a `missing:` note that withholds `AUTHENTIC` for each match record of the
    run holding a copy no recorded timeline covers (`UntimedCopy`, one per file, its first
    uncovered candidate). A copy nobody dated may be older than the capture (the timeline of
    step 5 is how the run finds out). `OUT_OF_CONTEXT` and `AI_GENERATED` do not need it."""
    first: dict[str, UntimedCopy] = {}
    for copy in sorted(copies, key=lambda c: (c.file, c.readable, c.candidate[1:].zfill(9))):
        first.setdefault(copy.file, copy)
    return [
        "missing: AUTHENTIC needs a recorded timeline of every copy the run matched: "
        + (
            f"{c.file} candidate {c.candidate} has none; run firstseen.py on {c.file}"
            if c.readable
            else f"{c.file} cannot be read as recorded, so its copies are unknown; start a new run"
        )
        for c in first.values()
    ]


def _ai_edits_shown(view: _View, uncited: Sequence[UncitedTag]) -> list[str]:
    """ADR-0028 Q3 (b) 3: a `missing:` note that withholds `AUTHENTIC` for every place a
    `C2PA_AI_EDIT` shows: a cited item of any kind, target, direction or strength, or an intake
    record of the run that no item cites (`UncitedTag`). A subject of several files is one
    picture or video: a signed AI edit of any of them is no unaltered capture. `MANIPULATED`
    still needs a cited gate item (8.1 step 3). A verdict-time board check like B-100: it adds
    no evidence and only lowers a verdict."""
    shown = [
        f"{e.file} ({e.id})"
        for e in view.everything
        if GateTag.C2PA_AI_EDIT in view.shown_tags_of(e)
    ]
    shown.extend(
        f"{u.file} at {u.pointer} (not cited)"
        for u in sorted(uncited, key=lambda u: (u.file, u.pointer))
        if u.tag == GateTag.C2PA_AI_EDIT
    )
    return [
        f"missing: AUTHENTIC needs no subject file with a signed AI edit: {where} shows "
        "C2PA_AI_EDIT"
        for where in shown
    ]


def _missing(
    view: _View,
    conflict: bool,
    errors: Sequence[str],
    ai: _Check,
    manipulated: _Check,
    authentic: _Check,
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
    earlier: Sequence[str] = (),
) -> list[str]:
    """`missing:` notes for an `UNVERIFIED` verdict: what the closest verdicts lack.

    Each verdict other than `UNVERIFIED` has a relevant score: score(H:ai_generated),
    score(H:manipulated), the most negative claim score negated (`OUT_OF_CONTEXT`), and the
    lowest of score(H:authentic) and the scores of the time, place and event claims
    (`AUTHENTIC`). The verdicts with the highest relevant score (all of them on a tie) report
    every condition they miss, in precedence order. Predicate errors (`errors`, the items, and
    the uncited timeline files, whose gate tags are unknown), a conflict, and a board without a
    time, place or event claim, are always reported as missing. `earlier` are the B-100 notes
    (`_earlier_copies_shown`), part of what `AUTHENTIC` misses. The list is never empty.
    """
    notes: list[str] = []
    if errors:
        notes.append(
            "missing: every verdict needs the predicate errors fixed: the gate tags of "
            f"{', '.join(errors)} are unknown (see the PREDICATE_ERROR warnings of board.py check)"
        )
    if conflict:
        notes.append(
            "missing: every verdict needs the conflict resolved: C2PA_CAPTURE and ORIGIN_TRACED "
            "cannot hold together with C2PA_AI, ORIGIN_AI, META_AI, WATERMARK_AI or "
            "FACTCHECK_AI, nor C2PA_CAPTURE with LOCAL_EDIT or FACTCHECK_EDIT; check which "
            "cited file is wrong"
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
    authentic_missing = [*authentic.missing, *earlier]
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


_STATUS_OF = {"H:ai_generated": "AI_GENERATED", "H:manipulated": "MANIPULATED",
              "H:authentic": "AUTHENTIC"}  # fmt: skip


def _needs(texts: Iterable[str]) -> list[str]:
    """The conditions of `missing:` texts (`missing: <status> needs <condition>`)."""
    return [t.partition(" needs ")[2] for t in texts]


def _cited_text(view: _View, target: str) -> str:
    """The items citing `target`, grouped by direction, kind, their own origin and the counted
    one where it differs (in that order, so the text does not depend on how the items are
    numbered; M10-05: an item merged with another site's is not shown as that site's)."""
    groups: dict[tuple[str, ...], list[Evidence]] = {}
    for e in view.evidence:
        if e.target == target:
            counted = view.origin_of(e)
            merged = (f"counted as {counted}",) if counted != e.origin else ()
            groups.setdefault((e.direction, e.kind, e.origin, *merged), []).append(e)
    if not groups:
        return "no evidence cites it"
    shown = "; ".join(f"{', '.join(_ids(items))} ({', '.join(key)})"
                      for key, items in sorted(groups.items()))  # fmt: skip
    return f"cited by {shown}"


def _open_notes(
    view: _View,
    claims: Sequence[Claim],
    statuses: Mapping[str, ClaimStatus],
    checks: Mapping[str, _Check],
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
) -> list[str]:
    """`open:` notes for every verdict (8.3, ADR-0029, decided by the maintainer on 2026-11-23).

    One per `time`, `place` or `event` claim whose status is `UNVERIFIED`: what `SUPPORTED`
    and what `CONTRADICTED` need, and the items that cite the claim; then one per hypothesis
    whose score is at or beyond T while its status does not hold: the condition it misses. A
    note says what would decide a question the verdict left open; it decides nothing, and no
    verdict, status, score or gate depends on it.
    """
    notes: list[str] = []
    for claim in claims:
        if claim.kind not in _AUTHENTIC_CLAIM_KINDS or statuses[claim.id] != "UNVERIFIED":
            continue
        for_it = "; ".join(supported[claim.id].missing) or "nothing more"
        against = "; ".join(_needs(contradicted[claim.id].missing))
        notes.append(
            f"open: {claim.id} ({claim.kind}) is UNVERIFIED: SUPPORTED needs {for_it}; "
            f"CONTRADICTED needs {against or 'nothing more'}; {_cited_text(view, claim.id)}"
        )
    for target, status in _STATUS_OF.items():
        check = checks[target]
        if check.holds or view.ratio(target) < _TEN:
            continue
        needs = "; ".join(_needs(check.missing))
        notes.append(
            f"open: {target} reaches the threshold ({_is_text(view, target)}) but {status} "
            f"needs {needs}"
        )
    return notes


def describe_run_error(error: TimelineError) -> str:
    """What a run error names: a latest output of the run, or a subject file no latest intake
    output measures (ADR-0028 Q3 (b) 1)."""
    if error.file.casefold().startswith("input/"):
        return "a subject file no latest irr.intake/1 output measures"
    return f"a latest {error.output_schema} output of the run, cited or not"


def _finding(target: str, status: str, uses: Iterable[GateUse]) -> str:
    return f"{target} {status} by {_uses_text(uses)}"


def board_view(
    board: Board,
    tags: Mapping[str, frozenset[GateTag]],
    facts: RunFacts = RunFacts(),  # noqa: B008
    contra: Mapping[str, str] | None = None,
) -> _View:
    """The board as section 8 (and section 11) reads it (`_View`): items by ID number, the
    recomputed tags less the outage holds a later timeline answered, canonical origins (`contra`
    for contradicting items in claims mode, `counted_origin`), scores and exact ratios, and the
    run facts. Pure."""
    target_scores = score_targets(board, contra)
    claims = sorted(board.claims, key=lambda c: _id_number(c.id))
    # ADR-0032 Q7 (b'): an outage hold a later timeline answered is not read on a citing item.
    lifted = {(u.file, u.pointer, u.tag) for u in facts.lifted_holds}
    return _View(
        evidence=tuple(sorted(active_evidence(board), key=lambda e: _id_number(e.id))),
        tags={
            e.id: frozenset(
                t for t in tags.get(e.id, frozenset()) if (e.file, e.pointer or "", t) not in lifted
            )
            for e in board.evidence
        },
        canon=canonical_origins(board),
        scores={t: s.score for t, s in target_scores.items()},
        ratios=likelihood_ratios(board, contra),
        claims={c.id: c for c in claims},
        partial=facts.partial_timelines,
        support=supporting_ratios(board),
        no_exiftool=facts.no_exiftool,
        everything=tuple(sorted(board.evidence, key=lambda e: _id_number(e.id))),
        signed_contradictions=facts.signed_contradictions,
        withdrawn_origins=dict(facts.withdrawn_origins),
        hold_origins=facts.hold_origins,
        ai_origins=dict(facts.ai_origins),
        mode=board.mode,
        contra_canon=contra,
    )


def derive_verdict(
    board: Board,
    tags: Mapping[str, frozenset[GateTag]],
    predicate_errors: frozenset[str] = frozenset(),
    facts: RunFacts = RunFacts(),  # noqa: B008 - frozen, never mutated
) -> VerdictReport:
    """Derive integrity, claim statuses, verdict, confidence and justification (section 8).

    `tags` maps evidence IDs to their gate tags recomputed from the cited files
    (`board_gates.evaluate_gates`); an item missing from it has no tags, and the tags stored
    on the board are ignored, so stale or hand-written tags decide nothing. `predicate_errors`
    names the items whose tags are unknown because a predicate failed on them
    (`CheckResult.predicate_errors`): while one is on the board the verdict is `UNVERIFIED`
    with confidence `none` (8.3 step 0, ADR-0012); integrity and claim statuses are still
    derived from the computed tags, and what they would decide is a secondary finding. IDs not
    on the board are ignored, in both arguments. Thresholds compare the exact
    `likelihood_ratios` (score >= T is a ratio >= 10); the reported scores come from
    `score_targets`. A gate counts only on gate items (section 8.0); the conflict check
    considers every item. A withdrawn item (ADR-0030 section 8) adds no score, satisfies no
    gate and is no origin or corroboration; its tags still count in the conflict check (and as
    `NEAR_LIMIT_HOLD` or a shown `C2PA_AI_EDIT`), a predicate error on it still holds the
    verdict, and a timeline it cites still withholds `AUTHENTIC` (`facts`). The function
    performs no I/O, does not check cited files
    (`board.py check` does, and a verdict of a board with violations means nothing) and gives
    the same report for the same board, tags and errors, whatever the order of the board's
    lists.

    `facts` are the run facts `check` computed (`CheckResult.run_facts`, ADR-0023 section 3):
    the `ORIGIN_TRACED`, `ORIGIN_AI` and `LOCAL_EDIT` of an item in `facts.partial_timelines`
    count for the conflict check only, with a `not counted:` note (B-099); and step 5
    (`AUTHENTIC`) is withheld while a copy in `facts.timeline_copies` was archived more than 24
    hours before the `start` of a time claim with a value, or (with such a claim) its archive
    lookup failed: the verdict is `UNVERIFIED`, the integrity status a secondary finding, and a
    `missing:` note names the record, the candidate and the claim (B-100). The conflict-side
    tags in `facts.uncited_tags` (every latest timeline of the run, cited or not; ADR-0025
    section 7, B-183) count in the conflict check as if cited, with a note naming their file and
    pointer, and nowhere else; a timeline in `facts.timeline_errors` is a predicate error
    (step 0). All of them only remove or lower a verdict.
    """
    if board.mode == "claims":
        # EVIDENCE-RULES section 11 (ADR-0036 section 3); imported here, as it builds on this
        # module.
        from irr_common.board_rules_claims import derive_claims_verdict

        return derive_claims_verdict(board, tags, predicate_errors, facts)
    claims = sorted(board.claims, key=lambda c: _id_number(c.id))
    view = board_view(board, tags, facts)
    conflict, conflict_note = _conflict(view, facts.uncited_tags)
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
    earlier = [
        *_earlier_copies_shown(view, facts.timeline_copies),
        *_ai_edits_shown(view, facts.uncited_tags),
        *_untimed_copies_shown(facts.untimed_copies),
    ]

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
        and not earlier  # B-100 and ADR-0028 Q3: an older copy, or a subject file's AI edit
    ):
        verdict = "AUTHENTIC"
        deciding = list(authentic.uses)
        for claim in required:
            deciding.extend(supported[claim.id].uses)
        # Every part must hold: the deciding score is the weakest of them.
        ratio = min([view.ratio("H:authentic"), *(view.ratio(c.id) for c in required)])
        confidence = _confidence(view, deciding, ratio)

    # 8.3 step 0: a predicate error leaves some tags unknown, so no verdict holds (ADR-0012);
    # so does a latest timeline of the run whose tags are unknown (ADR-0025 section 7).
    errors = sorted(predicate_errors & {e.id for e in board.evidence}, key=_id_number)
    timeline_errors = sorted(set(facts.timeline_errors), key=lambda t: (t.file, t.reason))
    unknown = [*errors, *sorted({t.file for t in timeline_errors})]
    held: list[str] = []
    if unknown and verdict != "UNVERIFIED":
        held.append(
            f"the computed tags alone give {verdict} ({confidence} confidence) by "
            f"{_uses_text(deciding)}; the gate tags of {', '.join(unknown)} are unknown"
        )
        verdict, confidence, deciding = "UNVERIFIED", "none", []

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
    secondary.extend(held)

    notes: list[str] = [conflict_note] if conflict else []
    by_id = {e.id: e for e in board.evidence}
    for eid in errors:
        item = by_id[eid]
        notes.append(
            f"predicate error: {eid} ({item.file}): gate tags unknown "
            f"({item.cited_schema or 'no schema'}); the verdict is UNVERIFIED until the error is "
            "fixed"
        )
    notes.extend(
        f"predicate error: {t.file} ({describe_run_error(t)}): "
        f"{t.reason}; its conflict tags are unknown, so the verdict is UNVERIFIED until the "
        "error is fixed"
        for t in timeline_errors
    )
    notes.extend(_tag_notes(facts.tag_notes, [*contradicted.values(), ai, manipulated]))
    notes.extend(_not_counted(view))
    if verdict == "UNVERIFIED":
        notes.extend(
            _missing(
                view,
                conflict,
                unknown,
                ai,
                manipulated,
                authentic,
                contradicted,
                supported,
                earlier,
            )
        )
    checks = {"H:ai_generated": ai, "H:manipulated": manipulated, "H:authentic": authentic}
    notes.extend(_open_notes(view, claims, statuses, checks, contradicted, supported))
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
