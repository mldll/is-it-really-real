"""Tests for status and verdict derivation: board_rules.derive_verdict (task M1-05).

One section per acceptance criterion. Boards are built directly; every gate tag is computed by a
test-only predicate for `irr.test/1` from the envelope an item cites (`evaluate_gate_bytes`), so
the tags reach `derive_verdict` the way `check` and `verdict` will pass them (M1-06).

Strength 10 contributes exactly ln(10) = T and strength 9.99 just below it; two independent
groups of strength 10 add up to exactly 2T.
"""

import json
import math
import random
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
)
from irr_common.board_model import Board, Claim, Evidence, OriginMerge, Subject
from irr_common.board_rules import (
    T,
    VerdictReport,
    derive_verdict,
    likelihood_ratios,
    score_targets,
)
from irr_common.envelope import InputRef, UntrustedText

from tests.conftest import gate_tags_in_temp_run

RUN_ID = "20260304T050607Z-0123abcd"
SHA = "a" * 64
TEST_SCHEMA = "irr.test/1"
QUOTE = "the photo was taken on 1 March 2026"
JUST_BELOW = 9.99  # ln(9.99) < T
HYPOTHESES = ("H:authentic", "H:manipulated", "H:ai_generated")


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@dataclass(frozen=True)
class Item:
    evidence: Evidence
    file_tags: tuple[str, ...]


def ev(
    number: int,
    target: str,
    direction: str = "supports",
    *,
    kind: str = "computed",
    strength: float = 20.0,
    origin: str = "subject",
    family: str | None = None,
    tags: Sequence[str | GateTag] = (),
    file: str | None = None,
) -> Item:
    """An item citing its own `irr.test/1` envelope (or `file`) whose file shows `tags`."""
    if family is None and kind in ("computed", "detector"):
        family = f"fam{number}"
    evidence = Evidence.model_validate(
        {
            "id": f"E{number}",
            "target": target,
            "direction": direction,
            "kind": kind,
            "strength": strength,
            "file": file or f"out/e{number}.json",
            "file_sha256": SHA,
            "cited_schema": TEST_SCHEMA,
            "quote": QUOTE if kind == "read" else None,
            "origin": origin,
            "family": family,
            "why": "test item",
        }
    )
    return Item(evidence, tuple(str(t) for t in tags))


def envelope_bytes(tags: Sequence[str]) -> bytes:
    return json.dumps(
        {
            "schema": TEST_SCHEMA,
            "tool": "test",
            "tool_version": "0.0.0",
            "created_at": "2026-03-04T05:06:07Z",
            "run_id": RUN_ID,
            "inputs": [{"path": "input/subject.jpg", "sha256": SHA}],
            "params": {},
            "result": {"tags": list(tags)},
        }
    ).encode()


def make_board(
    items: Sequence[Item],
    claims: Sequence[str] = ("event",),
    merges: Sequence[tuple[str, str]] = (),
) -> Board:
    return Board(
        mode="media",
        run_id=RUN_ID,
        revision=1,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256=SHA)],
            claimed_context=UntrustedText(text="Flood in X"),
        ),
        claims=[
            Claim(id=f"C{i + 1}", kind=kind, text=f"Claim {i + 1}.")  # type: ignore[arg-type]
            for i, kind in enumerate(claims)
        ],
        evidence=[i.evidence for i in items],
        merges=[
            OriginMerge.model_validate(
                {"into": a, "from": b, "file": "pages/copy.txt", "file_sha256": SHA, "why": "copy"}
            )
            for a, b in merges
        ],
    )


def tags_of(board: Board, items: Sequence[Item]) -> dict[str, frozenset[GateTag]]:
    """Each item's envelope is recorded in a temporary run, so its tags count (ADR-0011)."""
    return gate_tags_in_temp_run(board, [(i.evidence, envelope_bytes(i.file_tags)) for i in items])


def verdict(
    *items: Item, claims: Sequence[str] = ("event",), merges: Sequence[tuple[str, str]] = ()
) -> VerdictReport:
    board = make_board(items, claims, merges)
    return derive_verdict(board, tags_of(board, items))


def missing(report: VerdictReport) -> list[str]:
    return [n for n in report.notes if n.startswith("missing:")]


def not_counted(report: VerdictReport) -> list[str]:
    return [n for n in report.notes if n.startswith("not counted:")]


C = GateTag


# --- AC1, 8.1 step 1: conflict -------------------------------------------------------------------


@pytest.mark.parametrize("ai_tag", [C.C2PA_AI, C.ORIGIN_AI, C.META_AI])
def test_conflict_capture_and_ai_tags_on_gate_items(ai_tag: GateTag) -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", kind="read", strength=10.0, origin="domain:a.com", tags=[ai_tag]),
    )
    assert report.integrity == "CONFLICT"
    assert report.verdict == "UNVERIFIED"
    assert report.confidence == "none"
    assert report.deciding_gates == []
    conflict = [n for n in report.notes if n.startswith("conflict:")]
    assert len(conflict) == 1
    assert "C2PA_CAPTURE (E1)" in conflict[0]
    assert f"{ai_tag} (E2)" in conflict[0]
    assert any("conflict resolved" in n for n in missing(report))


def test_conflict_missed_without_an_ai_tag() -> None:
    report = verdict(ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]))
    assert report.integrity == "AUTHENTIC_CAPTURE"


def test_conflict_seen_when_the_ai_tag_is_on_a_detector_item() -> None:
    """ADR-0013 section 6: the conflict check reads items of every kind (8.0, exception)."""
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", kind="detector", strength=1.0, tags=[C.C2PA_AI]),
    )
    assert (report.integrity, report.verdict, report.confidence) == (
        "CONFLICT",
        "UNVERIFIED",
        "none",
    )
    assert any(
        "E2 carries C2PA_AI" in n and "detector" in n and "still counts for the conflict" in n
        for n in not_counted(report)
    )


def test_conflict_seen_when_the_capture_tag_is_on_an_observed_item() -> None:
    report = verdict(
        ev(1, "H:authentic", kind="observed", strength=1.0, tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", tags=[C.C2PA_AI]),
    )
    assert (report.integrity, report.verdict) == ("CONFLICT", "UNVERIFIED")
    [conflict] = [n for n in report.notes if n.startswith("conflict:")]
    assert "C2PA_CAPTURE (E1) and C2PA_AI (E2) are shown by the cited evidence" in conflict


# AC3 (B-018): C2PA_CAPTURE and META_AI conflict on items of any kind, target, direction and
# strength.
@pytest.mark.parametrize("weak_kind", ["observed", "detector"])
@pytest.mark.parametrize("weak_side", ["capture", "meta_ai"])
@pytest.mark.parametrize("target", ["C1", *HYPOTHESES])
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize("strength", [1.0, 3.0])
def test_capture_and_meta_ai_conflict_whatever_kind_cites_them(
    weak_kind: str, weak_side: str, target: str, direction: str, strength: float
) -> None:
    weak: dict[str, Any] = {"kind": weak_kind, "strength": strength}
    if weak_kind == "detector":
        weak["family"] = "exif"
    capture_tag, meta_tag = [C.C2PA_CAPTURE], [C.META_AI]
    if weak_side == "capture":
        items = (
            ev(1, target, direction, tags=capture_tag, **weak),
            ev(2, "H:ai_generated", family="exif", tags=meta_tag),
            ev(3, "H:ai_generated", kind="read", strength=10.0, origin="domain:a.com"),
        )
    else:
        items = (
            ev(1, "H:authentic", family="c2pa", tags=capture_tag),
            ev(2, "C1", family="c2pa-time", tags=capture_tag),
            ev(3, target, direction, tags=meta_tag, **weak),
        )
    report = verdict(*items, claims=("time",))
    assert (report.integrity, report.verdict, report.confidence) == (
        "CONFLICT",
        "UNVERIFIED",
        "none",
    )


# --- AC1, 8.1 step 2: AI_GENERATED ---------------------------------------------------------------


@pytest.mark.parametrize("tag", [C.C2PA_AI])
def test_ai_generated_strong_tag(tag: GateTag) -> None:
    report = verdict(ev(1, "H:ai_generated", strength=10.0, tags=[tag]))
    assert (report.integrity, report.verdict) == ("AI_GENERATED", "AI_GENERATED")
    assert [(g.target, g.tag, g.evidence_ids) for g in report.deciding_gates] == [
        ("H:ai_generated", tag, ["E1"])
    ]


# --- M3-10 AC2: ORIGIN_AI needs an outside corroboration (ADR-0016 section 3) -------------------


def test_origin_ai_alone_is_not_ai_generated() -> None:
    report = verdict(
        ev(
            1,
            "H:ai_generated",
            kind="computed",
            strength=20.0,
            origin="domain:a.com",
            family="firstseen",
            tags=[C.ORIGIN_AI],
        )
    )
    assert report.scores["H:ai_generated"] > T
    assert (report.integrity, report.verdict) == ("UNKNOWN", "UNVERIFIED")
    assert any(
        "ORIGIN_AI on E1; the items that say it is AI-generated have domain:a.com as their "
        "only origin" in n
        for n in missing(report)
    )


def test_origin_ai_with_another_outside_origin_is_ai_generated() -> None:
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", family="firstseen",
           tags=[C.ORIGIN_AI]),
        ev(2, "H:ai_generated", kind="read", strength=5.0, origin="domain:b.com"),
    )  # fmt: skip
    assert (report.integrity, report.verdict) == ("AI_GENERATED", "AI_GENERATED")
    [use] = report.deciding_gates
    assert (use.tag, use.evidence_ids, use.corroborated_by) == (C.ORIGIN_AI, ["E1"], ["E2"])


