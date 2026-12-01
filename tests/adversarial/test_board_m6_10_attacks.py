"""Adversarial tests for task M6-10: two-origin AI corroboration and open notes (ADR-0029;
EVIDENCE-RULES 8.1 step 2, 8.3 "Open notes", 8.4, I15).

The rules under attack, as the maintainer decided them on 2026-11-23:

- `META_AI`, `ORIGIN_AI` or `WATERMARK_AI` on a supporting gate item decides `AI_GENERATED`
  when the supporting gate items for `H:ai_generated` come from at least two distinct canonical
  origins, at least one outside (`domain:`, `account:`, `service:`). Two readings of one file
  (`subject`) or of one site (the page an `ORIGIN_AI` statement was read from and a quote of it)
  are one origin; `agent`, and every item of the canonical origin of an item carrying
  `NEAR_LIMIT_HOLD` (any kind, target or direction), count as none. The rule is monotone.
- Every verdict lists one `open:` note per `time`, `place` or `event` claim left `UNVERIFIED`
  and one per hypothesis at or beyond T whose status does not hold; open notes decide nothing.
  `report.py` lists them under "What is missing" with a fixed hint each.

A failing test is an attack the rules forbid but the code allows; a strict `xfail` is a result
the rules as written allow (or require) but that contradicts another sentence of them, its
reason an `[ARCH]` question for the maintainer; every other test is an attack that failed
("Holds.").
"""

import random
from collections.abc import Iterator, Sequence
from typing import Any
from unittest import mock

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from irr_common import board_rules
from irr_common.board_gates import (
    GateTag,
    clear_gates_for_tests,
    register_gate,
    register_origin,
    resolve_origin,
)
from irr_common.board_model import Board, Evidence
from irr_common.board_rules import RunFacts, T, VerdictReport, derive_verdict
from irr_common.gates.firstseen import statement_origin
from irr_common.origin import domain_origin
from irr_common.report_build import note_kind
from irr_common.report_text import MISSING_FALLBACK, open_hint
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.adversarial.test_match_m3_12_attacks import require
from tests.gate_records import RUN_ID, evaluate, make_run
from tests.test_board_invariants import (
    SUBJECT_SCHEMA,
    outcome,
    recomputed_tags,
    scenarios,
)
from tests.test_board_verdict import TEST_SCHEMA, Item, ev, make_board, tags_from_file
from tests.test_gates_firstseen import AI_TEXT, candidate, earliest, record

C = GateTag
AI = "H:ai_generated"
GALLERY = "domain:gallery.net"
BLOG = "domain:blog.org"


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    """The `irr.test/1` predicate of test_board_verdict and the subject schema of
    test_board_invariants (the scenarios cite both); production gates are put back after."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    register_gate(SUBJECT_SCHEMA, tags_from_file)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


@pytest.fixture(scope="module")
def run(tmp_path_factory: pytest.TempPathFactory) -> RunDir:
    return make_run(tmp_path_factory.mktemp("m6-10") / RUN_ID)


def decide(
    *items: Item,
    claims: Sequence[str] = ("event",),
    merges: Sequence[tuple[str, str]] = (),
    errors: frozenset[str] = frozenset(),
) -> VerdictReport:
    """`derive_verdict` with each item's file tags handed over as `check` would compute them."""
    board = make_board(items, claims, merges)
    tags = {i.evidence.id: frozenset(GateTag(t) for t in i.file_tags) for i in items}
    return derive_verdict(board, tags, errors)


def opened(report: VerdictReport) -> list[str]:
    return [n for n in report.notes if n.startswith("open:")]


def watermark(n: int = 1, strength: float = 10.0) -> Item:
    return ev(n, AI, strength=strength, origin="subject", family="watermark",
              tags=[C.WATERMARK_AI])  # fmt: skip


def meta_ai(n: int) -> Item:
    return ev(n, AI, strength=10.0, origin="subject", family="metadata", tags=[C.META_AI])


def origin_ai(n: int, origin: str = GALLERY, strength: float = 10.0) -> Item:
    return ev(n, AI, strength=strength, origin=origin, family="firstseen", tags=[C.ORIGIN_AI])


def quote(n: int, origin: str = GALLERY, strength: float = 3.0, **kw: Any) -> Item:
    return ev(n, kw.pop("target", AI), kind="read", strength=strength, origin=origin, **kw)


