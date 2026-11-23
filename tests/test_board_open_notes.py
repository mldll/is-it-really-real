"""Open notes in every verdict and two-origin AI corroboration (task M6-10, ADR-0029).

EVIDENCE-RULES 8.1 step 2 as decided by the maintainer on 2026-11-23: `META_AI`, `ORIGIN_AI` or
`WATERMARK_AI` decides `AI_GENERATED` when the supporting gate items for `H:ai_generated` come
from at least two distinct canonical origins, at least one of them outside; an item carrying
`NEAR_LIMIT_HOLD` supplies no origin. Section 8.3: every verdict lists an `open:` note per
time, place or event claim left `UNVERIFIED`, and per hypothesis at or beyond T whose status
does not hold.
"""

import re

import pytest
from irr_common.board_model import GateTag
from irr_common.board_rules import T, VerdictReport

from tests.test_board_verdict import Item, ev, registry, verdict  # noqa: F401 - registry: autouse fixture

C = GateTag
AI = "H:ai_generated"


def opened(report: VerdictReport) -> list[str]:
    return [n for n in report.notes if n.startswith("open:")]


def watermark(number: int = 1) -> Item:
    return ev(number, AI, strength=10.0, origin="subject", family="watermark",
              tags=[C.WATERMARK_AI])  # fmt: skip


def origin_ai(number: int, origin: str = "domain:gallery.net") -> Item:
    return ev(number, AI, strength=10.0, origin=origin, family="firstseen", tags=[C.ORIGIN_AI])


def quote(number: int, origin: str = "domain:gallery.net") -> Item:
    return ev(number, AI, kind="read", strength=3.0, origin=origin)


# --- criterion 1 (unit form): adding a true supporting item never removes AI_GENERATED -------


def test_the_watermark_and_the_gallerys_origin_ai_are_two_origins() -> None:
    report = verdict(watermark(), origin_ai(2))
    assert (report.integrity, report.verdict) == ("AI_GENERATED", "AI_GENERATED")


def test_adding_a_quote_of_the_same_page_keeps_ai_generated() -> None:
    """The M6-04 demonstration: watermark + quote is AI_GENERATED, and adding the timeline's
    ORIGIN_AI of the same page keeps it (it gave OUT_OF_CONTEXT before ADR-0029)."""
    with_quote = verdict(watermark(), quote(2))
    with_both = verdict(watermark(), quote(2), origin_ai(3))
    assert with_quote.integrity == "AI_GENERATED"
    assert with_both.integrity == "AI_GENERATED"


def test_every_subset_with_two_origins_is_ai_generated_and_adding_items_keeps_it() -> None:
    pool = [watermark(1), origin_ai(2), quote(3), quote(4, "domain:blog.org")]
    held = []
    for mask in range(1, 16):
        chosen = [item for bit, item in enumerate(pool) if mask >> bit & 1]
        report = verdict(*chosen)
        held.append((mask, report.integrity == "AI_GENERATED"))
    by_mask = dict(held)
    for mask, holds in held:
        for extra in range(4):
            bigger = mask | 1 << extra
            if holds:
                assert by_mask[bigger], (mask, bigger)


# --- criterion 2: one origin, read twice, or a held item, is not two origins ---------------


def test_meta_ai_and_watermark_ai_of_the_file_are_one_origin() -> None:
    report = verdict(
        watermark(1),
        ev(2, AI, strength=10.0, origin="subject", family="metadata", tags=[C.META_AI]),
    )
    assert report.integrity == "UNKNOWN"
    assert report.scores[AI] > T


def test_origin_ai_with_a_quote_of_its_own_domain_is_one_origin() -> None:
    report = verdict(origin_ai(1), quote(2))
    assert report.integrity == "UNKNOWN"


def test_two_outside_origins_without_a_subject_reading_are_two_origins() -> None:
    report = verdict(origin_ai(1), quote(2, "domain:blog.org"))
    assert report.integrity == "AI_GENERATED"
    [use] = report.deciding_gates
    assert (use.tag, use.evidence_ids, use.corroborated_by) == (C.ORIGIN_AI, ["E1"], ["E2"])


def test_the_agent_and_the_subject_are_not_outside() -> None:
    report = verdict(watermark(1), ev(2, AI, kind="read", strength=3.0, origin="agent"))
    assert report.integrity == "UNKNOWN"


def test_a_held_item_supplies_no_origin() -> None:
    """An item carrying NEAR_LIMIT_HOLD (a withheld ORIGIN_AI) corroborates nothing, nor does
    another item of its origin."""
    held = ev(2, AI, strength=10.0, origin="domain:gallery.net", family="firstseen",
              tags=[C.NEAR_LIMIT_HOLD])  # fmt: skip
    assert verdict(watermark(), held).integrity == "UNKNOWN"
    assert verdict(watermark(), held, quote(3)).integrity == "UNKNOWN"
    assert verdict(watermark(), held, quote(3, "domain:blog.org")).integrity == ("AI_GENERATED")


def test_a_weak_item_supplies_no_origin() -> None:
    """Only gate items count: an observed item or one of strength 1 adds no origin."""
    for weak in (ev(2, AI, kind="observed", strength=3.0, origin="domain:blog.org"),
                 ev(2, AI, kind="read", strength=1.0, origin="domain:blog.org")):  # fmt: skip
        assert verdict(watermark(), weak).integrity == "UNKNOWN"


# --- criterion 3: open notes ----------------------------------------------------------------


