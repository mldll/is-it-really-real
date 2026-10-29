"""Adversarial tests for M1-05 status and verdict derivation (`board_rules.derive_verdict`).

Each test is an attack that produced a verdict, status or confidence that
docs/EVIDENCE-RULES.md section 8 does not allow (the section "Rule gaps closed by ADR-0008":
attacks the M1-05 rules allowed; for strict `xfail` tests, one the rules as written allow but
should not, the reason names the owner). The docstring names the rule.
Boards are built directly and gate tags are passed to `derive_verdict` as the recomputed tags
(evidence ID -> tags), the way `check` and `verdict` will pass them.

Scores in section 6 are sums of natural logarithms compared with T = ln(10): a score of exactly
T is a likelihood ratio of exactly 10. Strengths 2 and 5 (two independent groups) are a ratio
of exactly 10, strengths 20 and 5 a ratio of exactly 100 (2T).
"""

import math
from collections.abc import Mapping, Sequence
from fractions import Fraction

import pytest
from irr_common.board_model import Board, Claim, Evidence, GateTag, Subject
from irr_common.board_rules import VerdictReport, derive_verdict
from irr_common.envelope import InputRef, UntrustedText

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
QUOTE = "the photo was taken on 1 March 2026"


def ev(
    number: int,
    target: str,
    direction: str = "supports",
    *,
    kind: str = "computed",
    strength: float = 20.0,
    origin: str = "subject",
    family: str | None = None,
) -> Evidence:
    if family is None and kind in ("computed", "detector"):
        family = f"fam{number}"
    return Evidence.model_validate(
        {
            "id": f"E{number}",
            "target": target,
            "direction": direction,
            "kind": kind,
            "strength": strength,
            "file": f"out/e{number}.json",
            "file_sha256": SHA,
            "cited_schema": "irr.test/1",
            "quote": QUOTE if kind == "read" else None,
            "origin": origin,
            "family": family,
            "why": "test item",
        }
    )


def make_board(items: Sequence[Evidence], claims: Sequence[str] = ("event",)) -> Board:
    return Board(
        mode="media",
        run_id=RUN_ID,
        revision=1,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
        claims=[
            Claim(id=f"C{i + 1}", kind=kind, text=f"Claim {i + 1}.")  # type: ignore[arg-type]
            for i, kind in enumerate(claims)
        ],
        evidence=list(items),
    )


def verdict(
    items: Sequence[Evidence],
    tags: Mapping[str, Sequence[GateTag]],
    claims: Sequence[str] = ("event",),
) -> VerdictReport:
    return derive_verdict(make_board(items, claims), {k: frozenset(v) for k, v in tags.items()})


# --- Section 6/8: the threshold is ln(10) exactly ---------------------------------------------


def test_likelihood_ratio_of_exactly_ten_meets_t() -> None:
    """Section 8.1 step 3 (score >= T): two independent groups of strength 2 and 5 are a
    likelihood ratio of exactly 10, so score(H:manipulated) = ln 2 + ln 5 = ln 10 = T.

    `score_targets` sums `Fraction(math.log(s))` of each rounded logarithm, which gives
    T - 4.4e-16 here, so the gate is missed and the report says
    "MANIPULATED needs score(H:manipulated) >= 2.303; it is 2.303".
    """
    report = verdict(
        [
            ev(1, "H:manipulated", strength=2.0),
            ev(2, "H:manipulated", strength=5.0, origin="domain:a.com"),
        ],
        {"E1": [GateTag.LOCAL_EDIT]},
    )
    assert report.verdict == "MANIPULATED", report.notes


def test_contradiction_ratio_of_exactly_ten_meets_minus_t() -> None:
    """Section 8.2 CONTRADICTED (score <= -T) and 8.3 step 4: contradicting groups of
    strength 2 and 5 give score(C1) = -ln 10 = -T exactly; the claim must be CONTRADICTED and
    the verdict OUT_OF_CONTEXT. The float sum is -T + 4.4e-16, so it is missed.
    """
    report = verdict(
        [
            ev(1, "C1", "contradicts", strength=2.0),
            ev(2, "C1", "contradicts", strength=5.0, origin="domain:a.com"),
        ],
        {"E1": [GateTag.EARLIER_COPY]},
    )
    assert report.claims["C1"] == "CONTRADICTED", report.notes
    assert report.verdict == "OUT_OF_CONTEXT"


