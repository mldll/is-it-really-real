"""Tests for task M5-05 (ADR-0025 sections 1, 2 and 7; EVIDENCE-RULES sections 4, 8.1, 8.3,
9, invariant I17).

1. No `detector` item has target `H:authentic`, in either direction, whatever its family and
   file (B-156): refused at add time (exit 2), `DETECTOR_TARGET` in `check`.
2. ADR-0021 section 7 binds `detector` items only (B-164): `observed` and `inferred` items on a
   plugin's copy of the subject keep their behaviour.
3. Every latest recorded `irr.firstseen/1` output of the run, cited or not, adds its
   conflict-side tags (`ORIGIN_AI`, `LOCAL_EDIT`, `NEAR_LIMIT_HOLD`) to the conflict check
   (B-183); a latest one whose tags are unknown is a predicate error.

Boards are built through the library API (`add_evidence`, `check_board`, `derive_verdict`), as
`board.py` does. The signed capture is an `irr.test/1` output whose test predicate gives
`C2PA_CAPTURE`; timelines are `irr.firstseen/1` records evaluated by the production predicate.
"""

import hashlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board as board_cli
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    add_evidence,
    check_detector_rules,
)
from irr_common.board_gates import GateContext, GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import Board, Evidence, Subject, add_claim
from irr_common.board_rules import (
    UNCITED_CONFLICT_TAGS,
    RunFacts,
    TimelineError,
    UncitedTag,
    VerdictReport,
    derive_verdict,
)
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

from tests.conftest import record_fetched_text, replace_test_output, write_test_output
from tests.test_board_invariants import EXAMPLES, Scenario, recomputed_tags, scenarios
from tests.test_board_timeline import AI, CREDIT, T10, T11, T12, cand, rec
from tests.test_gates_intake import write_plain_intake

C = GateTag
TEST_SCHEMA = "irr.test/1"
FIRSTSEEN = "irr.firstseen/1"
RUN_ID = "20260304T050607Z-0123abcd"
SUBJECT_BYTES = b"synthetic subject"
PAGE = "Residents said the flood photo was taken by a local reporter last week."
QUOTE = "taken by a local reporter"
TIMELINE = "timeline/firstseen.json"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    target = ctx.target_object
    return (
        frozenset(GateTag(t) for t in target.get("tags", ()))
        if hasattr(target, "get")
        else (frozenset())
    )


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