def held(n: int, origin: str = GALLERY, **kw: Any) -> Item:
    fields: dict[str, Any] = {"strength": 10.0, "family": "firstseen", **kw}
    return ev(n, fields.pop("target", AI), origin=origin, tags=[C.NEAR_LIMIT_HOLD], **fields)


def is_ai(report: VerdictReport) -> bool:
    return report.integrity == "AI_GENERATED"


# --- Broken ------------------------------------------------------------------------------------


def test_origin_ai_read_from_a_page_without_origin_basis_and_a_quote_of_it_are_one_site(
    run: RunDir,
) -> None:
    """8.1 step 2 (ADR-0029): "two readings of one site (the page an `ORIGIN_AI` statement was
    read from and a quote of it)" are one origin; I15; ADR-0029 "Two readings ... of one site
    stay one origin". Holds since ADR-0032 Q4 (the end-to-end board through `check` is in
    `tests/test_board_adr_0032.py`).

    `firstseen.py` (`date`) reads the AI statements of a candidate's fetched page whatever its
    `page_origin_basis` (`ai_statements=_statements(page.ai_statements if page else [], ...)`,
    the "remaining gap, stated" of ADR-0023 section 2.1, which relied on the corroboration
    rule), while `row_origin` gives a row with a null basis the origin of the picture's own host.
    So an imported candidate whose picture is served from `cdn-pictures.org` and whose page on
    `gallery.net` says "Made with AI" (the page does not list the picture) yields `ORIGIN_AI` of
    origin `domain:cdn-pictures.org`; a `read` quote of the same fetched page carries
    `domain:gallery.net`. The board counts two outside origins and decides `AI_GENERATED` from
    one sentence on one site, with no subject reading at all (and `high` confidence once the
    ratio reaches 100).
    """
    page = "https://gallery.net/art/42"
    pic = "https://cdn-pictures.org/i/42.png"
    fields = {"page_url": page, "image_url": pic, "image_final_url": pic,
              "ai_statements": [AI_TEXT], "page_origin_basis": None}  # fmt: skip
    rec = record(
        candidate("M1", "identical", "2020-01-01T00:00:00Z", **fields),
        top=earliest(**fields),
    )
    found = evaluate(run, "irr.firstseen/1", rec, pointer="/result/earliest", target=AI,
                     direction="supports", family="firstseen")  # fmt: skip
    require(found.warnings == (), f"predicate error: {found.warnings}")
    require(C.ORIGIN_AI in found.tags, f"no ORIGIN_AI: {found.tags}")
    row = resolve_origin("irr.firstseen/1", {"result": rec}, "/result/earliest")
    page_origin = domain_origin(page)
    require(row == "domain:cdn-pictures.org", f"row origin {row}")
    require(page_origin == GALLERY, f"page origin {page_origin}")
    assert row is not None
    assert page_origin is not None

    # ADR-0032 Q4 (was a strict xfail): for the AI corroboration the ORIGIN_AI counts under
    # the page its statement was read from (`statement_origin`), which `check` passes on.
    stated = statement_origin(rec["earliest"])
    require(stated == page_origin, f"statement origin {stated}")
    items = (origin_ai(1, origin=row, strength=10.0),
             quote(2, origin=page_origin, strength=10.0))  # fmt: skip  # the page's sentence
    board = make_board(items, ("event",), ())
    tags = {i.evidence.id: frozenset(GateTag(t) for t in i.file_tags) for i in items}
    report = derive_verdict(board, tags, facts=RunFacts(ai_origins=(("E1", page_origin),)))
    assert not is_ai(report), (report.verdict, report.confidence, report.deciding_gates)
    # The row's own origin (EARLIER_COPY, scoring) is unchanged: the picture's host.
    assert resolve_origin("irr.firstseen/1", {"result": rec}, "/result/candidates/0") == row