@pytest.mark.parametrize(
    ("second", "integrity"),
    [("agent", "UNKNOWN"), ("domain:a.com", "UNKNOWN"), ("subject", "AI_GENERATED")],
)
def test_origin_ai_with_its_own_origin_or_the_agent_is_not_corroborated(
    second: str, integrity: str
) -> None:
    """ADR-0029: the agent is no origin and a second reading of the page is one origin; a
    supporting gate item of the subject is a second origin (since ADR-0029)."""
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", family="firstseen",
           tags=[C.ORIGIN_AI]),
        ev(2, "H:ai_generated", kind="read", strength=5.0, origin=second),
    )  # fmt: skip
    assert report.integrity == integrity


def test_origin_ai_and_meta_ai_are_two_origins() -> None:
    """ADR-0029 (replacing "each needs an outside origin that no META_AI or ORIGIN_AI item
    has"): a page's AI statement and the file's AI declaration are two origins, one outside."""
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", family="firstseen",
           tags=[C.ORIGIN_AI]),
        ev(2, "H:ai_generated", strength=20.0, origin="subject", family="exif",
           tags=[C.META_AI]),
    )  # fmt: skip
    assert report.integrity == "AI_GENERATED"


def test_two_origin_ai_items_of_two_sites_are_two_origins() -> None:
    """ADR-0029: two sites that each state the picture is AI-generated are two outside origins."""
    report = verdict(
        ev(
            1,
            "H:ai_generated",
            strength=20.0,
            origin="domain:a.com",
            family="firstseen",
            tags=[C.ORIGIN_AI],
        ),
        ev(
            2,
            "H:ai_generated",
            kind="read",
            strength=10.0,
            origin="domain:b.com",
            tags=[C.ORIGIN_AI],
        ),
    )
    assert report.integrity == "AI_GENERATED"


def test_c2pa_ai_alone_still_decides() -> None:
    report = verdict(ev(1, "H:ai_generated", strength=20.0, family="c2pa", tags=[C.C2PA_AI]))
    assert (report.integrity, report.verdict) == ("AI_GENERATED", "AI_GENERATED")


# --- M3-10 AC1, AC6: the conflict pairs (ADR-0016 section 4) -----------------------------------


@pytest.mark.parametrize("ai_tag", [C.META_AI, C.ORIGIN_AI, C.C2PA_AI])
@pytest.mark.parametrize(
    "weak", [{}, {"kind": "observed", "strength": 2.0}, {"strength": 1.0}],
    ids=["gate", "observed", "strength-1"],
)  # fmt: skip
def test_origin_traced_with_an_ai_tag_is_a_conflict(ai_tag: GateTag, weak: dict[str, Any]) -> None:
    report = verdict(
        ev(1, "H:authentic", strength=20.0, family="firstseen", origin="domain:a.com",
           tags=[C.ORIGIN_TRACED]),
        ev(2, "H:ai_generated", tags=[ai_tag], **weak),
        claims=("time",),
    )  # fmt: skip
    assert (report.integrity, report.verdict, report.confidence) == (
        "CONFLICT",
        "UNVERIFIED",
        "none",
    )
    note = next(n for n in report.notes if n.startswith("conflict: "))
    assert f"ORIGIN_TRACED (E1) and {ai_tag} (E2)" in note


@pytest.mark.parametrize(
    "capture", [{}, {"kind": "observed", "strength": 2.0}, {"target": "C1"}],
    ids=["gate", "observed", "claim"],
)  # fmt: skip
def test_c2pa_capture_with_local_edit_is_a_conflict_not_manipulated(
    capture: dict[str, Any],
) -> None:
    fields: dict[str, Any] = {"target": "H:authentic", "family": "c2pa", **capture}
    target = fields.pop("target")
    report = verdict(
        ev(1, target, tags=[C.C2PA_CAPTURE], **fields),
        ev(2, "H:manipulated", strength=20.0, family="firstseen", origin="domain:a.com",
           tags=[C.LOCAL_EDIT]),
        claims=("time",),
    )  # fmt: skip
    assert report.scores["H:manipulated"] > T
    assert (report.integrity, report.verdict) == ("CONFLICT", "UNVERIFIED")
    note = next(n for n in report.notes if n.startswith("conflict: "))
    assert "C2PA_CAPTURE (E1) and LOCAL_EDIT (E2)" in note
    assert any("MANIPULATED" in s for s in report.secondary_findings)


def test_two_conflict_pairs_are_both_named() -> None:
    report = verdict(
        ev(1, "H:authentic", family="c2pa", tags=[C.C2PA_CAPTURE, C.ORIGIN_TRACED]),
        ev(2, "H:ai_generated", tags=[C.META_AI]),
        ev(3, "H:manipulated", tags=[C.LOCAL_EDIT]),
    )
    note = next(n for n in report.notes if n.startswith("conflict: "))
    assert "C2PA_CAPTURE (E1) and META_AI (E2)" in note
    assert "C2PA_CAPTURE (E1) and LOCAL_EDIT (E3)" in note
    assert "ORIGIN_TRACED (E1) and META_AI (E2)" in note


def test_ai_generated_missed_with_score_just_below_t() -> None:
    report = verdict(ev(1, "H:ai_generated", strength=JUST_BELOW, tags=[C.C2PA_AI]))
    assert (report.integrity, report.verdict) == ("UNKNOWN", "UNVERIFIED")
    assert any("AI_GENERATED needs score(H:ai_generated) >= 2.303" in n for n in missing(report))


def test_ai_generated_missed_without_a_gate() -> None:
    report = verdict(ev(1, "H:ai_generated"))
    assert report.integrity == "UNKNOWN"
    assert any("AI_GENERATED needs a supporting gate item" in n for n in missing(report))


