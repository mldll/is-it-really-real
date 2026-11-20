"""The board's rules for `irr.weather/1` and the per-schema item rule (`CONTEXT_RULE`), task
M5-01 (ADR-0026 sections 3 and 5), by acceptance criterion. The weather record is the one
`context.py weather` writes from the Valencia recording (`tests/context_fixtures.py`).
"""

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import context
import pytest
from irr_common import board_gates
from irr_common.board_check import VIOLATION_CODES, check_board
from irr_common.board_evidence import (
    DetectorRuleError,
    EvidenceSpec,
    ItemRuleError,
    add_evidence,
)
from irr_common.board_gates import (
    GateContext,
    GateTag,
    ItemView,
    all_registered_schemas,
    clear_gates_for_tests,
    declared_detector_families,
    declared_families,
    declared_origin,
    detector_only,
    item_rule_refusal,
    origin_group,
    register_gate,
    register_item_rule,
    registered_schemas,
)
from irr_common.board_model import Evidence
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.gates import context as weather_gates
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.context_fixtures import (
    MADRID_PLACE,
    MADRID_TIME,
    RECORDINGS,
    add_claim,
    make_run,
    record_path,
    run_cli,
    weather_cli,
)

SCHEMA = "irr.weather/1"
TEST_SCHEMA = "irr.test/1"
WHY = "The archive gives no rain for the claimed day."


@pytest.fixture(autouse=True)
def clean() -> Iterator[None]:
    clear_gates_for_tests()
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> RunDir:
    """A run with C1 (time), C2 (place), C3 (event) and the Valencia weather record."""
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(RECORDINGS))
    run = make_run(tmp_path, capsys)
    code, _, err = weather_cli(run, capsys, "--offline")
    assert code == 0, err
    return run


def spec(run: RunDir, **fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "contradicts", "kind": "detector", "strength": 3.0,
        "file": record_path(run), "origin": None, "family": "weather", "why": WHY,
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


def restage(run: RunDir, **changes: Any) -> None:
    """Rewrite the board's last item with `changes`, as a hand edit of `board.json` would (the
    add-time checks do not run), for what `check` reports."""
    current = load_board(run)
    last = current.evidence[-1].model_copy(update=changes)
    edited = current.model_copy(update={"evidence": [*current.evidence[:-1], last]})
    save_board(run, edited, expected_revision=current.revision)


# --- AC6: what may cite a weather record -------------------------------------------------------


@pytest.mark.parametrize("target", ["C1", "C2"])
def test_a_weather_item_contradicting_the_records_time_or_place_claim_is_accepted(
    run: RunDir, target: str
) -> None:
    item = add(run, target=target, strength=10.0)
    assert (item.kind, item.family, item.direction) == ("detector", "weather", "contradicts")
    assert item.origin == "domain:open-meteo.com"  # derived, the agent gave none
    assert (item.strength, item.strength_requested) == (3.0, 10.0)  # the detector cap
    assert item.cited_schema == SCHEMA
    assert item.gate_tags == []
    assert codes(run) == {}


def test_another_origin_than_open_meteo_is_refused(run: RunDir) -> None:
    err = refused(run, origin="service:open-meteo")
    assert "must carry origin domain:open-meteo.com" in err.message
    assert add(run, origin="domain:open-meteo.com").origin == "domain:open-meteo.com"


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"direction": "supports"}, "can only contradict a time or place claim"),
        ({"direction": "supports", "target": "C2"}, "can only contradict"),
        ({"target": "C3"}, "it says nothing about C3"),
        ({"target": "H:manipulated"}, "it says nothing about H:manipulated"),
        ({"target": "H:ai_generated", "direction": "supports"}, "can only contradict"),
        ({"pointer": "/result/summary", "direction": "supports"}, "can only contradict"),
    ],
)
def test_supporting_or_any_other_target_is_refused_as_context_rule(
    run: RunDir, fields: dict[str, Any], reason: str
) -> None:
    err = refused(run, **fields)
    assert isinstance(err, ItemRuleError)
    assert err.violation == "CONTEXT_RULE"
    assert reason in err.message
    assert int(err.code) == 2
    # The same item on a board (a hand edit) is what `check` reports.
    add(run)
    restage(run, **fields)
    assert codes(run) == {"CONTEXT_RULE": ["E1"]}


