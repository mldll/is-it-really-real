"""Tests for `CONTEXT_CONTRA`, the `irr.context/1` predicate (task M5-04, acceptance criteria 1
to 4 and 9; ADR-0026 sections 2 and 4; EVIDENCE-RULES sections 4, 7, 8.2 and 9).

The record is the one `context.py sun` writes for Kyiv at 23:30 local with `direct-sunlight` and
`night-sky` (`tests/context_fixtures.py`): rule 0 rules the observation out, rule 1 does not.
Hand-edited records are written through the test ledger, so they are traced outputs and only the
predicate decides their tags.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common import board_gates
from irr_common.board_check import check_board
from irr_common.board_evidence import EvidenceSpec, ItemRuleError, add_evidence
from irr_common.board_gates import GateContext, GateTag, evaluate_gates
from irr_common.board_model import Evidence, PlaceValue, TimeValue
from irr_common.board_rules import derive_verdict
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.context_model import evaluate_rules
from irr_common.gates import context as context_gates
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
DIRECT = "/result/rules/0"  # direct-sunlight
NIGHT = "/result/rules/1"  # night-sky
WHY = "The sun was far below the horizon; the crop shows hard shadows."
C = GateTag


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    board_gates.clear_gates_for_tests()
    yield
    board_gates.clear_gates_for_tests()


def sun_run(tmp_path: Path, capsys: Any, time: Any, name: str = "night") -> RunDir:
    (tmp_path / name).mkdir()
    run = make_run(tmp_path / name, capsys, time, KYIV_PLACE)
    make_crop(run)
    code, _, err = sun_cli(run, capsys, shows=("direct-sunlight", "night-sky"))
    assert code == 0, err
    return run


@pytest.fixture
def night(tmp_path: Path, capsys: Any) -> RunDir:
    return sun_run(tmp_path, capsys, KYIV_NIGHT)


@pytest.fixture
def day(tmp_path: Path, capsys: Any) -> RunDir:
    return sun_run(tmp_path, capsys, KYIV_MORNING, "day")


def item(rel: str, **fields: Any) -> Evidence:
    values: dict[str, Any] = {
        "id": "E1", "target": "C1", "direction": "contradicts", "kind": "computed",
        "strength": 10.0, "file": rel, "file_sha256": "0" * 64, "cited_schema": SCHEMA,
        "pointer": DIRECT, "origin": "subject", "family": "sun", "why": WHY,
    }  # fmt: skip
    values.update(fields)
    return Evidence.model_validate(values)


def tags(run: RunDir, rel: str | None = None, **fields: Any) -> frozenset[GateTag]:
    found = evaluate_gates(item(rel or sun_record_path(run), **fields), run, load_board(run))
    assert found.warnings == ()
    assert found.notes == ()
    return found.tags


def result_of(run: RunDir) -> dict[str, Any]:
    doc = json.loads((run.path / sun_record_path(run)).read_text(encoding="utf-8"))
    result: dict[str, Any] = doc["result"]
    return result


def with_extremes(result: dict[str, Any], low: float, high: float) -> dict[str, Any]:
    """`result` with other stored extremes and the rules they give: a record that validates."""
    rules = evaluate_rules(list(result["observations"]), low, high)
    elevation = {**result["elevation"], "min_deg": low, "max_deg": high}
    return {**result, "elevation": elevation,
            "rules": [r.model_dump(mode="json") for r in rules]}  # fmt: skip


def spec(run: RunDir, **fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "contradicts", "kind": "computed", "strength": 10.0,
        "origin": None, "family": "sun", "why": WHY, "pointer": DIRECT,
    }  # fmt: skip
    values.update(fields)
    if "file" not in values:
        values["file"] = sun_record_path(run)
    return EvidenceSpec(**values)


def add(run: RunDir, **fields: Any) -> Evidence:
    current = load_board(run)
    updated, result = add_evidence(current, run, spec(run, **fields))
    save_board(run, updated, expected_revision=current.revision)
    return result.evidence


def refused(run: RunDir, **fields: Any) -> BadInputError:
    with pytest.raises(BadInputError) as caught:
        add_evidence(load_board(run), run, spec(run, **fields))
    return caught.value


def violations(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        if issue.level == "violation":
            found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


# --- AC1: Kyiv at 23:30 with direct sunlight ------------------------------------------------------


def test_the_schema_has_the_predicate() -> None:
    assert SCHEMA in board_gates.registered_schemas()


@pytest.mark.parametrize("target", ["C1", "C2"])
def test_direct_sunlight_at_night_gives_the_tag_on_the_time_or_place_claim(
    night: RunDir, target: str
) -> None:
    assert tags(night, target=target) == {C.CONTEXT_CONTRA}
    assert tags(night, target=target, pointer=NIGHT) == frozenset()  # night-sky at night


@pytest.mark.parametrize("target", ["C3", "H:authentic", "H:manipulated", "H:ai_generated"])
def test_another_target_gives_no_tag(night: RunDir, target: str) -> None:
    assert tags(night, target=target) == frozenset()


def test_night_sky_by_day_gives_the_tag(day: RunDir) -> None:
    assert tags(day, pointer=NIGHT) == {C.CONTEXT_CONTRA}
    assert tags(day, pointer=DIRECT) == frozenset()


@pytest.mark.parametrize("target", ["C1", "C2"])
def test_through_the_cli_to_out_of_context(night: RunDir, capsys: Any, target: str) -> None:
    """AC1: a `computed` item at strength 10 contradicting the time (or place) claim gives
    `CONTRADICTED` and `OUT_OF_CONTEXT`; the note shows the sun's range and the crop."""
    argv = ["evidence", "add", "--run", str(night.path), "--kind", "computed", "--family",
            "sun", "--strength", "10", "--file", sun_record_path(night), "--pointer", DIRECT,
            "--direction", "contradicts", "--target", target, "--why", WHY]  # fmt: skip
    code, _, err = run_cli(board, argv, capsys)
    assert code == 0, err
    assert load_board(night).evidence[0].gate_tags == [C.CONTEXT_CONTRA]
    code, out, err = run_cli(board, ["verdict", "--run", str(night.path)], capsys)
    assert code == 0, err
    assert out.splitlines()[0].startswith("verdict: OUT_OF_CONTEXT")
    doc = json.loads((night.path / "report" / "verdict.json").read_text(encoding="utf-8"))
    report = doc["result"]
    assert report["claims"][target] == "CONTRADICTED"
    assert [(g["tag"], g["evidence_ids"]) for g in report["deciding_gates"]] == [
        ("CONTEXT_CONTRA", ["E1"])
    ]
    (note,) = [n for n in report["notes"] if n.startswith("CONTEXT_CONTRA")]
    assert note.startswith("CONTEXT_CONTRA (E1): the sun was between -")
    assert note.endswith(f"degrees over the claimed time and place; the crop {CROP} shows "
                         "direct-sunlight")  # fmt: skip
    assert f"note: {note}" in out


