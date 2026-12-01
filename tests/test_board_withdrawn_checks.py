"""A withdrawn item is checked only for its file (task M6-25, ADR-0031 section 1).

On a withdrawn item, `board.py check` keeps the violations that make its recomputed tags
untrustworthy (its tags still count in the conflict check, ADR-0030 section 8): the file missing,
outside the run or changed, the cited schema changed, a board output cited, the pointer
unresolved. It drops the violations about how the item would count (strength, stored tags,
origin, citation, detector, computed-source, quote and item rules): a withdrawn item counts for
nothing. Board-level checks and warnings are unchanged. So withdrawing an item and adding it
again recovers a board that spans a rule change or a skill update.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from irr_common import board_check
from irr_common.board_check import check_board
from irr_common.board_citations import CitationRuleError
from irr_common.board_evidence import (
    CitedFileError,
    ComputedSourceError,
    DetectorRuleError,
    ItemRuleError,
    OriginRuleError,
)
from irr_common.board_gates import (
    GateContext,
    clear_gates_for_tests,
    register_gate,
    register_origin_resolver,
)
from irr_common.board_model import GateTag, withdraw_evidence
from irr_common.board_store import load_board, save_board, withdraw_recorded
from irr_common.cli import BadInputError
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_06_attacks import add
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_m6_20_strength import TEST_SCHEMA, _cite, _run
from tests.test_m6_20_strength import test_tags as test_tags  # the fixture

AT = "2026-11-28T12:00:00Z"
KEPT = ("FILE_MISSING", "FILE_OUTSIDE_RUN", "FILE_CHANGED", "SCHEMA_CHANGED",
        "BOARD_OUTPUT_CITED", "POINTER_UNRESOLVED", "OUTPUT_UNTRACED",
        "COMPUTED_NOT_OUTPUT")  # fmt: skip


def _withdraw(run: RunDir, eid: str) -> None:
    withdraw_recorded(run, eid, "added again after a rule change", AT)


def _edit(run: RunDir, eid: str, **update: Any) -> None:
    """A hand edit of item `eid` in board.json (or what an older skill version stored)."""
    board = load_board(run)
    items = [e.model_copy(update=update) if e.id == eid else e for e in board.evidence]
    board = board.model_copy(update={"evidence": items})
    save_board(run, board, expected_revision=board.revision)


def _violations(run: RunDir) -> list[tuple[str, str | None]]:
    result, _ = check_board(load_board(run), run)
    return [(i.code, i.evidence_id) for i in result.violations]


def _report_key(run: RunDir) -> tuple[Any, ...]:
    r = run_verdict(run)
    return (r.verdict, r.confidence, r.integrity, r.claims, r.scores, r.deciding_gates)


def _skill_update() -> None:
    """The installed predicate changes under the run: it now also reads `tags_v2`."""

    def v2(ctx: GateContext) -> frozenset[GateTag]:
        obj = ctx.target_object
        return frozenset(GateTag(t) for t in [*obj.get("tags", ()), *obj.get("tags_v2", ())])

    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, v2)


# --- AC1: a clamp that came later -----------------------------------------------------------------


def test_ac1_withdraw_and_add_again_recovers_from_strength_unclamped(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _run(tmp_path, media)
    item = _cite(run, [])  # a match item on the time claim: clamped to 2 when added
    assert (item.strength, item.clamp) == (2.0, "no_earlier_copy")
    _edit(run, "E1", strength=20.0, strength_requested=None, clamp=None)  # before the clamp
    assert _violations(run) == [("STRENGTH_UNCLAMPED", "E1")]
    _withdraw(run, "E1")
    assert _violations(run) == []
    again = add(run, target="C1", direction="supports", file=item.file, family="match",
                origin="subject")  # fmt: skip
    assert (again.id, again.strength, again.clamp) == ("E2", 2.0, "no_earlier_copy")
    assert _violations(run) == []
    (tmp_path / "fresh").mkdir()
    fresh = _run(tmp_path / "fresh", media)
    _cite(fresh, [])
    assert _report_key(run) == _report_key(fresh)


# --- AC2 and AC8: a skill update under the run (GATES_CHANGED) ----------------------------------


@pytest.mark.parametrize("rerun", [False, True])
def test_ac2_withdraw_and_add_again_recovers_from_gates_changed(
    tmp_path: Path, media: MediaFixtures, test_tags: None, rerun: bool
) -> None:
    """R8's shape: the installed predicate now reads more of the record, so the stored tags
    differ. With the re-run instruction the script's output is written again onto a new path
    and the new item cites it."""
    run = _run(tmp_path, media)
    rel = "out/e1.json"
    write_test_output(run, rel, {"tags": [], "tags_v2": ["NEAR_DUP"]})
    add(run, target="C2", direction="supports", file=rel, family="match", origin="subject")
    _skill_update()
    assert _violations(run) == [("GATES_CHANGED", "E1")]
    _withdraw(run, "E1")
    assert _violations(run) == []
    if rerun:
        rel = "out/e1-rerun.json"
        write_test_output(run, rel, {"tags": [], "tags_v2": ["NEAR_DUP"]})
    again = add(run, target="C2", direction="supports", file=rel, family="match",
                origin="subject")  # fmt: skip
    assert [str(t) for t in again.gate_tags] == ["NEAR_DUP"]
    assert _violations(run) == []
    run_verdict(run)  # the board gives its verdict


def test_ac8_the_gates_changed_message_names_the_re_run_instruction(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _run(tmp_path, media)
    write_test_output(run, "out/e1.json", {"tags": [], "tags_v2": ["NEAR_DUP"]})
    add(run, target="C2", direction="supports", file="out/e1.json", family="match",
        origin="subject")  # fmt: skip
    _skill_update()
    result, _ = check_board(load_board(run), run)
    [issue] = result.violations
    assert issue.code == "GATES_CHANGED"
    words = ["run the script that wrote out/e1.json again", "onto a new path", "withdraw E1",
             "add it again citing the new record", "or start a new run"]  # fmt: skip
    for part in words:
        assert part in issue.message, issue.message


# --- AC3: the file violations stay -------------------------------------------------------------


def _break_file(run: RunDir, how: str, monkeypatch: pytest.MonkeyPatch) -> None:
    path = run.path / "out" / "e1.json"
    if how == "FILE_CHANGED":
        path.write_bytes(path.read_bytes() + b" ")
    elif how == "FILE_MISSING":
        path.unlink()
    elif how == "SCHEMA_CHANGED":
        _edit(run, "E1", cited_schema="irr.other/1")
    elif how == "POINTER_UNRESOLVED":
        _edit(run, "E1", pointer="/result/absent")
    elif how == "FILE_OUTSIDE_RUN":

        def outside(*_: Any, **__: Any) -> Any:
            raise CitedFileError("reached through a link", outside=True)

        monkeypatch.setattr(board_check, "resolve_cited_file", outside)
    elif how in ("OUTPUT_UNTRACED", "COMPUTED_NOT_OUTPUT"):
        violation = how

        def untraced(*_: Any, **__: Any) -> None:
            raise ComputedSourceError("no longer traces", violation=violation)  # type: ignore[arg-type]

        monkeypatch.setattr(board_check, "check_computed_source", untraced)
    elif how == "BOARD_OUTPUT_CITED":

        def board_output(*_: Any, **__: Any) -> None:
            raise BadInputError("a board output is cited")

        monkeypatch.setattr(board_check, "check_board_output", board_output)


@pytest.mark.parametrize("code", KEPT)
def test_ac3_a_withdrawn_item_still_raises_its_file_violations(
    tmp_path: Path, media: MediaFixtures, test_tags: None, code: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:  # fmt: skip
    run = _run(tmp_path, media)
    _cite(run, [], target="C2")
    _withdraw(run, "E1")
    _break_file(run, code, monkeypatch)
    assert (code, "E1") in _violations(run)


# --- AC4: the counting violations go; board-level checks stay ----------------------------------


def _raiser(exc: Callable[[], Exception]) -> Callable[..., None]:
    def fail(*_: Any, **__: Any) -> None:
        raise exc()

    return fail


DROPPED: list[tuple[str, str, Callable[[], Exception]]] = [
    ("ORIGIN_MISMATCH", "check_item_origin",
     lambda: OriginRuleError("origin", violation="ORIGIN_MISMATCH")),
    ("OBSERVED_NOT_PICTURE", "check_citation",
     lambda: CitationRuleError("citation", violation="OBSERVED_NOT_PICTURE")),
    ("DETECTOR_TARGET", "check_detector_rules",
     lambda: DetectorRuleError("detector", violation="DETECTOR_TARGET")),
    ("FAMILY_UNDECLARED", "check_computed_source",
     lambda: ComputedSourceError("source", violation="FAMILY_UNDECLARED")),
    ("CONTEXT_RULE", "check_item_rule", lambda: ItemRuleError("item rule")),
]  # fmt: skip


@pytest.mark.parametrize("withdrawn", [False, True])
@pytest.mark.parametrize(("code", "name", "exc"), DROPPED, ids=[d[0] for d in DROPPED])
def test_ac4_a_withdrawn_item_raises_none_of_the_counting_violations(
    tmp_path: Path, media: MediaFixtures, test_tags: None, monkeypatch: pytest.MonkeyPatch,
    code: str, name: str, exc: Callable[[], Exception], withdrawn: bool,
) -> None:  # fmt: skip
    """Each rule family made to fail on the item: the active item (the control) raises it,
    the withdrawn one does not."""
    run = _run(tmp_path, media)
    _cite(run, [], target="C2")
    if withdrawn:
        _withdraw(run, "E1")
    monkeypatch.setattr(board_check, name, _raiser(exc))
    assert ((code, "E1") in _violations(run)) is not withdrawn


@pytest.mark.parametrize("withdrawn", [False, True])
def test_ac4_a_withdrawn_items_quote_is_not_checked(
    tmp_path: Path, media: MediaFixtures, test_tags: None, withdrawn: bool
) -> None:
    run = _run(tmp_path, media)
    _cite(run, [], target="C2")
    if withdrawn:
        _withdraw(run, "E1")
    _edit(run, "E1", quote="words the file does not hold")
    assert (("QUOTE_MISSING", "E1") in _violations(run)) is not withdrawn


def test_ac4_target_unknown_still_fires_and_family_split_no_longer_does_on_a_withdrawn_item(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """`TARGET_UNKNOWN` still fires on a withdrawn item; `FAMILY_SPLIT` leaves withdrawn items
    out since ADR-0032 Q12 (was: it fired, M6-25)."""
    run = _run(tmp_path, media)
    first = _cite(run, [], target="C2")
    add(run, target="C3", direction="supports", file=first.file, family="match",
        origin="subject")  # fmt: skip
    _withdraw(run, "E2")
    _edit(run, "E2", family="firstseen")
    assert ("FAMILY_SPLIT", "E2") not in _violations(run)
    _edit(run, "E2", family="match", target="C9")
    assert ("TARGET_UNKNOWN", "E2") in _violations(run)


# --- AC5: recomputed tags count in the conflict check, never the stored ones --------------------


@pytest.mark.parametrize("stored", ["equal", "differ", "unclamped"])
def test_ac5_a_withdrawn_items_recomputed_tags_count_in_the_conflict_check(
    tmp_path: Path, media: MediaFixtures, test_tags: None, stored: str
) -> None:
    run = _run(tmp_path, media)
    write_test_output(run, "out/capture.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, target="H:authentic", direction="supports", file="out/capture.json",
        family="c2pa", origin="subject")  # fmt: skip
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]})
    add(run, target="H:ai_generated", direction="supports", file="out/ai.json",
        family="firstseen", origin="subject")  # fmt: skip
    _withdraw(run, "E2")
    if stored == "differ":
        _edit(run, "E2", gate_tags=[])
    elif stored == "unclamped":
        _edit(run, "E2", target="C1", direction="contradicts", gate_tags=[])
    assert _violations(run) == []
    report = run_verdict(run)
    assert report.integrity == "CONFLICT", report.notes
    assert report.verdict == "UNVERIFIED"


# --- AC6: a withdrawn spared contradiction; no verdict becomes easier --------------------------


def test_ac6_a_withdrawn_spared_contradiction_with_changed_stored_tags_still_counts(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """R-11c (A): stored tags that differ but lose none still leave the item spared, and the
    conflict stands; stored tags the file does not show are a lost tag (decided on 2026-11-28):
    the board is refused, so the conflict cannot be hidden either way."""
    from tests.adversarial.test_board_m6_22_attacks import check_result, spared_beside_watermark

    run = spared_beside_watermark(tmp_path, media)
    _withdraw(run, "E1")
    _edit(run, "E1", gate_tags=[])  # emptied: whatever it showed is only gained back
    assert _violations(run) == []
    assert check_result(run).signed_contradictions == ["E1"]
    assert run_verdict(run).integrity == "CONFLICT"
    _edit(run, "E1", gate_tags=[GateTag.NEAR_DUP])  # a tag the file does not show: lost
    assert ("GATES_CHANGED", "E1") in _violations(run)


@pytest.mark.parametrize("strength", [1.5, 2.0, 20.0])
@pytest.mark.parametrize("stored", [[], ["NEAR_DUP"], ["C2PA_AI"]])
@pytest.mark.parametrize("origin", ["subject", "domain:other.com"])
def test_ac6_a_withdrawn_items_counting_fields_change_no_verdict(
    tmp_path: Path, media: MediaFixtures, test_tags: None,
    strength: float, stored: list[str], origin: str,
) -> None:  # fmt: skip
    """The fields a withdrawn item would count by (strength, stored tags, origin) do not move
    the verdict: it equals the verdict with the item as added."""
    run = _run(tmp_path, media)
    write_test_output(run, "out/near.json", {"tags": ["NEAR_DUP"]})
    add(run, target="C2", direction="supports", file="out/near.json", family="match",
        origin="subject")  # fmt: skip
    _cite(run, ["NEAR_DUP"], target="C2", strength=10.0)
    _withdraw(run, "E2")
    baseline = _report_key(run)
    _edit(run, "E2", strength=strength, gate_tags=[GateTag(t) for t in stored], origin=origin)
    if set(stored) - {"NEAR_DUP"}:  # a stored tag the file does not show: lost, refused
        assert _violations(run) == [("GATES_CHANGED", "E2")]
        return
    assert _violations(run) == []
    assert _report_key(run) == baseline


def test_ac5_a_timeline_a_withdrawn_item_cites_still_withholds_authentic_after_an_edit(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """8.3 step 5 (B-100) on the path M6-25 opens: the withdrawn item's stored tags differ (a
    dropped `GATES_CHANGED`), `verdict` proceeds, and the earlier copy of the timeline it cites
    still withholds AUTHENTIC."""
    from tests.adversarial.test_board_m3_04_attacks import FakeArchive
    from tests.adversarial.test_board_m3_06_attacks import (
        SITE_B,
        make_run,
        support_context,
        timeline,
    )
    from tests.test_board_timeline import START_2026, credited

    run = make_run(tmp_path, media.camera, [("time", START_2026), ("time", None)])
    _, rel, _ = timeline(run, [credited(media)], FakeArchive(), {"a.jpg": "20260301100000"})
    add(run, target="H:authentic", file=rel, pointer="/result/earliest")
    support_context(run, "C1", "C2")
    assert run_verdict(run).verdict == "AUTHENTIC"
    _, other, _ = timeline(run, [("b.jpg", media.resized, SITE_B, [])], FakeArchive(),
                           {"b.jpg": "20200101000000"})  # fmt: skip
    item = add(run, target="H:manipulated", kind="inferred", family=None, strength=2.0,
               file=other, pointer="/result/candidates/0")  # fmt: skip
    _withdraw(run, item.id)
    _edit(run, item.id, gate_tags=[])  # stored tags differ, none lost: no GATES_CHANGED
    assert _violations(run) == []
    after = run_verdict(run)
    assert after.verdict == "UNVERIFIED"
    assert any(other in n and "cite it against C1" in n for n in after.notes), after.notes


# --- The hold of a withdrawn item withholds its derived origin (review of M6-25) ---------------

HOLD_SCHEMA = "irr.test/8"


def _hold_board(tmp_path: Path, media: MediaFixtures) -> RunDir:
    """META_AI of the file (origin `subject`) and a page item of `domain:gallery.net` give
    AI_GENERATED by two origins (ADR-0029); E3, a `NEAR_LIMIT_HOLD` item whose origin the
    schema's resolver derives as `domain:gallery.net`, removes that origin: UNVERIFIED."""

    def site(doc: Any, obj: Any, ptr: Any) -> str | None:
        try:
            return str(obj["site"])
        except (KeyError, TypeError):
            return None

    register_gate(
        HOLD_SCHEMA, lambda ctx: frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))
    )
    register_origin_resolver(HOLD_SCHEMA, site)
    run = _run(tmp_path, media)
    write_test_output(run, "out/meta.json", {"tags": ["META_AI"]})
    add(run, target="H:ai_generated", direction="supports", file="out/meta.json", family="match",
        origin="subject", strength=10.0)  # fmt: skip
    rows = {"rows": [{"site": "domain:gallery.net", "tags": []},
                     {"site": "domain:gallery.net", "tags": ["NEAR_LIMIT_HOLD"]}]}  # fmt: skip
    write_test_output(run, "out/rows.json", rows, schema=HOLD_SCHEMA)
    for i in (0, 1):
        add(run, target="H:ai_generated", direction="supports", file="out/rows.json",
            pointer=f"/result/rows/{i}", family="match", origin=None, strength=5.0)  # fmt: skip
    assert run_verdict(run).verdict == "UNVERIFIED"
    return run


