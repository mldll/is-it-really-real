"""Adversarial tests for task M3-10: the provenance conflict pairs and the `ORIGIN_AI`
corroboration rule (ADR-0016 sections 3-4, EVIDENCE-RULES 8.1 steps 1-2, I1, I11, I15).

Each docstring names the rule under attack. A failing test is an attack the rules forbid but the
code allows. Tests marked "Holds." document attacks that were tried and failed.

The M3 predicates do not exist yet (M3-06), so tags come from the test predicate of
`tests/test_board_verdict.py` (`irr.test/1`, the cited object's `tags` field) and the attacks run
at the `derive_verdict` level.
"""

import itertools
from collections.abc import Iterator
from typing import Any

import pytest
from irr_common.board_gates import GateTag, clear_gates_for_tests, register_gate
from irr_common.board_rules import derive_verdict

from tests.test_board_verdict import (
    TEST_SCHEMA,
    Item,
    ev,
    make_board,
    missing,
    tags_from_file,
    tags_of,
    verdict,
)

C = GateTag
AI_TAGS = (C.C2PA_AI, C.ORIGIN_AI, C.META_AI)


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


def conflict_notes(*items: Item) -> list[str]:
    return [n for n in verdict(*items).notes if n.startswith("conflict:")]


# --- Broken -------------------------------------------------------------------------------------

# Ways to cite an ORIGIN_AI page so that the item is not a supporting gate item for
# H:ai_generated: a weak kind, strength 1, the other direction, another target.
DEMOTIONS: dict[str, dict[str, Any]] = {
    "observed": {"kind": "observed", "strength": 3.0},
    "inferred": {"kind": "inferred", "strength": 2.0},
    "strength-1": {"kind": "read", "strength": 1.0},
    "contradicts": {"kind": "read", "strength": 5.0, "direction": "contradicts"},
    "other-target": {"kind": "read", "strength": 5.0, "target": "H:manipulated"},
}


def demoted_origin_ai(number: int, origin: str, how: str) -> Item:
    fields = dict(DEMOTIONS[how])
    target = str(fields.pop("target", "H:ai_generated"))
    direction = str(fields.pop("direction", "supports"))
    return ev(
        number,
        target,
        direction,
        kind=str(fields["kind"]),
        strength=float(fields["strength"]),
        origin=origin,
        tags=[C.ORIGIN_AI],
    )


@pytest.mark.parametrize("how", list(DEMOTIONS))
def test_the_origin_ai_page_corroborates_meta_ai_whatever_its_item_is_cited_as(how: str) -> None:
    """Since ADR-0029 (8.1 step 2: two distinct canonical origins, one outside) the page
    corroborates the subject's `META_AI` whether its `ORIGIN_AI` item is a gate item or
    demoted: the verdict no longer depends on the kind the agent picks (the monotonicity this
    attack found broken). The M3-10 text below described the rule ADR-0029 replaced.

    8.1 step 2 and I15: the corroborating item's canonical origin "differs from that of every
    `META_AI` and every `ORIGIN_AI` item"; "nor [can] the page the `ORIGIN_AI` statement was read
    from" corroborate. I15: no `AI_GENERATED` without an outside origin "that no `ORIGIN_AI` or
    `META_AI` item has".

    `_ai_generated` collects the excluded origins only from `ORIGIN_AI`/`META_AI` carriers that
    are supporting gate items for H:ai_generated (`weak = carrying(items, ...)`). An
    `ORIGIN_AI` item on page domain:b cited as observed, at strength 1, contradicting, or for
    another target drops domain:b from the excluded set, and a `read` item quoting the same
    page (its AI statement) then corroborates the subject's `META_AI`: `AI_GENERATED`.

    Monotonicity is broken too: cite the same `ORIGIN_AI` page as a supporting `read` item
    (stronger evidence) and the verdict is `UNVERIFIED` (control at the end); demote it and the
    verdict becomes `AI_GENERATED`. The kind the agent picks decides whether a phrase page
    counts as independent corroboration (cf. ADR-0013 section 6 for conflicts).
    """
    meta = ev(1, "H:ai_generated", kind="computed", strength=20.0, tags=[C.META_AI])
    page = ev(3, "H:ai_generated", kind="read", strength=5.0, origin="domain:b.com")
    as_gate = ev(
        2, "H:ai_generated", kind="read", strength=5.0, origin="domain:b.com", tags=[C.ORIGIN_AI]
    )
    assert verdict(meta, as_gate, page).integrity == "AI_GENERATED"
    report = verdict(meta, demoted_origin_ai(2, "domain:b.com", how), page)
    assert report.integrity == "AI_GENERATED", report.notes