def test_below_the_threshold_the_tag_does_not_decide(night: RunDir) -> None:
    add(night, strength=8.0)
    current = load_board(night)
    result, found = check_board(current, night)
    report = derive_verdict(current, found, result.predicate_errors, result.run_facts)
    assert found["E1"] == {C.CONTEXT_CONTRA}
    assert report.claims["C1"] == "UNVERIFIED"
    assert report.verdict == "UNVERIFIED"
    assert not any(n.startswith("CONTEXT_CONTRA") for n in report.notes)


def test_another_claim_is_refused(night: RunDir) -> None:
    err = refused(night, target="C3")
    assert isinstance(err, ItemRuleError)
    assert "it says nothing about C3" in err.message


# --- AC2: the stored reading is never read --------------------------------------------------------


def test_a_record_whose_stored_values_say_mismatch_but_the_sun_does_not(day: RunDir) -> None:
    """Kyiv at 12:00 local, edited to say the sun was 15 degrees below the horizon: the record
    validates (its rules follow from its stored extremes) and says `direct-sunlight` is a
    mismatch, but the recomputed sun is high: no tag, and the item is refused."""
    edited = with_extremes(result_of(day), -20.0, -15.0)
    assert edited["rules"][0]["mismatch"] is True
    write_test_output(day, "context/edited.json", edited, schema=SCHEMA)
    assert tags(day, "context/edited.json") == frozenset()
    err = refused(day, file="context/edited.json")
    assert isinstance(err, ItemRuleError)
    assert "shows no mismatch at /result/rules/0 for C1" in err.message


