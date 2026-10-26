"""Adversarial tests for M1-05 status and verdict derivation (`board_rules.derive_verdict`).

Each test is an attack that produced a verdict, status or confidence that
docs/EVIDENCE-RULES.md section 8 does not allow (or, for strict `xfail` tests, one the rules as
written allow but should not; the reason names the owner). The docstring names the rule.
Boards are built directly and gate tags are passed to `derive_verdict` as the recomputed tags
(evidence ID -> tags), the way `check` and `verdict` will pass them.

Scores in section 6 are sums of natural logarithms compared with T = ln(10): a score of exactly
T is a likelihood ratio of exactly 10. Strengths 2 and 5 (two independent groups) are a ratio
of exactly 10, strengths 20 and 5 a ratio of exactly 100 (2T).
"""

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


# --- Rule gaps (strict xfail, owner named) ----------------------------------------------------


@pytest.mark.xfail(
    strict=True,
    reason="rule gap, owned by M2-00 [ARCH] (C2PA handling and the META_AI condition): 8.1 "
    "step 1 makes only C2PA_AI/ORIGIN_AI conflict with C2PA_CAPTURE, so unsigned AI metadata "
    "overrides a valid signed capture manifest; the maintainer decides whether META_AI against "
    "a C2PA_CAPTURE gate item is a CONFLICT or blocks AI_GENERATED",
)
def test_unsigned_ai_metadata_does_not_override_a_signed_capture_manifest() -> None:
    """Section 8.1 step 1 (conflict) and ADR-0004 (false confidence is worse than no verdict).

    E1 (computed) cites a valid signed C2PA manifest with a capture action and no AI source
    type (C2PA_CAPTURE); E2 cites unsigned metadata declaring AI generation (META_AI),
    corroborated by a read item E3 from another origin. The board answers AI_GENERATED with
    `high` confidence, and the report neither flags a conflict nor mentions the signed capture
    manifest, which counted for nothing because score(H:ai_generated) >= T blocks
    AUTHENTIC_CAPTURE.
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


@pytest.mark.xfail(
    strict=True,
    reason="rule gap, [ARCH] for the maintainer (M1-08 board walkthrough): 8.3 step 5 needs "
    "every time, place and event claim SUPPORTED, which holds vacuously on a board without "
    "such claims, so AUTHENTIC (the media is what it claims to be) needs no claim checked",
)
@pytest.mark.parametrize("claims", [(), ("source",), ("other",)])
def test_authentic_needs_a_checked_context_claim(claims: tuple[str, ...]) -> None:
    """Section 8.3 step 5 and I10 (AUTHENTIC only with every time, place and event claim
    SUPPORTED).

    The subject was shared as "Flood in X on 1 March 2026", but the agent created no time,
    place or event claim. One computed C2PA_CAPTURE item (strength 20) gives AUTHENTIC with
    no `missing:` note and no hint that the claimed context was never tested; skipping claim
    extraction is the cheapest way to an AUTHENTIC verdict.
    """
    report = verdict(
        [ev(1, "H:authentic", family="c2pa")], {"E1": [GateTag.C2PA_CAPTURE]}, claims=claims
    )
    assert report.verdict != "AUTHENTIC"