def test_the_ai_open_note_hint_does_not_claim_one_origin_when_two_are_there() -> None:
    """8.3 "Open notes" (ADR-0029): an `open:` hypothesis note names "the condition it misses",
    and `report.py` lists it with its fixed hint (`report_text.OPEN_HINTS`); a hint "says what
    to look for" (`open_hint`). The `H:ai_generated` note is written whenever the score is at T
    and `AI_GENERATED` does not hold, also when the supporting gate items already come from two
    outside origins and what is missing is the AI tag itself. Its hint then says the signals
    "come from one origin" and that "a supporting gate item from a second origin ... would
    decide it": false on this board, and a second origin would decide nothing.
    """
    report = decide(quote(1, GALLERY, 10.0), quote(2, BLOG, 10.0), claims=("time",))
    require(report.scores[AI] >= T and not is_ai(report), f"{report.scores}")
    [note] = [n for n in opened(report) if n.startswith("open: H:ai_generated")]
    require("META_AI on" not in note and "ORIGIN_AI on" not in note, note)  # no tag at all
    hint = open_hint(note) or MISSING_FALLBACK
    assert "one origin" not in hint, (note, hint)


def test_a_held_supporting_gate_item_removes_its_origin_as_stated() -> None:
    """Holds. 8.1 step 2 states the one exception to "adding a supporting gate item never
    removes `AI_GENERATED`" (the text said "the rule is monotone" without it when this attack
    was found, and was corrected in the M6-10 review): an item carrying `NEAR_LIMIT_HOLD`
    removes its origin. The watermark and a quote of the gallery page are `AI_GENERATED`;
    adding the gallery's held timeline row removes the quote's origin and the verdict. That
    the exclusion reads cited items only is a stated gap (ADR-0029 "Consequences")."""
    before = decide(watermark(1), quote(2))
    require(is_ai(before), f"{before.integrity}")
    after = decide(watermark(1), quote(2), held(3))
    assert not is_ai(after), after.notes


# --- Holds: one outside source, one file, one site ----------------------------------------------


def test_one_outside_source_alone_is_not_ai_generated() -> None:
    """Holds. 8.1 step 2: one outside origin, however many items, is one origin."""
    for items in (
        (origin_ai(1, strength=20.0),),
        (origin_ai(1), quote(2)),
        (origin_ai(1), quote(2), quote(3, strength=9.0, family=None),
         ev(4, AI, strength=20.0, origin=GALLERY, family="match")),
    ):  # fmt: skip
        report = decide(*items)
        assert report.scores[AI] >= T
        assert not is_ai(report), items


def test_one_file_read_twice_is_not_ai_generated() -> None:
    """Holds. 8.1 step 2: two readings of one file (`subject`) stay one origin: META_AI and
    WATERMARK_AI, plus a `read` quote of the intake record."""
    report = decide(watermark(1), meta_ai(2), quote(3, origin="subject", strength=10.0))
    assert report.scores[AI] >= 2 * T
    assert not is_ai(report)


@pytest.mark.parametrize(
    "spelling",
    ["domain:www.gallery.net", "domain:art.gallery.net", "domain:Gallery.net",
     "domain:gallery.net.", "domain:https://gallery.net/p"],
)  # fmt: skip
def test_two_spellings_of_one_registrable_domain_cannot_be_two_origins(spelling: str) -> None:
    """Holds. Section 5, 8.1 step 2: two pages of one registrable domain are one origin; a board
    with a second spelling does not load (`check_origin`), so a quote of `art.gallery.net`
    cannot pose as a second site next to `domain:gallery.net`."""
    with pytest.raises(ValidationError):
        quote(2, origin=spelling)


def test_origins_merged_into_one_canonical_origin_are_one_origin() -> None:
    """Holds. 8.1 step 2: origins merged into one canonical origin stay one, in either
    direction of the merge."""
    for merge in ((GALLERY, BLOG), (BLOG, GALLERY)):
        report = decide(origin_ai(1), quote(2, BLOG), merges=[merge])
        assert not is_ai(report), merge


WEAK_SECOND: dict[str, dict[str, Any]] = {
    "agent-read": {"kind": "read", "strength": 10.0, "origin": "agent"},
    "agent-computed": {"kind": "computed", "strength": 20.0, "origin": "agent"},
    "observed": {"kind": "observed", "strength": 3.0, "origin": BLOG},
    "inferred": {"kind": "inferred", "strength": 2.0, "origin": BLOG},
    "detector": {"kind": "detector", "strength": 3.0, "origin": BLOG},
    "strength-1": {"kind": "read", "strength": 1.0, "origin": BLOG},
    "contradicts": {"kind": "read", "strength": 10.0, "origin": BLOG, "direction": "contradicts"},
    "other-target": {"kind": "read", "strength": 10.0, "origin": BLOG, "target": "H:manipulated"},
    "claim-target": {"kind": "read", "strength": 10.0, "origin": BLOG, "target": "C1"},
}