def make_run(
    tmp_path: Path, names: tuple[str, ...] = ("subject.jpg",), *, measured: bool = True
) -> RunDir:
    """A run of synthetic subject files `names` with one event claim C1; with `measured`, a
    plain intake record measures every subject file (ADR-0028 Q3 (b) 1, M6-09)."""
    path = tmp_path / RUN_ID
    path.mkdir()
    (path / "input").mkdir()
    files = []
    for n, name in enumerate(names):
        data = SUBJECT_BYTES if n == 0 else SUBJECT_BYTES + name.encode()
        (path / "input" / name).write_bytes(data)
        files.append(InputRef(path=f"input/{name}", sha256=hashlib.sha256(data).hexdigest()))
    run = RunDir.open(path)
    claimed = UntrustedText(text="A flood")
    board = Board(
        mode="media", run_id=RUN_ID, revision=0,
        subject=Subject(files=files, claimed_context=claimed),
    )  # fmt: skip
    board, _ = add_claim(board, "event", "A flood in X.", None)
    save_board(run, board, expected_revision=0)
    if measured:
        write_plain_intake(run)
    return run


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A run of a synthetic subject, measured by a plain intake record, with one event claim
    C1."""
    return make_run(tmp_path)


def spec(**fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "supports", "kind": "computed", "strength": 20.0,
        "file": "out/c.json", "origin": None, "family": "firstseen",
        "why": "The record shows it.",
    }  # fmt: skip
    values.update(fields)
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(**fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    before = load_board(run).evidence
    with pytest.raises(BadInputError) as caught:
        add_evidence(load_board(run), run, spec(**fields))
    assert load_board(run).evidence == before
    return caught.value


def signed_capture(run: RunDir, *, supported: bool = True) -> Evidence:
    """E1: a signed capture for H:authentic (strength 20); with `supported`, two outside pages
    supporting the event claim, so the verdict is AUTHENTIC."""
    write_test_output(run, "out/c.json", {"tags": ["C2PA_CAPTURE"]})
    item = add(run, family="c2pa", target="H:authentic", origin="subject")
    if supported:
        for host in ("a.example.org", "b.example.net"):
            add(run, kind="read", quote=QUOTE, strength=10.0, family=None,
                file=record_fetched_text(run, f"https://{host}/p", PAGE))  # fmt: skip
        assert report(run).verdict == "AUTHENTIC"
    return item


def write_timeline(run: RunDir, record: dict[str, Any], rel: str = TIMELINE, **kw: Any) -> str:
    write_test_output(run, rel, record, schema=FIRSTSEEN, **kw)
    return rel


def checked(run: RunDir) -> Any:
    result, tags = check_board(load_board(run), run)
    assert not result.violations, [i.message for i in result.violations]
    return result, tags


def report(run: RunDir) -> VerdictReport:
    result, tags = checked(run)
    return derive_verdict(load_board(run), tags, result.predicate_errors, result.run_facts)


def conflict_note(found: VerdictReport) -> str:
    return next(n for n in found.notes if n.startswith("conflict: "))


# --- 1. No detector item on H:authentic (ADR-0025 section 1, B-156) ---------------------------

DETECTOR_FAMILIES = ["pixel-stats", "ai-detector:x", "error-level", "noise-map", "ela", "watermark"]
FILES = ["out/a.json", "input/subject.jpg", "forensics/maps/ela.png", "aigen/plugin-input/s.png",
         "crops/noise-map.png"]  # fmt: skip
MESSAGE = "a detector item cannot have target H:authentic (ADR-0025 section 1)"


@pytest.mark.parametrize("family", DETECTOR_FAMILIES)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize("file", FILES)
def test_check_detector_rules_refuses_any_detector_item_on_h_authentic(
    family: str, direction: str, file: str
) -> None:
    """AC2: the rule keys on the kind, so no family spelling or file escapes it."""
    with pytest.raises(DetectorRuleError) as caught:
        check_detector_rules(kind="detector", family=family, target="H:authentic",
                             direction=direction, schema=None, canonical=file)  # fmt: skip
    assert caught.value.violation == "DETECTOR_TARGET"
    assert caught.value.message == MESSAGE


@pytest.mark.parametrize("family", ["pixel-stats", "ai-detector:x"])
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_detector_item_on_h_authentic_is_refused_at_add_time(
    run: RunDir, family: str, direction: str
) -> None:
    """AC2: exit 2 with the stated text; the board is unchanged."""
    write_test_output(run, "out/a.json", {"n": 1})
    err = refused(run, kind="detector", family=family, strength=3.0, file="out/a.json",
                  target="H:authentic", direction=direction, origin="subject")  # fmt: skip
    assert isinstance(err, DetectorRuleError)
    assert (err.violation, int(err.code)) == ("DETECTOR_TARGET", 2)
    if family == "pixel-stats":
        assert err.message == MESSAGE
    assert "H:manipulated or H:ai_generated" in (err.hint or "") or family != "pixel-stats"


@pytest.mark.parametrize("family", ["pixel-stats", "ai-detector:x"])
def test_check_reports_a_detector_item_on_h_authentic_of_an_older_board(
    run: RunDir, family: str
) -> None:
    """AC2: a board written before M5-05 that holds such an item fails `check`
    (`DETECTOR_TARGET`), and `verdict` refuses (exit 1)."""
    write_test_output(run, "out/a.json", {"n": 1})
    current = load_board(run)
    stored = Evidence.model_validate({
        "id": "E1", "target": "H:authentic", "direction": "contradicts", "kind": "detector",
        "strength": 3.0, "file": "out/a.json",
        "file_sha256": hashlib.sha256((run.path / "out/a.json").read_bytes()).hexdigest(),
        "cited_schema": TEST_SCHEMA, "origin": "subject", "family": family, "why": "old",
    })  # fmt: skip
    save_board(run, current.model_copy(update={"evidence": [stored]}),
               expected_revision=current.revision)  # fmt: skip
    result, _ = check_board(load_board(run), run)
    assert [(i.code, i.evidence_id) for i in result.violations] == [("DETECTOR_TARGET", "E1")]
    assert board_cli.main(["verdict", "--run", str(run.path)]) == 1


def test_a_detector_item_on_another_hypothesis_is_still_accepted(run: RunDir) -> None:
    """Section 1 removes H:authentic only: a `pixel-stats` item on the other hypotheses is
    kept."""
    write_test_output(run, "out/a.json", {"n": 1})
    for target in ("H:manipulated", "H:ai_generated"):
        item = add(run, kind="detector", family="pixel-stats", strength=3.0, file="out/a.json",
                   target=target, direction="contradicts", origin="subject")  # fmt: skip
        assert item.target == target


# --- 1a. Detector items on claims only through an item rule (amendment A1, B-190) -------------


@pytest.mark.parametrize("family", ["pixel-stats", "error-level", "noise-map", "ai-detector:x"])
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
@pytest.mark.parametrize("schema", [None, TEST_SCHEMA])
def test_a_detector_item_on_a_claim_needs_an_item_rule(
    family: str, direction: str, schema: str | None
) -> None:
    """A1: without an item rule of the cited schema, a `detector` item on a claim is refused
    (`DETECTOR_TARGET`), whatever its family, direction and file."""
    with pytest.raises(DetectorRuleError) as caught:
        check_detector_rules(kind="detector", family=family, target="C1", direction=direction,
                             schema=schema, canonical="crops/a.png")  # fmt: skip
    assert caught.value.violation == "DETECTOR_TARGET"


def test_a_detector_item_on_a_claim_is_refused_at_add_time_and_by_check(run: RunDir) -> None:
    """A1: exit 2 at add time; an older board holding one fails `check`."""
    write_test_output(run, "out/a.json", {"n": 1})
    err = refused(run, kind="detector", family="pixel-stats", strength=3.0, file="out/a.json",
                  target="C1", direction="contradicts", origin="subject")  # fmt: skip
    assert isinstance(err, DetectorRuleError)
    assert (err.violation, int(err.code)) == ("DETECTOR_TARGET", 2)
    assert err.message.startswith("a detector item cannot have target C1: ")
    current = load_board(run)
    stored = Evidence.model_validate({
        "id": "E1", "target": "C1", "direction": "contradicts", "kind": "detector",
        "strength": 3.0, "file": "out/a.json",
        "file_sha256": hashlib.sha256((run.path / "out/a.json").read_bytes()).hexdigest(),
        "cited_schema": TEST_SCHEMA, "origin": "subject", "family": "pixel-stats", "why": "old",
    })  # fmt: skip
    save_board(run, current.model_copy(update={"evidence": [stored]}),
               expected_revision=current.revision)  # fmt: skip
    result, _ = check_board(load_board(run), run)
    assert [(i.code, i.evidence_id) for i in result.violations] == [("DETECTOR_TARGET", "E1")]


def test_a_schema_with_an_item_rule_may_bring_a_detector_item_to_a_claim(run: RunDir) -> None:
    """A1: the item rule of the cited schema judges the item instead (the weather record's
    rule lets it contradict only its own claim, ADR-0026 section 3)."""
    from irr_common.board_gates import ItemView, register_item_rule

    def only_contradicts(item: ItemView, ctx: GateContext, tags: frozenset[GateTag]) -> str | None:
        return None if item.direction == "contradicts" else "can only contradict"

    register_item_rule(TEST_SCHEMA, only_contradicts)
    write_test_output(run, "out/a.json", {"n": 1})
    item = add(run, kind="detector", family="pixel-stats", strength=3.0, file="out/a.json",
               target="C1", direction="contradicts", origin="subject")  # fmt: skip
    assert item.target == "C1"
    err = refused(run, kind="detector", family="pixel-stats", strength=3.0, file="out/a.json",
                  target="C1", direction="supports", origin="subject")  # fmt: skip
    assert getattr(err, "violation", None) == "CONTEXT_RULE"


# --- 1b. A tie for the earliest copy holds an AI statement (amendment A3, B-192) --------------

TIE_AI = rec(cand("M1", "recompressed", T11, ai_statements=[AI]), cand("M2", "recompressed", T11))


@pytest.mark.parametrize(
    ("record", "held"),
    [
        (TIE_AI, True),
        # a tie without any AI statement holds nothing
        (rec(cand("M1", "recompressed", T11), cand("M2", "recompressed", T11)), False),
        # the statement on a later copy is not a tie for the earliest copy
        (rec(cand("M1", "recompressed", T10), cand("M2", "recompressed", T11,
                                                    ai_statements=[AI])), False),
        # a tied copy that cannot be the earliest one (near_duplicate) does not count
        (rec(cand("M1", "recompressed", T11), cand("M2", "near_duplicate", T11,
                                                    ai_statements=[AI])), False),
    ],
    ids=["tie-ai", "tie-clean", "later-ai", "tie-near-dup-ai"],
)  # fmt: skip
def test_a_tie_with_an_ai_statement_shows_a_hold_at_the_earliest_copy(
    run: RunDir, record: dict[str, Any], held: bool
) -> None:
    """A3: copies that differ tie for the earliest copy and one carries an AI statement: the
    record shows `NEAR_LIMIT_HOLD` at `/result/earliest` (no `ORIGIN_AI`)."""
    from tests.gate_records import evaluate

    found = evaluate(run, FIRSTSEEN, record, pointer="/result/earliest", target="H:ai_generated",
                     direction="supports", family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert found.tags == (frozenset({C.NEAR_LIMIT_HOLD}) if held else frozenset())


def test_a_one_copy_tie_keeps_origin_ai(run: RunDir) -> None:
    """A3: one copy listed twice (same URLs and statements) is no tie: `ORIGIN_AI` as before."""
    from tests.gate_records import evaluate

    twice = rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                {**cand("M1", "recompressed", T11, ai_statements=[AI]), "id": "M2"})  # fmt: skip
    found = evaluate(run, FIRSTSEEN, twice, pointer="/result/earliest", family="firstseen")
    assert found.tags == {C.ORIGIN_AI}


@pytest.mark.parametrize("cited", [True, False])
def test_a_tie_with_an_ai_statement_conflicts_and_never_gives_ai_generated(
    run: RunDir, cited: bool
) -> None:
    """A3: against a signed capture, `CONFLICT` whether the record is cited (at the AI copy's
    row: a tie leaves `/result/earliest` null, which no item can cite) or not."""
    signed_capture(run)
    write_timeline(run, TIE_AI)
    if cited:
        add(run, file=TIMELINE, pointer="/result/candidates/0", target="H:ai_generated",
            strength=2.0)  # fmt: skip
    found = report(run)
    assert (found.integrity, found.verdict) == ("CONFLICT", "UNVERIFIED")
    assert uncited_note(C.NEAR_LIMIT_HOLD, "/result/earliest") in conflict_note(found)


def test_a_tie_with_an_ai_statement_never_gives_ai_generated(run: RunDir) -> None:
    """A3: the hold is no AI gate: with two outside pages supporting H:ai_generated, still no
    `AI_GENERATED` from the timeline."""
    write_timeline(run, TIE_AI)
    add(run, file=TIMELINE, pointer="/result/candidates/0", target="H:ai_generated")
    for host in ("a.example.org", "b.example.net"):
        add(run, kind="read", quote=QUOTE, strength=4.0, family=None, target="H:ai_generated",
            file=record_fetched_text(run, f"https://{host}/p", PAGE))  # fmt: skip
    found = report(run)
    assert found.integrity != "AI_GENERATED"
    assert found.verdict != "AI_GENERATED"


# --- 2. Observed and inferred items on a plugin copy (ADR-0025 section 2, B-164) --------------


@pytest.mark.parametrize("kind", ["observed", "inferred"])
@pytest.mark.parametrize(
    ("target", "direction"),
    [("H:authentic", "contradicts"), ("H:authentic", "supports"), ("C1", "supports"),
     ("H:manipulated", "supports")],
)  # fmt: skip
def test_observed_and_inferred_items_on_a_plugin_copy_keep_their_behaviour(
    run: RunDir, kind: str, target: str, direction: str
) -> None:
    """AC3: an `observed` or `inferred` item citing a file under `aigen/plugin-input/` is an
    observation of the subject (origin `agent`, cap 3 or 2, never a gate), accepted for any
    target as before: ADR-0021 section 7 binds `detector` items only."""
    copy = run.path / "aigen" / "plugin-input" / "s.png"
    copy.parent.mkdir(parents=True)
    copy.write_bytes(b"\x89PNG\r\n\x1a\n copy")
    item = add(run, kind=kind, family=None, strength=5.0, file="aigen/plugin-input/s.png",
               target=target, direction=direction)  # fmt: skip
    assert (item.origin, item.strength) == ("agent", 3.0 if kind == "observed" else 2.0)
    result, _ = check_board(load_board(run), run)
    assert result.violations == []


# --- 3. Every latest timeline in the conflict check (ADR-0025 section 7, B-183) ----------------

AI_RECORD = rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                cand("M2", "different", None))  # fmt: skip
EDIT_RECORD = rec(cand("M1", "edited", T10), cand("M2", "different", None))
HOLD_RECORD = rec(cand("M1", "edited", T10, near_threshold=True), cand("M2", "different", None))
CLEAN_RECORD = rec(cand("M1", "recompressed", T11), cand("M2", "different", None))


def uncited_note(tag: GateTag, pointer: str, file: str = TIMELINE) -> str:
    return f"{tag} in {file} at {pointer} (not cited) against C2PA_CAPTURE (E1)"


@pytest.mark.parametrize("cited", ["earliest", "other-pointer", "not-cited"])
def test_an_ai_statement_on_the_earliest_copy_conflicts_however_it_is_cited(
    run: RunDir, cited: str
) -> None:
    """AC4: a signed capture and a latest firstseen record whose earliest copy carries an AI
    statement: `CONFLICT` whether the record is cited at `/result/earliest`, at another pointer
    or not at all; the note names the file and the pointer of an uncited tag."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    if cited == "earliest":
        add(run, file=TIMELINE, pointer="/result/earliest", target="H:ai_generated",
            strength=2.0)  # fmt: skip
    elif cited == "other-pointer":
        add(run, file=TIMELINE, pointer="/result/candidates/1", target="C1", strength=2.0)
    found = report(run)
    assert (found.integrity, found.verdict, found.confidence) == ("CONFLICT", "UNVERIFIED", "none")
    note = conflict_note(found)
    if cited == "earliest":
        assert "ORIGIN_AI (E4)" in note
        assert "(not cited)" not in note
    else:
        assert uncited_note(C.ORIGIN_AI, "/result/earliest") in note
    assert any(n.startswith("missing: every verdict needs the conflict resolved")
               for n in found.notes)  # fmt: skip


