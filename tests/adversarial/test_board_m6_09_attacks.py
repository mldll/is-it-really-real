"""Adversarial tests for M6-09: every board's subject files are measured by intake
(EVIDENCE-RULES section 1 and 8.1 step 1 "Every subject file is measured", invariant I22,
ADR-0028 Q3 (b) 1).

Each test is an attack that obtains a verdict the rules forbid; it fails until the
implementation is fixed. Each docstring names the invariant it breaks.

The common cause: `board_timeline._measured` counts a subject file as measured when any latest
`irr.intake/1` output that validates lists its path and sha256 in `result.files`, while the
production predicate (`gates/intake.intake_tags`) gives no tags at all from a record whose file
is not among the envelope's `inputs`, or that was made with other trust anchors, AI rules or
source-type table than the installed ones. Such a record lifts the "no latest irr.intake/1
output of the run measures this subject file" predicate error, yet the board reads nothing of
what it records: an AI declaration in it shows no `META_AI`, so `ORIGIN_TRACED` alone gives
`AUTHENTIC`, which a traced record of the same file turns into `CONFLICT`. `check` gives no
warning. The timeline rule "a record that is not a traced output counts too, since its tags can
only lower a verdict" (8.1 step 1) does not carry over: counted as measuring, such a record
raises the verdict.

Controls that hold (not kept as tests): an intake record naming another run id is still read
(its `META_AI` conflicts); a subject file listed with another sha256, only in a superseded
ledger line, or dropped from `result.files` by a same-path re-run that keeps it in `inputs`,
stays a predicate error; path spellings cannot match, since `RunRelativePath` checks and never
normalises, and `Subject` refuses duplicate files.
"""

import hashlib
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_store import load_board
from irr_common.envelope import InputRef
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.test_board_uncited_timelines import make_run, report, traced_origin
from tests.test_board_uncited_timelines import registry as registry
from tests.test_gates_intake import SCHEMA, declaration, record, result

STALE = "0" * 64  # a rules or trust-list hash other than the installed one


def declared_ai(ref: InputRef) -> dict[str, Any]:
    """An exiftool-read intake record of `ref` with an XMP AI declaration (`META_AI` when the
    predicate reads it)."""
    return record(declarations=[declaration()], path=ref.path, sha256=ref.sha256)


def subject_files(run: RunDir) -> list[InputRef]:
    return list(load_board(run).subject_files)


def traced_control(tmp_path: Path) -> str:
    """The verdict of the same board with a traced intake record made with the installed
    tables: `META_AI` against `ORIGIN_TRACED` gives `CONFLICT`, so `UNVERIFIED`."""
    base = tmp_path / "control"
    base.mkdir()
    run = make_run(base, measured=False)
    records = [declared_ai(f) for f in subject_files(run)]
    write_test_output(run, "intake/intake.json", result(*records), schema=SCHEMA)
    traced_origin(run)
    return report(run).verdict


@pytest.mark.parametrize("inputs", ["no-inputs", "another-file"])
def test_an_intake_record_that_does_not_trace_measures_the_subject(
    tmp_path: Path, inputs: str
) -> None:
    """EVIDENCE-RULES 8.1 step 1 "Every subject file is measured" ("no verdict, `AUTHENTIC`
    through `ORIGIN_TRACED` included, rests on a subject whose metadata and C2PA store nobody
    read"), section 1 ("every subject file is measured by intake, and every rule covers all of
    them"), I22 (a conflict-side tag the latest intake output shows for any subject file gives
    `CONFLICT`; a subject file no latest intake output measures gives `UNVERIFIED`).

    Attack: a recorded `irr.intake/1` output lists the subject file (right path and sha256) with
    an exiftool-read AI declaration, but its envelope `inputs` are empty or name another file.
    `_measured` counts the file as measured, so the M6-09 predicate error is lifted; the intake
    predicate gives no tags from a record whose file is not among its `inputs`, so the
    declaration shows no `META_AI` and `ORIGIN_TRACED` alone gives `AUTHENTIC`. The same record
    traced gives `CONFLICT`: changing only the envelope's `inputs` raises the verdict.
    """
    assert traced_control(tmp_path) == "UNVERIFIED"
    run = make_run(tmp_path, measured=False)
    refs: list[InputRef] = []
    if inputs == "another-file":
        (run.path / "input" / "other.png").write_bytes(b"another file")
        refs = [
            InputRef(path="input/other.png", sha256=hashlib.sha256(b"another file").hexdigest())
        ]
    records = [declared_ai(f) for f in subject_files(run)]
    write_test_output(run, "intake/intake.json", result(*records), schema=SCHEMA, inputs=refs)
    traced_origin(run)
    assert report(run).verdict != "AUTHENTIC"