@pytest.mark.parametrize("how", ["observed", "strength-1"])
def test_two_ai_statement_pages_are_two_origins_however_one_is_cited(how: str) -> None:
    """Since ADR-0029 two sites that each state the picture is AI-generated are two outside
    origins, whether the second site's `ORIGIN_AI` item is a gate item or demoted, so the
    verdict no longer depends on the kind chosen. The M3-10 text below described the rule
    ADR-0029 replaced.

    8.1 step 2, I15 (ADR-0016 section 3: "a phrase on a page can be negated or quoted"): two
    pages that each only state "AI-generated" by rule are two `ORIGIN_AI` items, and an
    `ORIGIN_AI` item needs an outside origin that no `ORIGIN_AI` item has; two `ORIGIN_AI`
    gate items on domain:a and domain:b correctly give `UNKNOWN`.

    Citing page domain:b's `ORIGIN_AI` record as observed (or at strength 1) next to a `read`
    item quoting domain:b's statement gives `AI_GENERATED` from `ORIGIN_AI` on domain:a,
    "corroborated" by the other phrase page, with `high` confidence (20 x 5 = 100, two origins).
    """
    origin_ai = ev(
        1,
        "H:ai_generated",
        kind="computed",
        strength=20.0,
        origin="domain:a.com",
        tags=[C.ORIGIN_AI],
    )
    page = ev(3, "H:ai_generated", kind="read", strength=5.0, origin="domain:b.com")
    report = verdict(origin_ai, demoted_origin_ai(2, "domain:b.com", how), page)
    assert report.integrity == "AI_GENERATED", report.notes
    as_gate = ev(2, "H:ai_generated", kind="read", strength=5.0, origin="domain:b.com",
                 tags=[C.ORIGIN_AI])  # fmt: skip
    assert verdict(origin_ai, as_gate, page).integrity == "AI_GENERATED"


# --- Holds: ORIGIN_AI / META_AI corroboration ---------------------------------------------------


def test_origin_ai_alone_at_the_kind_cap_is_not_ai_generated() -> None:
    """Holds. M3-10 AC2: `ORIGIN_AI` alone above T is `UNKNOWN`; the missing note names the tag
    and its origin."""
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", tags=[C.ORIGIN_AI])
    )
    assert (report.integrity, report.verdict) == ("UNKNOWN", "UNVERIFIED")
    assert any("ORIGIN_AI on E1" in n and "domain:a.com" in n for n in missing(report))


@pytest.mark.parametrize(
    "corroborator",
    [
        {"origin": "agent", "kind": "read"},
        {"origin": "domain:a.com", "kind": "read"},  # the ORIGIN_AI page itself
        {"origin": "domain:b.com", "kind": "observed"},
        {"origin": "domain:b.com", "kind": "detector"},
        {"origin": "domain:b.com", "kind": "read", "strength": 1.0},
        {"origin": "domain:b.com", "kind": "read", "direction": "contradicts"},
        {"origin": "domain:b.com", "kind": "read", "target": "H:manipulated"},
    ],
    ids=[
        "agent",
        "own-page",
        "observed",
        "detector",
        "strength-1",
        "contradicts",
        "other-target",
    ],
)
def test_origin_ai_bad_corroborators_do_not_decide(corroborator: dict[str, Any]) -> None:
    """Holds. 8.1 step 2 (ADR-0029): the second origin is a supporting gate item for
    H:ai_generated of another canonical origin than the page, never the agent's."""
    c = dict(corroborator)
    strength = float(c.pop("strength", 3.0 if c["kind"] in ("observed", "detector") else 5.0))
    second = ev(
        2,
        str(c.pop("target", "H:ai_generated")),
        str(c.pop("direction", "supports")),
        kind=str(c.pop("kind")),
        strength=strength,
        origin=str(c.pop("origin")),
        tags=list(c.pop("tags", [])),
    )
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", tags=[C.ORIGIN_AI]), second
    )
    assert report.integrity != "AI_GENERATED", report.deciding_gates


