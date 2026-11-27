"""Tests for task M6-24 (ADR-0030 sections 13 and 14): intake records of the board's subject
files (B-247), the AI side of every reading of the cited file (B-248), the conflict note of a
spared contradiction (B-249), the reason of a pair against `NEAR_LIMIT_HOLD` (B-251) and the
refusal hint that names a failed credited row (B-252).

Boards are built as in `tests/adversarial/test_board_m6_22_attacks.py` (the intake records) and
`tests/test_board_traced_hold.py` (the timelines), whose helpers are reused.
"""

from pathlib import Path
from typing import Any

import pytest
from irr_common.board_store import load_board
from irr_common.rundir import RunDir

from tests.adversarial.test_board_m3_06_attacks import add, make_run
from tests.adversarial.test_board_m3_06_attacks import verdict as run_verdict
from tests.adversarial.test_board_m6_22_attacks import (
    ADD_INTAKE,
    AFTER,
    kept,
    weak_earlier_copy,
)
from tests.conftest import write_test_output
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_gates_intake import (
    AI,
    CAPTURE,
    COMPOSITE,
    act,
    declaration,
    manifest,
    record,
    result,
    store,
)
from tests.test_m6_20_strength import DAY
from tests.test_m6_22_clamps import captured


def _two_readings(tmp_path: Path, media: MediaFixtures, second: dict[str, Any] | None) -> RunDir:
    """A run whose cited reading `intake/intake.json` is a clean signed capture of the next day,
    beside a second latest reading `intake/second.json` of the same file (`second`, a record
    of the subject file, or none)."""
    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    clean = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(clean), schema="irr.intake/1")
    if second is not None:
        write_test_output(run, "intake/second.json",
                          result({**second, "path": subject.path, "sha256": subject.sha256}),
                          schema="irr.intake/1")  # fmt: skip
    return run


def _second(kind: str) -> dict[str, Any]:
    """A second reading of the subject file that shows `kind` on the AI side, or is clean."""
    if kind == "C2PA_AI":
        return record(store("Trusted", manifest("urn:ai", act(dst=AI))))
    if kind == "META_AI":
        return record(store("Trusted", captured(AFTER)), [declaration()])
    if kind == "C2PA_AI_EDIT":
        edited = manifest(
            "urn:active", act(dst=CAPTURE, when=AFTER), act("c2pa.edited", dst=COMPOSITE)
        )
        return record(store("Trusted", edited))
    if kind == "exiftool-error":
        from irr_common.intake_model import NOTE_EXIFTOOL_ERROR

        clean = record(store("Trusted", captured(AFTER)))
        return {**clean, "metadata": {**clean["metadata"], "notes": [NOTE_EXIFTOOL_ERROR]}}
    if kind == "no-exiftool":
        clean = record(store("Trusted", captured(AFTER)))
        return {**clean, "metadata": {**clean["metadata"], "extractor": "pillow"}}
    return record(store("Trusted", captured(AFTER)))


# --- B-248: every latest reading of the cited file ---------------------------------------------


@pytest.mark.parametrize(
    "kind", ["C2PA_AI_EDIT", "C2PA_AI", "META_AI", "no-exiftool", "exiftool-error"]
)
def test_an_ai_side_in_another_reading_clamps_the_contradiction(
    tmp_path: Path, media: MediaFixtures, kind: str
) -> None:
    """AC2: a second latest reading of the cited file that shows `C2PA_AI` or `META_AI`, or was
    read without exiftool, makes the clean reading sign no value: the contradiction is clamped
    to 2 and a weak earlier copy does not give `OUT_OF_CONTEXT`."""
    run = _two_readings(tmp_path, media, _second(kind))
    against = add(run, target="C1", direction="contradicts", **ADD_INTAKE)
    assert kept(against) is False
    weak_earlier_copy(run, media)
    assert run_verdict(run).verdict != "OUT_OF_CONTEXT"