@pytest.mark.parametrize("how", sorted(WEAK_SECOND))
@pytest.mark.parametrize("first", ["watermark", "origin-ai"])
def test_a_second_origin_that_is_no_supporting_gate_item_or_agent_is_none(
    how: str, first: str
) -> None:
    """Holds. 8.1 step 2, 8.0, I11, I15: the second origin must be a supporting gate item for
    H:ai_generated; `agent`, a weak kind, strength 1, another direction or target give none.
    The first item is strong enough for the score alone."""
    spec = dict(WEAK_SECOND[how])
    target = spec.pop("target", AI)
    direction = spec.pop("direction", "supports")
    one = watermark(1, 20.0) if first == "watermark" else origin_ai(1, strength=20.0)
    report = decide(one, ev(2, target, direction, **spec))
    assert not is_ai(report), report.deciding_gates


HELD_DEMOTIONS: dict[str, dict[str, Any]] = {
    "supporting-gate": {},
    "strength-1": {"strength": 1.0},
    "contradicts": {"direction": "contradicts"},
    "other-target": {"target": "H:manipulated"},
    "claim-target": {"target": "C1"},
    "observed": {"kind": "observed", "strength": 3.0, "family": None},
    "detector": {"kind": "detector", "strength": 3.0},
}


@pytest.mark.parametrize("how", sorted(HELD_DEMOTIONS))
def test_every_item_of_a_held_origin_supplies_no_origin(how: str) -> None:
    """Holds. 8.1 step 2, I15: every item of the canonical origin of an item carrying
    NEAR_LIMIT_HOLD, of any kind, target or direction, counts as no origin: neither the quote of
    the held page nor its ORIGIN_AI."""
    spec = dict(HELD_DEMOTIONS[how])
    direction = spec.pop("direction", "supports")
    target = spec.pop("target", AI)
    hold = ev(9, target, direction, origin=GALLERY, tags=[C.NEAR_LIMIT_HOLD],
              **{"strength": 10.0, "family": "firstseen", **spec})  # fmt: skip
    assert not is_ai(decide(watermark(1), quote(2, strength=10.0), hold))
    assert not is_ai(decide(origin_ai(1), quote(2, BLOG, strength=10.0), hold))
    # Another site still counts: the hold withholds only its own origin.
    assert is_ai(decide(watermark(1), quote(2, BLOG, strength=10.0), hold))


@pytest.mark.parametrize("hold_direction", ["supports", "contradicts"])
def test_a_held_origin_merged_with_the_quoted_site_supplies_no_origin(hold_direction: str) -> None:
    """Holds. 8.1 step 2: the excluded origin is the canonical origin of the held item, so a
    held copy on a mirror merged with the gallery withholds the gallery's quote, whatever the
    held item's direction."""
    mirror = "domain:mirror-gallery.org"
    hold = held(3, origin=mirror, direction=hold_direction)
    report = decide(watermark(1), quote(2, strength=10.0), hold, merges=[(GALLERY, mirror)])
    assert not is_ai(report)


def test_two_origin_ai_below_twice_t_has_medium_confidence() -> None:
    """Holds. 8.4: `high` needs the deciding score at 2T or more; two origins at a ratio just
    below 100 give `medium`, and agent or held items add no origin to the gate."""
    report = decide(watermark(1), quote(2, BLOG, strength=9.99))
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "medium")
    report = decide(watermark(1), quote(2, BLOG, strength=10.0))
    assert (report.verdict, report.confidence) == ("AI_GENERATED", "high")
    [use] = report.deciding_gates
    assert (use.evidence_ids, use.corroborated_by) == (["E1"], ["E2"])
    report = decide(watermark(1), quote(2, BLOG, strength=9.99),
                    quote(3, "agent", strength=10.0), held(4, "domain:other.org"))  # fmt: skip
    [use] = report.deciding_gates
    assert "E3" not in use.corroborated_by
    assert "E4" not in use.corroborated_by