@pytest.mark.parametrize(
    ("other", "decides"),
    [
        ({"origin": "domain:example.com", "kind": "read"}, True),  # AC4: a page
        # ADR-0032 Q5: a computed item without an AI tag says nothing about AI: no origin
        ({"origin": "service:x", "kind": "computed", "family": "c2pa"}, False),
    ],
)
def test_ai_generated_meta_ai_with_another_origin(other: dict[str, str], decides: bool) -> None:
    report = verdict(
        ev(1, "H:ai_generated", strength=10.0, family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", strength=2.0, **other),
    )
    if not decides:
        assert report.verdict == "UNVERIFIED"
        assert any("E2 carries no AI tag and is no such origin" in n for n in missing(report))
        return
    assert report.verdict == "AI_GENERATED"
    [use] = report.deciding_gates
    assert (use.tag, use.evidence_ids, use.corroborated_by) == (C.META_AI, ["E1"], ["E2"])


@pytest.mark.parametrize("same_file", [True, False], ids=["same-file", "other-file"])
@pytest.mark.parametrize(
    "other",
    [
        {"origin": "subject", "kind": "read"},  # AC4: another group (label read), same origin
        {"origin": "subject", "kind": "computed", "family": "c2pa"},  # another family
    ],
)
def test_ai_generated_meta_ai_from_the_same_origin_is_not_corroborated(
    other: dict[str, str], same_file: bool
) -> None:
    """ADR-0013 section 7 (B-038): a second reading of the subject is not corroboration, even
    in another group; the corroborating item needs another canonical origin."""
    file, tags = ("out/e1.json", [C.META_AI]) if same_file else (None, [])  # same file, same tags
    report = verdict(
        ev(1, "H:ai_generated", strength=10.0, family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", strength=10.0, file=file, tags=tags, **other),
    )
    assert report.verdict == "UNVERIFIED"
    assert report.integrity == "UNKNOWN"
    assert any("have subject as their only origin" in n for n in missing(report))


def test_ai_generated_meta_ai_corroboration_from_a_merged_origin_is_not_another_origin() -> None:
    """The origins are compared canonical: a page merged into the META_AI origin is that one."""
    items = (
        ev(
            1,
            "H:ai_generated",
            strength=10.0,
            family="exif",
            origin="domain:a.com",
            tags=[C.META_AI],
        ),
        ev(2, "H:ai_generated", kind="read", strength=10.0, origin="domain:b.com"),
    )
    assert verdict(*items).verdict == "AI_GENERATED"
    assert verdict(*items, merges=[("domain:a.com", "domain:b.com")]).verdict == "UNVERIFIED"


def test_ai_generated_meta_ai_alone_is_not_enough() -> None:
    report = verdict(ev(1, "H:ai_generated", tags=[C.META_AI]))
    assert report.verdict == "UNVERIFIED"
    assert any(
        "META_AI on E1; the items that say it is AI-generated have subject as their only "
        "origin" in n
        for n in missing(report)
    )


def test_ai_generated_meta_ai_with_an_item_of_the_same_group_is_not_enough() -> None:
    """One origin and family is one group, also across two output files (section 5)."""
    report = verdict(
        ev(1, "H:ai_generated", family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", family="exif"),
    )
    assert report.verdict == "UNVERIFIED"


@pytest.mark.parametrize(
    ("kind", "direction", "target"),
    [
        ("observed", "supports", "H:ai_generated"),  # not a gate item
        ("detector", "supports", "H:ai_generated"),
        ("read", "contradicts", "H:ai_generated"),  # other direction
        ("read", "supports", "H:manipulated"),  # other target
    ],
)
def test_ai_generated_meta_ai_corroboration_must_be_a_supporting_gate_group(
    kind: str, direction: str, target: str
) -> None:
    report = verdict(
        ev(1, "H:ai_generated", family="exif", tags=[C.META_AI]),
        ev(2, target, direction, kind=kind, strength=1.0, origin="domain:b.com"),
    )
    assert report.verdict == "UNVERIFIED"


def test_two_meta_ai_items_of_two_origins_decide_and_a_third_keeps_it() -> None:
    """ADR-0029 (replacing ADR-0013 section 7's "two META_AI items do not corroborate each
    other"): the file's declaration and a page's are two origins; a third origin keeps the
    verdict and corroborates as well."""
    meta = (
        ev(1, "H:ai_generated", family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", kind="read", strength=2.0, origin="domain:b.com", tags=[C.META_AI]),
    )
    alone = verdict(*meta)
    assert alone.verdict == "AI_GENERATED"
    report = verdict(
        *meta, ev(3, "H:ai_generated", kind="read", strength=2.0, origin="domain:c.org")
    )
    assert report.verdict == "AI_GENERATED"
    [use] = report.deciding_gates
    assert (use.evidence_ids, use.origins, use.corroborated_by) == (
        ["E1", "E2"],
        ["domain:b.com", "subject"],
        ["E3"],
    )


# --- AC1, 8.1 step 3: MANIPULATED ----------------------------------------------------------------


def test_manipulated() -> None:
    report = verdict(ev(1, "H:manipulated", strength=10.0, tags=[C.LOCAL_EDIT]))
    assert (report.integrity, report.verdict) == ("MANIPULATED", "MANIPULATED")


def test_a_signed_generative_edit_is_a_manipulated_gate() -> None:
    """ADR-0017 section 4: C2PA_AI_EDIT satisfies 8.1 step 3 like LOCAL_EDIT."""
    report = verdict(ev(1, "H:manipulated", strength=20.0, tags=[C.C2PA_AI_EDIT]))
    assert (report.integrity, report.verdict) == ("MANIPULATED", "MANIPULATED")


def test_an_ai_root_with_a_later_edit_is_ai_generated() -> None:
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, tags=[C.C2PA_AI]),
        ev(2, "H:manipulated", strength=20.0, tags=[C.C2PA_AI_EDIT]),
    )
    assert (report.integrity, report.verdict) == ("AI_GENERATED", "AI_GENERATED")
    assert report.secondary_findings == ["H:manipulated meets MANIPULATED by C2PA_AI_EDIT (E2)"]


def test_manipulated_missed_with_score_just_below_t() -> None:
    report = verdict(ev(1, "H:manipulated", strength=JUST_BELOW, tags=[C.LOCAL_EDIT]))
    assert report.integrity == "UNKNOWN"
    assert any("MANIPULATED needs score(H:manipulated) >= 2.303" in n for n in missing(report))


def test_manipulated_missed_without_local_edit() -> None:
    report = verdict(ev(1, "H:manipulated", tags=[C.NEAR_DUP]))
    assert report.integrity == "UNKNOWN"
    assert any("MANIPULATED needs a supporting" in n for n in missing(report))
    assert not_counted(report) == []  # NEAR_DUP is used by no gate: no note


# --- AC1, 8.1 step 4: AUTHENTIC_CAPTURE ----------------------------------------------------------


@pytest.mark.parametrize("tag", [C.C2PA_CAPTURE, C.ORIGIN_TRACED])
def test_authentic_capture(tag: GateTag) -> None:
    report = verdict(
        ev(1, "H:authentic", strength=10.0, tags=[tag]),
        ev(2, "C1", strength=10.0, tags=[C.C2PA_CAPTURE]),
        claims=("time",),
    )
    assert report.integrity == "AUTHENTIC_CAPTURE"
    assert report.verdict == "AUTHENTIC"


def test_authentic_capture_missed_with_score_just_below_t() -> None:
    report = verdict(ev(1, "H:authentic", strength=JUST_BELOW, tags=[C.ORIGIN_TRACED]), claims=())
    assert report.integrity == "UNKNOWN"
    assert any("AUTHENTIC needs score(H:authentic) >= 2.303" in n for n in missing(report))


def test_authentic_capture_missed_without_a_gate() -> None:
    report = verdict(ev(1, "H:authentic"), claims=())
    assert report.integrity == "UNKNOWN"


@pytest.mark.parametrize("other", ["H:manipulated", "H:ai_generated"])
def test_authentic_capture_blocked_by_another_hypothesis_at_t(other: str) -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.ORIGIN_TRACED]),
        ev(2, other, strength=10.0),  # exactly T, no gate: that status does not hold
        claims=(),
    )
    assert report.integrity == "UNKNOWN"
    assert any(f"AUTHENTIC needs score({other}) < 2.303" in n for n in missing(report))


@pytest.mark.parametrize("other", ["H:manipulated", "H:ai_generated"])
def test_authentic_capture_not_blocked_just_below_t(other: str) -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.ORIGIN_TRACED]),
        ev(2, other, strength=JUST_BELOW),
        claims=(),
    )
    assert report.integrity == "AUTHENTIC_CAPTURE"


def test_unknown_on_an_empty_board() -> None:
    report = verdict()
    assert (report.integrity, report.verdict, report.confidence) == (
        "UNKNOWN",
        "UNVERIFIED",
        "none",
    )
    assert report.claims == {"C1": "UNVERIFIED"}
    assert report.scores == {
        "C1": 0.0,
        "H:authentic": 0.0,
        "H:manipulated": 0.0,
        "H:ai_generated": 0.0,
    }
    assert missing(report)


# --- AC1, 8.2: claims ----------------------------------------------------------------------------


@pytest.mark.parametrize("tag", [C.EARLIER_COPY, C.CONTEXT_CONTRA, C.FACTCHECK_MATCH])
def test_claim_contradicted(tag: GateTag) -> None:
    report = verdict(ev(1, "C1", "contradicts", strength=10.0, tags=[tag]))  # score exactly -T
    assert report.claims == {"C1": "CONTRADICTED"}
    assert report.verdict == "OUT_OF_CONTEXT"
    assert [(g.target, g.tag, g.evidence_ids) for g in report.deciding_gates] == [
        ("C1", tag, ["E1"])
    ]


def test_claim_contradicted_missed_with_score_just_above_minus_t() -> None:
    report = verdict(ev(1, "C1", "contradicts", strength=JUST_BELOW, tags=[C.EARLIER_COPY]))
    assert report.claims == {"C1": "UNVERIFIED"}
    assert any("OUT_OF_CONTEXT needs score(C1) <= -2.303" in n for n in missing(report))


def test_claim_contradicted_missed_without_a_gate() -> None:
    report = verdict(ev(1, "C1", "contradicts"))
    assert report.claims == {"C1": "UNVERIFIED"}
    assert (
        "missing: OUT_OF_CONTEXT needs a contradicting gate item (computed or read, strength "
        "at least 1.5) with EARLIER_COPY, "
        "CONTEXT_CONTRA or FACTCHECK_MATCH for claim C1" in report.notes
    )