def test_ratio_of_exactly_one_hundred_gives_high_confidence() -> None:
    """Section 8.4 high (|score| >= 2T): LOCAL_EDIT on gate items from two canonical origins
    with strengths 20 and 5, a likelihood ratio of exactly 100, so score = ln 100 = 2T.
    The float sum is 2T - 8.9e-16 and confidence drops to `medium`.
    """
    report = verdict(
        [
            ev(1, "H:manipulated", strength=20.0),
            ev(2, "H:manipulated", strength=5.0, origin="domain:a.com"),
        ],
        {"E1": [GateTag.LOCAL_EDIT], "E2": [GateTag.LOCAL_EDIT]},
    )
    assert report.verdict == "MANIPULATED"
    assert report.confidence == "high"


def test_likelihood_ratio_below_ten_does_not_meet_t() -> None:
    """Section 8.1 step 3 (score >= T) and ADR-0004 (false confidence is worse than no
    verdict): strengths 7.3 and 1.36986301369863 multiply (exactly, as the stored floats) to
    less than 10, so the score is below T and no verdict may be given. The rounded logarithms
    sum to T or more, and the board reports MANIPULATED.
    """
    a, b = 7.3, 1.36986301369863
    assert Fraction(a) * Fraction(b) < 10  # the exact likelihood ratio is below 10
    report = verdict(
        [
            ev(1, "H:manipulated", strength=a),
            ev(2, "H:manipulated", strength=b, origin="domain:a.com"),
        ],
        {"E1": [GateTag.LOCAL_EDIT]},
    )
    assert report.verdict == "UNVERIFIED"


@pytest.mark.parametrize(
    ("target", "direction", "tag", "shown"),
    [
        ("H:manipulated", "supports", GateTag.LOCAL_EDIT, "(ratio 10)"),
        ("C1", "contradicts", GateTag.EARLIER_COPY, "(ratio 0.1)"),
    ],
)
def test_missing_note_does_not_show_a_ratio_that_meets_the_threshold(
    target: str, direction: str, tag: GateTag, shown: str
) -> None:
    """M1-05 AC5 ("missing" notes say which threshold was not met): the ratio fix decides on
    exact likelihood ratios and prints the ratio to explain a score shown as 2.303. With a
    ratio just past the threshold on the wrong side (10 - 8e-16), `_ratio_text` (`.10g`)
    rounds it back to the threshold, so the note reads "needs ... (likelihood ratio >= 10);
    it is 2.303 (ratio 10)": the same self-contradicting note as before the fix.
    """
    a, b = 7.3, 1.36986301369863
    report = verdict(
        [
            ev(1, target, direction, strength=a),
            ev(2, target, direction, strength=b, origin="domain:a.com"),
        ],
        {"E1": [tag]},
    )
    assert report.verdict == "UNVERIFIED"
    below = [n for n in report.notes if "likelihood ratio" in n and target in n]
    assert below, report.notes
    assert not any(shown in n for n in below), below


# --- Rule gaps closed by ADR-0008 ---------------------------------------------------------------


def test_unsigned_ai_metadata_does_not_override_a_signed_capture_manifest() -> None:
    """Section 8.1 step 1 (conflict) and ADR-0004 (false confidence is worse than no verdict).

    E1 (computed) cites a valid signed C2PA manifest with a capture action and no AI source
    type (C2PA_CAPTURE); E2 cites unsigned metadata declaring AI generation (META_AI),
    corroborated by a read item E3 from another origin. Under the M1-05 rules the board answered
    AI_GENERATED with `high` confidence, and the report neither flagged a conflict nor
    mentioned the signed capture manifest. Since ADR-0008 META_AI conflicts with C2PA_CAPTURE.
    """
    report = verdict(
        [
            ev(1, "H:authentic", family="c2pa"),
            ev(2, "H:ai_generated", family="exif"),
            ev(3, "H:ai_generated", kind="read", strength=10.0, origin="domain:a.com"),
        ],
        {"E1": [GateTag.C2PA_CAPTURE], "E2": [GateTag.META_AI]},
    )
    assert report.verdict != "AI_GENERATED", (report.confidence, report.notes)


