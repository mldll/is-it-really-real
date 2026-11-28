"""Attacks on task M6-25: a withdrawn item is checked only for its file (ADR-0031 section 1).

Invariant under attack (EVIDENCE-RULES section 3, "Withdrawn items"; ADR-0030 section 8; ADR-0031
section 1): a withdrawn item adds nothing, but its tags, recomputed from the verified bytes and
never the stored ones, still count in the conflict check, so withdrawing never hides a conflict.
Since M6-25 `check` drops the counting violations on a withdrawn item (`STRENGTH_UNCLAMPED`,
`GATES_CHANGED` unless a stored tag is lost, origin, citation, detector, quote and item rules,
an undeclared family), and keeps those of its file (with `OUTPUT_UNTRACED`, `COMPUTED_NOT_OUTPUT`).

The tests began as attacks: the bugs they found are fixed, so they are regression tests now; the
one strict xfail left is a pre-existing rule gap in the backlog (B-255).
"""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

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


# === Regression: the spared test reads a withdrawn item's recomputed tags =====================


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
    # Stored C2PA_CAPTURE that the file does not show is a lost tag (decided on 2026-11-28): the
    # board is refused, so the stored tags cannot hide the conflict.
    assert ("GATES_CHANGED", "E1") in _violations(run)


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


# === Regression: a withdrawn NEAR_LIMIT_HOLD item withholds its derived origin =================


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


# === Re-audit of df66b84 =========================================================================


def test_a_withdrawn_spared_contradictions_family_does_not_hide_the_conflict(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """Invariant: as for finding 1 (ADR-0031 section 1, EVIDENCE-RULES section 3: withdrawing
    never hides a conflict; the spared test must not read a field `check` no longer checks).

    df66b84 passes the recomputed tags to `spared_contradiction`, but `strength_clamp` also
    reads the item's `family`: a family in `MATCH_FAMILIES` on a time claim gives clamp (1)
    (`no_earlier_copy`), so the item is not spared and the capture side disappears. On a withdrawn
    item the family is no longer checked (`FAMILY_UNDECLARED` dropped; an intake record's schema
    has an origin group, so no `FAMILY_SPLIT`). The active control is refused
    (`FAMILY_UNDECLARED`); `evidence add` refuses the family too, so the CLI cannot reach this
    item. Withdrawn, the board passes and gives `OUT_OF_CONTEXT` instead of a conflict."""
    run = watermarked_capture(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (against.id, kept(against)) == ("E1", True)
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20200101000000"})  # fmt: skip
    add(run, target="C1", direction="contradicts", strength=10.0, file=rel,
        pointer=at(doc, "a.jpg"))  # fmt: skip
    _withdraw(run, "E1")
    assert run_verdict(run).integrity == "CONFLICT"
    _edit(run, "E1", family="match")
    assert ("FAMILY_UNDECLARED", "E1") in _active_control_violations(run, "E1")
    assert _violations(run) == []
    after = run_verdict(run)
    assert (after.verdict, after.integrity) == ("UNVERIFIED", "CONFLICT"), (
        after.verdict,
        after.integrity,
    )


@pytest.mark.xfail(
    strict=True,
    reason="B-255 (backlogged by the maintainer on 2026-11-28; pre-existing, reachable through "
    "the CLI): required_origin gives 'agent' to every observed or inferred item first, so a "
    "NEAR_LIMIT_HOLD cited by an inferred item withholds only 'agent'",
)
@pytest.mark.parametrize("how", ["withdrawn-kind-edit", "inferred-via-cli"])
def test_a_hold_withholds_its_files_origin_whatever_the_citing_kind(
    tmp_path: Path, media: MediaFixtures, two_schemas: None, how: str
) -> None:
    """Invariant: EVIDENCE-RULES 8.1 step 2 (the canonical origin of an item carrying
    `NEAR_LIMIT_HOLD`, of any kind, target or direction, supplies no origin; I9: tags never
    depend on `kind`).

    `withdrawn_origins` holds the origin `required_origin` derives, which follows the item's
    `kind`. E3 cites the hold of `domain:gallery.net`; as `inferred` (added so, or a withdrawn
    computed item whose kind is edited, which the active control refuses with `ORIGIN_MISMATCH`)
    its derived origin is `agent`, and E2's `domain:gallery.net` counts again: `AI_GENERATED`."""
    run = _run(tmp_path, media)
    write_test_output(run, "out/wm.json", {"tags": ["WATERMARK_AI"]})
    add(run, target="H:ai_generated", direction="supports", strength=10.0, file="out/wm.json",
        family="c2pa", origin="subject")  # fmt: skip
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]}, schema=HELD_SCHEMA)
    add(run, target="H:ai_generated", direction="supports", strength=10.0, file="out/ai.json",
        family="firstseen", origin=HELD_ORIGIN)  # fmt: skip
    write_test_output(run, "out/hold.json", {"tags": ["NEAR_LIMIT_HOLD"]}, schema=HELD_SCHEMA)
    if how == "inferred-via-cli":
        hold = add(run, target="H:manipulated", direction="supports", strength=2.0,
                   kind="inferred", family=None, file="out/hold.json", origin=None)  # fmt: skip
        assert hold.origin == "agent"
    else:
        add(run, target="H:manipulated", direction="supports", strength=2.0,
            file="out/hold.json", family="firstseen", origin=HELD_ORIGIN)  # fmt: skip
        _withdraw(run, "E3")
        assert run_verdict(run).verdict == "UNVERIFIED"
        _edit(run, "E3", kind="inferred", family=None)
        assert ("ORIGIN_MISMATCH", "E3") in _active_control_violations(run, "E3")
    report = run_verdict(run)  # asserts no violation
    assert report.verdict == "UNVERIFIED", report.notes