def test_claim_supported_by_two_origins() -> None:
    report = verdict(
        ev(1, "C1", kind="read", strength=5.0, origin="domain:a.com"),
        ev(2, "C1", kind="read", strength=5.0, origin="domain:b.com"),
    )
    assert report.claims == {"C1": "SUPPORTED"}


def test_claim_supported_missed_with_one_origin() -> None:
    # Two groups (families differ) give 2T, but both from one origin.
    report = verdict(
        ev(1, "C1", strength=10.0, family="exif"), ev(2, "C1", strength=10.0, family="c2pa")
    )
    assert report.claims == {"C1": "UNVERIFIED"}


def test_claim_supported_missed_when_merged_origins_are_one() -> None:
    items = (
        ev(1, "C1", kind="read", strength=10.0, origin="domain:a.com"),
        ev(2, "C1", strength=10.0, origin="domain:b.com"),
    )
    assert verdict(*items).claims == {"C1": "SUPPORTED"}
    merged = verdict(*items, merges=[("domain:a.com", "domain:b.com")])
    assert merged.claims == {"C1": "UNVERIFIED"}


def test_claim_supported_missed_when_the_second_origin_is_observed() -> None:
    report = verdict(
        ev(1, "C1", kind="read", strength=10.0, origin="domain:a.com"),
        ev(2, "C1", kind="observed", strength=3.0, origin="agent"),
    )
    assert report.claims == {"C1": "UNVERIFIED"}


def test_claim_supported_missed_with_score_just_below_t() -> None:
    report = verdict(
        ev(1, "C1", kind="read", strength=3.0, origin="domain:a.com"),
        ev(2, "C1", kind="read", strength=JUST_BELOW / 3.0, origin="domain:b.com"),
    )
    assert report.scores["C1"] < T
    assert report.claims == {"C1": "UNVERIFIED"}


@pytest.mark.parametrize("kind", ["time", "place"])
def test_claim_supported_by_c2pa_capture_for_time_and_place(kind: str) -> None:
    report = verdict(ev(1, "C1", strength=10.0, tags=[C.C2PA_CAPTURE]), claims=(kind,))
    assert report.claims == {"C1": "SUPPORTED"}


@pytest.mark.parametrize("kind", ["event", "source", "other"])
def test_claim_c2pa_capture_does_not_support_other_kinds(kind: str) -> None:
    report = verdict(ev(1, "C1", tags=[C.C2PA_CAPTURE]), claims=(kind,))
    assert report.claims == {"C1": "UNVERIFIED"}
    assert any("C2PA_CAPTURE counts only on items" in n for n in not_counted(report))


def test_claim_supported_by_c2pa_capture_missed_with_score_just_below_t() -> None:
    report = verdict(ev(1, "C1", strength=JUST_BELOW, tags=[C.C2PA_CAPTURE]), claims=("time",))
    assert report.claims == {"C1": "UNVERIFIED"}


# --- AC2: precedence -----------------------------------------------------------------------------


def test_ai_generated_wins_over_a_contradicted_claim() -> None:
    report = verdict(
        ev(1, "H:ai_generated", tags=[C.C2PA_AI]),
        ev(2, "C1", "contradicts", tags=[C.EARLIER_COPY]),
        claims=("time",),
    )
    assert report.verdict == "AI_GENERATED"
    assert report.claims == {"C1": "CONTRADICTED"}
    assert report.secondary_findings == ["C1 CONTRADICTED by EARLIER_COPY (E2)"]


def test_ai_generated_wins_over_manipulated() -> None:
    report = verdict(
        ev(1, "H:ai_generated", tags=[C.C2PA_AI]), ev(2, "H:manipulated", tags=[C.LOCAL_EDIT])
    )
    assert (report.integrity, report.verdict) == ("AI_GENERATED", "AI_GENERATED")
    assert report.secondary_findings == ["H:manipulated meets MANIPULATED by LOCAL_EDIT (E2)"]


def test_manipulated_wins_over_a_contradicted_claim() -> None:
    report = verdict(
        ev(1, "H:manipulated", tags=[C.LOCAL_EDIT]),
        ev(2, "C1", "contradicts", tags=[C.CONTEXT_CONTRA]),
    )
    assert report.verdict == "MANIPULATED"
    assert report.secondary_findings == ["C1 CONTRADICTED by CONTEXT_CONTRA (E2)"]


def test_conflict_gives_unverified_with_findings_kept() -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", tags=[C.C2PA_AI]),
        ev(3, "C1", "contradicts", tags=[C.EARLIER_COPY]),
    )
    assert (report.integrity, report.verdict) == ("CONFLICT", "UNVERIFIED")
    assert report.claims == {"C1": "CONTRADICTED"}
    assert report.secondary_findings == [
        "H:ai_generated meets AI_GENERATED by C2PA_AI (E2)",
        "C1 CONTRADICTED by EARLIER_COPY (E3)",
    ]
    assert any(n.startswith("conflict:") for n in report.notes)


def test_out_of_context_on_an_authentic_capture() -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "C1", "contradicts", tags=[C.EARLIER_COPY]),
        claims=("time",),
    )
    assert (report.integrity, report.verdict) == ("AUTHENTIC_CAPTURE", "OUT_OF_CONTEXT")
    assert report.secondary_findings == ["H:authentic meets AUTHENTIC_CAPTURE by C2PA_CAPTURE (E1)"]


def test_out_of_context_lists_every_contradicted_claim() -> None:
    report = verdict(
        ev(1, "C2", "contradicts", tags=[C.FACTCHECK_MATCH]),
        ev(2, "C1", "contradicts", origin="service:x", tags=[C.EARLIER_COPY, C.CONTEXT_CONTRA]),
        claims=("time", "place"),
    )
    assert report.verdict == "OUT_OF_CONTEXT"
    assert [(g.target, g.tag) for g in report.deciding_gates] == [
        ("C1", C.EARLIER_COPY),
        ("C1", C.CONTEXT_CONTRA),
        ("C2", C.FACTCHECK_MATCH),
    ]


# --- AC3: AUTHENTIC needs every time, place and event claim SUPPORTED (I10) -----------------------


def supported(number: int, claim: str) -> list[Item]:
    """Two read items from two origins that make `claim` SUPPORTED (score 2 ln 5 > T)."""
    return [
        ev(number, claim, kind="read", strength=5.0, origin="domain:a.com"),
        ev(number + 1, claim, kind="read", strength=5.0, origin="domain:b.com"),
    ]


def test_authentic_with_time_place_and_event_supported() -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        *supported(2, "C1"),
        *supported(4, "C2"),
        *supported(6, "C3"),
        claims=("time", "place", "event"),
    )
    assert report.claims == {"C1": "SUPPORTED", "C2": "SUPPORTED", "C3": "SUPPORTED"}
    assert report.verdict == "AUTHENTIC"


@pytest.mark.parametrize("unsupported", ["C1", "C2", "C3"])
def test_authentic_missed_when_one_required_claim_is_unverified(unsupported: str) -> None:
    items = [ev(1, "H:authentic", tags=[C.C2PA_CAPTURE])]
    for n, claim in enumerate(("C1", "C2", "C3")):
        if claim != unsupported:
            items.extend(supported(10 * (n + 1), claim))
    report = verdict(*items, claims=("time", "place", "event"))
    assert report.integrity == "AUTHENTIC_CAPTURE"
    assert report.verdict == "UNVERIFIED"
    assert any(f"AUTHENTIC needs claim {unsupported}" in n for n in missing(report))
    assert report.secondary_findings == ["H:authentic meets AUTHENTIC_CAPTURE by C2PA_CAPTURE (E1)"]


def test_source_and_other_claims_do_not_block_authentic() -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        *supported(2, "C1"),
        claims=("time", "source", "other"),
    )
    assert report.claims == {"C1": "SUPPORTED", "C2": "UNVERIFIED", "C3": "UNVERIFIED"}
    assert report.verdict == "AUTHENTIC"


def test_authentic_lists_the_c2pa_gates_of_its_claims() -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "C1", tags=[C.C2PA_CAPTURE]),
        claims=("time",),
    )
    assert report.verdict == "AUTHENTIC"
    assert [(g.target, g.tag) for g in report.deciding_gates] == [
        ("H:authentic", C.C2PA_CAPTURE),
        ("C1", C.C2PA_CAPTURE),
    ]


# --- AC4: confidence -----------------------------------------------------------------------------


def two_t(target: str, direction: str, tag: GateTag, second_origin: str) -> list[Item]:
    """Two tagged gate items of strength 10 in two groups: exactly 2T in magnitude."""
    return [
        ev(1, target, direction, strength=10.0, origin="subject", tags=[tag]),
        ev(2, target, direction, kind="read", strength=10.0, origin=second_origin, tags=[tag]),
    ]