# Supporting items for H:ai_generated without NEAR_LIMIT_HOLD and without a conflict tag.
MONOTONE_POOL = (
    watermark(1),
    meta_ai(2),
    origin_ai(3),
    quote(4),
    quote(5, BLOG),
    quote(6, "agent", strength=10.0),
    ev(7, AI, kind="observed", strength=3.0, origin="domain:third.org"),
    ev(8, AI, kind="detector", strength=3.0, origin="subject", family="ai-detector:x"),
    quote(9, "domain:third.org", strength=1.0),
    origin_ai(10, "domain:third.org", strength=2.0),
    ev(11, AI, strength=5.0, origin="service:tineye", family="match"),
)


def test_adding_a_supporting_item_without_a_hold_never_removes_ai_generated() -> None:
    """Holds. 8.1 step 2, "The rule is monotone": over every subset of a pool of supporting
    items (gate items of five origins, agent, weak kinds, strength 1), with and without a merge,
    adding one item never removes AI_GENERATED."""
    n = len(MONOTONE_POOL)
    for merges in ((), ((GALLERY, BLOG),), ((BLOG, "domain:third.org"),)):
        holds: dict[int, bool] = {}
        for mask in range(1 << n):
            chosen = [MONOTONE_POOL[b] for b in range(n) if mask >> b & 1]
            holds[mask] = bool(chosen) and is_ai(decide(*chosen, merges=merges))
        for mask, yes in holds.items():
            if yes:
                for b in range(n):
                    assert holds[mask | 1 << b], (merges, mask, b)


def test_the_ai_decision_does_not_depend_on_evidence_order_or_numbering() -> None:
    """Holds. I4 for the two-origin rule: permuting and renumbering the pool's items never
    changes the integrity or the deciding origins."""
    rng = random.Random(1029)
    for _ in range(200):
        chosen = rng.sample(MONOTONE_POOL, rng.randint(1, len(MONOTONE_POOL)))
        reference = decide(*sorted(chosen, key=lambda i: int(i.evidence.id[1:])))
        shuffled = [
            Item(i.evidence.model_copy(update={"id": f"E{n}"}), i.file_tags)
            for n, i in enumerate(rng.sample(chosen, len(chosen)), start=1)
        ]
        report = decide(*shuffled)
        assert (report.integrity, report.confidence) == (reference.integrity,
                                                          reference.confidence)  # fmt: skip
        assert sorted(o for g in report.deciding_gates for o in g.origins) == sorted(
            o for g in reference.deciding_gates for o in g.origins
        )


# --- Holds: open notes --------------------------------------------------------------------------

SCENARIOS = settings(max_examples=120, deadline=None)


def _hypothesis_holds(report: VerdictReport, status: str) -> bool:
    integrity = {"AI_GENERATED": "AI_GENERATED", "MANIPULATED": "MANIPULATED",
                 "AUTHENTIC": "AUTHENTIC_CAPTURE"}[status]  # fmt: skip
    return report.integrity == integrity or any(
        f"meets {integrity}" in s for s in report.secondary_findings
    )


@SCENARIOS
@given(scenarios())
def test_open_notes_decide_nothing(scenario: Any) -> None:
    """Holds. 8.3 "Open notes": no verdict, status, score, confidence or gate depends on them;
    the board without them gives the same report, open notes aside."""
    board: Board = scenario.board()
    tags = recomputed_tags(board, scenario.items)
    report = derive_verdict(board, tags)
    with mock.patch.object(board_rules, "_open_notes", return_value=[]):
        bare = derive_verdict(board, tags)
    assert outcome(bare) == outcome(report)
    assert bare.notes == [n for n in report.notes if not n.startswith("open:")]