@pytest.mark.parametrize(
    "corroborator",
    [
        {"origin": "subject", "kind": "read"},
        {"origin": "domain:b.com", "kind": "read", "tags": [C.ORIGIN_AI]},
        {"origin": "domain:b.com", "kind": "read", "tags": [C.META_AI]},
    ],
    ids=["subject", "second-origin-ai", "corroborator-meta-ai"],
)
def test_origin_ai_with_a_gate_item_of_a_second_origin_decides(
    corroborator: dict[str, Any],
) -> None:
    """ADR-0029: a supporting gate item of the subject, or of another site carrying an AI tag
    itself, is the second origin (before ADR-0029 a tag carrier's origin was excluded)."""
    c = dict(corroborator)
    second = ev(2, "H:ai_generated", kind=str(c.pop("kind")), strength=5.0,
                origin=str(c.pop("origin")), tags=list(c.pop("tags", [])))  # fmt: skip
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", tags=[C.ORIGIN_AI]), second
    )
    assert report.integrity == "AI_GENERATED"


def test_origin_ai_and_meta_ai_with_a_third_outside_origin_decide() -> None:
    """Holds. 8.1 step 2 (ADR-0029): each weak tag gets a gate use, corroborated by the items of
    the other origins."""
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, tags=[C.META_AI]),
        ev(
            2,
            "H:ai_generated",
            kind="read",
            strength=5.0,
            origin="domain:a.com",
            tags=[C.ORIGIN_AI],
        ),
        ev(3, "H:ai_generated", kind="read", strength=5.0, origin="domain:c.com"),
    )
    assert report.verdict == "AI_GENERATED"
    assert {(u.tag, tuple(u.corroborated_by)) for u in report.deciding_gates} == {
        (C.META_AI, ("E2", "E3")),
        (C.ORIGIN_AI, ("E1", "E3")),
    }


def test_a_merge_cannot_split_the_corroborator_from_the_origin_ai_page() -> None:
    """Holds. 8.1 step 2 with merges (ADR-0015 section 5): a corroborator on a site merged with
    the ORIGIN_AI page's site shares its canonical origin, whatever the merge direction."""
    for merges in ([("domain:a.com", "domain:z.com")], [("domain:z.com", "domain:a.com")]):
        report = verdict(
            ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", tags=[C.ORIGIN_AI]),
            ev(2, "H:ai_generated", kind="read", strength=5.0, origin="domain:z.com"),
            merges=merges,
        )
        assert report.integrity != "AI_GENERATED"


@pytest.mark.parametrize(("strength", "expected"), [(1.0001, "UNVERIFIED"), (1.5, "AI_GENERATED")])
def test_origin_ai_with_a_corroborator_at_the_floor_is_medium_below_2t(
    strength: float, expected: str
) -> None:
    """Holds. 8.4: a corroborated ORIGIN_AI below 2T is `medium`, never `high`. Since ADR-0030
    section 7 (M6-20) a corroborator needs strength at least 1.5: one of 1.0001 is none."""
    report = verdict(
        ev(1, "H:ai_generated", strength=20.0, origin="domain:a.com", tags=[C.ORIGIN_AI]),
        ev(2, "H:ai_generated", kind="read", strength=strength, origin="domain:b.com"),
    )
    assert report.verdict == expected
    assert report.confidence == ("medium" if expected == "AI_GENERATED" else "none")


def test_c2pa_ai_alone_still_decides() -> None:
    """Holds. M3-10 AC3."""
    report = verdict(ev(1, "H:ai_generated", strength=20.0, tags=[C.C2PA_AI]))
    assert report.verdict == "AI_GENERATED"


# --- Holds: conflict pairs ----------------------------------------------------------------------

PLACEMENTS: list[dict[str, Any]] = [
    {"target": "H:ai_generated", "kind": "computed", "strength": 20.0},
    {"target": "H:ai_generated", "kind": "detector", "strength": 1.0},
    {"target": "H:authentic", "kind": "observed", "strength": 3.0, "direction": "contradicts"},
    {"target": "C1", "kind": "inferred", "strength": 1.0},
    {"target": "H:manipulated", "kind": "read", "strength": 1.0, "direction": "contradicts"},
]


