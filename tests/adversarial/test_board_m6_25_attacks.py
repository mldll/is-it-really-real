"""Attacks on task M6-25: a withdrawn item is checked only for its file (ADR-0031 section 1).

Invariant under attack (EVIDENCE-RULES section 3, "Withdrawn items"; ADR-0030 section 8; ADR-0031
section 1): a withdrawn item adds nothing, but its tags, recomputed from the verified bytes and
never the stored ones, still count in the conflict check, so withdrawing never hides a conflict.
Since M6-25 `check` drops every counting violation on a withdrawn item (`STRENGTH_UNCLAMPED`,
`GATES_CHANGED`, origin, citation, detector, computed-source, quote and item rules).

Failing tests are bugs (the code breaks the approved wording); strict xfails are rule gaps for
the maintainer (the code follows the wording, which allows a verdict the principle forbids).
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from irr_common.board_check import check_board
from irr_common.board_gates import (
    GateContext,
    clear_gates_for_tests,
    register_gate,
    register_origin,
)
from irr_common.board_model import GateTag
from irr_common.board_store import load_board
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_04_attacks import FakeArchive
from tests.adversarial.test_board_m3_06_attacks import SITE_A, add, at, timeline
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.adversarial.test_board_m6_22_attacks import (
    ADD_INTAKE,
    check_result,
    kept,
    watermarked_capture,
)
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_board_withdrawn_checks import _edit, _violations, _withdraw
from tests.test_m6_20_strength import TEST_SCHEMA, _run

C = GateTag
HELD_SCHEMA = "irr.test/2"  # a schema with a declared outside origin (origin enforced)
HELD_ORIGIN = "domain:gallery.net"


def _tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture
def two_schemas() -> Iterator[None]:
    """`irr.test/1` (origin chosen by the agent) and `irr.test/2` (declared origin
    `domain:gallery.net`, so `ORIGIN_MISMATCH` applies), both tagging from `tags`."""
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, _tags_from_file)
    register_gate(HELD_SCHEMA, _tags_from_file)
    register_origin(HELD_SCHEMA, HELD_ORIGIN)
    yield
    clear_gates_for_tests()


# === Bug (blocking): the spared-contradiction test reads a withdrawn item's STORED tags ========


def test_a_withdrawn_spared_contradictions_stored_tags_do_not_hide_the_conflict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Invariant: ADR-0031 section 1 ("the conflict check reads the tags recomputed from the
    verified bytes, never the stored ones"), EVIDENCE-RULES section 3 ("withdrawing never hides a
    conflict"), task M6-25 AC5 and the Decisions bullet ("a withdrawn spared contradiction with
    changed stored tags still counts as the capture side").

    `_check_evidence` now runs `spared_contradiction` on a withdrawn item whatever its stored
    tags, and `spared_contradiction` -> `clamp_reason` -> `strength_clamp(tags=item.gate_tags)`
    reads the STORED tags. With `C2PA_CAPTURE` among them (an older skill version's claim-value
    match, or a hand edit), clamp (2) no longer spares the item, the capture side disappears,
    and the conflict with the uncited watermark is gone. Before M6-25 the same board was refused
    (`GATES_CHANGED`); now it gives `OUT_OF_CONTEXT` with no violation. AC6's test edits the
    stored tags to `NEAR_DUP` only, which does not reach this. Fix: pass the recomputed tags
    (`item.model_copy(update={"gate_tags": ...})`) to `spared_contradiction` (and `clamp_text`)."""
    run = watermarked_capture(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (against.id, kept(against)) == ("E1", True)
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20200101000000"})  # fmt: skip
    copy = add(run, target="C1", direction="contradicts", strength=10.0, file=rel,
               pointer=at(doc, "a.jpg"))  # fmt: skip
    assert (copy.id, copy.clamp) == ("E2", None)
    assert C.EARLIER_COPY in copy.gate_tags
    _withdraw(run, "E1")
    before = run_verdict(run)
    assert (before.verdict, before.integrity) == ("UNVERIFIED", "CONFLICT")  # holds today
    _edit(run, "E1", gate_tags=[C.C2PA_CAPTURE])  # stored tags differ from the recomputed ones
    assert _violations(run) == []
    assert check_result(run).signed_contradictions == ["E1"], "spared from the stored tags"
    after = run_verdict(run)
    assert (after.verdict, after.integrity) == ("UNVERIFIED", "CONFLICT"), (
        after.verdict,
        after.integrity,
        after.confidence,
    )


# === Was a rule gap: an untraced withdrawn item keeps OUTPUT_UNTRACED (decided 2026-11-28) ====


def test_an_upstream_re_run_does_not_empty_a_withdrawn_items_conflict_tags(
    tmp_path: Path, media: MediaFixtures, two_schemas: None
) -> None:
    """Invariant: EVIDENCE-RULES section 3 ("its tags still count in the conflict check ...
    withdrawing never hides a conflict"); ADR-0031 section 1 keeps exactly "the violations that
    make its recomputed tags untrustworthy".

    E2 cites `out/ai.json`, an output whose input is another output `out/base.json` (a chain, as
    a timeline over a match record, or a match record over a crop). After E2 is withdrawn the
    upstream script runs again onto its own path (`out/base.json`, same schema and subject
    inputs: `write_output` allows it, and `out/base.json` is not cited, so no `FILE_CHANGED`).
    `out/ai.json` no longer traces to the subject, `evaluate_gate_bytes` gives it no tags, and
    the `ORIGIN_AI` that conflicted with E1's `C2PA_CAPTURE` is gone. The active control is
    refused (`OUTPUT_UNTRACED`), and before M6-25 the withdrawn item was refused too; now the
    board passes with integrity `UNKNOWN`. The run-level backstop (`board_timeline`) covers only
    `irr.firstseen/1`, `irr.intake/1` and `irr.aigen/1`, and no capture-side tag."""
    run = _run(tmp_path, media)
    write_test_output(run, "out/capture.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, target="H:authentic", direction="supports", file="out/capture.json",
        family="c2pa", origin="subject")  # fmt: skip
    base = write_test_output(run, "out/base.json", {"tags": []})
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]}, inputs=[base])
    add(run, target="H:ai_generated", direction="supports", file="out/ai.json",
        family="firstseen", origin="subject")  # fmt: skip
    _withdraw(run, "E2")
    assert run_verdict(run).integrity == "CONFLICT"  # holds before the re-run
    write_test_output(run, "out/base.json", {"tags": [], "rerun": True})  # upstream re-run
    # Control: the same board with E2 active is refused.
    assert ("OUTPUT_UNTRACED", "E2") in _active_control_violations(run, "E2")
    # Decided by the maintainer on 2026-11-28 (ADR-0031 section 1): the withdrawn item keeps
    # OUTPUT_UNTRACED, so the board is refused instead of losing the conflict.
    result, _ = check_board(load_board(run), run)
    assert ("OUTPUT_UNTRACED", "E2") in [(i.code, i.evidence_id) for i in result.violations]


