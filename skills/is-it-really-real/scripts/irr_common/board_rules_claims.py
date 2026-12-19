"""Claim statuses and the verdict of a claims-mode board (EVIDENCE-RULES section 11, ADR-0036).

A claims board checks the claims of a text (a post, an article): it has no integrity
hypotheses, and its verdict is `SUPPORTED`, `CONTRADICTED` or `UNVERIFIED`. Scores, groups, kind
caps, gate items (8.0) and canonical origins are those of media mode (`board_rules`); only the
gates differ (ADR-0036 section 5):

- `CONTRADICTED`: score <= -T and either a contradicting gate item carrying `FACTCHECK_RATED`,
  or contradicting gate items carrying `SOURCE_QUOTED` or `FACTCHECK_RATED` from at least two
  canonical origins;
- `SUPPORTED`: score >= T and supporting gate items carrying `SOURCE_QUOTED` or
  `FACTCHECK_RATED` from at least two canonical origins;
- otherwise `UNVERIFIED`.

Origins count as in media mode (`board_rules.counted_origin`, EVIDENCE-RULES section 5): merges
apply to supporting items only, so a merge never weakens a contradiction. The origin rules of
ADR-0036 section 4 (network lists, the input's own source, near-identical page text) come with
M9-05 and M9-06. Media-mode tags on a claims-mode item decide nothing and are listed as
`not counted: media-mode tag`. Every function is pure, like `board_rules`.
"""

from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction

from irr_common.board_model import (
    CLAIMS_GATE_TAGS,
    GATE_FLOOR,
    Board,
    Claim,
    Evidence,
    GateTag,
)
from irr_common.board_rules import (
    _HUNDRED,
    _T_TEXT,
    _TEN,
    GATE_KINDS,
    ClaimStatus,
    ClaimsVerdict,
    Confidence,
    GateUse,
    RunFacts,
    VerdictReport,
    _Check,
    _cited_text,
    _id_number,
    _is_text,
    _needs,
    _uses_text,
    _View,
    board_view,
    describe_run_error,
)

__all__ = ["derive_claims_verdict"]

# The claims-mode gate tags in the order notes name them.
_GATE_TAGS: tuple[GateTag, ...] = (GateTag.SOURCE_QUOTED, GateTag.FACTCHECK_RATED)
_GATE_ITEM = "gate item (computed or read, strength at least 1.5)"


def _gate_origins(view: _View, items: Iterable[Evidence]) -> list[str]:
    """The counted origins of `items` (section 5: merges for supporting items only)."""
    return view.origins(items)


def _carrying_any(view: _View, items: Iterable[Evidence]) -> list[Evidence]:
    """The items whose tags include a claims-mode gate tag."""
    return [e for e in items if view.tags_of(e) & CLAIMS_GATE_TAGS]


def _contradicted(view: _View, claim: Claim) -> _Check:
    """11.6: score(C) <= -T and a contradicting gate item with `FACTCHECK_RATED`, or contradicting
    gate items with `SOURCE_QUOTED` or `FACTCHECK_RATED` from two canonical origins."""
    items = view.gate_items(claim.id, "contradicts")
    rated = view.carrying(items, GateTag.FACTCHECK_RATED)
    origins = _gate_origins(view, _carrying_any(view, items))
    missing: list[str] = []
    if not rated and len(origins) < 2:
        missing.append(
            f"missing: CONTRADICTED needs a contradicting {_GATE_ITEM} carrying FACTCHECK_RATED, "
            "or contradicting gate items carrying SOURCE_QUOTED or FACTCHECK_RATED from two "
            f"distinct canonical origins (it has {len(origins)}), for claim {claim.id}"
        )
    if view.ratio(claim.id) > 1 / _TEN:
        missing.append(
            f"missing: CONTRADICTED needs score({claim.id}) <= -{_T_TEXT} "
            f"(likelihood ratio <= 1/10); {_is_text(view, claim.id)}"
        )
    uses = view.tag_uses(claim.id, "contradicts", _GATE_TAGS) if not missing else []
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _supported(view: _View, claim: Claim) -> _Check:
    """11.6: score(C) >= T and supporting gate items with `SOURCE_QUOTED` or `FACTCHECK_RATED`
    from two canonical origins. Missing texts are fragments, as in media mode."""
    items = view.gate_items(claim.id, "supports")
    origins = _gate_origins(view, _carrying_any(view, items))
    missing: list[str] = []
    if view.ratio(claim.id) < _TEN:
        missing.append(
            f"score({claim.id}) >= {_T_TEXT}, likelihood ratio >= 10 ({_is_text(view, claim.id)})"
        )
    if len(origins) < 2:
        missing.append(
            f"supporting gate items (computed or read, strength at least 1.5) carrying "
            f"SOURCE_QUOTED or FACTCHECK_RATED from two distinct canonical origins (it has "
            f"{len(origins)})"
        )
    uses = view.tag_uses(claim.id, "supports", _GATE_TAGS) if not missing else []
    return _Check(holds=not missing, uses=tuple(uses), missing=tuple(missing))