@pytest.mark.parametrize("claims", [(), ("source",), ("other",)])
def test_authentic_needs_a_checked_context_claim(claims: tuple[str, ...]) -> None:
    """Section 8.3 step 5 and I10 (AUTHENTIC only with every time, place and event claim
    SUPPORTED).

    The subject was shared as "Flood in X on 1 March 2026", but the agent created no time,
    place or event claim. Under the M1-05 rules one computed C2PA_CAPTURE item (strength 20)
    gave AUTHENTIC with no hint that the claimed context was never tested; skipping claim
    extraction was the cheapest way to an AUTHENTIC verdict. Since ADR-0008 AUTHENTIC needs at
    least one time, place or event claim.
    """
    report = verdict(
        [ev(1, "H:authentic", family="c2pa")], {"E1": [GateTag.C2PA_CAPTURE]}, claims=claims
    )
    assert report.verdict != "AUTHENTIC"


# --- Attacks on the ADR-0008 rules ---------------------------------------------------------------

# The smallest float above 1: a likelihood ratio that adds 2.2e-16 to a score.
JUST_ABOVE_ONE = math.nextafter(1.0, 2.0)


def test_context_claim_note_even_when_authentic_is_not_the_closest_verdict() -> None:
    """ADR-0008 Decision 2 (and M1-05 AC5): without a time, place or event claim the verdict is
    `UNVERIFIED`, integrity `AUTHENTIC_CAPTURE` is reported as a secondary finding, "and a
    `missing:` note asks for a context claim".

    The note was only added to the `AUTHENTIC` candidate of the "closest verdicts" logic. A
    `source` claim contradicted to a ratio of 1/200 (no contradiction gate) makes
    `OUT_OF_CONTEXT` closer than `AUTHENTIC` (ratio 10), so the report says only what
    `OUT_OF_CONTEXT` lacks and never asks for the context claim, although the C2PA capture
    meets `AUTHENTIC_CAPTURE` and the claimed context was never tested.
    """
    report = verdict(
        [
            ev(1, "H:authentic", strength=10.0, family="c2pa"),
            ev(2, "C1", "contradicts", strength=20.0),
            ev(3, "C1", "contradicts", kind="read", strength=10.0, origin="domain:a.com"),
        ],
        {"E1": [GateTag.C2PA_CAPTURE]},
        claims=("source",),
    )
    assert (report.integrity, report.verdict) == ("AUTHENTIC_CAPTURE", "UNVERIFIED")
    assert any(
        n.startswith("missing:") and "at least one time, place or event claim" in n
        for n in report.notes
    ), report.notes