def test_an_untraced_record_of_the_second_subject_file_hides_its_ai_declaration(
    tmp_path: Path,
) -> None:
    """EVIDENCE-RULES 8.1 step 1 "Every subject file is measured" ("measuring only one file of
    a two-file subject ... never hides the other"; "a capture of one subject file conflicts
    with an AI declaration ... of another"), section 1, I22.

    Attack: a two-file subject. `intake/a.json` is a traced, clean record of a.
    `intake/b.json` records b's exiftool-read AI declaration, but its `inputs` leave b out. b
    counts as measured, its declaration shows no `META_AI`, and `ORIGIN_TRACED` gives
    `AUTHENTIC` for a subject one of whose files declares itself AI-made.
    """
    run = make_run(tmp_path, ("a.jpg", "b.jpg"), measured=False)
    a, b = subject_files(run)
    clean = result(record(path=a.path, sha256=a.sha256))
    write_test_output(run, "intake/a.json", clean, schema=SCHEMA, inputs=[a])
    write_test_output(run, "intake/b.json", result(declared_ai(b)), schema=SCHEMA, inputs=[a])
    traced_origin(run)
    assert report(run).verdict != "AUTHENTIC"


@pytest.mark.parametrize("table", ["ai-rules", "before-m4-08", "trust-list"])
def test_an_intake_record_of_other_rule_tables_measures_the_subject(
    tmp_path: Path, table: str
) -> None:
    """EVIDENCE-RULES 8.1 step 1 "Every subject file is measured" (the error's own reason:
    "what its metadata and C2PA store show is unknown"), section 7 ("No tags from a record ...
    measured with other trust anchors, AI rules or source-type table than the installed ones
    ...; a skill update under a run is then `GATES_CHANGED`"), I22.

    Attack: the run's only intake output is traced and lists the subject with an exiftool-read
    AI declaration, but was made with another AI-rules table, before M4-08 (no
    `tools.source_types_sha256`) or with other trust anchors: what a skill or trust-list update
    under a run leaves behind, no forgery needed. The predicate gives it no tags (so no
    `META_AI`), `_measured` still counts the file as measured, nothing is `GATES_CHANGED` (no
    item cites the record) and `check` warns of nothing: `ORIGIN_TRACED` alone gives
    `AUTHENTIC` on a subject whose recorded declaration the board cannot read.
    """
    run = make_run(tmp_path, measured=False)
    records = [declared_ai(f) for f in subject_files(run)]
    tools: dict[str, Any]
    if table == "ai-rules":
        tools = {"ai_rules_sha256": STALE}
    elif table == "before-m4-08":
        tools = {"source_types_sha256": None}
    else:
        tools = {"trust_list_sha256": STALE}
        for item in records:
            item["c2pa"] = {**item["c2pa"], "trust_list_sha256": STALE}
    write_test_output(run, "intake/intake.json", result(*records, tools=tools), schema=SCHEMA)
    traced_origin(run)
    assert report(run).verdict != "AUTHENTIC"


@pytest.mark.parametrize("extractor", ["none", "exiftool"])
def test_an_intake_record_that_read_nothing_measures_the_subject(
    tmp_path: Path, extractor: str
) -> None:
    """EVIDENCE-RULES 8.1 step 1 "Every subject file is measured", I22, as ADR-0032 Q1 decided
    (was a strict xfail, M6-09 Follow-ups).

    Attack: intake ran, but read neither part of the file: no metadata extractor
    (`extractor: none`, a file Pillow cannot open while exiftool is missing) and a C2PA store
    the SDK could not parse (`read_error` set, `validation_state: Invalid`). Since Q1 a record
    with `extractor: none` does not measure the file: a predicate error naming the remedy, so
    `ORIGIN_TRACED` alone no longer gives `AUTHENTIC`. A C2PA `read_error` alone does not change
    measuring: the same record read with exiftool measures the file (`AUTHENTIC`).
    """
    run = make_run(tmp_path, measured=False)
    records = []
    for f in subject_files(run):
        item = record(path=f.path, sha256=f.sha256)
        if extractor == "none":
            item["metadata"] = {**item["metadata"], "extractor": "none", "exiftool_version": None}
        unparsed = {"text": "cannot parse the store", "untrusted": True}
        item["c2pa"] = {**item["c2pa"], "present": True, "validation_state": "Invalid",
                        "read_error": unparsed}  # fmt: skip
        records.append(item)
    tools = {"exiftool": None} if extractor == "none" else {}
    write_test_output(run, "intake/intake.json", result(*records, tools=tools), schema=SCHEMA)
    traced_origin(run)
    found = report(run)
    if extractor == "exiftool":
        assert found.verdict == "AUTHENTIC", found.notes
        return
    assert found.verdict == "UNVERIFIED"
    assert any(
        n.startswith("predicate error: input/subject.jpg")
        and "no metadata extractor read this subject file (extractor none): install exiftool "
        "and run intake.py again"
        in n
        for n in found.notes
    ), found.notes
