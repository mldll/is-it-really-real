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
from irr_common.board_gates import GateContext, clear_gates_for_tests, register_gate
from irr_common.board_model import GateTag, withdraw_evidence
from irr_common.board_store import load_board, save_board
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
        "BOARD_OUTPUT_CITED", "POINTER_UNRESOLVED")  # fmt: skip


def _withdraw(run: RunDir, eid: str) -> None:
    board = load_board(run)
    board, _ = withdraw_evidence(board, eid, "added again after a rule change", AT)
    save_board(run, board, expected_revision=board.revision)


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
    ("OUTPUT_UNTRACED", "check_computed_source",
     lambda: ComputedSourceError("source", violation="OUTPUT_UNTRACED")),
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


def test_ac4_target_unknown_and_family_split_still_fire_on_a_withdrawn_item(
    tmp_path: Path, media: MediaFixtures, test_tags: None
) -> None:
    run = _run(tmp_path, media)
    first = _cite(run, [], target="C2")
    add(run, target="C3", direction="supports", file=first.file, family="match",
        origin="subject")  # fmt: skip
    _withdraw(run, "E2")
    _edit(run, "E2", family="firstseen")
    assert ("FAMILY_SPLIT", "E2") in _violations(run)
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
    """R-11c (A): before M6-25 a counting violation on the withdrawn item skipped the spared
    test; now the item is still read as the capture side, and the conflict stands."""
    from tests.adversarial.test_board_m6_22_attacks import check_result, spared_beside_watermark

    run = spared_beside_watermark(tmp_path, media)
    _withdraw(run, "E1")
    _edit(run, "E1", gate_tags=["NEAR_DUP"])
    assert _violations(run) == []
    assert check_result(run).signed_contradictions == ["E1"]
    assert run_verdict(run).integrity == "CONFLICT"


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
    _edit(run, "E2", strength=strength, gate_tags=stored, origin=origin)
    assert _violations(run) == []
    assert _report_key(run) == baseline
