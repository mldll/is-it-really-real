"""The board's rules for `irr.context/1`, the sun record (task M5-02, acceptance criteria 9 and
10; ADR-0026 sections 1 to 4). The record is the one `context.py sun` writes for Kyiv at 23:30
local with `direct-sunlight` and `night-sky` (`tests/context_fixtures.py`): rule 0 holds a
mismatch, rule 1 does not.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import context
import pytest
from irr_common import board_gates, outputs
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    CitationRuleError,
    EvidenceSpec,
    ItemRuleError,
    OriginRuleError,
    add_evidence,
)
from irr_common.board_gates import (
    all_registered_schemas,
    clear_gates_for_tests,
    declared_detector_families,
    declared_families,
    declared_origin,
    detector_only,
    origin_group,
    read_citable,
    registered_schemas,
)
from irr_common.board_model import Evidence, GateTag
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.gates import context as context_gates
from irr_common.hashing import sha256_file
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.context_fixtures import (
    CROP,
    KYIV_MORNING,
    KYIV_NIGHT,
    KYIV_PLACE,
    add_claim,
    make_crop,
    make_run,
    run_cli,
    sun_cli,
    sun_record_path,
)

SCHEMA = "irr.context/1"
WHY = "The sun was 15 degrees below the horizon; the crop shows hard shadows."
MISMATCH = "/result/rules/0"  # direct-sunlight at night
NO_MISMATCH = "/result/rules/1"  # night-sky at night


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    clear_gates_for_tests()
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path, capsys: Any) -> RunDir:
    """A run with C1 (time), C2 (place), C3 (event) and the Kyiv night sun record."""
    run = make_run(tmp_path, capsys, KYIV_NIGHT, KYIV_PLACE)
    make_crop(run)
    code, _, err = sun_cli(run, capsys, shows=("direct-sunlight", "night-sky"))
    assert code == 0, err
    return run


def spec(run: RunDir, **fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "contradicts", "kind": "computed", "strength": 8.0,
        "file": sun_record_path(run), "origin": None, "family": "sun", "why": WHY,
        "pointer": MISMATCH,
    }  # fmt: skip
    values.update(fields)
    if values["kind"] not in ("computed", "detector") and "family" not in fields:
        values["family"] = None
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(run, **fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    before = load_board(run).evidence
    with pytest.raises(BadInputError) as caught:
        add_evidence(load_board(run), run, spec(run, **fields))
    assert load_board(run).evidence == before
    return caught.value


def codes(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        if issue.level == "violation":
            found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


def restage(run: RunDir, *, retag: bool = False, **changes: Any) -> None:
    """Rewrite the board's last item with `changes`, as a hand edit of `board.json` would; with
    `retag`, also store the tags the edited item now shows (an edit that keeps `check`'s
    `GATES_CHANGED` quiet, so the item rule is the only violation left)."""
    current = load_board(run)
    last = current.evidence[-1].model_copy(update=changes)
    if retag:
        tags = board_gates.evaluate_gates(last, run, current).tags
        last = last.model_copy(update={"gate_tags": sorted(tags)})
    edited = current.model_copy(update={"evidence": [*current.evidence[:-1], last]})
    save_board(run, edited, expected_revision=current.revision)


def result_of(run: RunDir) -> dict[str, Any]:
    doc = json.loads((run.path / sun_record_path(run)).read_text(encoding="utf-8"))
    result: dict[str, Any] = doc["result"]
    return result


# --- AC9: declarations  ------


def test_the_sun_schema_declares_subject_and_the_computed_family_sun() -> None:
    assert declared_origin(SCHEMA) == "subject"
    assert origin_group(SCHEMA) == SCHEMA
    assert declared_families(SCHEMA) == frozenset({"sun"})
    assert not declared_detector_families(SCHEMA)
    assert not detector_only(SCHEMA)
    assert SCHEMA in all_registered_schemas()
    assert SCHEMA in registered_schemas()  # CONTEXT_CONTRA (M5-04)
    assert SCHEMA in board_gates.READ_REFUSED_SCHEMAS
    assert not read_citable(SCHEMA)
    assert context_gates.SUN_SCHEMA == SCHEMA
    assert context.SUN_SCHEMA == SCHEMA  # the repository test scans the scripts for this literal


# --- AC10: what may cite a sun record  ------


@pytest.mark.parametrize("target", ["C1", "C2"])
def test_a_computed_sun_item_contradicting_the_time_or_place_claim_is_accepted(
    run: RunDir, target: str
) -> None:
    item = add(run, target=target)
    assert (item.kind, item.family, item.direction) == ("computed", "sun", "contradicts")
    assert item.origin == "subject"  # derived, the agent gave none
    assert item.cited_schema == SCHEMA
    assert item.gate_tags == ["CONTEXT_CONTRA"]  # M5-04
    assert codes(run) == {}
    rel = sun_record_path(run)
    subject = load_board(run).subject_files
    assert outputs.traces_to_subject(run, rel, sha256_file(run.path / rel), subject)
    inputs = json.loads((run.path / rel).read_text(encoding="utf-8"))["inputs"]
    assert [ref.model_dump() for ref in subject] == inputs[1:-1]
    assert inputs[-1] == {"path": CROP, "sha256": sha256_file(run.path / CROP)}


def test_another_origin_than_subject_is_refused(run: RunDir) -> None:
    err = refused(run, origin="domain:noaa.gov")
    assert "must carry origin subject" in err.message


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"direction": "supports"}, "can only contradict a time or place claim"),
        ({"direction": "supports", "target": "C2"}, "can only contradict"),
        ({"direction": "supports", "pointer": NO_MISMATCH}, "can only contradict"),
        ({"target": "C3"}, "it says nothing about C3"),
        ({"target": "H:authentic"}, "it says nothing about H:authentic"),
        ({"target": "H:manipulated"}, "it says nothing about H:manipulated"),
        ({"target": "H:authentic", "direction": "supports"}, "can only contradict"),
        ({"pointer": NO_MISMATCH}, "shows no mismatch at /result/rules/1 for C1"),
        ({"pointer": NO_MISMATCH, "target": "C2"}, "shows no mismatch at /result/rules/1 for C2"),
        ({"pointer": None}, "must point at a decisive rule"),
        ({"pointer": "/result"}, "must point at a decisive rule"),
        ({"pointer": "/result/rules"}, "must point at a decisive rule"),
        ({"pointer": "/result/rules/0/mismatch"}, "must point at a decisive rule"),
        ({"pointer": "/result/elevation"}, "must point at a decisive rule"),
        ({"pointer": "/params"}, "must point at a decisive rule"),
    ],
)
def test_any_other_filing_is_refused_as_context_rule(
    run: RunDir, fields: dict[str, Any], reason: str
) -> None:
    err = refused(run, **fields)
    assert isinstance(err, ItemRuleError)
    assert err.violation == "CONTEXT_RULE"
    assert reason in err.message
    assert int(err.code) == 2
    # The same item on a board (a hand edit) is what `check` reports.
    add(run)
    restage(run, retag=True, **fields)
    assert codes(run) == {"CONTEXT_RULE": ["E1"]}


@pytest.mark.parametrize("family", ["weather", "match", "exif", "shadows", "ela", "watermark"])
def test_another_family_is_refused(run: RunDir, family: str) -> None:
    """At add time an earlier rule may answer first (a family the schema does not declare, a
    detector family on a `computed` item); on a board, `check` reports `CONTEXT_RULE`."""
    refused(run, family=family)
    add(run)
    restage(run, family=family)
    assert codes(run)["CONTEXT_RULE"] == ["E1"]


@pytest.mark.parametrize("kind", ["read", "observed", "inferred", "detector"])
def test_any_other_kind_citing_the_record_is_refused(run: RunDir, kind: str) -> None:
    fields: dict[str, Any] = {"kind": kind, "strength": 2.0}
    if kind == "read":
        fields["quote"] = "direct-sunlight"
    if kind == "detector":
        fields["family"] = "sun"
    err = refused(run, **fields)
    if kind == "read":
        assert isinstance(err, OriginRuleError)
        assert err.violation == "READ_NOT_FETCHED"
    if kind == "observed":  # ADR-0028 Q1: an observed item cites a picture
        assert isinstance(err, CitationRuleError)
        assert err.violation == "OBSERVED_NOT_PICTURE"
    if kind == "inferred":
        assert isinstance(err, ItemRuleError)
        assert err.violation == "CONTEXT_RULE"
    add(run)
    restage(
        run,
        kind=kind,
        strength=2.0,
        family=fields.get("family"),
        quote=fields.get("quote"),
        origin="agent" if kind in ("observed", "inferred") else "subject",
    )
    assert "CONTEXT_RULE" in codes(run)


def test_the_cli_refuses_and_accepts_as_the_rules_say(run: RunDir, capsys: Any) -> None:
    base = ["evidence", "add", "--run", str(run.path), "--kind", "computed", "--family", "sun",
            "--strength", "8", "--file", sun_record_path(run), "--why", WHY,
            "--target", "C1"]  # fmt: skip
    code, _, err = run_cli(
        board, [*base, "--direction", "contradicts", "--pointer", NO_MISMATCH], capsys
    )
    assert code == 2
    assert "shows no mismatch" in err
    code, _, err = run_cli(board, [*base, "--direction", "supports", "--pointer", MISMATCH], capsys)
    assert code == 2
    code, _, err = run_cli(
        board, [*base, "--direction", "contradicts", "--pointer", MISMATCH], capsys
    )
    assert code == 0, err
    assert run_cli(board, ["check", "--run", str(run.path)], capsys)[0] == 0
    restage(run, pointer=NO_MISMATCH)
    code, out, _ = run_cli(board, ["check", "--run", str(run.path)], capsys)
    assert code == 1
    assert "CONTEXT_RULE" in out


def test_the_record_must_be_made_for_the_claims_value(run: RunDir, capsys: Any) -> None:
    """A record of another interval or circle (the claim was changed after the check, or the
    record was written by hand) says nothing about the claim."""
    assert add_claim(run, capsys, "time", "Taken in the morning.", KYIV_MORNING) == "C4"
    other = {**KYIV_PLACE, "radius_m": 9000.0}
    assert add_claim(run, capsys, "place", "Taken near Kyiv.", other) == "C5"
    result = result_of(run)
    retargeted = {**result, "claims": {"time": "C4", "place": "C5"}}
    write_test_output(run, "context/retargeted.json", retargeted, schema=SCHEMA)
    err = refused(run, file="context/retargeted.json", target="C4")
    assert "made for another value of time claim C4" in err.message
    err = refused(run, file="context/retargeted.json", target="C5")
    assert "made for another value of place claim C5" in err.message
    swapped = {**result, "claims": {"time": "C3", "place": "C1"}}
    write_test_output(run, "context/swapped.json", swapped, schema=SCHEMA)
    for target in ("C1", "C3"):
        assert isinstance(refused(run, file="context/swapped.json", target=target), ItemRuleError)


def test_a_record_that_does_not_validate_cannot_be_cited(run: RunDir) -> None:
    result = result_of(run)
    flipped = [{**result["rules"][0]}, {**result["rules"][1], "mismatch": True}]
    broken: list[Any] = [{}, [1], "text", {**result, "rules": flipped}, {**result, "rules": []}]
    for index, content in enumerate(broken):
        rel = f"context/broken-{index}.json"
        write_test_output(run, rel, content, schema=SCHEMA)
        pointer = NO_MISMATCH if index == 3 else MISMATCH
        refused(run, file=rel, pointer=pointer)
        add(run)
        restage(run, file=rel, file_sha256=sha256_file(run.path / rel), pointer=pointer)
        assert "CONTEXT_RULE" in codes(run), index
        restage(run, file=sun_record_path(run), pointer=MISMATCH,
                file_sha256=sha256_file(run.path / sun_record_path(run)))  # fmt: skip


def test_a_hand_written_or_copied_record_is_not_a_traced_output(run: RunDir) -> None:
    data = (run.path / sun_record_path(run)).read_bytes()
    (run.path / "notes").mkdir()
    (run.path / "notes" / "copy.json").write_bytes(data)
    refused(run, file="notes/copy.json")
    # and a copy never escapes the item rule either
    for name in ("copy.json", "copy.txt"):
        (run.path / "notes" / name).write_bytes(b"\xef\xbb\xbf" + data)
        refused(run, file=f"notes/{name}", kind="observed", strength=2.0)
        refused(run, file=f"notes/{name}", kind="detector", family="weather", strength=2.0)


def test_a_sun_item_below_the_threshold_tags_but_does_not_decide(run: RunDir) -> None:
    """Since M5-04 the item carries `CONTEXT_CONTRA`; at strength 8 (below T) no claim is
    contradicted (8.2 needs score <= -T as well as the gate)."""
    add(run, target="C1")
    add(run, target="C2")
    current = load_board(run)
    result, tags = check_board(current, run)
    assert not result.violations
    assert all(found == {GateTag.CONTEXT_CONTRA} for found in tags.values())
    report = derive_verdict(current, tags, result.predicate_errors, result.run_facts)
    assert report.verdict == "UNVERIFIED"
    assert report.deciding_gates == []
    assert set(report.claims.values()) == {"UNVERIFIED"}