def _confidence(view: _View, uses: Sequence[GateUse], ratio: Fraction) -> Confidence:
    """8.4 in claims mode: `high` when the gate items of `uses` come from two canonical origins
    and the deciding likelihood ratio is at least 100 or at most 1/100, else `medium`."""
    ids = {i for use in uses for i in use.evidence_ids}
    origins = _gate_origins(view, (e for e in view.evidence if e.id in ids))
    strong = ratio >= _HUNDRED or ratio <= 1 / _HUNDRED
    return "high" if len(origins) >= 2 and strong else "medium"


def _not_counted(view: _View) -> list[str]:
    """`not counted:` notes (8.0, 11.5): a media-mode tag on any item (it decides nothing on a
    claims board), and a claims-mode tag on an item that is not a gate item (a weak kind, a
    strength below 1.5, a target that is not a claim of the board). Items with the same text
    share one note."""
    groups: dict[str, list[str]] = {}
    for item in view.evidence:
        for tag in sorted(view.shown_tags_of(item)):
            where = f"{tag} for {item.target} ({item.direction})"
            if tag not in CLAIMS_GATE_TAGS:
                if tag == GateTag.NEAR_DUP:
                    continue  # it decides no status in either mode (as in media mode)
                key = (
                    f"media-mode tag: {{ids}} {{verb}} {where}, which decides nothing in "
                    "claims mode"
                )
            elif item.kind not in GATE_KINDS:
                key = (
                    f"{{ids}} {{verb}} {where} as {item.kind} evidence, which counts for no gate; "
                    "cite the file as computed or read evidence"
                )
            elif item.target not in view.claims:
                key = f"{{ids}} {{verb}} {where}, which is not a claim on the board"
            elif item.strength < GATE_FLOOR:
                weight = (
                    "adds no weight"
                    if item.strength == 1.0
                    else f"is below the gate floor {GATE_FLOOR:g}"
                )
                key = f"{{ids}} {{verb}} {where} at strength {item.strength:g}, which {weight}"
            else:
                continue
            groups.setdefault(key, []).append(item.id)
    notes: list[str] = []
    for key, ids in groups.items():
        ordered = sorted(set(ids), key=_id_number)
        verb = "carries" if len(ordered) == 1 else "carry"
        notes.append("not counted: " + key.format(ids=", ".join(ordered), verb=verb))
    return notes


def _missing(
    view: _View,
    claims: Sequence[Claim],
    errors: Sequence[str],
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
) -> list[str]:
    """`missing:` notes of an `UNVERIFIED` verdict: predicate errors first; with no claim,
    `missing: no claim`; otherwise what the closer of `CONTRADICTED` (the claim nearest to
    -T) and `SUPPORTED` (the weakest claim) lacks, both on a tie."""
    notes: list[str] = []
    if errors:
        notes.append(
            "missing: every verdict needs the predicate errors fixed: the gate tags of "
            f"{', '.join(errors)} are unknown (see the PREDICATE_ERROR warnings of board.py check)"
        )
    if not claims:
        notes.append(
            "missing: no claim: SUPPORTED and CONTRADICTED need at least one claim; turn the "
            "input's statements into claims (board.py claim add --span)"
        )
        return notes
    against = max(1 / view.ratio(c.id) for c in claims)
    weakest = min(view.ratio(c.id) for c in claims)
    contra_notes = [
        text
        for c in claims
        if 1 / view.ratio(c.id) == against
        for text in contradicted[c.id].missing
    ]
    support_notes = [
        f"missing: SUPPORTED needs claim {c.id} ({c.kind}) SUPPORTED: "
        + "; ".join(supported[c.id].missing)
        for c in claims
        if supported[c.id].missing
    ]
    if against >= weakest:
        notes.extend(contra_notes)
    if weakest >= against:
        notes.extend(support_notes)
    if not notes:  # pragma: no cover - an UNVERIFIED verdict always misses a condition
        notes.append("missing: no verdict's conditions are met")
    return notes


def _open_notes(
    view: _View,
    claims: Sequence[Claim],
    statuses: Mapping[str, ClaimStatus],
    contradicted: Mapping[str, _Check],
    supported: Mapping[str, _Check],
) -> list[str]:
    """`open:` notes (ADR-0029) for every claim left `UNVERIFIED`, of any kind (ADR-0036
    section 3): what `SUPPORTED` and `CONTRADICTED` need, and the items that cite it. They
    decide nothing."""
    notes: list[str] = []
    for claim in claims:
        if statuses[claim.id] != "UNVERIFIED":
            continue
        for_it = "; ".join(supported[claim.id].missing) or "nothing more"
        against = "; ".join(_needs(contradicted[claim.id].missing)) or "nothing more"
        notes.append(
            f"open: {claim.id} ({claim.kind}) is UNVERIFIED: SUPPORTED needs {for_it}; "
            f"CONTRADICTED needs {against}; {_cited_text(view, claim.id)}"
        )
    return notes