def test_a_record_whose_stored_values_say_no_mismatch_but_the_sun_does(night: RunDir) -> None:
    """The reverse edit: the stored extremes say the sun was up, the recomputed sun is far
    below the horizon. The tag follows the recomputation (ADR-0026 section 2)."""
    edited = with_extremes(result_of(night), 20.0, 30.0)
    assert edited["rules"][0]["mismatch"] is False
    write_test_output(night, "context/edited.json", edited, schema=SCHEMA)
    assert tags(night, "context/edited.json") == {C.CONTEXT_CONTRA}
    assert add(night, file="context/edited.json").gate_tags == [C.CONTEXT_CONTRA]


def test_a_record_of_more_than_seven_days_gives_no_tag(night: RunDir) -> None:
    result = result_of(night)
    span = {"start": "2025-07-01T20:30:00Z", "end": "2025-07-08T20:31:00Z"}
    long = {**result, "claim_values": {**result["claim_values"], "time": span},
            "interval": {**result["interval"], **span}}  # fmt: skip
    write_test_output(night, "context/long.json", long, schema=SCHEMA)
    edit_claim(night, "C1", span)
    assert tags(night, "context/long.json") == frozenset()
    assert tags(night, "context/long.json", target="C2") == frozenset()


def test_a_record_that_does_not_validate_is_a_predicate_error(night: RunDir) -> None:
    broken = {**result_of(night), "observations": ["night-sky", "direct-sunlight"]}
    write_test_output(night, "context/broken.json", broken, schema=SCHEMA)
    found = evaluate_gates(item("context/broken.json"), night, load_board(night))
    assert found.tags == frozenset()
    assert found.warnings
    assert "raised ValidationError" in found.warnings[0]


@pytest.mark.parametrize(
    "pointer", [None, "/result", "/result/rules", "/result/rules/0/mismatch", "/result/elevation"]
)
def test_other_pointers_give_no_tag_and_no_warning(night: RunDir, pointer: str | None) -> None:
    assert tags(night, pointer=pointer) == frozenset()


# --- AC3: the claim's current value ---------------------------------------------------------------


def edit_claim(run: RunDir, claim_id: str, value: dict[str, Any]) -> None:
    path = run.path / "board.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    (claim,) = [c for c in doc["result"]["claims"] if c["id"] == claim_id]
    claim["value"] = value
    path.write_text(json.dumps(doc), encoding="utf-8")
    load_board(run)


@pytest.mark.parametrize(
    ("claim_id", "value"),
    [
        ("C1", KYIV_MORNING),
        ("C1", {"start": "2025-07-15T20:30:01Z", "end": "2025-07-15T20:30:01Z"}),
        ("C2", {**KYIV_PLACE, "radius_m": 5001.0}),
        ("C2", {"name": "Kyiv"}),
    ],
)
def test_a_claim_value_other_than_the_records_gives_no_tag(
    night: RunDir, claim_id: str, value: dict[str, Any]
) -> None:
    add(night, target=claim_id)
    edit_claim(night, claim_id, value)
    assert tags(night, target=claim_id) == frozenset()
    assert violations(night) == {"CONTEXT_RULE": ["E1"], "GATES_CHANGED": ["E1"]}