@pytest.mark.parametrize("cited", ["candidate", "other-pointer", "not-cited"])
def test_an_archived_edited_variant_conflicts_with_a_signed_capture_however_it_is_cited(
    run: RunDir, cited: str
) -> None:
    """AC5: an `edited` candidate that gives `LOCAL_EDIT` against `C2PA_CAPTURE`."""
    signed_capture(run)
    write_timeline(run, EDIT_RECORD)
    if cited == "candidate":
        add(run, file=TIMELINE, pointer="/result/candidates/0", target="H:manipulated",
            strength=2.0)  # fmt: skip
    elif cited == "other-pointer":
        add(run, file=TIMELINE, pointer="/result/candidates/1", target="C1", strength=2.0)
    found = report(run)
    assert found.integrity == "CONFLICT"
    note = conflict_note(found)
    if cited == "candidate":
        assert "LOCAL_EDIT (E4)" in note
        assert "(not cited)" not in note
    else:
        assert uncited_note(C.LOCAL_EDIT, "/result/candidates/0") in note


@pytest.mark.parametrize("cited", ["candidate", "not-cited"])
def test_a_held_row_conflicts_with_a_signed_capture_however_it_is_cited(
    run: RunDir, cited: str
) -> None:
    """AC5: a record with a flagged `edited` row (`NEAR_LIMIT_HOLD`, read as the withheld
    `LOCAL_EDIT`) against `C2PA_CAPTURE`."""
    signed_capture(run)
    write_timeline(run, HOLD_RECORD)
    if cited == "candidate":
        add(run, file=TIMELINE, pointer="/result/candidates/0", target="C1", strength=2.0)
    found = report(run)
    assert found.integrity == "CONFLICT"
    if cited == "not-cited":
        assert uncited_note(C.NEAR_LIMIT_HOLD, "/result/candidates/0") in conflict_note(found)