@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_target_h_authentic_is_refused_first_as_detector_target(
    run: RunDir, direction: str
) -> None:
    """M5-05 (ADR-0025 section 1): a weather item is a `detector` item, so target `H:authentic`
    is refused by the detector rule before the item rule; `check` reports both."""
    err = refused(run, target="H:authentic", direction=direction)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_TARGET"
    add(run)
    restage(run, target="H:authentic", direction=direction)
    assert codes(run) == {"CONTEXT_RULE": ["E1"], "DETECTOR_TARGET": ["E1"]}


@pytest.mark.parametrize("kind", ["computed", "read", "observed", "inferred"])
def test_any_other_kind_citing_the_record_is_refused_as_detector_only(
    run: RunDir, kind: str
) -> None:
    fields: dict[str, Any] = {"kind": kind, "strength": 2.0}
    if kind == "read":
        fields["quote"] = "Weather data by Open-Meteo.com"
    if kind == "computed":
        fields["family"] = "weather"
    err = refused(run, **fields)
    assert isinstance(err, DetectorRuleError)
    assert err.violation == "DETECTOR_ONLY"
    add(run)
    restage(
        run,
        kind=kind,
        strength=2.0,
        family="weather" if kind == "computed" else None,
        quote=fields.get("quote"),
        origin="agent" if kind in ("observed", "inferred") else "domain:open-meteo.com",
    )
    assert codes(run)["DETECTOR_ONLY"] == ["E1"]


@pytest.mark.parametrize("family", ["ela", "ai-detector:x", "watermark", "rain", "match"])
def test_only_the_weather_family_may_cite_the_record(run: RunDir, family: str) -> None:
    err = refused(run, family=family)
    assert isinstance(err, DetectorRuleError)
    assert err.violation in ("FAMILY_UNDECLARED", "DETECTOR_TARGET")


def test_the_cli_refuses_and_accepts_as_the_rules_say(run: RunDir, capsys: Any) -> None:
    base = ["evidence", "add", "--run", str(run.path), "--kind", "detector", "--family",
            "weather", "--strength", "3", "--file", record_path(run), "--why", WHY]  # fmt: skip
    code, _, err = run_cli(board, [*base, "--target", "C1", "--direction", "supports"], capsys)
    assert code == 2
    assert "can only contradict" in err
    code, _, err = run_cli(board, [*base, "--target", "C2", "--direction", "contradicts"], capsys)
    assert code == 0, err
    code, out, _ = run_cli(board, ["check", "--run", str(run.path)], capsys)
    assert code == 0
    restage(run, direction="supports")
    code, out, _ = run_cli(board, ["check", "--run", str(run.path)], capsys)
    assert code == 1
    assert "CONTEXT_RULE" in out


def test_the_record_must_be_made_for_the_claims_value(run: RunDir, capsys: Any) -> None:
    """A record whose interval or place is not the target claim's (a record of another run, or
    one edited by hand) says nothing about the claim."""
    result = json.loads((run.path / record_path(run)).read_text(encoding="utf-8"))["result"]
    other_time = {**result, "interval": {"start": "2020-01-01T00:00:00Z",
                                         "end": "2020-01-01T23:00:00Z"}}  # fmt: skip
    write_test_output(run, "context/other-time.json", other_time, schema=SCHEMA)
    err = refused(run, file="context/other-time.json")
    assert isinstance(err, ItemRuleError)
    assert "made for another value of time claim C1" in err.message
    # ADR-0028 Q11 (M6-06): the record's other claim must hold its value too
    err = refused(run, file="context/other-time.json", target="C2")
    assert isinstance(err, ItemRuleError)
    assert err.message.endswith("the record was made for another value of C1")
    other_place = {**result, "request": {**result["request"], "lat": 40.4, "lon": -3.7}}
    write_test_output(run, "context/other-place.json", other_place, schema=SCHEMA)
    err = refused(run, file="context/other-place.json", target="C2")
    assert "made for another value of place claim C2" in err.message
    # Claim IDs of the wrong kind: a record naming the event claim as its time claim.
    swapped = {**result, "claims": {"time": "C3", "place": "C1"}}
    write_test_output(run, "context/swapped.json", swapped, schema=SCHEMA)
    for target in ("C1", "C3"):
        assert isinstance(refused(run, file="context/swapped.json", target=target), ItemRuleError)
    # A place claim given only by name was never checked.
    assert add_claim(run, capsys, "place", "Taken in Valencia.", {"name": "Valencia"}) == "C4"
    named = {**result, "claims": {"time": "C1", "place": "C4"}}
    write_test_output(run, "context/named.json", named, schema=SCHEMA)
    assert isinstance(refused(run, file="context/named.json", target="C4"), ItemRuleError)