@SCENARIOS
@given(scenarios(), st.sampled_from(["none", "error", "conflict"]))
def test_open_notes_name_exactly_the_open_claims_and_hypotheses(scenario: Any, how: str) -> None:
    """Holds. 8.3 "Open notes": every verdict (also UNVERIFIED by a predicate error or a
    conflict) lists one open note per time, place or event claim whose status is UNVERIFIED,
    none for a decided claim or a source or other claim, and one per hypothesis whose ratio is
    at least 10 while its status does not hold. Every note has a kind and a fixed hint."""
    board: Board = scenario.board()
    tags = dict(recomputed_tags(board, scenario.items))
    errors: frozenset[str] = frozenset()
    if how == "error" and board.evidence:
        errors = frozenset({board.evidence[0].id})
    if how == "conflict" and board.evidence:
        first = board.evidence[0].id
        tags[first] = tags.get(first, frozenset()) | {C.C2PA_CAPTURE, C.META_AI}
    report = derive_verdict(board, tags, errors)
    ratios = board_rules.likelihood_ratios(board)

    claims = [n for n in opened(report) if not n.startswith("open: H:")]
    expected = [
        f"open: {c.id} ({c.kind}) is UNVERIFIED: "
        for c in sorted(board.claims, key=lambda c: int(c.id[1:]))
        if c.kind in ("time", "place", "event") and report.claims[c.id] == "UNVERIFIED"
    ]
    assert len(claims) == len(expected)
    for note, prefix in zip(claims, expected, strict=True):
        assert note.startswith(prefix), (note, prefix)
        assert "SUPPORTED needs " in note
        assert "; CONTRADICTED needs " in note

    hypotheses = [n.split(" ")[1] for n in opened(report) if n.startswith("open: H:")]
    wanted = [
        h
        for h, status in (
            ("H:ai_generated", "AI_GENERATED"),
            ("H:manipulated", "MANIPULATED"),
            ("H:authentic", "AUTHENTIC"),
        )
        if ratios.get(h, 1) >= 10 and not _hypothesis_holds(report, status)
    ]
    assert hypotheses == wanted, (hypotheses, wanted, report.integrity, report.secondary_findings)

    for note in report.notes:
        note_kind(note)  # never raises
    for note in opened(report):
        hint = open_hint(note)
        assert hint is not None, note
        assert hint != MISSING_FALLBACK, note


def test_open_note_text_is_the_same_for_every_order_of_the_board_lists() -> None:
    """Holds. 8.3 "Open notes", I4: the items citing a claim are grouped by direction, kind and
    counted origin, so permuting the board's lists gives the same notes (renumbering is covered
    by test_board_invariants I4, which compares every note with the IDs renamed)."""
    items = [
        ev(1, "C1", strength=2.0, origin="subject", family="metadata"),
        quote(2, GALLERY, target="C1"),
        ev(3, "C1", "contradicts", kind="read", strength=2.0, origin=BLOG),
        ev(4, "C2", kind="observed", strength=2.0, origin="agent"),
        watermark(5),
        meta_ai(6),
    ]  # fmt: skip
    reference = opened(decide(*items, claims=("time", "place", "event")))
    rng = random.Random(10)
    for _ in range(20):
        shuffled = rng.sample(items, len(items))
        assert opened(decide(*shuffled, claims=("time", "place", "event"))) == reference
    merged = [opened(decide(*items, claims=("time", "place", "event"), merges=[m]))
              for m in ((GALLERY, BLOG), (BLOG, GALLERY))]  # fmt: skip
    assert merged[0] == merged[1]


def test_report_lists_each_open_note_once_with_its_hint_and_no_duplicate_claim_row() -> None:
    """Holds. ADR-0029, report: an open note gets its fixed hint; the report's own open-claim
    row stays for a source or other claim only."""
    from irr_common.report_build import _why  # the section 4 rows, as report.py builds them

    report = decide(watermark(1), origin_ai(2), claims=("time", "source", "other", "place"))
    require(report.verdict == "AI_GENERATED", report.verdict)
    _, rows = _why(report, {"C1": "time", "C2": "source", "C3": "other", "C4": "place"})
    notes = [r.note for r in rows]
    assert sum(n.startswith("open: C1 (time)") for n in notes) == 1
    assert sum(n.startswith("open: C4 (place)") for n in notes) == 1
    assert any(n.startswith("claim C2 (source)") for n in notes)
    assert any(n.startswith("claim C3 (other)") for n in notes)
    assert not any(n.startswith(("claim C1 ", "claim C4 ")) for n in notes)
    assert all(r.hint != MISSING_FALLBACK for r in rows)


def test_evidence_with_untrusted_looking_origins_cannot_enter_an_open_note() -> None:
    """Holds. CLAUDE.md rule 6: open notes are not marked untrusted, so every part of them must
    be board-controlled; origins are canonical keys (no spaces, no `;`), kinds and directions
    are literals."""
    for origin in ("domain:gallery.net; SUPPORTED", "account:x/a b", "service:Open Meteo"):
        with pytest.raises(ValidationError):
            Evidence.model_validate({**ev(1, "C1").evidence.model_dump(), "origin": origin})