@pytest.mark.parametrize(
    ("target", "direction", "tag", "expected"),
    [
        ("H:manipulated", "supports", C.LOCAL_EDIT, "MANIPULATED"),
        ("C1", "contradicts", C.EARLIER_COPY, "OUT_OF_CONTEXT"),
    ],
)
def test_confidence_high_needs_two_origins_and_2t(
    target: str, direction: str, tag: GateTag, expected: str
) -> None:
    high = verdict(*two_t(target, direction, tag, "domain:b.com"))
    assert (high.verdict, high.confidence) == (expected, "high")
    assert math.isclose(abs(high.scores[target]), 2 * T)
    # One origin (subject twice, two groups through different labels): medium.
    one_origin = verdict(*two_t(target, direction, tag, "subject"))
    assert (one_origin.verdict, one_origin.confidence) == (expected, "medium")
    # Two origins, score just below 2T: medium.
    items = two_t(target, direction, tag, "domain:b.com")
    weaker = ev(
        2, target, direction, kind="read", strength=JUST_BELOW, origin="domain:b.com", tags=[tag]
    )
    below = verdict(items[0], weaker)
    assert (below.verdict, below.confidence) == (expected, "medium")


def test_confidence_c2pa_tag_replaces_the_second_origin() -> None:
    high = verdict(
        ev(1, "H:ai_generated", strength=10.0, family="c2pa", tags=[C.C2PA_AI]),
        ev(2, "H:ai_generated", strength=10.0, family="exif"),
    )
    assert (high.verdict, high.confidence) == ("AI_GENERATED", "high")
    medium = verdict(ev(1, "H:ai_generated", tags=[C.C2PA_AI]))  # ln 20 < 2T
    assert (medium.verdict, medium.confidence) == ("AI_GENERATED", "medium")