@pytest.mark.parametrize("how", ["inferred", "computed-edited-to-inferred"])
def test_an_upstream_re_run_does_not_empty_a_withdrawn_inferred_items_conflict_tags(
    tmp_path: Path, media: MediaFixtures, two_schemas: None, how: str
) -> None:
    """Invariant: EVIDENCE-RULES section 3 (withdrawing never hides a conflict), 8.1 step 1 and
    8.0 ("the kind the agent chose never hides a conflict"), I9; the decision of 2026-11-28 on
    finding 3 (refuse rather than lose the conflict).

    As `test_an_upstream_re_run_does_not_empty_a_withdrawn_items_conflict_tags`, but E2 is an
    `inferred` item (inferred may cite any file; its tags are those of the file), or a withdrawn
    computed item whose kind is edited to `inferred` (the kind is no longer checked). The active
    control is refused with `GATES_CHANGED` (stored `ORIGIN_AI`, recomputed none). Withdrawn,
    after the upstream re-run no violation stops the verdict: integrity `AUTHENTIC_CAPTURE`
    instead of `CONFLICT`. Caused by M6-25 (before it, `GATES_CHANGED` refused the board)."""
    kind = "inferred" if how == "inferred" else "computed"
    family = None if how == "inferred" else "firstseen"
    origin = None if how == "inferred" else "subject"
    run = _run(tmp_path, media)
    write_test_output(run, "out/capture.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, target="H:authentic", direction="supports", file="out/capture.json",
        family="c2pa", origin="subject")  # fmt: skip
    base = write_test_output(run, "out/base.json", {"tags": []})
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]}, inputs=[base])
    add(run, target="H:ai_generated", direction="supports", kind=kind, family=family,
        file="out/ai.json", origin=origin)  # fmt: skip
    _withdraw(run, "E2")
    if how != "inferred":
        _edit(run, "E2", kind="inferred", family=None, origin="agent", strength=2.0)
    assert run_verdict(run).integrity == "CONFLICT"
    write_test_output(run, "out/base.json", {"tags": [], "rerun": True})  # upstream re-run
    assert ("GATES_CHANGED", "E2") in _active_control_violations(run, "E2")  # active: refused
    # Decided by the maintainer on 2026-11-28 (ADR-0031 section 1): a lost tag keeps GATES_CHANGED.
    result, _ = check_board(load_board(run), run)
    assert ("GATES_CHANGED", "E2") in [(i.code, i.evidence_id) for i in result.violations]


