"""M6-06 AC2 and AC3: captures read without exiftool and subjects of several files
(ADR-0028 Q2 and Q3 (b); EVIDENCE-RULES sections 1, 7, 8.1 and 8.3).

Q2: a `C2PA_CAPTURE` from an intake record whose `metadata.extractor` is not `exiftool` counts
in the conflict check and satisfies no gate (`missing: AUTHENTIC needs a C2PA_CAPTURE read with
exiftool`, warning `NO_EXIFTOOL`); every latest intake output of the run is read by the conflict
check, cited or not. Q3 (b): every subject file's intake and watermark records count in the
conflict check, an uncited `C2PA_AI_EDIT` of any subject file withholds `AUTHENTIC`, and
`match.py` names a mask by subject and candidate.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from irr_common.rundir import RunDir

from tests.adversarial.test_gates_intake_attacks import authentic_attempt, subject_run
from tests.conftest import write_test_output
from tests.test_gates_aigen import picture as aigen_picture
from tests.test_gates_aigen import record as aigen_record
from tests.test_gates_intake import (
    COMPOSITE,
    SCHEMA,
    act,
    add_item,
    capture_store,
    cli,
    declaration,
    record,
    result,
    verdict,
)

AIGEN_SCHEMA = "irr.aigen/1"
EXIFTOOL_NOTE = "missing: AUTHENTIC needs a C2PA_CAPTURE read with exiftool"


def fallback(rec: dict[str, Any]) -> dict[str, Any]:
    """`rec` as the Pillow fallback records it."""
    rec["metadata"] = {**rec["metadata"], "extractor": "pillow", "exiftool_version": None}
    return rec


def check_json(run: RunDir, capsys: Any) -> dict[str, Any]:
    _, out = cli(["check", "--run", str(run.path), "--json"], capsys)
    data: dict[str, Any] = json.loads(out)["result"]
    return data


def codes(run: RunDir, capsys: Any) -> set[str]:
    return {i["code"] for i in check_json(run, capsys)["issues"]}


# --- Q2: captures read without exiftool ------------------------------------------------------


def test_a_fallback_capture_alone_satisfies_no_gate(tmp_path: Path, capsys: Any) -> None:
    run, [subject] = subject_run(tmp_path, capsys)
    rec = fallback(record(capture_store(), path=subject.path, sha256=subject.sha256))
    write_test_output(run, "intake/pillow.json", result(rec, tools={"exiftool": None}),
                      schema=SCHEMA)  # fmt: skip
    assert authentic_attempt(run, capsys, file="intake/pillow.json") == "UNVERIFIED"
    report = verdict(run, capsys)
    assert report["integrity"] == "UNKNOWN"
    assert EXIFTOOL_NOTE in report["notes"]
    assert any("an intake record read without exiftool" in n for n in report["notes"])
    data = check_json(run, capsys)
    warned = [i for i in data["issues"] if i["code"] == "NO_EXIFTOOL"]
    assert [i["evidence_id"] for i in warned] == ["E1", "E2"]
    assert (
        "no C2PA_CAPTURE from a reading without exiftool; install exiftool"
        in (warned[0]["message"])
    )
    assert data["no_exiftool"] == ["E1", "E2"]


def test_a_fallback_record_that_sees_the_declaration_still_conflicts(
    tmp_path: Path, capsys: Any
) -> None:
    """The constraint of Q2: the fallback capture stays in the conflict check, so a fallback
    record showing both `C2PA_CAPTURE` and `META_AI` gives `CONFLICT`, never `META_AI` alone."""
    run, [subject] = subject_run(tmp_path, capsys)
    rec = fallback(record(capture_store(), [declaration()], path=subject.path,
                          sha256=subject.sha256))  # fmt: skip
    write_test_output(run, "intake/pillow.json", result(rec, tools={"exiftool": None}),
                      schema=SCHEMA)  # fmt: skip
    add_item(run, capsys, "H:ai_generated", file="intake/pillow.json")
    add_item(run, capsys, "H:authentic", file="intake/pillow.json")
    report = verdict(run, capsys)
    assert (report["integrity"], report["verdict"]) == ("CONFLICT", "UNVERIFIED")


def test_a_capture_read_with_exiftool_stays_authentic(tmp_path: Path, capsys: Any) -> None:
    run, [subject] = subject_run(tmp_path, capsys)
    rec = record(capture_store(), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    assert authentic_attempt(run, capsys) == "AUTHENTIC"
    assert "NO_EXIFTOOL" not in codes(run, capsys)


def test_citing_only_the_fallback_while_an_exiftool_record_shows_meta_ai_conflicts(
    tmp_path: Path, capsys: Any
) -> None:
    """Q2 (b): the exiftool record nobody cites is read by the conflict check."""
    run, [subject] = subject_run(tmp_path, capsys)
    full = record(capture_store(), [declaration()], path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(full), schema=SCHEMA)
    rec = fallback(record(capture_store(), path=subject.path, sha256=subject.sha256))
    write_test_output(run, "intake/pillow.json", result(rec, tools={"exiftool": None}),
                      schema=SCHEMA)  # fmt: skip
    authentic_attempt(run, capsys, file="intake/pillow.json")
    report = verdict(run, capsys)
    assert (report["integrity"], report["verdict"]) == ("CONFLICT", "UNVERIFIED")
    note = next(n for n in report["notes"] if n.startswith("conflict: "))
    assert "META_AI in intake/intake.json at /result/files/0 (not cited)" in note


def test_an_uncited_intake_record_edited_after_recording_is_a_predicate_error(
    tmp_path: Path, capsys: Any
) -> None:
    run, [subject] = subject_run(tmp_path, capsys)
    rec = record(capture_store(), path=subject.path, sha256=subject.sha256)
    write_test_output(run, "intake/intake.json", result(rec), schema=SCHEMA)
    write_test_output(run, "intake/second.json", result(rec), schema=SCHEMA)
    assert authentic_attempt(run, capsys) == "AUTHENTIC"
    second = run.path / "intake" / "second.json"
    second.write_text(second.read_text("utf-8").replace("12.76", "12.77"), "utf-8")
    report = verdict(run, capsys)
    assert report["verdict"] == "UNVERIFIED"
    assert any(n.startswith("predicate error: intake/second.json (a latest irr.intake/1 output")
               for n in report["notes"])  # fmt: skip


# --- Q3 (b): every subject file counts -------------------------------------------------------


def test_a_capture_of_one_file_and_an_ai_declaration_of_the_other_conflict(
    tmp_path: Path, capsys: Any
) -> None:
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    doc = result(
        record(capture_store(), path=a.path, sha256=a.sha256),
        record(declarations=[declaration()], path=b.path, sha256=b.sha256),
    )
    write_test_output(run, "intake/intake.json", doc, schema=SCHEMA)
    assert authentic_attempt(run, capsys) == "UNVERIFIED"
    report = verdict(run, capsys)
    assert report["integrity"] == "CONFLICT"
    note = next(n for n in report["notes"] if n.startswith("conflict: "))
    assert "META_AI in intake/intake.json at /result/files/1 (not cited)" in note


def test_a_capture_of_one_file_and_an_uncited_watermark_of_the_other_conflict(
    tmp_path: Path, capsys: Any
) -> None:
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    doc = result(record(capture_store(), path=a.path, sha256=a.sha256),
                 record(path=b.path, sha256=b.sha256))  # fmt: skip
    write_test_output(run, "intake/intake.json", doc, schema=SCHEMA)
    assert authentic_attempt(run, capsys) == "AUTHENTIC"
    marked = aigen_record(aigen_picture(path=b.path, sha256=b.sha256),
                          subject={"path": b.path, "sha256": b.sha256})  # fmt: skip
    write_test_output(run, "aigen/aigen-b.json", marked, schema=AIGEN_SCHEMA)
    report = verdict(run, capsys)
    assert (report["integrity"], report["verdict"]) == ("CONFLICT", "UNVERIFIED")
    note = next(n for n in report["notes"] if n.startswith("conflict: "))
    assert "WATERMARK_AI in aigen/aigen-b.json at /result/pictures/0/watermarks/1" in note


def test_an_uncited_signed_ai_edit_of_the_other_file_withholds_authentic(
    tmp_path: Path, capsys: Any
) -> None:
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    edited = capture_store(act("c2pa.edited", dst=COMPOSITE))
    doc = result(record(capture_store(), path=a.path, sha256=a.sha256),
                 record(edited, path=b.path, sha256=b.sha256))  # fmt: skip
    write_test_output(run, "intake/intake.json", doc, schema=SCHEMA)
    assert authentic_attempt(run, capsys) == "UNVERIFIED"
    report = verdict(run, capsys)
    assert report["integrity"] == "AUTHENTIC_CAPTURE"  # a secondary finding
    assert (
        "missing: AUTHENTIC needs no subject file with a signed AI edit: intake/intake.json at "
        "/result/files/1 (not cited) shows C2PA_AI_EDIT"
    ) in report["notes"]
    assert report["verdict"] != "MANIPULATED"  # MANIPULATED still needs a cited gate item


def test_a_one_file_board_is_unchanged(tmp_path: Path, capsys: Any) -> None:
    run, [subject] = subject_run(tmp_path, capsys)
    write_test_output(run, "intake/intake.json",
                      result(record(capture_store(), path=subject.path, sha256=subject.sha256)),
                      schema=SCHEMA)  # fmt: skip
    assert authentic_attempt(run, capsys) == "AUTHENTIC"
    data = check_json(run, capsys)
    assert (data["uncited_conflict_tags"], data["timeline_errors"]) == ([], [])


@pytest.mark.parametrize("cited", [True, False])
def test_an_uncited_tag_shown_by_a_cited_item_is_not_repeated(
    tmp_path: Path, capsys: Any, cited: bool
) -> None:
    run, [a, b] = subject_run(tmp_path, capsys, ("a.png", "b.png"))
    doc = result(record(capture_store(), path=a.path, sha256=a.sha256),
                 record(declarations=[declaration()], path=b.path, sha256=b.sha256))  # fmt: skip
    write_test_output(run, "intake/intake.json", doc, schema=SCHEMA)
    if cited:
        cli(["evidence", "add", "--run", str(run.path), "--target", "H:ai_generated",
             "--direction", "supports", "--kind", "computed", "--strength", "20", "--file",
             "intake/intake.json", "--pointer", "/result/files/1", "--family", "metadata",
             "--why", "The declaration of b."], capsys)  # fmt: skip
    uncited = check_json(run, capsys)["uncited_conflict_tags"]
    shown = {"file": "intake/intake.json", "pointer": "/result/files/1", "tag": "META_AI"}
    assert uncited == ([] if cited else [shown])