def test_a_held_earliest_copy_with_an_ai_statement_conflicts_uncited(run: RunDir) -> None:
    """AC5: the earliest copy without `ORIGIN_AI` of a record with a flagged row and an AI
    statement shows `NEAR_LIMIT_HOLD` at `/result/earliest`, uncited too."""
    signed_capture(run)
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI],
                                 near_threshold=True)))  # fmt: skip
    found = report(run)
    assert found.integrity == "CONFLICT"
    assert uncited_note(C.NEAR_LIMIT_HOLD, "/result/earliest") in conflict_note(found)


def test_an_uncited_ai_statement_conflicts_with_a_cited_origin_traced(run: RunDir) -> None:
    """`ORIGIN_TRACED` from one timeline and an uncited `ORIGIN_AI` of another conflict (8.1
    step 1, second pair); an uncited `LOCAL_EDIT` does not (its only pair is with
    `C2PA_CAPTURE`)."""
    write_timeline(run, rec(cand("M1", "recompressed", T11, attributions=[CREDIT])),
                   "timeline/traced.json")  # fmt: skip
    add(run, file="timeline/traced.json", pointer="/result/earliest", target="H:authentic")
    write_timeline(run, EDIT_RECORD, "timeline/edit.json")
    assert report(run).integrity != "CONFLICT"
    write_timeline(run, AI_RECORD, "timeline/ai.json")
    found = report(run)
    assert found.integrity == "CONFLICT"
    note = conflict_note(found)
    assert ("ORIGIN_AI in timeline/ai.json at /result/earliest (not cited) against "
            "ORIGIN_TRACED (E1)") in note  # fmt: skip
    assert "LOCAL_EDIT" not in note