def test_an_unreadable_latest_reading_clamps_the_contradiction(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """ADR-0030 section 14.2, the cautious reading: a latest intake output whose bytes no longer
    match the ledger may show the AI side, so the cited reading signs no value."""
    run = _two_readings(tmp_path, media, _second("clean"))
    path = run.path / "intake" / "second.json"
    path.write_bytes(path.read_bytes().replace(b'"schema"', b' "schema"', 1))
    assert kept(add(run, target="C1", direction="contradicts", **ADD_INTAKE)) is False


def test_a_clean_second_reading_changes_nothing(tmp_path: Path, media: MediaFixtures) -> None:
    """AC2: a clean second reading of the same file keeps the contradiction at 20."""
    run = _two_readings(tmp_path, media, _second("clean"))
    assert kept(add(run, target="C1", direction="contradicts", **ADD_INTAKE)) is True


def test_a_later_ai_reading_makes_check_report_the_kept_item(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """AC2, `add` and `check` agree: a reading with an AI side added after the item was kept
    makes `check` report it (`STRENGTH_UNCLAMPED`), as for the other clamp inputs."""
    from irr_common.board_check import check_board

    run = _two_readings(tmp_path, media, None)
    assert kept(add(run, target="C1", direction="contradicts", **ADD_INTAKE)) is True
    [subject] = load_board(run).subject.files
    second = {**_second("META_AI"), "path": subject.path, "sha256": subject.sha256}
    write_test_output(run, "intake/second.json", result(second), schema="irr.intake/1")
    found, _ = check_board(load_board(run), run)
    assert any(v.code == "STRENGTH_UNCLAMPED" for v in found.violations), found.violations


def test_the_capture_tags_of_the_cited_reading_are_unchanged(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """B-248 changes only what signs a value: the clean reading cited for `H:authentic` still
    carries `C2PA_CAPTURE` beside an AI reading (which the conflict check reads uncited)."""
    run = _two_readings(tmp_path, media, _second("META_AI"))
    assert add(run, target="H:authentic", **ADD_INTAKE).gate_tags == ["C2PA_CAPTURE"]


# --- B-249: the spared contradiction's note ---------------------------------------------------


def test_the_conflict_note_says_why_a_spared_contradiction_is_the_capture(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """AC3: E1 contradicts the day claim with a signed value outside it (clamp (2) spares it)
    beside an uncited open watermark: the note names E1 as `C2PA_CAPTURE` and says why."""
    from tests.adversarial.test_board_m6_22_attacks import spared_beside_watermark

    run = spared_beside_watermark(tmp_path, media)
    [note] = [n for n in run_verdict(run).notes if n.startswith("conflict: ")]
    assert "against C2PA_CAPTURE (E1)" in note
    assert note.endswith(
        "; E1 contradicts C1 with a signed value outside it, which counts as C2PA_CAPTURE, so "
        "no verdict is given"
    ), note


# --- B-251 and B-252: the hold's reason and the refusal hint ---------------------------------


def _timeline_run(tmp_path: Path) -> RunDir:
    from tests.test_board_uncited_timelines import make_run as make_timeline_run

    (tmp_path / "t").mkdir()
    return make_timeline_run(tmp_path / "t")


def test_a_credit_against_a_hold_gets_the_holds_reason(tmp_path: Path) -> None:
    """AC3a (B-251): a cited credited earliest copy (`ORIGIN_TRACED`) and an uncited timeline's
    `NEAR_LIMIT_HOLD` conflict with the hold's reason, not "an AI tag says ..."; an AI tag against
    the credit keeps its own reason."""
    from tests.test_board_timeline import AI, CREDIT, T10, T11, cand, rec
    from tests.test_board_uncited_timelines import add as add_item
    from tests.test_board_uncited_timelines import report, write_timeline

    run = _timeline_run(tmp_path)
    write_timeline(run, rec(cand("M1", "recompressed", T10, attributions=[CREDIT])),
                   "timeline/traced.json")  # fmt: skip
    add_item(run, file="timeline/traced.json", pointer="/result/earliest", target="H:authentic")
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)), "timeline/tie.json")  # fmt: skip
    [note] = [n for n in report(run).notes if n.startswith("conflict: ")]
    expected = (
        "NEAR_LIMIT_HOLD in timeline/tie.json at /result/earliest (not cited) against "
        "ORIGIN_TRACED (E1); NEAR_LIMIT_HOLD marks an AI or edit tag withheld"
    )
    assert expected in note
    assert "an AI tag says" not in note


@pytest.mark.parametrize("tie", [False, True], ids=["lone-copy", "tie-after-outage"])
def test_a_refused_earliest_citation_names_the_failed_credited_row(
    tmp_path: Path, tie: bool
) -> None:
    """AC3b (B-252): with no earliest copy left, citing `/result/earliest` is refused with a hint
    naming the failed credited row; a record without such a row keeps the general hint."""
    from irr_common.cli import BadInputError

    from tests.test_board_timeline import CREDIT, T11, cand, rec
    from tests.test_board_uncited_timelines import TIMELINE, write_timeline
    from tests.test_board_uncited_timelines import add as add_item

    run = _timeline_run(tmp_path)
    failed = cand("M1", "recompressed", None, archive_status="unavailable", attributions=[CREDIT])
    others = (cand("M2", "recompressed", T11), cand("M3", "resized", T11)) if tie else ()
    record = rec(failed, *others)
    assert record["earliest"] is None
    write_timeline(run, record)
    with pytest.raises(BadInputError) as refused:
        add_item(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    row = next(i for i, c in enumerate(record["candidates"]) if c["id"] == "M1")
    assert refused.value.hint == (
        "the timeline has no earliest copy; this row shows TRACED_HOLD, a credited copy whose "
        f"archive lookup failed and that may be the first publication: cite M1 "
        f"(/result/candidates/{row})"
    )


def test_without_a_held_row_the_refusal_keeps_the_general_hint(tmp_path: Path) -> None:
    """AC3b: a tie of clean copies (no failed credited row) gets the general hint."""
    from irr_common.cli import BadInputError

    from tests.test_board_timeline import T11, cand, rec
    from tests.test_board_uncited_timelines import TIMELINE, write_timeline
    from tests.test_board_uncited_timelines import add as add_item

    run = _timeline_run(tmp_path)
    write_timeline(run, rec(cand("M2", "recompressed", T11), cand("M3", "resized", T11)))
    with pytest.raises(BadInputError) as refused:
        add_item(run, file=TIMELINE, pointer="/result/earliest", target="H:authentic")
    assert str(refused.value.hint).startswith("cite one object that names its source")


def test_b247_the_subject_files_own_record_still_counts_and_check_agrees(
    tmp_path: Path, media: MediaFixtures
) -> None:
    """AC1 (B-247), board level: in a hand-written envelope listing the subject and another
    `input/` file, the subject file's own signed record keeps `C2PA_CAPTURE` and its kept
    contradiction, the other file's record gives neither, and `check` agrees with `add`."""
    from irr_common.board_check import check_board
    from irr_common.envelope import InputRef

    run = make_run(tmp_path, media.camera, [("time", DAY)])
    [subject] = load_board(run).subject.files
    other = run.copy_input(media.recompressed)
    mine = record(store("Trusted", captured(AFTER)), path=subject.path, sha256=subject.sha256)
    theirs = record(store("Trusted", captured(AFTER)), path=other.path, sha256=other.sha256)
    inputs = [subject, InputRef(path=other.path, sha256=other.sha256)]
    write_test_output(run, "intake/intake.json", result(mine, theirs), inputs=inputs,
                      schema="irr.intake/1")  # fmt: skip
    own = {**ADD_INTAKE, "pointer": "/result/files/0"}
    foreign = {**ADD_INTAKE, "pointer": "/result/files/1"}
    assert add(run, target="H:authentic", **own).gate_tags == ["C2PA_CAPTURE"]
    assert kept(add(run, target="C1", direction="contradicts", **own)) is True
    assert add(run, target="H:authentic", **foreign).gate_tags == []
    assert kept(add(run, target="C1", direction="contradicts", **foreign)) is False
    found, _ = check_board(load_board(run), run)
    assert not [v for v in found.violations if v.code in ("GATES_CHANGED", "STRENGTH_UNCLAMPED")]


def test_b251_a_cited_hold_against_a_credit_gets_the_holds_reason(tmp_path: Path) -> None:
    """AC3a (B-251), the cited hold: the credited earliest copy (`ORIGIN_TRACED`) and a cited
    `NEAR_LIMIT_HOLD` of another timeline; a signed capture against the same hold keeps its own
    reason (the decision covers the credit's pairs only)."""
    from tests.test_board_timeline import AI, CREDIT, T10, T11, cand, rec
    from tests.test_board_uncited_timelines import add as add_item
    from tests.test_board_uncited_timelines import report, write_timeline

    run = _timeline_run(tmp_path)
    write_timeline(run, rec(cand("M1", "recompressed", T10, attributions=[CREDIT])),
                   "timeline/traced.json")  # fmt: skip
    add_item(run, file="timeline/traced.json", pointer="/result/earliest", target="H:authentic")
    write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                            cand("M2", "recompressed", T11)), "timeline/tie.json")  # fmt: skip
    add_item(run, kind="inferred", family=None, strength=2.0, file="timeline/tie.json",
             pointer="/result/earliest", target="H:ai_generated")  # fmt: skip
    [note] = [n for n in report(run).notes if n.startswith("conflict: ")]
    assert ("ORIGIN_TRACED (E1) and NEAR_LIMIT_HOLD (E2) are shown by the cited evidence; "
            "NEAR_LIMIT_HOLD marks an AI or edit tag withheld") in note  # fmt: skip


def test_b251_a_signed_capture_against_a_hold_keeps_its_reason(tmp_path: Path) -> None:
    """B-251 scope: `C2PA_CAPTURE` against an uncited hold keeps "the media cannot be both a
    signed capture and AI-generated"."""
    from irr_common.board_gates import clear_gates_for_tests, register_gate

    from tests.test_board_timeline import AI, T11, cand, rec
    from tests.test_board_uncited_timelines import (
        TEST_SCHEMA,
        report,
        signed_capture,
        tags_from_file,
        write_timeline,
    )

    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    try:
        run = _timeline_run(tmp_path)
        signed_capture(run)
        write_timeline(run, rec(cand("M1", "recompressed", T11, ai_statements=[AI]),
                                cand("M2", "recompressed", T11)))  # fmt: skip
        [note] = [n for n in report(run).notes if n.startswith("conflict: ")]
        assert ("against C2PA_CAPTURE (E1); the media cannot be both a signed capture and "
                "AI-generated") in note  # fmt: skip
    finally:
        clear_gates_for_tests()