def placed(number: int, tag: GateTag, where: dict[str, Any]) -> Item:
    return ev(
        number,
        str(where["target"]),
        str(where.get("direction", "supports")),
        kind=str(where["kind"]),
        strength=float(where["strength"]),
        origin="domain:p.com" if where["kind"] == "read" else "subject",
        tags=[tag],
    )


@pytest.mark.parametrize("ai_tag", AI_TAGS)
@pytest.mark.parametrize("where", PLACEMENTS)
@pytest.mark.parametrize("capture_where", PLACEMENTS)
def test_origin_traced_conflicts_with_ai_tags_anywhere(
    ai_tag: GateTag, where: dict[str, Any], capture_where: dict[str, Any]
) -> None:
    """Holds. 8.1 step 1, I1, I11: ORIGIN_TRACED with an AI tag on items of any kind, target,
    direction and strength is CONFLICT, and the note names the pair."""
    report = verdict(placed(1, C.ORIGIN_TRACED, capture_where), placed(2, ai_tag, where))
    assert (report.integrity, report.verdict, report.confidence) == (
        "CONFLICT",
        "UNVERIFIED",
        "none",
    )
    note = next(n for n in report.notes if n.startswith("conflict:"))
    assert "ORIGIN_TRACED (E1)" in note
    assert f"{ai_tag} (E2)" in note


@pytest.mark.parametrize("where", PLACEMENTS)
def test_signed_capture_with_local_edit_never_gives_manipulated(where: dict[str, Any]) -> None:
    """Holds. M3-10 AC6: C2PA_CAPTURE anywhere plus LOCAL_EDIT on a supporting H:manipulated
    gate item above T is CONFLICT, not MANIPULATED, in either evidence order."""
    for first, second in itertools.permutations((1, 2)):
        capture = placed(first, C.C2PA_CAPTURE, where)
        edit = ev(second, "H:manipulated", strength=20.0, origin="subject", tags=[C.LOCAL_EDIT])
        report = verdict(capture, edit)
        assert (report.integrity, report.verdict) == ("CONFLICT", "UNVERIFIED")


def test_both_pairs_are_named_in_one_note() -> None:
    """Holds. 8.1 step 1: the note names every pair that holds."""
    notes = conflict_notes(
        ev(1, "H:authentic", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:manipulated", tags=[C.LOCAL_EDIT]),
        ev(3, "H:ai_generated", kind="read", strength=1.0, origin="domain:p.com", tags=[C.META_AI]),
        ev(
            4,
            "H:authentic",
            kind="observed",
            strength=3.0,
            origin="domain:p.com",
            tags=[C.ORIGIN_TRACED],
        ),
    )
    assert len(notes) == 1
    assert "C2PA_CAPTURE (E1) and META_AI (E3)" in notes[0]
    assert "C2PA_CAPTURE (E1) and LOCAL_EDIT (E2)" in notes[0]
    assert "ORIGIN_TRACED (E4) and META_AI (E3)" in notes[0]


def test_origin_traced_with_local_edit_is_not_a_pair() -> None:
    """Holds (spec): ORIGIN_TRACED with LOCAL_EDIT is no conflict pair; MANIPULATED wins 8.1's
    order over AUTHENTIC_CAPTURE."""
    report = verdict(
        ev(
            1,
            "H:authentic",
            kind="read",
            strength=10.0,
            origin="domain:p.com",
            tags=[C.ORIGIN_TRACED],
        ),
        ev(2, "H:manipulated", strength=20.0, tags=[C.LOCAL_EDIT]),
    )
    assert report.integrity == "MANIPULATED"


def test_a_predicate_error_on_the_capture_side_still_gives_unverified() -> None:
    """Holds. 8.3 step 0, I12: hiding the ORIGIN_TRACED carrier behind a predicate error does
    not let the AI tag decide the verdict."""
    items = [
        ev(1, "H:authentic", kind="read", strength=10.0, origin="domain:p.com"),
        ev(2, "H:ai_generated", strength=20.0, tags=[C.C2PA_AI]),
    ]
    board = make_board(items)
    report = derive_verdict(board, tags_of(board, items), frozenset({"E1"}))
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")