def test_the_predicate_sees_only_the_target_claims_value(night: RunDir) -> None:
    """I9: the other claim's value is the record's, so an item against the time claim keeps
    its tag when the place claim changes; since M6-06 the item rule compares the other claim
    with the board's (ADR-0028 Q11), so `check` reports `CONTEXT_RULE` for it."""
    add(night, target="C1")
    edit_claim(night, "C2", {"lat": -33.87, "lon": 151.21, "radius_m": 5000.0})
    assert tags(night, target="C1") == {C.CONTEXT_CONTRA}
    assert violations(night) == {"CONTEXT_RULE": ["E1"]}


# --- AC4: refusals --------------------------------------------------------------------------------


def test_a_rule_without_a_mismatch_or_a_supporting_item_is_refused(night: RunDir) -> None:
    for fields in ({"pointer": NIGHT}, {"direction": "supports"},
                   {"direction": "supports", "pointer": NIGHT}):  # fmt: skip
        assert isinstance(refused(night, **fields), ItemRuleError)
    add(night)
    current = load_board(night)
    last = current.evidence[-1].model_copy(update={"pointer": NIGHT, "gate_tags": []})
    save_board(night, current.model_copy(update={"evidence": [last]}),
               expected_revision=current.revision)  # fmt: skip
    assert violations(night) == {"CONTEXT_RULE": ["E1"]}


# --- AC9 (predicate side) -------------------------------------------------------------------------


KIND_FIELDS: list[dict[str, Any]] = [
    {"kind": "computed", "family": "sun"},
    {"kind": "computed", "family": "weather"},
    {"kind": "read", "family": None, "quote": "direct-sunlight"},
    {"kind": "observed", "family": None},
    {"kind": "inferred", "family": "sun"},
    {"kind": "detector", "family": "weather"},
    {"kind": "detector", "family": "shadows"},
]


@pytest.mark.parametrize("fields", KIND_FIELDS)
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_the_tag_ignores_kind_direction_family_origin_and_why(
    night: RunDir, fields: dict[str, Any], direction: str
) -> None:
    for origin, why in (("subject", WHY), ("agent", "Something else entirely.")):
        for strength in (1.0, 2.0):
            found = tags(night, direction=direction, origin=origin, why=why,
                         strength=strength, **fields)  # fmt: skip
            assert found == {C.CONTEXT_CONTRA}


# --- The verdict note -----------------------------------------------------------------------------


def test_the_note_is_cleaned_and_bounded(night: RunDir) -> None:
    result = result_of(night)
    crop = "crops/" + "a​" * 200 + ".png"
    doc = {"schema": SCHEMA, "result": {**result, "crop": {**result["crop"], "path": crop}}}
    time = TimeValue.model_validate(KYIV_NIGHT)
    ctx = GateContext(schema=SCHEMA, document=doc, target_object=None, pointer=DIRECT,
                      target="C1", claim_value=time)  # fmt: skip
    note = context_gates.sun_note(ctx)
    assert "​" not in note
    shown = note.split("the crop ")[1].split(" shows ")[0]
    assert len(shown) == context_gates.CROP_SHOWN_CHARS
    place = PlaceValue.model_validate(KYIV_PLACE)
    ctx = GateContext(schema=SCHEMA, document=doc, target_object=None, pointer=DIRECT,
                      target="C2", claim_value=place)  # fmt: skip
    assert context_gates.sun_note(ctx) == note


def test_a_second_sun_check_for_the_same_claims_counts_once(night: RunDir, capsys: Any) -> None:
    """Section 5: every item citing a sun record has origin `subject` in one group."""
    make_crop(night, "crops/other.png", shade=20)
    assert sun_cli(night, capsys, crop="crops/other.png")[0] == 0
    first, second = sorted(p.relative_to(night.path).as_posix()
                           for p in (night.path / "context").glob("sun-*.json"))  # fmt: skip
    add(night, file=first, strength=20.0)
    add(night, file=second, strength=20.0)
    assert add_claim(night, capsys, "source", "Posted by the photographer.") == "C4"
    current = load_board(night)
    result, found = check_board(current, night)
    report = derive_verdict(current, found, result.predicate_errors, result.run_facts)
    assert report.verdict == "OUT_OF_CONTEXT"
    assert report.confidence == "medium"  # one origin