def derive_claims_verdict(
    board: Board,
    tags: Mapping[str, frozenset[GateTag]],
    predicate_errors: frozenset[str] = frozenset(),
    facts: RunFacts = RunFacts(),  # noqa: B008 - frozen, never mutated
) -> VerdictReport:
    """Claim statuses, verdict and confidence of a claims-mode board (EVIDENCE-RULES section
    11), with the same inputs as `board_rules.derive_verdict`, which calls it for a claims board.

    Step 0 of 8.3 first: while an item's tags are unknown (`predicate_errors`, or a run error
    in `facts`) the verdict is `UNVERIFIED` with confidence `none`, and what the computed tags
    alone would give is a secondary finding. Then `CONTRADICTED` if any claim is; `SUPPORTED`
    if there is at least one claim and every claim is; else `UNVERIFIED`. Confidence (8.4): for
    `CONTRADICTED` from the contradicted claim with the largest magnitude, for `SUPPORTED` from
    the weakest supported claim. The report's `integrity` is None. A verdict says the cited
    evidence meets the rules for every claim (or contradicts one), not that the text as a whole
    is true or false, nor anything about its author.
    """
    view = board_view(board, tags, facts)
    claims = sorted(board.claims, key=lambda c: _id_number(c.id))
    contradicted = {c.id: _contradicted(view, c) for c in claims}
    supported = {c.id: _supported(view, c) for c in claims}
    statuses: dict[str, ClaimStatus] = {}
    for claim in claims:
        if contradicted[claim.id].holds:
            statuses[claim.id] = "CONTRADICTED"
        elif supported[claim.id].holds:
            statuses[claim.id] = "SUPPORTED"
        else:
            statuses[claim.id] = "UNVERIFIED"
    contradicted_ids = [c.id for c in claims if statuses[c.id] == "CONTRADICTED"]

    verdict: ClaimsVerdict = "UNVERIFIED"
    confidence: Confidence = "none"
    deciding: list[GateUse] = []
    if contradicted_ids:
        verdict = "CONTRADICTED"
        for cid in contradicted_ids:
            deciding.extend(contradicted[cid].uses)
        largest = min(view.ratio(cid) for cid in contradicted_ids)
        levels = [
            _confidence(view, contradicted[cid].uses, largest)
            for cid in contradicted_ids
            if view.ratio(cid) == largest
        ]
        confidence = "high" if "high" in levels else "medium"
    elif claims and all(statuses[c.id] == "SUPPORTED" for c in claims):
        verdict = "SUPPORTED"
        for claim in claims:
            deciding.extend(supported[claim.id].uses)
        weakest = min(view.ratio(c.id) for c in claims)
        levels = [
            _confidence(view, supported[c.id].uses, weakest)
            for c in claims
            if view.ratio(c.id) == weakest
        ]
        confidence = "medium" if "medium" in levels else "high"

    errors = sorted(predicate_errors & {e.id for e in board.evidence}, key=_id_number)
    run_errors = sorted(set(facts.timeline_errors), key=lambda t: (t.file, t.reason))
    unknown = [*errors, *sorted({t.file for t in run_errors})]
    secondary: list[str] = []
    if unknown and verdict != "UNVERIFIED":
        secondary.append(
            f"the computed tags alone give {verdict} ({confidence} confidence) by "
            f"{_uses_text(deciding)}; the gate tags of {', '.join(unknown)} are unknown"
        )
        verdict, confidence, deciding = "UNVERIFIED", "none", []
    if verdict != "CONTRADICTED":
        secondary.extend(
            f"{cid} CONTRADICTED by {_uses_text(contradicted[cid].uses)}"
            for cid in contradicted_ids
        )

    notes: list[str] = []
    by_id = {e.id: e for e in board.evidence}
    for eid in errors:
        item = by_id[eid]
        notes.append(
            f"predicate error: {eid} ({item.file}): gate tags unknown "
            f"({item.cited_schema or 'no schema'}); the verdict is UNVERIFIED until the error is "
            "fixed"
        )
    notes.extend(
        f"predicate error: {t.file} ({describe_run_error(t)}): {t.reason}; the verdict is "
        "UNVERIFIED until the error is fixed"
        for t in run_errors
    )
    notes.extend(_not_counted(view))
    if verdict == "UNVERIFIED":
        notes.extend(_missing(view, claims, unknown, contradicted, supported))
    notes.extend(_open_notes(view, claims, statuses, contradicted, supported))
    return VerdictReport(
        mode="claims",
        verdict=verdict,
        confidence=confidence,
        integrity=None,
        claims=statuses,
        scores=dict(view.scores),
        deciding_gates=deciding,
        secondary_findings=secondary,
        notes=notes,
    )