def test_confidence_meta_ai_counts_the_corroborating_origin() -> None:
    other_origin = verdict(
        ev(1, "H:ai_generated", strength=10.0, family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", kind="read", strength=10.0, origin="domain:b.com"),
    )
    assert (other_origin.verdict, other_origin.confidence) == ("AI_GENERATED", "high")
    below_2t = verdict(
        ev(1, "H:ai_generated", strength=10.0, family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", kind="read", strength=2.0, origin="domain:b.com"),
    )
    assert (below_2t.verdict, below_2t.confidence) == ("AI_GENERATED", "medium")


def test_confidence_authentic_uses_the_weakest_deciding_score() -> None:
    capture = ev(1, "H:authentic", strength=20.0, family="c2pa", tags=[C.C2PA_CAPTURE])
    more = ev(2, "H:authentic", strength=20.0, family="exif")
    strong_claim = [
        ev(3, "C1", kind="read", strength=10.0, origin="domain:a.com"),
        ev(4, "C1", kind="read", strength=10.0, origin="domain:b.com"),
    ]
    assert verdict(capture, more, *strong_claim, claims=("time",)).confidence == "high"
    report = verdict(capture, more, *supported(3, "C1"), claims=("time",))  # C1: 2 ln 5 < 2T
    assert (report.verdict, report.confidence) == ("AUTHENTIC", "medium")


def test_confidence_authentic_counts_the_c2pa_gate_of_a_claim() -> None:
    """AC4: a C2PA tag among the deciding gate items, here on the time claim, allows high."""
    report = verdict(
        ev(1, "H:authentic", strength=20.0, family="match", tags=[C.ORIGIN_TRACED]),
        ev(2, "H:authentic", strength=20.0, family="exif"),
        ev(3, "C1", strength=20.0, family="c2pa", tags=[C.C2PA_CAPTURE]),
        ev(4, "C1", strength=20.0, family="exif"),
        claims=("time",),
    )
    assert [(g.target, g.tag) for g in report.deciding_gates] == [
        ("H:authentic", C.ORIGIN_TRACED),
        ("C1", C.C2PA_CAPTURE),
    ]
    assert (report.verdict, report.confidence) == ("AUTHENTIC", "high")


def test_confidence_authentic_without_c2pa_needs_two_origins_in_its_gate() -> None:
    items = [
        ev(1, "H:authentic", strength=20.0, family="match", tags=[C.ORIGIN_TRACED]),
        ev(2, "H:authentic", strength=20.0, family="exif"),
        ev(3, "C1", kind="read", strength=10.0, origin="domain:a.com"),
        ev(4, "C1", kind="read", strength=10.0, origin="domain:b.com"),
    ]
    assert verdict(*items, claims=("time",)).confidence == "medium"
    second = ev(
        5, "H:authentic", kind="read", strength=2.0, origin="domain:c.com", tags=[C.ORIGIN_TRACED]
    )
    assert verdict(*items, second, claims=("time",)).confidence == "high"


def test_gate_use_reports_the_own_origins_of_contradicting_items() -> None:
    """ADR-0015 section 5: merges apply to supporting items only, so two contradicting items of
    merged origins keep their own origins (two groups, two origins in the gate use)."""
    report = verdict(
        ev(
            1,
            "C1",
            "contradicts",
            kind="read",
            strength=10.0,
            origin="domain:b.com",
            tags=[C.EARLIER_COPY],
        ),
        ev(
            2,
            "C1",
            "contradicts",
            kind="read",
            strength=10.0,
            origin="domain:a.com",
            tags=[C.EARLIER_COPY],
        ),
        merges=[("domain:b.com", "domain:a.com")],
    )
    [use] = report.deciding_gates
    assert (use.evidence_ids, use.origins) == (["E1", "E2"], ["domain:a.com", "domain:b.com"])
    assert report.scores["C1"] == pytest.approx(-2 * math.log(10))  # two groups


def test_confidence_out_of_context_takes_the_best_claim() -> None:
    report = verdict(
        ev(1, "C1", "contradicts", tags=[C.EARLIER_COPY]),  # medium on its own
        ev(2, "C2", "contradicts", strength=10.0, tags=[C.EARLIER_COPY]),
        ev(
            3,
            "C2",
            "contradicts",
            kind="read",
            strength=10.0,
            origin="domain:b.com",
            tags=[C.EARLIER_COPY],
        ),
        claims=("time", "place"),
    )
    assert (report.verdict, report.confidence) == ("OUT_OF_CONTEXT", "high")


def test_confidence_none_for_unverified() -> None:
    assert (
        verdict(ev(1, "H:ai_generated", strength=JUST_BELOW, tags=[C.C2PA_AI])).confidence == "none"
    )


# --- AC5 and AC6: missing notes, determinism (properties) ----------------------------------------

TARGETS = ("C1", "C2", "C3", *HYPOTHESES)
ORIGINS = ("subject", "agent", "domain:a.com", "domain:b.com", "service:x")
KIND_STRENGTH = {"computed": 20.0, "read": 10.0, "observed": 3.0, "inferred": 2.0, "detector": 3.0}


@st.composite
def boards(draw: st.DrawFn) -> tuple[list[Item], list[tuple[str, str]]]:
    count = draw(st.integers(min_value=0, max_value=10))
    items: list[Item] = []
    for n in range(1, count + 1):
        kind = draw(st.sampled_from(sorted(KIND_STRENGTH)))
        items.append(
            ev(
                n,
                draw(st.sampled_from(TARGETS)),
                draw(st.sampled_from(["supports", "contradicts"])),
                kind=kind,
                strength=draw(st.floats(min_value=1.0, max_value=KIND_STRENGTH[kind])),
                origin=draw(st.sampled_from(ORIGINS)),
                family=draw(st.sampled_from(["exif", "c2pa", "match"])),
                tags=draw(st.lists(st.sampled_from(list(GateTag)), max_size=3, unique=True)),
            )
        )
    merges = draw(
        st.lists(st.tuples(st.sampled_from(ORIGINS), st.sampled_from(ORIGINS)), max_size=2)
    )
    return items, [(a, b) for a, b in merges if a != b]


CLAIM_KINDS = ("time", "event", "source")


@pytest.mark.slow
@settings(max_examples=200, deadline=None)
@given(boards())
def test_unverified_always_has_a_missing_note(
    drawn: tuple[list[Item], list[tuple[str, str]]],
) -> None:
    items, merges = drawn
    report = verdict(*items, claims=CLAIM_KINDS, merges=merges)
    assert (report.verdict == "UNVERIFIED") == (report.confidence == "none")
    if report.verdict == "UNVERIFIED":
        assert missing(report)
        assert report.deciding_gates == []
    else:
        assert not missing(report)
        assert report.deciding_gates


@pytest.mark.slow
@settings(max_examples=200, deadline=None)
@given(boards(), st.randoms(use_true_random=False))
def test_same_board_gives_an_identical_report(
    drawn: tuple[list[Item], list[tuple[str, str]]], rng: random.Random
) -> None:
    items, merges = drawn
    first = verdict(*items, claims=CLAIM_KINDS, merges=merges)
    shuffled = list(items)
    rng.shuffle(shuffled)
    again = verdict(*shuffled, claims=CLAIM_KINDS, merges=list(reversed(merges)))
    assert again.model_dump_json() == first.model_dump_json()


@pytest.mark.slow
@settings(max_examples=200, deadline=None)
@given(boards())
def test_exact_ratios_match_the_displayed_scores(
    drawn: tuple[list[Item], list[tuple[str, str]]],
) -> None:
    """Thresholds use `likelihood_ratios`; it is exp(score) without rounding (same targets)."""
    items, merges = drawn
    board = make_board(items, CLAIM_KINDS, merges)
    ratios, scores = likelihood_ratios(board), score_targets(board)
    assert list(ratios) == list(scores)
    for target, ratio in ratios.items():
        log_ratio = math.log(ratio.numerator) - math.log(ratio.denominator)
        assert math.isclose(log_ratio, scores[target].score, rel_tol=1e-12, abs_tol=1e-12)


def test_threshold_is_decided_on_the_exact_ratio() -> None:
    """Strengths 2 and 5 are a ratio of exactly 10 although ln 2 + ln 5 rounds below T."""
    report = verdict(
        ev(1, "H:manipulated", strength=2.0, tags=[C.LOCAL_EDIT]),
        ev(2, "H:manipulated", strength=5.0, origin="domain:a.com"),
    )
    assert report.verdict == "MANIPULATED"
    below = verdict(
        ev(1, "H:manipulated", strength=2.0, tags=[C.LOCAL_EDIT]),
        ev(2, "H:manipulated", strength=4.999999, origin="domain:a.com"),
    )
    assert below.verdict == "UNVERIFIED"
    assert any(
        "(likelihood ratio >= 10); it is 2.303 (ratio 9.999998)" in n for n in missing(below)
    )


def test_report_is_stable_when_claims_are_reordered() -> None:
    items = [
        ev(1, "C2", "contradicts", tags=[C.EARLIER_COPY]),
        ev(2, "C1", "contradicts", tags=[C.EARLIER_COPY]),
    ]
    board = make_board(items, claims=("time", "place"))
    reordered = board.model_copy(update={"claims": list(reversed(board.claims))})
    tags = tags_of(board, items)
    assert derive_verdict(reordered, tags) == derive_verdict(board, tags)
    assert list(derive_verdict(reordered, tags).claims) == ["C1", "C2"]


# --- Tags: recomputed only, never the stored ones ------------------------------------------------


def test_stored_gate_tags_are_ignored() -> None:
    item = ev(1, "C1", "contradicts")
    stored = item.evidence.model_copy(update={"gate_tags": [C.EARLIER_COPY]})
    board = make_board([Item(stored, ())])
    assert derive_verdict(board, {}).verdict == "UNVERIFIED"
    assert derive_verdict(board, {"E1": frozenset({C.EARLIER_COPY})}).verdict == "OUT_OF_CONTEXT"


def test_tags_for_unknown_evidence_ids_are_ignored() -> None:
    board = make_board([ev(1, "C1", "contradicts")])
    assert derive_verdict(board, {"E9": frozenset({C.EARLIER_COPY})}).verdict == "UNVERIFIED"


def test_tags_for_a_target_not_on_the_board_do_not_count() -> None:
    report = verdict(ev(1, "C9", "contradicts", tags=[C.EARLIER_COPY]))
    assert report.verdict == "UNVERIFIED"
    assert any(
        "for C9 (contradicts), which is not a claim on the board" in n for n in not_counted(report)
    )


# --- AC7: gate items (I11, ADR-0007) -------------------------------------------------------------


def test_adr_0007_observed_items_do_not_satisfy_a_gate() -> None:
    items = [
        ev(
            n,
            "C1",
            "contradicts",
            kind="observed",
            strength=3.0,
            origin=f"domain:{d}.com",
            tags=[C.EARLIER_COPY],
        )
        for n, d in ((1, "a"), (2, "b"), (3, "c"))
    ]
    report = verdict(*items, claims=("time",))
    assert math.isclose(report.scores["C1"], -3 * math.log(3))
    assert report.scores["C1"] <= -T
    assert (report.claims["C1"], report.verdict) == ("UNVERIFIED", "UNVERIFIED")
    assert (
        "not counted: E1, E2, E3 carry EARLIER_COPY for C1 (contradicts) as observed evidence, "
        "which counts for no gate; cite the file as computed or read evidence" in report.notes
    )
    assert any("OUT_OF_CONTEXT needs a contradicting gate item" in n for n in missing(report))


def test_adr_0007_the_same_file_as_computed_decides() -> None:
    report = verdict(ev(1, "C1", "contradicts", tags=[C.EARLIER_COPY]), claims=("time",))
    assert (report.claims["C1"], report.verdict) == ("CONTRADICTED", "OUT_OF_CONTEXT")
    assert not_counted(report) == []


@dataclass(frozen=True)
class Gate:
    tag: GateTag
    target: str
    direction: str
    other_target: str

    def status(self, report: VerdictReport) -> str:
        return report.claims["C1"] if self.target == "C1" else report.media_integrity()


GATES = {
    "AI_GENERATED": [
        Gate(C.C2PA_AI, "H:ai_generated", "supports", "H:manipulated"),
    ],  # ORIGIN_AI and META_AI need a second item: see test_origin_ai_alone_is_not_ai_generated
    "MANIPULATED": [Gate(C.LOCAL_EDIT, "H:manipulated", "supports", "H:ai_generated")],
    "AUTHENTIC_CAPTURE": [
        Gate(C.C2PA_CAPTURE, "H:authentic", "supports", "H:manipulated"),
        Gate(C.ORIGIN_TRACED, "H:authentic", "supports", "H:ai_generated"),
    ],
    "CONTRADICTED": [
        Gate(tag, "C1", "contradicts", "C2")
        for tag in (C.EARLIER_COPY, C.CONTEXT_CONTRA, C.FACTCHECK_MATCH)
    ],
    "SUPPORTED": [Gate(C.C2PA_CAPTURE, "C1", "supports", "C2")],
}
GATE_CASES = [
    pytest.param(status, gate, id=f"{status}-{gate.tag}")
    for status, gates in GATES.items()
    for gate in gates
]
OPPOSITE = {"supports": "contradicts", "contradicts": "supports"}
GATE_CLAIMS = ("time", "time")


@pytest.mark.parametrize(
    ("kind", "strength"), [("computed", 20.0), ("read", 10.0)], ids=["computed", "read"]
)
@pytest.mark.parametrize(("status", "gate"), GATE_CASES)
def test_gate_on_a_gate_item_is_satisfied(
    status: str, gate: Gate, kind: str, strength: float
) -> None:
    report = verdict(
        ev(1, gate.target, gate.direction, kind=kind, strength=strength, tags=[gate.tag]),
        claims=GATE_CLAIMS,
    )
    assert gate.status(report) == status
    assert not_counted(report) == []


def test_weak_item_with_a_misplaced_tag_is_not_told_to_cite_as_computed() -> None:
    report = verdict(ev(1, "H:authentic", kind="observed", strength=1.0, tags=[C.LOCAL_EDIT]))
    assert not_counted(report) == [
        "not counted: E1 carries LOCAL_EDIT for H:authentic (supports) as observed evidence, "
        "which counts for no gate (it still counts for the conflict check); LOCAL_EDIT counts "
        "only on computed or read items supporting H:manipulated"
    ]


def test_weak_item_note_says_a_conflict_tag_does_not_count_for_the_conflict_check() -> None:
    report = verdict(ev(1, "H:ai_generated", kind="detector", strength=1.0, tags=[C.C2PA_AI]))
    [note] = not_counted(report)
    assert (
        "which counts for no gate (it still counts for the conflict check); cite the file" in note
    )


@pytest.mark.parametrize("weak", ["observed", "inferred", "detector"])
@pytest.mark.parametrize(("status", "gate"), GATE_CASES)
def test_gate_tag_on_a_weak_item_does_not_satisfy(status: str, gate: Gate, weak: str) -> None:
    report = verdict(
        ev(1, gate.target, gate.direction),  # the score, without a tag
        ev(2, gate.target, gate.direction, kind=weak, strength=1.0, tags=[gate.tag]),
        claims=GATE_CLAIMS,
    )
    assert gate.status(report) != status
    assert any(
        n.startswith(f"not counted: E2 carries {gate.tag}") and weak in n for n in report.notes
    )


@pytest.mark.parametrize(("status", "gate"), GATE_CASES)
def test_gate_tag_for_another_target_does_not_satisfy(status: str, gate: Gate) -> None:
    report = verdict(
        ev(1, gate.target, gate.direction),
        ev(2, gate.other_target, gate.direction, strength=1.0, tags=[gate.tag]),
        claims=GATE_CLAIMS,
    )
    assert gate.status(report) != status
    if gate.other_target.startswith("H:"):  # on claim C2 the tag counts, for C2
        assert any(n.startswith(f"not counted: E2 carries {gate.tag}") for n in report.notes)


@pytest.mark.parametrize(("status", "gate"), GATE_CASES)
def test_gate_tag_in_the_other_direction_does_not_satisfy(status: str, gate: Gate) -> None:
    report = verdict(
        ev(1, gate.target, gate.direction),
        ev(2, gate.target, OPPOSITE[gate.direction], strength=1.0, tags=[gate.tag]),
        claims=GATE_CLAIMS,
    )
    assert gate.status(report) != status
    assert any(n.startswith(f"not counted: E2 carries {gate.tag}") for n in report.notes)


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize("target", ["C1", *HYPOTHESES])
def test_c2pa_ai_on_a_read_item_for_any_target_triggers_conflict(
    target: str, direction: str
) -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(
            2, target, direction, kind="read", strength=1.0, origin="domain:a.com", tags=[C.C2PA_AI]
        ),
    )
    assert report.integrity == "CONFLICT"
    assert report.verdict == "UNVERIFIED"


# --- ADR-0008: META_AI conflicts with a capture; AUTHENTIC needs a context claim; strength 1 -----


def test_meta_ai_conflicts_with_a_signed_capture() -> None:
    report = verdict(
        ev(1, "H:authentic", family="c2pa", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", family="exif", tags=[C.META_AI]),
        ev(3, "H:ai_generated", kind="read", strength=10.0, origin="domain:a.com"),
    )
    assert (report.integrity, report.verdict, report.confidence) == (
        "CONFLICT",
        "UNVERIFIED",
        "none",
    )
    assert report.secondary_findings == [
        "H:ai_generated meets AI_GENERATED by META_AI (E2; corroborated by E3)"
    ]
    [conflict] = [n for n in report.notes if n.startswith("conflict:")]
    assert "C2PA_CAPTURE (E1) and META_AI (E2)" in conflict


def test_meta_ai_on_a_weak_item_conflicts() -> None:
    """ADR-0013 section 6 (B-018): the conflict check reads items of every kind."""
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", kind="detector", strength=1.0, tags=[C.META_AI]),
        claims=(),
    )
    assert report.integrity == "CONFLICT"
    [note] = not_counted(report)
    assert "META_AI" in note
    assert "(it still counts for the conflict check)" in note


@pytest.mark.parametrize("claims", [(), ("source",), ("other",), ("source", "other")])
def test_authentic_needs_a_time_place_or_event_claim(claims: tuple[str, ...]) -> None:
    report = verdict(ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]), claims=claims)
    assert (report.integrity, report.verdict, report.confidence) == (
        "AUTHENTIC_CAPTURE",
        "UNVERIFIED",
        "none",
    )
    assert report.secondary_findings == ["H:authentic meets AUTHENTIC_CAPTURE by C2PA_CAPTURE (E1)"]
    assert (
        "missing: AUTHENTIC needs at least one time, place or event claim; the claimed context "
        "was not tested" in report.notes
    )