@pytest.mark.xfail(
    strict=True,
    reason="rule gap, [ARCH] for the maintainer (backlog B-018, with M2-00 C2PA handling): "
    "8.1 step 1 looks for C2PA_CAPTURE and META_AI only on computed or read items, so the "
    "agent-chosen kind of the item citing the signed manifest (or the AI metadata) decides "
    "whether the conflict is seen; a conflict only stops a verdict, so it could consider tags "
    "on items of every kind",
)
@pytest.mark.parametrize(
    ("weak_side", "forbidden"),
    [("capture", "AI_GENERATED"), ("meta_ai", "AUTHENTIC")],
    ids=["capture-cited-as-observed", "meta-ai-cited-as-detector"],
)
def test_signed_capture_and_ai_metadata_stop_the_verdict_whatever_kind_cites_them(
    weak_side: str, forbidden: str
) -> None:
    """Section 8.1 step 1 and ADR-0008 Consequences: "A board whose subject carries both a
    signed capture and unsigned AI metadata answers `UNVERIFIED` (conflict)."

    Tags are computed from the cited file, never from `kind` (I9), so both files show what
    their tags say. Citing the intake output with the signed capture manifest as `observed`
    (strength 3) gives `AI_GENERATED` with `high` confidence from the unsigned metadata and one
    corroborating page: the ADR-0008 board with one field changed. Citing the unsigned AI
    metadata as `detector` instead gives `AUTHENTIC`. Each time only a `not counted:` note says
    that the tag "counts for no gate or the conflict check".
    """
    if weak_side == "capture":
        # The signed manifest is cited as observed; the AI metadata as computed, corroborated.
        items = [
            ev(1, "H:authentic", kind="observed", strength=3.0),
            ev(2, "H:ai_generated", family="exif"),
            ev(3, "H:ai_generated", kind="read", strength=10.0, origin="domain:a.com"),
        ]
        tags = {"E1": [GateTag.C2PA_CAPTURE], "E2": [GateTag.META_AI]}
    else:
        # The signed manifest supports H:authentic and the time claim (computed); the AI
        # metadata is cited as detector output.
        items = [
            ev(1, "H:authentic", family="c2pa"),
            ev(2, "C1", family="c2pa-time"),
            ev(3, "H:ai_generated", kind="detector", strength=3.0, family="exif"),
        ]
        tags = {
            "E1": [GateTag.C2PA_CAPTURE],
            "E2": [GateTag.C2PA_CAPTURE],
            "E3": [GateTag.META_AI],
        }
    report = verdict(items, tags, claims=("time",))
    assert report.verdict != forbidden, (report.confidence, report.notes)
    assert report.verdict == "UNVERIFIED"


@pytest.mark.xfail(
    strict=True,
    reason="rule gap, [ARCH] for the maintainer (backlog B-019, ADR-0008 Q3, revisit with "
    "M6-05 real-data validation): 'strength above 1' has no margin, so an item whose strength "
    "adds 2.2e-16 to the score (rated as worthless as 1.0) is a gate item, an independent "
    "origin and a META_AI corroboration; every ADR-0008 example is reproduced with "
    "nextafter(1, 2) in place of 1.0",
)
@pytest.mark.parametrize("case", ["tag-carrier", "second-origin", "meta-ai-corroboration"])
def test_strength_just_above_one_adds_no_weight_and_decides_nothing(case: str) -> None:
    """Section 8.0, I11 and ADR-0008 Decision 3 ("an item of strength 1 adds no weight, so it is
    neither a gate, nor an independent origin, nor corroboration").

    The ADR's own examples with strength 1.0000000000000002 instead of 1.0:
    - tag-carrier: the ADR-0007 board (three observed `EARLIER_COPY` items, score -3.30) plus
      a computed `EARLIER_COPY` item gives `OUT_OF_CONTEXT`, all the weight from observed items;
    - second-origin: a place claim with a weather check (20) and a blog post is `SUPPORTED`;
    - meta-ai-corroboration: `META_AI` (10) and a page from another origin give
      `AI_GENERATED`.
    The report shows the item's contribution as 2.2e-16 and no `not counted:` note.
    """
    claims: tuple[str, ...] = ("time",)
    tags: dict[str, list[GateTag]] = {}
    if case == "tag-carrier":
        items = [
            ev(n, "C1", "contradicts", kind="observed", strength=3.0, origin=f"domain:{d}.com")
            for n, d in ((1, "a"), (2, "b"), (3, "c"))
        ]
        items.append(ev(4, "C1", "contradicts", strength=JUST_ABOVE_ONE, family="firstseen"))
        tags = {f"E{n}": [GateTag.EARLIER_COPY] for n in range(1, 5)}
    elif case == "second-origin":
        claims = ("place",)
        items = [
            ev(1, "C1", origin="service:open-meteo", family="weather"),
            ev(2, "C1", kind="read", strength=JUST_ABOVE_ONE, origin="domain:blog.com"),
        ]
    else:
        items = [
            ev(1, "H:ai_generated", strength=10.0, family="exif"),
            ev(2, "H:ai_generated", kind="read", strength=JUST_ABOVE_ONE, origin="domain:b.com"),
        ]
        tags = {"E1": [GateTag.META_AI]}
    report = verdict(items, tags, claims=claims)
    assert report.verdict == "UNVERIFIED", (report.claims, report.deciding_gates)
    assert report.claims["C1"] == "UNVERIFIED"