def test_an_unverified_run_names_what_would_decide_each_claim() -> None:
    """e2e-0003: unsigned metadata supports the time and place claims; nothing decides them."""
    report = verdict(
        ev(1, "C1", strength=2.0, origin="subject", family="metadata"),
        ev(2, "C2", strength=2.0, origin="subject", family="metadata"),
        claims=("time", "place"),
    )
    assert report.verdict == "UNVERIFIED"
    notes = opened(report)
    assert [n.split(" is UNVERIFIED")[0] for n in notes] == ["open: C1 (time)", "open: C2 (place)"]
    for note in notes:
        assert "SUPPORTED needs" in note
        assert "CONTRADICTED needs" in note
        assert "EARLIER_COPY" in note
        assert "subject" in note
    assert any(n.startswith("missing:") for n in report.notes)  # the UNVERIFIED notes stay


def test_an_out_of_context_verdict_names_its_open_claims() -> None:
    """e2e-0001: the time claim is contradicted; the place and event claims stay open."""
    report = verdict(
        ev(1, "C1", "contradicts", strength=20.0, origin="domain:a.org", family="firstseen",
           tags=[C.EARLIER_COPY]),
        claims=("time", "place", "event"),
    )  # fmt: skip
    assert report.verdict == "OUT_OF_CONTEXT"
    assert [n.split(" is UNVERIFIED")[0] for n in opened(report)] == [
        "open: C2 (place)",
        "open: C3 (event)",
    ]
    assert "no evidence cites it" in opened(report)[0]
    assert not any(n.startswith("missing:") for n in report.notes)


def test_a_hypothesis_at_the_threshold_without_its_gate_is_named() -> None:
    """e2e-0002 round 1: the AI score is beyond T, but every item has one origin."""
    report = verdict(
        watermark(1),
        ev(2, AI, strength=10.0, origin="subject", family="metadata", tags=[C.META_AI]),
        ev(3, "C1", "contradicts", strength=20.0, origin="domain:a.org", family="firstseen",
           tags=[C.EARLIER_COPY]),
        claims=("time",),
    )  # fmt: skip
    assert (report.verdict, report.integrity) == ("OUT_OF_CONTEXT", "UNKNOWN")
    [note] = [n for n in opened(report) if n.startswith("open: H:ai_generated")]
    assert "reaches the threshold" in note
    assert "AI_GENERATED needs" in note
    assert "outside" in note
    assert "subject" in note


def test_no_open_note_for_a_decided_claim_a_held_status_or_other_kinds() -> None:
    report = verdict(watermark(1), origin_ai(2), claims=("source", "other"))
    assert report.verdict == "AI_GENERATED"
    assert opened(report) == []


def test_open_notes_change_no_verdict_status_or_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """With the open notes switched off, every other field of the verdict is the same."""
    import irr_common.board_rules as rules

    boards = [
        dict(items=[ev(1, "C1", strength=2.0, origin="subject", family="metadata")],
             claims=("time", "place")),
        dict(items=[watermark(1), ev(2, AI, strength=10.0, origin="subject", family="metadata",
                                     tags=[C.META_AI]),
                    ev(3, "C1", "contradicts", strength=20.0, origin="domain:a.org",
                       family="firstseen", tags=[C.EARLIER_COPY])], claims=("time", "event")),
        dict(items=[watermark(1), origin_ai(2)], claims=("event",)),
    ]  # fmt: skip
    with_notes = [verdict(*b["items"], claims=b["claims"]) for b in boards]  # type: ignore[arg-type]
    monkeypatch.setattr(rules, "_open_notes", lambda *args, **kwargs: [])
    without = [verdict(*b["items"], claims=b["claims"]) for b in boards]  # type: ignore[arg-type]
    for a, b in zip(with_notes, without, strict=True):
        assert opened(a)
        assert not opened(b)
        assert a.model_copy(update={"notes": []}) == b.model_copy(update={"notes": []})
        assert [n for n in a.notes if not n.startswith("open:")] == b.notes


def test_real_open_notes_of_every_form_find_one_hint() -> None:
    """Every `open:` form, as derive_verdict writes it, finds exactly one fixed hint."""
    from irr_common.report_text import OPEN_HINTS, open_hint

    reports = [
        verdict(ev(1, "C1", strength=2.0, origin="subject", family="metadata"),
                claims=("time", "place", "event")),
        verdict(watermark(1)),
        verdict(ev(1, "H:manipulated", strength=20.0, origin="subject", family="metadata")),
        verdict(ev(1, "H:authentic", strength=20.0, origin="subject", family="metadata")),
    ]  # fmt: skip
    notes = [n for r in reports for n in opened(r)]
    starts = {n.split(" is UNVERIFIED")[0].split(" reaches")[0] for n in notes}
    assert {"open: C1 (time)", "open: C2 (place)", "open: C3 (event)", "open: H:ai_generated",
            "open: H:manipulated", "open: H:authentic"} <= starts  # fmt: skip
    for note in notes:
        assert len([p for p, _ in OPEN_HINTS if re.search(p, note)]) == 1, note
        assert open_hint(note)


def test_a_manipulation_score_without_an_edit_tag_is_named() -> None:
    report = verdict(ev(1, "H:manipulated", strength=20.0, origin="subject", family="metadata"))
    [note] = [n for n in opened(report) if n.startswith("open: H:manipulated")]
    assert "MANIPULATED needs a supporting gate item" in note
    assert "LOCAL_EDIT or C2PA_AI_EDIT" in note


def test_a_capture_blocked_by_another_hypothesis_names_that_hypothesis() -> None:
    report = verdict(
        ev(1, "H:authentic", strength=20.0, family="c2pa", tags=[C.C2PA_CAPTURE]),
        ev(2, "H:manipulated", strength=20.0, origin="subject", family="metadata"),
    )
    assert report.integrity == "UNKNOWN"
    [note] = [n for n in opened(report) if n.startswith("open: H:authentic")]
    assert "AUTHENTIC needs score(H:manipulated) < 2.303" in note