def test_a_withdrawn_holds_edited_origin_moves_nothing(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _hold_board(tmp_path, media)
    _withdraw(run, "E3")
    assert run_verdict(run).verdict == "UNVERIFIED"  # the hold still removes its origin
    _edit(run, "E3", origin="domain:other.com")  # a hand edit, or a skill update's derivation
    assert _violations(run) == []
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED", report.notes  # the derived origin is held


def test_a_withdrawn_hold_whose_origin_cannot_be_derived_holds_every_origin(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _hold_board(tmp_path, media)
    _withdraw(run, "E3")

    def no_source_for_the_hold(doc: Any, obj: Any, ptr: Any) -> str | None:
        return None if "NEAR_LIMIT_HOLD" in obj["tags"] else str(obj["site"])

    register_origin_resolver(HOLD_SCHEMA, no_source_for_the_hold)  # a skill update
    result, _ = check_board(load_board(run), run)
    assert result.withdrawn_origins == {"E3": None}
    report = run_verdict(run)
    assert report.verdict == "UNVERIFIED"
    assert any("no origin counts: a withdrawn item carrying NEAR_LIMIT_HOLD" in n
               for n in report.notes), report.notes  # fmt: skip


# --- ADR-0032 Q11 and Q12 ----------------------------------------------------------------------


def _verdict_refused(run: RunDir) -> None:
    with pytest.raises(AssertionError):
        run_verdict(run)  # the helper asserts that check reports no violation


def test_q11_a_withdrawal_that_differs_from_its_record_is_withdrawal_unrecorded(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """ADR-0032 Q11: board.json's withdrawal edited by hand (the reason) no longer matches
    `board/withdraw-E1.json`: `check` reports `WITHDRAWAL_UNRECORDED` and `verdict` refuses, as
    `report.py` does."""
    run = _run(tmp_path, media)
    _cite(run, [])
    _withdraw(run, "E1")
    assert _violations(run) == []
    board = load_board(run)
    withdrawal = board.evidence[0].withdrawn
    assert withdrawal is not None
    _edit(run, "E1", withdrawn=withdrawal.model_copy(update={"why": "another reason"}))
    assert _violations(run) == [("WITHDRAWAL_UNRECORDED", "E1")]
    result, _ = check_board(load_board(run), run)
    [issue] = result.violations
    assert "withdraw the item again with board.py evidence withdraw" in issue.message
    _verdict_refused(run)


def test_q11_a_withdrawn_item_without_a_record_is_withdrawal_unrecorded(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """ADR-0032 Q11: an item withdrawn in board.json only (no ledger record)."""
    run = _run(tmp_path, media)
    _cite(run, [])
    board = load_board(run)
    board, _ = withdraw_evidence(board, "E1", "by hand", AT)
    save_board(run, board, expected_revision=board.revision)
    assert _violations(run) == [("WITHDRAWAL_UNRECORDED", "E1")]
    _verdict_refused(run)


def test_q11_a_record_whose_item_is_not_withdrawn_is_withdrawal_unrecorded(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """ADR-0032 Q11, the other direction: the ledger records `board/withdraw-E1.json`, but
    board.json was edited back so E1 is not withdrawn."""
    run = _run(tmp_path, media)
    _cite(run, [])
    _withdraw(run, "E1")
    _edit(run, "E1", withdrawn=None)
    assert _violations(run) == [("WITHDRAWAL_UNRECORDED", "E1")]
    _verdict_refused(run)


def test_q11_matching_withdrawals_and_records_are_unaffected(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _run(tmp_path, media)
    _cite(run, [])
    _cite(run, [])
    _withdraw(run, "E1")
    _withdraw(run, "E2")
    assert _violations(run) == []
    run_verdict(run)


def test_q12_a_withdrawn_items_family_raises_no_family_split(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    """ADR-0032 Q12: an output first cited under a family later found wrong is withdrawn, then
    cited again under the right family: `FAMILY_SPLIT` leaves the withdrawn item out, at add
    time and in `check`."""
    run = _run(tmp_path, media)
    first = _cite(run, [], target="C2")
    assert first.family == "match"
    with pytest.raises(BadInputError, match="one output, one family"):
        add(run, target="C2", direction="supports", file=first.file, family="firstseen",
            origin="subject")  # fmt: skip
    _withdraw(run, "E1")
    again = add(run, target="C2", direction="supports", file=first.file, family="firstseen",
                origin="subject")  # fmt: skip
    assert again.family == "firstseen"
    assert _violations(run) == []