@pytest.mark.parametrize("result", [{}, {"claims": {"time": "C1", "place": "C2"}}, [1], "text"])
def test_a_record_that_does_not_validate_cannot_be_cited(run: RunDir, result: Any) -> None:
    write_test_output(run, "context/broken.json", result, schema=SCHEMA)
    err = refused(run, file="context/broken.json")
    assert isinstance(err, ItemRuleError)
    assert "not a valid irr.weather/1 record" in err.message


def test_a_copy_of_the_record_is_held_to_the_same_rule(run: RunDir) -> None:
    """The rule reads the cited bytes: an unrecorded copy at another path does not escape it."""
    data = (run.path / record_path(run)).read_bytes()
    notes = run.path / "notes"
    notes.mkdir()
    copies = {"copy.json": data, "copy.txt": data, "bom.json": b"\xef\xbb\xbf" + data,
              "bom.dat": b"\xef\xbb\xbf \n" + data}  # fmt: skip
    for name, content in copies.items():
        (notes / name).write_bytes(content)
        file = f"notes/{name}"
        for fields in ({"direction": "supports"}, {"target": "C3"}, {"target": "H:manipulated"}):
            err = refused(run, file=file, **fields)
            assert isinstance(err, ItemRuleError), (name, fields)
        assert isinstance(refused(run, file=file, kind="observed"), DetectorRuleError)
        assert add(run, file=file).cited_schema == SCHEMA
        assert codes(run) == {}
        restage(run, direction="supports")
        assert codes(run) == {"CONTEXT_RULE": [load_board(run).evidence[-1].id]}
        restage(run, direction="contradicts")


def test_a_pointer_that_cannot_be_followed_refuses_the_item(run: RunDir) -> None:
    add(run, pointer="/result/summary")
    restage(run, pointer="/result/nowhere")
    found = codes(run)
    assert found["CONTEXT_RULE"] == ["E1"]
    assert found["POINTER_UNRESOLVED"] == ["E1"]


def test_weather_weakens_a_claim_a_little_and_never_decides(run: RunDir, capsys: Any) -> None:
    """ADR-0026 section 5: cap 3, ln 5 in all, never a verdict (I1)."""
    add(run, target="C1")
    add(run, target="C1", pointer="/result/summary")  # the same record cited twice: one group
    assert add_claim(run, capsys, "time", "Taken on the snowy day.", MADRID_TIME) == "C4"
    assert add_claim(run, capsys, "place", "Taken in Madrid.", MADRID_PLACE) == "C5"
    board = load_board(run)
    score = score_targets(board)["C1"]
    assert math.isclose(score.score, -math.log(3.0), abs_tol=1e-9)
    assert len(score.groups) == 1
    result, tags = check_board(board, run)
    assert not result.violations
    assert all(not found for found in tags.values())
    report = derive_verdict(board, tags)
    assert report.verdict == "UNVERIFIED"
    assert report.deciding_gates == []


# --- AC7, AC9: declarations --------------------------------------------------------------------


def test_the_weather_schema_registers_no_predicate_and_gives_no_tag(run: RunDir) -> None:
    assert SCHEMA not in registered_schemas()
    assert SCHEMA in all_registered_schemas()
    item = add(run)
    assert board_gates.compute_gate_tags(item, run, load_board(run)) == frozenset()
    # Whatever the claim, the record never gives CONTEXT_CONTRA (that is the sun check's, M5-04).
    for target in ("C1", "C2"):
        probe = item.model_copy(update={"target": target})
        assert board_gates.evaluate_gates(probe, run, load_board(run)).tags == frozenset()