def test_strength_one_is_not_a_second_origin_for_supported() -> None:
    weather = ev(1, "C1", origin="service:open-meteo", family="weather")
    blog = ev(2, "C1", kind="read", strength=1.0, origin="domain:blog.com")
    assert verdict(weather, blog, claims=("place",)).claims == {"C1": "UNVERIFIED"}
    stronger = ev(2, "C1", kind="read", strength=1.5, origin="domain:blog.com")
    assert verdict(weather, stronger, claims=("place",)).claims == {"C1": "SUPPORTED"}


def test_strength_one_does_not_corroborate_meta_ai() -> None:
    meta = ev(1, "H:ai_generated", strength=10.0, family="exif", tags=[C.META_AI])
    page = ev(2, "H:ai_generated", kind="read", strength=1.0, origin="domain:b.com")
    report = verdict(meta, page)
    assert report.verdict == "UNVERIFIED"
    assert any(
        "META_AI on E1; the items that say it is AI-generated have subject as their only "
        "origin" in n
        for n in missing(report)
    )
    page_2 = ev(2, "H:ai_generated", kind="read", strength=2.0, origin="domain:b.com")
    assert verdict(meta, page_2).verdict == "AI_GENERATED"


def test_strength_one_is_not_a_second_origin_for_high_confidence() -> None:
    items = [
        ev(1, "H:manipulated", family="ela", tags=[C.LOCAL_EDIT]),
        ev(2, "H:manipulated", family="match"),
    ]
    weightless = ev(
        3, "H:manipulated", kind="read", strength=1.0, origin="domain:a.com", tags=[C.LOCAL_EDIT]
    )
    report = verdict(*items, weightless)
    assert (report.verdict, report.confidence) == ("MANIPULATED", "medium")
    assert [g.evidence_ids for g in report.deciding_gates] == [["E1"]]
    weighted = ev(
        3, "H:manipulated", kind="read", strength=2.0, origin="domain:a.com", tags=[C.LOCAL_EDIT]
    )
    assert verdict(*items, weighted).confidence == "high"


def test_strength_one_gate_carrier_does_not_decide_the_adr_0007_board() -> None:
    observed = [
        ev(
            n,
            "C1",
            "contradicts",
            kind="observed",
            strength=3.0,
            origin=f"domain:{d}.com",
            tags=[C.EARLIER_COPY],
        )
        for n, d in ((1, "a"), (2, "b"), (3, "c"))
    ]
    carrier = ev(4, "C1", "contradicts", strength=1.0, family="firstseen", tags=[C.EARLIER_COPY])
    report = verdict(*observed, carrier, claims=("time",))
    assert (report.claims["C1"], report.verdict) == ("UNVERIFIED", "UNVERIFIED")
    assert (
        "not counted: E4 carries EARLIER_COPY for C1 (contradicts) at strength 1, which adds no "
        "weight and counts for no gate" in report.notes
    )
    weighted = ev(4, "C1", "contradicts", strength=1.5, family="firstseen", tags=[C.EARLIER_COPY])
    assert verdict(*observed, weighted, claims=("time",)).verdict == "OUT_OF_CONTEXT"


@pytest.mark.parametrize(("status", "gate"), GATE_CASES)
def test_gate_tag_on_a_strength_one_item_does_not_satisfy(status: str, gate: Gate) -> None:
    report = verdict(
        ev(1, gate.target, gate.direction),  # the score, without a tag
        ev(2, gate.target, gate.direction, kind="read", strength=1.0, tags=[gate.tag]),
        claims=GATE_CLAIMS,
    )
    assert gate.status(report) != status
    assert any(
        n.startswith(f"not counted: E2 carries {gate.tag}") and "strength 1" in n
        for n in report.notes
    )


@pytest.mark.parametrize("tag", [C.C2PA_AI, C.ORIGIN_AI, C.META_AI])
def test_conflict_check_still_sees_strength_one_items(tag: GateTag) -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", kind="read", strength=1.0, origin="domain:a.com", tags=[tag]),
    )
    assert report.integrity == "CONFLICT"


def test_context_claim_note_even_when_authentic_is_not_the_closest_verdict() -> None:
    """The AUTHENTIC_CAPTURE condition holds, but the only claim is a `source` claim that is
    strongly contradicted without a gate: OUT_OF_CONTEXT is closest, and the note still says
    why AUTHENTIC was not given."""
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "C1", "contradicts", family="match"),
        ev(3, "C1", "contradicts", kind="read", strength=10.0, origin="domain:a.com"),
        claims=("source",),
    )
    assert (report.integrity, report.verdict) == ("AUTHENTIC_CAPTURE", "UNVERIFIED")
    assert any("OUT_OF_CONTEXT needs a contradicting gate item" in n for n in missing(report))
    assert (
        "missing: AUTHENTIC needs at least one time, place or event claim; the claimed context "
        "was not tested" in report.notes
    )
    assert (
        report.notes.count(
            "missing: AUTHENTIC needs at least one time, place or event claim; the claimed context "
            "was not tested"
        )
        == 1
    )