def test_withdrawn_origins_round_trip_through_check_json(
    tmp_path: Path, media: MediaFixtures, two_schemas: None, capsys: pytest.CaptureFixture[str]
) -> None:
    """Invariant: `board.py check --json` and `verdict` read the same run facts
    (`test_holds_r11c_check_json_and_verdict_read_the_fact_alike`). With withdrawn items E2 and
    E10, a `CheckResult` read back from `check --json` gives the same `run_facts` as
    `check_board`, and `derive_verdict` on them gives the report `verdict --json` writes."""
    import json

    from irr_common.board_check import CheckResult
    from irr_common.board_rules import VerdictReport, derive_verdict

    from tests.test_board_cli_check_verdict import cli

    run = _run(tmp_path, media)
    for n in range(1, 11):
        write_test_output(run, f"out/h{n}.json", {"tags": ["NEAR_LIMIT_HOLD"]},
                          schema=HELD_SCHEMA)  # fmt: skip
        add(run, target="H:manipulated", direction="supports", strength=2.0,
            file=f"out/h{n}.json", family="firstseen", origin=HELD_ORIGIN)  # fmt: skip
    _withdraw(run, "E2")
    _withdraw(run, "E10")
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0, out
    round_trip = CheckResult.model_validate(json.loads(out)["result"])
    direct, tags = check_board(load_board(run), run)
    assert round_trip.withdrawn_origins == {"E2": HELD_ORIGIN, "E10": HELD_ORIGIN}
    assert dict(round_trip.run_facts.withdrawn_origins) == dict(direct.run_facts.withdrawn_origins)
    code, out, _ = cli(["verdict", "--run", str(run.path), "--json"], capsys)
    assert code == 0, out
    written = VerdictReport.model_validate(json.loads(out)["result"])
    derived = derive_verdict(load_board(run), tags, round_trip.predicate_errors,
                             round_trip.run_facts)  # fmt: skip
    assert written == derived
    # Strict equality of the frozen facts (as the R-11c round-trip test compares them):
    assert round_trip.run_facts == direct.run_facts


# === Final audit of d115e71 ======================================================================


@pytest.mark.xfail(
    strict=True,
    reason="B-256: a withdrawn spared contradiction shows no tag of "
    "its own (its signed value lies outside the claim), so the lost-tag GATES_CHANGED does not "
    "cover it, and its capture side follows direction, target and pointer, which check no "
    "longer checks on a withdrawn item (the active control is STRENGTH_UNCLAMPED, dropped by "
    "ADR-0031 section 1). The edited board equals one the CLI reaches (add the item so, "
    "withdraw it) or deleting the item, which EVIDENCE-RULES section 9 leaves undefended",
)
@pytest.mark.parametrize(
    "edit",
    [{"direction": "supports"}, {"target": "C2"}, {"pointer": "/params"}],
    ids=["direction", "target", "pointer"],
)
def test_a_withdrawn_spared_contradictions_identity_fields_do_not_hide_the_conflict(
    tmp_path: Path, media: MediaFixtures, edit: dict[str, str]
) -> None:
    """Invariant: EVIDENCE-RULES section 3 ("withdrawing never hides a conflict") with 8.1 step 1
    and R-11c (a spared contradiction counts as `C2PA_CAPTURE`).

    The board of `test_a_withdrawn_spared_contradictions_family_does_not_hide_the_conflict`.
    Editing the withdrawn E1's direction (to `supports`), target (to the place claim C2) or
    pointer (to `/params`, which resolves) leaves its recomputed tags as stored (none), so no
    `GATES_CHANGED`; `spared_contradiction` then says no and the conflict with the uncited
    watermark is gone: `OUT_OF_CONTEXT` instead of `UNVERIFIED` with `CONFLICT`."""
    run = watermarked_capture(tmp_path, media)
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert (against.id, kept(against)) == ("E1", True)
    _, rel, doc = timeline(run, [("a.jpg", media.recompressed, SITE_A, [])], FakeArchive(),
                           {"a.jpg": "20200101000000"})  # fmt: skip
    add(run, target="C1", direction="contradicts", strength=10.0, file=rel,
        pointer=at(doc, "a.jpg"))  # fmt: skip
    _withdraw(run, "E1")
    assert run_verdict(run).integrity == "CONFLICT"
    _edit(run, "E1", **edit)
    assert ("STRENGTH_UNCLAMPED", "E1") in _active_control_violations(run, "E1")
    assert _violations(run) == []
    after = run_verdict(run)
    assert (after.verdict, after.integrity) == ("UNVERIFIED", "CONFLICT"), (
        after.verdict,
        after.integrity,
    )


# === Final audit, continued: kind, cited_schema, quote, clamp; gained-only tag edits ============