def test_the_weather_schema_declares_its_origin_group_and_families() -> None:
    assert declared_origin(SCHEMA) == "domain:open-meteo.com"
    assert origin_group(SCHEMA) == SCHEMA
    assert declared_families(SCHEMA) == frozenset()
    assert declared_detector_families(SCHEMA) == frozenset({"weather"})
    assert detector_only(SCHEMA)
    assert weather_gates.SCHEMA == SCHEMA
    assert context.SCHEMA == SCHEMA  # the repository test scans the scripts for this literal
    assert "CONTEXT_RULE" in VIOLATION_CODES


# --- the item-rule hook --------------------------------------------------------------------------


def one_tag(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset({GateTag.NEAR_DUP})


def test_an_item_rule_sees_the_item_the_context_and_the_tags(run: RunDir) -> None:
    seen: list[tuple[ItemView, GateContext, frozenset[GateTag]]] = []

    def rule(item: ItemView, ctx: GateContext, tags: frozenset[GateTag]) -> str | None:
        seen.append((item, ctx, tags))
        return None if item.direction == "supports" else "only support is allowed here"

    register_gate(TEST_SCHEMA, one_tag)
    register_item_rule(TEST_SCHEMA, rule)
    write_test_output(run, "out/a.json", {"rows": [{"n": 1}]})
    item = add(run, file="out/a.json", kind="computed", family="match", target="C1",
               direction="supports", origin="subject", pointer="/result/rows/0")  # fmt: skip
    view, ctx, tags = seen[-1]
    claims = {c.id: c.value for c in load_board(run).claims}
    assert view == ItemView(kind="computed", family="match", target="C1", direction="supports",
                            pointer="/result/rows/0", claims=claims)  # fmt: skip
    assert (ctx.schema, ctx.pointer, ctx.target) == (TEST_SCHEMA, "/result/rows/0", "C1")
    assert dict(ctx.target_object) == {"n": 1}
    assert ctx.claim_value == load_board(run).claims[0].value
    assert tags == frozenset({GateTag.NEAR_DUP})
    assert item.gate_tags == [GateTag.NEAR_DUP]
    err = refused(run, file="out/a.json", kind="computed", family="match", origin="subject")
    assert isinstance(err, ItemRuleError)
    assert "only support is allowed here" in err.message
    assert codes(run) == {}
    register_item_rule(TEST_SCHEMA, lambda item, ctx, tags: "no longer allowed")
    assert codes(run) == {"CONTEXT_RULE": ["E1"]}


@pytest.mark.parametrize(
    "broken",
    [
        lambda item, ctx, tags: 1 / 0,
        lambda item, ctx, tags: True,
        lambda item, ctx, tags: "",
        lambda item, ctx, tags: ["refused"],
    ],
    ids=["raises", "bool", "empty", "list"],
)
def test_a_failing_item_rule_refuses_the_item(run: RunDir, broken: Any) -> None:
    register_item_rule(TEST_SCHEMA, broken)
    write_test_output(run, "out/a.json", {})
    err = refused(run, file="out/a.json", origin="subject", family="pixel-stats")  # Q12
    assert isinstance(err, ItemRuleError)
    assert "the item is refused" in err.message


def test_item_rules_apply_only_to_envelopes_of_their_schema(run: RunDir) -> None:
    register_item_rule(TEST_SCHEMA, lambda item, ctx, tags: "never")
    write_test_output(run, "out/b.json", {}, schema="irr.test/2")
    # M5-05 (ADR-0025 amendment A1): without an item rule a detector item targets a hypothesis.
    assert add(run, file="out/b.json", origin="subject", family="pixel-stats",
               target="H:manipulated").id == "E1"  # fmt: skip
    plain = run.path / "notes" / "n.png"
    plain.parent.mkdir()
    plain.write_bytes(b"\x89PNG")
    item = add(run, file="notes/n.png", origin="agent", family="pixel-stats",
               target="H:manipulated")  # fmt: skip
    assert item_rule_refusal(b"not json", item, load_board(run), frozenset()) is None
    with pytest.raises(ValueError, match="invalid schema"):
        register_item_rule("weather", lambda item, ctx, tags: None)
    clear_gates_for_tests()
    assert TEST_SCHEMA not in all_registered_schemas()