def test_meta_ai_on_a_strength_one_item_is_not_a_gate() -> None:
    report = verdict(
        ev(1, "H:ai_generated", strength=1.0, family="exif", tags=[C.META_AI]),
        ev(2, "H:ai_generated", kind="read", strength=10.0, origin="domain:b.com"),
    )
    assert report.verdict == "UNVERIFIED"
    assert (
        "not counted: E1 carries META_AI for H:ai_generated (supports) at strength 1, which adds "
        "no weight and counts for no gate (it still counts for the conflict check)" in report.notes
    )


def test_strength_one_capture_note_names_the_conflict_check() -> None:
    report = verdict(ev(1, "H:authentic", strength=1.0, tags=[C.C2PA_CAPTURE]), claims=())
    assert not_counted(report) == [
        "not counted: E1 carries C2PA_CAPTURE for H:authentic (supports) at strength 1, which "
        "adds no weight and counts for no gate (it still counts for the conflict check)"
    ]


def test_authentic_with_only_an_event_claim() -> None:
    report = verdict(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]), *supported(2, "C1"), claims=("event",)
    )
    assert (report.claims, report.verdict) == ({"C1": "SUPPORTED"}, "AUTHENTIC")


# --- M2-12 AC1, 8.3 step 0: a predicate error makes the verdict UNVERIFIED (ADR-0012) ----------


def authentic_board_items() -> tuple[Item, ...]:
    """A board that is AUTHENTIC (medium) with its tags, plus a META_AI item whose tags are lost."""
    return (
        ev(1, "H:authentic", family="c2pa", tags=[C.C2PA_CAPTURE]),
        ev(2, "C1", family="c2pa-time", tags=[C.C2PA_CAPTURE]),
        ev(3, "H:ai_generated", strength=5.0, family="exif"),  # its META_AI is unknown
    )


def test_predicate_error_turns_an_authentic_board_unverified() -> None:
    items = authentic_board_items()
    board = make_board(items, claims=("time",))
    tags = tags_of(board, items)
    assert derive_verdict(board, tags).verdict == "AUTHENTIC"
    report = derive_verdict(board, tags, frozenset({"E3"}))
    assert (report.verdict, report.confidence, report.integrity) == (
        "UNVERIFIED",
        "none",
        "AUTHENTIC_CAPTURE",
    )
    assert report.claims == {"C1": "SUPPORTED"}
    assert report.deciding_gates == []
    assert report.secondary_findings == [
        "H:authentic meets AUTHENTIC_CAPTURE by C2PA_CAPTURE (E1)",
        "the computed tags alone give AUTHENTIC (medium confidence) by C2PA_CAPTURE (E1), "
        "C2PA_CAPTURE (E2); the gate tags of E3 are unknown",
    ]
    assert (
        "predicate error: E3 (out/e3.json): gate tags unknown (irr.test/1); the verdict is "
        "UNVERIFIED until the error is fixed" in report.notes
    )
    assert missing(report)[0].startswith(
        "missing: every verdict needs the predicate errors fixed: the gate tags of E3 are unknown"
    )


@pytest.mark.parametrize(
    ("items", "would_be"),
    [
        ((ev(1, "H:ai_generated", tags=[C.C2PA_AI]),), "AI_GENERATED"),
        ((ev(1, "H:manipulated", tags=[C.LOCAL_EDIT]),), "MANIPULATED"),
        ((ev(1, "C1", "contradicts", tags=[C.EARLIER_COPY]),), "OUT_OF_CONTEXT"),
    ],
)
def test_predicate_error_on_any_item_holds_every_verdict(
    items: tuple[Item, ...], would_be: str
) -> None:
    """The error may be on an item that decides nothing (here a weak observation)."""
    weak = ev(9, "H:authentic", kind="observed", strength=1.0)
    board = make_board((*items, weak))
    tags = tags_of(board, (*items, weak))
    assert derive_verdict(board, tags).verdict == would_be
    report = derive_verdict(board, tags, frozenset({"E9"}))
    assert (report.verdict, report.confidence, report.deciding_gates) == ("UNVERIFIED", "none", [])
    assert any(
        f.startswith(f"the computed tags alone give {would_be}") for f in report.secondary_findings
    )
    assert [n for n in report.notes if n.startswith("predicate error:")] == [
        "predicate error: E9 (out/e9.json): gate tags unknown (irr.test/1); the verdict is "
        "UNVERIFIED until the error is fixed"
    ]


def test_predicate_errors_give_one_note_per_item_and_ignore_unknown_ids() -> None:
    items = (ev(1, "H:ai_generated", tags=[C.C2PA_AI]), ev(2, "H:authentic"), ev(3, "C1"))
    board = make_board(items)
    tags = tags_of(board, items)
    report = derive_verdict(board, tags, frozenset({"E3", "E1", "E77"}))
    assert [n.split(" (")[0] for n in report.notes if n.startswith("predicate error:")] == [
        "predicate error: E1",
        "predicate error: E3",
    ]
    assert derive_verdict(board, tags, frozenset({"E77"})) == derive_verdict(board, tags)


def test_predicate_error_on_an_unverified_board_adds_no_would_be_finding() -> None:
    items = (ev(1, "H:authentic"),)
    board = make_board(items)
    report = derive_verdict(board, tags_of(board, items), frozenset({"E1"}))
    assert report.verdict == "UNVERIFIED"
    assert not any("computed tags alone" in f for f in report.secondary_findings)
    assert any(n.startswith("predicate error: E1") for n in report.notes)


def test_predicate_error_and_conflict_are_both_reported() -> None:
    items = (
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:ai_generated", tags=[C.C2PA_AI]),
        ev(3, "C1"),
    )
    board = make_board(items)
    report = derive_verdict(board, tags_of(board, items), frozenset({"E3"}))
    assert (report.verdict, report.integrity) == ("UNVERIFIED", "CONFLICT")
    prefixes = [n.split(":")[0] for n in report.notes]
    assert prefixes[:2] == ["conflict", "predicate error"]
    assert "missing: every verdict needs the predicate errors fixed" in missing(report)[0]
    assert "missing: every verdict needs the conflict resolved" in missing(report)[1]


def test_a_computed_item_at_a_detector_maximum_leaves_the_cap() -> None:
    """EVIDENCE-RULES I3 and section 4 (maintainer decision, M3-11): a computed item that reaches
    the maximum a detector item set in its group is new non-detector evidence, so that part no
    longer shares the detector cap. Two detector parts of 3 count as ln 5 together; with a
    computed 3 in the first group they count as ln 3 + ln 3."""
    base = [
        ev(1, "H:manipulated", "contradicts", strength=1.0, family="x"),
        ev(2, "H:manipulated", "contradicts", kind="detector", strength=3.0, family="x"),
        ev(3, "H:manipulated", "contradicts", kind="detector", strength=3.0, family="y"),
    ]
    before = score_targets(make_board(base))["H:manipulated"].score
    weaker = ev(4, "H:manipulated", "contradicts", strength=1.0, family="x")
    same = score_targets(make_board([*base, weaker]))["H:manipulated"].score
    reached = ev(4, "H:manipulated", "contradicts", strength=3.0, family="x")
    after = score_targets(make_board([*base, reached]))["H:manipulated"].score
    assert before == pytest.approx(-math.log(5))
    assert same == before  # no stronger than the group's computed item: nothing changes
    assert after == pytest.approx(-2 * math.log(3))


# --- M4-14, maintainer 2026-11-13: a flagged row never lifts a conflict ----------------------


@pytest.mark.parametrize("capture", [C.C2PA_CAPTURE, C.ORIGIN_TRACED])
def test_a_held_conflict_tag_still_withholds_the_verdict(capture: GateTag) -> None:
    """`NEAR_LIMIT_HOLD` (a flagged row withheld ORIGIN_AI or LOCAL_EDIT) is read by 8.1 step 1
    as the withheld tag: with a capture-side tag there is a conflict and no verdict."""
    report = verdict(
        ev(1, "H:authentic", tags=[capture]),
        ev(2, "H:ai_generated", kind="read", strength=2.0, family="firstseen",
           origin="domain:a.com", tags=[C.NEAR_LIMIT_HOLD]),
        claims=("time",),
    )  # fmt: skip
    assert report.integrity == "CONFLICT"
    assert report.verdict == "UNVERIFIED"
    note = next(n for n in report.notes if n.startswith("conflict: "))
    assert f"{capture} (E1)" in note
    assert "NEAR_LIMIT_HOLD (E2)" in note


def test_a_held_tag_alone_decides_nothing() -> None:
    report = verdict(
        ev(1, "H:ai_generated", kind="read", strength=10.0, family="firstseen",
           origin="domain:a.com", tags=[C.NEAR_LIMIT_HOLD]),
    )  # fmt: skip
    assert report.integrity != "CONFLICT"
    assert report.verdict not in ("AI_GENERATED", "MANIPULATED")