def _active_control_violations(run: RunDir, eid: str) -> list[tuple[str, str | None]]:
    """The violations of the board with `eid` un-withdrawn (read on a copy, not saved)."""
    board = load_board(run)
    items = [e.model_copy(update={"withdrawn": None}) if e.id == eid else e for e in board.evidence]
    result, _ = check_board(board.model_copy(update={"evidence": items}), run)
    return [(i.code, i.evidence_id) for i in result.violations]


# === Bug: a withdrawn NEAR_LIMIT_HOLD item's origin is unchecked, yet the hold reads it =========


def test_a_withdrawn_holds_origin_cannot_be_moved_to_free_its_origin(
    tmp_path: Path, media: MediaFixtures, two_schemas: None
) -> None:
    """Invariant: EVIDENCE-RULES 8.1 step 2 (the canonical origin of an item carrying
    `NEAR_LIMIT_HOLD`, of any kind, target or direction, supplies no origin) with section 3
    (a withdrawn item's tags still count where they only lower a verdict; ADR-0030 section 8;
    `tests/test_board_withdraw.py::test_a_withdrawn_near_limit_hold_still_removes_its_origin`).
    ADR-0031 section 1 drops the origin rules on a withdrawn item because "it counts for
    nothing", but `_ai_generated`'s `held` set reads the STORED origin of every item showing
    `NEAR_LIMIT_HOLD`, withdrawn ones included.

    E1 `WATERMARK_AI` (subject) and E2 `ORIGIN_AI` (`domain:gallery.net`, a declared origin)
    reach `AI_GENERATED`; E3, a `NEAR_LIMIT_HOLD` of the same origin, withdrawn, still holds it
    (`UNVERIFIED`). Editing E3's stored origin (a hand edit, or an origin spelling an older skill
    version derived) raised `ORIGIN_MISMATCH` before M6-25; at 041faaf it passes, the hold moves
    to an origin no item counts under, and the verdict is `AI_GENERATED`. Fix: hold the origin
    derived from the withdrawn item's file, not the stored one."""
    run = _run(tmp_path, media)
    write_test_output(run, "out/wm.json", {"tags": ["WATERMARK_AI"]})
    add(run, target="H:ai_generated", direction="supports", strength=10.0, file="out/wm.json",
        family="c2pa", origin="subject")  # fmt: skip
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]}, schema=HELD_SCHEMA)
    add(run, target="H:ai_generated", direction="supports", strength=10.0, file="out/ai.json",
        family="firstseen", origin=HELD_ORIGIN)  # fmt: skip
    assert run_verdict(run).verdict == "AI_GENERATED"
    write_test_output(run, "out/hold.json", {"tags": ["NEAR_LIMIT_HOLD"]}, schema=HELD_SCHEMA)
    add(run, target="H:manipulated", direction="supports", strength=2.0, file="out/hold.json",
        family="firstseen", origin=HELD_ORIGIN)  # fmt: skip
    _withdraw(run, "E3")
    assert run_verdict(run).verdict == "UNVERIFIED"  # the withdrawn hold still holds
    _edit(run, "E3", origin="domain:elsewhere.org")
    # Control: the same edit on the active item is ORIGIN_MISMATCH.
    assert ("ORIGIN_MISMATCH", "E3") in _active_control_violations(run, "E3")
    report = run_verdict(run)  # asserts no violation
    assert report.verdict == "UNVERIFIED", report.notes