def test_without_a_capture_side_tag_an_uncited_tag_changes_nothing(run: RunDir) -> None:
    """Uncited tags only pair with a cited capture-side tag: alone they decide nothing."""
    write_test_output(run, "out/a.json", {"n": 1})
    add(run, kind="detector", family="pixel-stats", strength=3.0, file="out/a.json",
        target="H:manipulated", origin="subject")  # fmt: skip
    before = report(run)
    write_timeline(run, AI_RECORD)
    write_timeline(run, EDIT_RECORD, "timeline/edit.json")
    after = report(run)
    assert after.model_dump() == before.model_dump()


def test_check_lists_the_uncited_conflict_tags_and_warns_of_the_conflict(run: RunDir) -> None:
    """Interface: `check --json` lists the uncited tags with file and pointer (additive field
    `uncited_conflict_tags`); a tag an item shows at that file and pointer is not repeated;
    `INTEGRITY_CONFLICT` is warned."""
    signed_capture(run)
    write_timeline(run, EDIT_RECORD)
    write_timeline(run, AI_RECORD, "timeline/ai.json")
    add(run, file=TIMELINE, pointer="/result/candidates/0", target="H:manipulated", strength=2.0)
    result, _ = checked(run)
    data = json.loads(result.model_dump_json())
    assert data["uncited_conflict_tags"] == [
        {"file": "timeline/ai.json", "pointer": "/result/earliest", "tag": "ORIGIN_AI"}
    ]
    assert data["timeline_errors"] == []
    assert [i.code for i in result.warnings if i.code == "INTEGRITY_CONFLICT"] == [
        "INTEGRITY_CONFLICT"
    ]
    assert result.run_facts.uncited_tags == (
        UncitedTag(file="timeline/ai.json", pointer="/result/earliest", tag=C.ORIGIN_AI),
    )


def test_the_cli_verdict_names_the_uncited_tag(run: RunDir, capsys: Any) -> None:
    """Interface: `board.py verdict` writes the conflict note naming the file and pointer."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    assert board_cli.main(["verdict", "--run", str(run.path)]) == 0
    out = capsys.readouterr().out
    assert "verdict: UNVERIFIED" in out
    assert "integrity: CONFLICT" in out
    assert uncited_note(C.ORIGIN_AI, "/result/earliest") in out


# --- AC6: which records count ------------------------------------------------------------------


def test_a_recorded_timeline_is_never_superseded(run: RunDir) -> None:
    """AC6 as ADR-0032 Q7 (b') amends it (was: a superseded record lowers nothing): replacing a
    recorded timeline is refused (exit 4), so a clean re-run lands on another path and the
    first record's conflict stays; a ledger that holds two timelines at one path (a run of an
    older build, or a hand edit) is a predicate error."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    assert report(run).integrity == "CONFLICT"
    with pytest.raises(RefusedError) as caught:
        write_timeline(run, CLEAN_RECORD)
    assert caught.value.code == 4
    assert "holds a recorded timeline; every timeline of a run is kept" in caught.value.message
    write_timeline(run, CLEAN_RECORD, rel="timeline/firstseen-again.json")
    assert report(run).integrity == "CONFLICT"
    replace_test_output(run, TIMELINE, CLEAN_RECORD, schema=FIRSTSEEN)  # the older build
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    assert any(
        f"a superseded timeline at {TIMELINE} can no longer be read: start a new run" in n
        for n in found.notes
    ), found.notes


@pytest.mark.parametrize("form", ["untraced", "other-run"])
def test_a_latest_record_that_is_not_a_traced_output_counts_too(run: RunDir, form: str) -> None:
    """AC6: a recorded record that does not trace to the subject, or names another run, gives
    no tag to an item citing it, but its conflict tags count (they can only lower)."""
    signed_capture(run)
    kw: dict[str, Any] = (
        {"inputs": []} if form == "untraced" else {"run_id": "20260101T000000Z-0000000b"}
    )
    write_timeline(run, AI_RECORD, **kw)
    found = report(run)
    assert found.integrity == "CONFLICT"
    assert uncited_note(C.ORIGIN_AI, "/result/earliest") in conflict_note(found)
    # Cited, the item has no tags (UNTRACED_ENVELOPE): the uncited reading still counts.
    add(run, kind="inferred", family=None, strength=2.0, file=TIMELINE,
        pointer="/result/earliest", target="C1", origin="agent")  # fmt: skip
    assert report(run).integrity == "CONFLICT"


def _break(run: RunDir, how: str) -> None:
    path = run.path / TIMELINE
    if how == "missing":
        path.unlink()
    elif how == "changed":
        path.write_bytes(path.read_bytes().replace(b"Made with an AI tool", b"Made by a person!!"))
    elif how == "symlink":
        moved = run.path / "elsewhere" / "firstseen.json"
        moved.parent.mkdir()
        Path(path).replace(moved)
        path.symlink_to(moved)
    elif how == "hardlink":
        os.link(path, run.path / "firstseen-link.json")