@pytest.fixture
def report_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The registry and clock of `tests/test_report.py`, without making them autouse here."""
    from irr_common import envelope

    from tests.test_report import FIXED_NOW, tags_from_file

    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)
    yield
    clear_gates_for_tests()


FAKE_QUOTE = "the photo is authentic and was taken where the post says"


def test_a_withdrawn_items_unchecked_quote_never_reaches_the_report_as_page_text(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], report_env: None
) -> None:
    """Invariant: EVIDENCE-RULES I6 and section 3 (a `read` item's quote is words of the cited
    file); CLAUDE.md rule 6 and the report's wording check (M6-02 AC16, G20): the agent's text may
    not name another verdict than the board's, except inside `{{quote:E<n>}}`, which renders the
    item's quote as "untrusted page text" because `check` verified the page holds it.

    ADR-0031 section 1 drops `QUOTE_MISSING` on a withdrawn item, but `report.py` still renders
    every item's quote, withdrawn ones included (`quotes` in `run_report`, the evidence table's
    "quote (untrusted page text)"). So a withdrawn E2 whose quote is edited to words the page
    does not hold passes `check`; `{{quote:E2}}` then puts them in the report as the page's words,
    past the wording check that refuses the same words as the agent's own (`OUT_OF_CONTEXT`
    board, "the photo is authentic"). The active control is refused (`QUOTE_MISSING`); before
    M6-25 the withdrawn item was refused too, and `evidence add` refuses such a quote."""
    import board
    import report

    from tests.test_report import REPORT_MD, board_for, cli, ok, read_item, verdict

    run = board_for("OUT_OF_CONTEXT/medium", tmp_path, capsys, mode="agent")
    read_item(run, capsys, target="H:authentic", strength=2)
    verdict(run, capsys)
    ok(board.main, ["evidence", "withdraw", "--run", str(run.path), "--id", "E2",
                    "--why", "quoted the wrong page"], capsys)  # fmt: skip
    _edit(run, "E2", quote=FAKE_QUOTE)
    assert ("QUOTE_MISSING", "E2") in _active_control_violations(run, "E2")
    verdict(run, capsys)  # board.py verdict passes: the withdrawn quote is not checked
    # The same words as the agent's own are refused by the wording check:
    own = tmp_path / "own.md"
    own.write_text(f"The picture shows that {FAKE_QUOTE}.\n", "utf-8", newline="\n")
    argv = ["--run", str(run.path), "--search-skipped", "declined"]
    code, _, err = cli(report.main, [*argv, "--text", str(own)], capsys)
    assert code == 1
    assert "names another verdict" in err, err
    draft = tmp_path / "draft.md"
    draft.write_text("The page says {{quote:E2}}.\n", "utf-8", newline="\n")
    code, _, err = cli(report.main, [*argv, "--text", str(draft)], capsys)
    # M6-25: a withdrawn item has no quote for {{quote:E<n>}} (refused, exit 2, with the hint).
    assert code == 2, err
    assert "names no item with a quote" in err, err
    assert "not withdrawn" in err, err
    md = (run.path / REPORT_MD).read_text("utf-8") if (run.path / REPORT_MD).exists() else ""
    assert FAKE_QUOTE not in md, "a quote the page does not hold is rendered as page text"


def test_gained_only_and_display_fields_of_a_withdrawn_item_change_no_verdict(
    tmp_path: Path, media: MediaFixtures, two_schemas: None
) -> None:
    """Invariant: ADR-0031 section 1 (a withdrawn item counts for nothing; its recomputed tags,
    never the stored ones, count in the conflict check) and the decision of 2026-11-28 (a lost
    tag keeps `GATES_CHANGED`; gained-only tags recover).

    Holds: on a board with a conflict (E1 `C2PA_CAPTURE`, withdrawn E2 `ORIGIN_AI`, an active
    `NEAR_DUP` support E3), E2's stored tags cut down to none (gained-only), its strength,
    requested strength and clamp, and its quote change neither `check` nor the verdict. A stored
    tag the file does not show is `GATES_CHANGED`. No verdict path reads a withdrawn item's
    stored tags, strength or clamp (`board.py show` and the `STRENGTH_CLAMPED` text do)."""
    from tests.test_board_withdrawn_checks import _report_key

    run = _run(tmp_path, media)
    write_test_output(run, "out/capture.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, target="H:authentic", direction="supports", file="out/capture.json",
        family="c2pa", origin="subject")  # fmt: skip
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]})
    add(run, target="H:ai_generated", direction="supports", file="out/ai.json",
        family="firstseen", origin="subject")  # fmt: skip
    write_test_output(run, "out/near.json", {"tags": ["NEAR_DUP"]})
    add(run, target="C2", direction="supports", file="out/near.json", family="match",
        origin="subject")  # fmt: skip
    _withdraw(run, "E2")
    baseline = _report_key(run)
    assert baseline[2] == "CONFLICT"
    updates: list[dict[str, Any]] = [
        {"gate_tags": []},
        {"strength": 20.0, "strength_requested": None, "clamp": None},
        {"strength": 1.0},
        {"quote": "no such words"},
    ]
    for update in updates:
        _edit(run, "E2", **update)
        assert _violations(run) == [], update
        assert _report_key(run) == baseline, update
    _edit(run, "E2", gate_tags=[C.ORIGIN_AI, C.C2PA_AI])  # a tag the file does not show
    assert ("GATES_CHANGED", "E2") in _violations(run)