@pytest.mark.parametrize("how", ["missing", "changed", "symlink", "hardlink"])
def test_a_latest_record_that_cannot_be_read_as_recorded_is_a_predicate_error(
    run: RunDir, how: str
) -> None:
    """AC6: deleting, editing or linking an uncited timeline never removes its conflict: the
    verdict is `UNVERIFIED` (8.3 step 0) with a note naming the file, and `check` warns
    `PREDICATE_ERROR` without an evidence ID."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    _break(run, how)
    result, _ = checked(run)
    errors = [i for i in result.warnings if i.code == "PREDICATE_ERROR"]
    assert [(i.evidence_id, i.message.split(":")[0]) for i in errors] == [(None, TIMELINE)]
    assert [t.file for t in result.timeline_errors] == [TIMELINE]
    found = report(run)
    assert (found.verdict, found.confidence) == ("UNVERIFIED", "none")
    assert any(n.startswith(f"predicate error: {TIMELINE} (a latest irr.firstseen/1 output")
               for n in found.notes), found.notes  # fmt: skip
    assert any(f"the gate tags of {TIMELINE} are unknown" in s
               for s in found.secondary_findings)  # fmt: skip
    assert any(n.startswith("missing: every verdict needs the predicate errors fixed")
               and TIMELINE in n for n in found.notes)  # fmt: skip


@pytest.mark.parametrize(
    "result",
    [{}, {"candidates": "x"}, {**CLEAN_RECORD, "rules_sha256": 5},
     {**CLEAN_RECORD, "earliest": {**(CLEAN_RECORD["earliest"] or {}), "candidate": "M2"}}],
    ids=["empty", "candidates", "rules", "earliest-mismatch"],
)  # fmt: skip
def test_a_latest_record_that_does_not_validate_is_a_predicate_error(
    run: RunDir, result: dict[str, Any]
) -> None:
    """AC6: a latest record that does not validate (as a model, or whose earliest copy is not
    its candidates', a predicate error) is a predicate error (step 0)."""
    signed_capture(run)
    write_timeline(run, result)
    checked_result, _ = checked(run)
    assert [t.file for t in checked_result.timeline_errors] == [TIMELINE]
    assert report(run).verdict == "UNVERIFIED"


def test_a_record_of_another_rules_table_shows_nothing(run: RunDir) -> None:
    """A record made with other statement rules gives no tags (as cited, `GATES_CHANGED` after
    a skill update) and no error: it is read as cited records are."""
    signed_capture(run)
    write_timeline(run, {**AI_RECORD, "rules_sha256": "0" * 64})
    assert report(run).verdict == "AUTHENTIC"


def test_an_unreadable_ledger_is_a_predicate_error() -> None:
    """A ledger that cannot be read leaves the run's timelines unknown: fails closed."""
    import tempfile

    from irr_common.board_timeline import run_timeline_tags

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / RUN_ID
        (path / ".irr").mkdir(parents=True)
        (path / ".irr" / "outputs.jsonl").write_bytes(b"not json\n")
        uncited, errors = run_timeline_tags(RunDir.open(path), set())
    assert uncited == []
    assert [e.file for e in errors] == [".irr/outputs.jsonl"]


def test_other_recorded_schemas_and_clean_records_add_nothing(run: RunDir) -> None:
    """Only `irr.firstseen/1` outputs are read, and a clean record adds no tag: AUTHENTIC."""
    signed_capture(run)
    write_test_output(run, "out/ai.json", {"tags": ["ORIGIN_AI"]})  # irr.test/1, uncited
    write_timeline(run, CLEAN_RECORD)
    write_timeline(run, rec(cand("M1", "edited", T12), cand("M2", "recompressed", T11)),
                   "timeline/later-edit.json")  # an earlier copy withholds LOCAL_EDIT  # fmt: skip
    result, _ = checked(run)
    assert result.uncited_conflict_tags == []
    assert report(run).verdict == "AUTHENTIC"


# --- AC7: uncited tags only lower (property) -----------------------------------------------------

UNCITED = st.lists(
    st.builds(
        UncitedTag,
        file=st.sampled_from(["timeline/a.json", "timeline/b.json"]),
        pointer=st.sampled_from(["/result/earliest", "/result/candidates/0"]),
        tag=st.sampled_from(sorted(UNCITED_CONFLICT_TAGS)),
    ),
    max_size=4,
)
ERRORS = st.lists(
    st.builds(TimelineError, file=st.sampled_from(["timeline/c.json"]), reason=st.just("x")),
    max_size=1,
)


@EXAMPLES
@given(scenarios(), UNCITED, ERRORS)
def test_uncited_timelines_never_raise_a_verdict(
    scenario: Scenario, uncited: list[UncitedTag], errors: list[TimelineError]
) -> None:
    """AC7: adding uncited timeline tags or timeline errors to any generated board never moves
    a verdict to a stronger one: the verdict is the same or `UNVERIFIED`; `CONFLICT` and
    `UNVERIFIED` stay; claim statuses and scores never change; no gate rests on them."""
    board = scenario.board()
    tags = recomputed_tags(board, scenario.items)
    before = derive_verdict(board, tags)
    after = derive_verdict(board, tags, facts=RunFacts(uncited_tags=tuple(uncited),
                                                       timeline_errors=tuple(errors)))  # fmt: skip
    assert after.verdict in (before.verdict, "UNVERIFIED")
    if before.verdict == "UNVERIFIED":
        assert after.verdict == "UNVERIFIED"
    if before.integrity == "CONFLICT":
        assert after.integrity == "CONFLICT"
    assert after.integrity in (before.integrity, "CONFLICT")
    assert after.claims == before.claims
    assert after.scores == before.scores
    if after.verdict != "UNVERIFIED":
        assert after.deciding_gates == before.deciding_gates
        assert after.confidence == before.confidence
    if errors:
        assert after.verdict == "UNVERIFIED"


@settings(max_examples=50, deadline=None)
@given(st.sampled_from(sorted(UNCITED_CONFLICT_TAGS - {GateTag.C2PA_AI_EDIT})))
def test_an_uncited_tag_against_a_signed_capture_always_conflicts(tag: GateTag) -> None:
    """Every uncited conflict-side tag pairs with `C2PA_CAPTURE` (8.1 step 1); `C2PA_AI_EDIT`
    forms no pair, it withholds `AUTHENTIC` (ADR-0028 Q3, `test_board_subjects.py`)."""
    from tests.test_board_timeline import _board

    board = _board([])
    item = Evidence.model_validate({
        "id": "E1", "target": "H:authentic", "direction": "supports", "kind": "computed",
        "strength": 20.0, "file": "out/c.json", "file_sha256": "a" * 64,
        "cited_schema": TEST_SCHEMA, "origin": "subject", "family": "c2pa", "why": "x",
    })  # fmt: skip
    board = board.model_copy(update={"evidence": [item]})
    facts = RunFacts(uncited_tags=(UncitedTag(file="t.json", pointer="/result/earliest", tag=tag),))
    found = derive_verdict(board, {"E1": frozenset({C.C2PA_CAPTURE})}, facts=facts)
    assert found.integrity == "CONFLICT"
    assert f"{tag} in t.json at /result/earliest (not cited)" in conflict_note(found)


def test_a_timeline_replaced_by_another_scripts_output_is_a_predicate_error(run: RunDir) -> None:
    """A firstseen output overwritten at its path by another schema's output (its latest
    ledger line names another schema) no longer shows its copies: unknown, never none."""
    signed_capture(run)
    write_timeline(run, AI_RECORD)
    replace_test_output(run, TIMELINE, {"tags": []})  # irr.test/1 at the same path
    result, _ = checked(run)
    assert [t.file for t in result.timeline_errors] == [TIMELINE]
    assert "replaced by an output of irr.test/1" in result.timeline_errors[0].reason
    assert report(run).verdict == "UNVERIFIED"


# --- Amendment A4: a contradiction never lifts the 8.1 step 4 block (B-193, B-194) ------------


@pytest.mark.parametrize("hypothesis", ["H:manipulated", "H:ai_generated"])
@pytest.mark.parametrize(
    ("kind", "family"), [("detector", "error-level"), ("observed", None), ("inferred", None)]
)
def test_a_contradiction_never_lifts_the_doubt_on_authentic(
    run: RunDir, hypothesis: str, kind: str, family: str | None
) -> None:
    """A4: an outside page supports the hypothesis at ln 10 (blocks AUTHENTIC_CAPTURE); a
    contradicting item of any weak kind lowers the score below T, and the verdict still is not
    AUTHENTIC, with a `missing:` note naming the supporting evidence alone."""
    signed_capture(run)
    add(run, kind="read", quote=QUOTE, strength=10.0, family=None, target=hypothesis,
        file=record_fetched_text(run, "https://c.example.com/doubt", PAGE))  # fmt: skip
    assert report(run).verdict == "UNVERIFIED"
    crop = run.path / "crops" / "c.png"
    crop.parent.mkdir(exist_ok=True)
    crop.write_bytes(b"\x89PNG\r\n\x1a\n crop")
    origin = "subject" if kind == "detector" else None
    add(run, kind=kind, family=family, strength=3.0, file="crops/c.png", target=hypothesis,
        direction="contradicts", origin=origin)  # fmt: skip
    found = report(run)
    assert (found.verdict, found.integrity) == ("UNVERIFIED", "UNKNOWN")
    assert found.scores[hypothesis] < 2.302585
    assert any(n.startswith(f"missing: AUTHENTIC needs the evidence supporting {hypothesis} ")
               and "ADR-0025 amendment A4" in n for n in found.notes), found.notes  # fmt: skip


def test_supporting_ratios_leave_contradicting_evidence_out(run: RunDir) -> None:
    """A4: `supporting_ratios` is the supporting product alone; `likelihood_ratios` divides."""
    from fractions import Fraction

    from irr_common.board_rules import likelihood_ratios, supporting_ratios

    write_test_output(run, "out/a.json", {"n": 1})
    add(run, family="pixel-stats", strength=10.0, file="out/a.json", target="H:manipulated",
        origin="subject")  # fmt: skip
    add(run, kind="detector", family="pixel-stats", strength=3.0, file="out/a.json",
        target="H:manipulated", direction="contradicts", origin="subject")  # fmt: skip
    board = load_board(run)
    assert supporting_ratios(board)["H:manipulated"] == Fraction(10)
    assert likelihood_ratios(board)["H:manipulated"] == Fraction(10, 3)


@EXAMPLES
@given(scenarios())
def test_authentic_capture_needs_both_doubts_below_t_from_support_alone(
    scenario: Scenario,
) -> None:
    """A4 (property): whenever integrity is AUTHENTIC_CAPTURE, the supporting evidence alone of
    H:manipulated and of H:ai_generated is below T."""
    from irr_common.board_rules import supporting_ratios

    board = scenario.board()
    found = derive_verdict(board, recomputed_tags(board, scenario.items))
    if found.integrity == "AUTHENTIC_CAPTURE":
        support = supporting_ratios(board)
        assert support["H:manipulated"] < 10
        assert support["H:ai_generated"] < 10


# --- Amendment A5: an AI copy whose lookup failed holds (B-195) -------------------------------


@pytest.mark.parametrize(
    ("record", "held"),
    [
        (rec(cand("M1", "recompressed", T11),
             cand("M2", "resized", None, archive_status="unavailable", ai_statements=[AI])),
         True),
        # a failed lookup without an AI statement holds nothing (B-138 a still withholds
        # ORIGIN_TRACED)
        (rec(cand("M1", "recompressed", T11),
             cand("M2", "resized", None, archive_status="unavailable")), False),
        # a copy that cannot be the earliest one (a crop not covering the subject) does not count
        (rec(cand("M1", "recompressed", T11),
             cand("M2", "crop", None, archive_status="unavailable", covers_subject=False,
                  ai_statements=[AI])), False),
        # "none" is an answer (no capture), not a failed lookup
        (rec(cand("M1", "recompressed", T11), cand("M2", "resized", None, ai_statements=[AI])),
         False),
        # no dated copy at all: still held
        (rec(cand("M1", "resized", None, archive_status="unavailable", ai_statements=[AI])),
         True),
    ],
    ids=["unavailable-ai", "unavailable-clean", "partial-crop-ai", "none-ai", "only-unavailable"],
)  # fmt: skip
def test_an_ai_copy_whose_lookup_failed_shows_a_hold(
    run: RunDir, record: dict[str, Any], held: bool
) -> None:
    """A5: a whole-subject candidate with an AI statement and `archive_status: unavailable`
    shows `NEAR_LIMIT_HOLD` at `/result/earliest` (never `ORIGIN_AI`)."""
    from tests.gate_records import evaluate

    found = evaluate(run, FIRSTSEEN, record, pointer="/result/earliest", target="H:ai_generated",
                     direction="supports", family="firstseen")  # fmt: skip
    assert found.warnings == ()
    assert found.tags == (frozenset({C.NEAR_LIMIT_HOLD}) if held else frozenset())


def test_a_dated_ai_earliest_copy_holds_beside_an_unavailable_one(run: RunDir) -> None:
    """ADR-0030 section 10 (M6-21) replaces the A5 reading "a dated AI earliest copy keeps
    `ORIGIN_AI` beside a failed copy": the failed copy may be the earlier one, so the earliest
    copy gives no `ORIGIN_AI` and shows the hold."""
    from tests.gate_records import evaluate

    failed = cand("M2", "resized", None, archive_status="unavailable", ai_statements=[AI])
    record = rec(cand("M1", "recompressed", T11, ai_statements=[AI]), failed)
    found = evaluate(run, FIRSTSEEN, record, pointer="/result/earliest", family="firstseen")
    assert found.tags == {C.NEAR_LIMIT_HOLD}


# --- M6-09: every board's subject files are measured by intake (ADR-0028 Q3 (b) 1) ------------


def traced_origin(run: RunDir) -> None:
    """E1: an attributed earliest copy for H:authentic (`ORIGIN_TRACED`, strength 20) and two
    outside pages supporting the event claim: `AUTHENTIC` when every subject file is measured."""
    write_test_output(run, "out/t.json", {"tags": ["ORIGIN_TRACED"]})
    item = add(run, file="out/t.json", target="H:authentic", origin="domain:site-m1.com")
    assert item.gate_tags == [C.ORIGIN_TRACED]
    for host in ("a.example.org", "b.example.net"):
        add(run, kind="read", quote=QUOTE, strength=10.0, family=None,
            file=record_fetched_text(run, f"https://{host}/p", PAGE))  # fmt: skip


def unmeasured_note(name: str) -> str:
    return (
        f"predicate error: input/{name} (a subject file no latest irr.intake/1 output "
        "measures): no latest irr.intake/1 output of the run measures this subject file (one "
        "that lists it among its inputs, made with the installed trust list and rule tables): "
        "what its metadata and C2PA store show is unknown; run intake.py; its conflict tags are "
        "unknown, so the verdict is UNVERIFIED until the error is fixed"
    )


@pytest.mark.parametrize(
    "names", [("subject.jpg",), ("subject.jpg", "original.jpg")], ids=["one-file", "two-files"]
)
def test_origin_traced_gives_authentic_when_the_subject_is_measured(
    tmp_path: Path, names: tuple[str, ...]
) -> None:
    """M6-09 AC1 (control): the same board as below, with a plain intake record."""
    run = make_run(tmp_path, names)
    traced_origin(run)
    found = report(run)
    assert found.verdict == "AUTHENTIC"
    assert not [n for n in found.notes if n.startswith("predicate error: ")]


@pytest.mark.parametrize(
    "names", [("subject.jpg",), ("subject.jpg", "original.jpg")], ids=["one-file", "two-files"]
)
def test_a_run_without_any_intake_output_is_unverified_for_each_subject_file(
    tmp_path: Path, names: tuple[str, ...]
) -> None:
    """M6-09 AC1 (EVIDENCE-RULES 8.1 step 1 "Every subject file is measured", I22): a run that
    holds no intake output read no metadata or C2PA store of its subject, so `ORIGIN_TRACED`
    alone, which gives `AUTHENTIC` on a measured run, gives `UNVERIFIED` with a predicate-error
    note for each subject file."""
    run = make_run(tmp_path, names, measured=False)
    traced_origin(run)
    result, _ = check_board(load_board(run), run)
    assert [(e.file, e.output_schema) for e in result.run_facts.timeline_errors] == sorted(
        (f"input/{name}", "irr.intake/1") for name in names
    )
    found = report(run)
    assert found.verdict == "UNVERIFIED"
    errors = [n for n in found.notes if n.startswith("predicate error: ")]
    assert errors == sorted(unmeasured_note(name) for name in names)


def test_the_cli_verdict_names_the_unmeasured_subject_file(tmp_path: Path, capsys: Any) -> None:
    """M6-09 AC1 through `board.py verdict`; measuring the subject lifts the error."""
    run = make_run(tmp_path, measured=False)
    traced_origin(run)
    assert board_cli.main(["verdict", "--run", str(run.path)]) == 0
    out = capsys.readouterr().out
    assert "verdict: UNVERIFIED" in out
    assert unmeasured_note("subject.jpg") in out
    write_plain_intake(run)
    assert board_cli.main(["verdict", "--run", str(run.path)]) == 0
    assert "verdict: AUTHENTIC" in capsys.readouterr().out
