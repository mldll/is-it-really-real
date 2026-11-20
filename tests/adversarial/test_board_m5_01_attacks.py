"""Adversarial tests for task M5-01 (ADR-0026 sections 3 and 5; EVIDENCE-RULES sections 3, 4, 5
and 9): the weather record `irr.weather/1` and the per-schema item rule (`CONTEXT_RULE`).

Each test is an attack on the rule that a weather record can only be cited by a `detector` item
of family `weather` that contradicts the time or place claim the record was made for, at add
time and in `check`, and that the hook weakens no other rule.

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; every other test is an attack that failed ("Holds").

The weather record is the one `context.py weather` writes from the Valencia recording
(`tests/context_fixtures.py`); boards are built through the library API, as `board.py` does.
"""

import json
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    CitationRuleError,
    DetectorRuleError,
    EvidenceSpec,
    ItemRuleError,
    add_evidence,
    envelope_schema,
)
from irr_common.board_gates import (
    GateContext,
    GateTag,
    ItemView,
    clear_gates_for_tests,
    register_gate,
    register_item_rule,
)
from irr_common.board_model import Board, Evidence
from irr_common.board_rules import DETECTOR_AGGREGATE_CAP, derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import MAX_JSON_DEPTH
from irr_common.rundir import RunDir

from tests.conftest import write_test_output
from tests.context_fixtures import RECORDINGS, make_run, record_path, weather_cli

SCHEMA = "irr.weather/1"
TEST_SCHEMA = "irr.test/1"
PERMISSIVE = "irr.test/2"
ORIGIN = "domain:open-meteo.com"
WHY = "The archive gives no rain for the claimed day."
BOM = b"\xef\xbb\xbf"
# What the rule forbids on the record itself: supporting, a hypothesis, another claim.
FORBIDDEN: list[dict[str, Any]] = [
    {"direction": "supports"},
    {"target": "C2", "direction": "supports"},
    {"target": "H:authentic", "direction": "supports"},
    {"target": "H:manipulated", "direction": "supports"},
    {"target": "H:ai_generated", "direction": "supports"},
    {"target": "H:authentic"},
    {"target": "C3"},
]
FORBIDDEN_IDS = [
    "supports-C1", "supports-C2", "supports-authentic", "supports-manipulated",
    "supports-ai", "contradicts-authentic", "contradicts-C3",
]  # fmt: skip
OTHER_NAMES = ["notes/w.txt", "notes/w", "notes/w.json.bak", "notes/w.jsonl", "notes/.json"]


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


def held_to_the_rule(err: BadInputError, fields: dict[str, Any]) -> bool:
    """The item rule refuses the item; for target `H:authentic` the detector rule refuses it
    first (`DETECTOR_TARGET`, ADR-0025 section 1, M5-05)."""
    if fields.get("target") == "H:authentic":
        return isinstance(err, DetectorRuleError) and err.violation == "DETECTOR_TARGET"
    return isinstance(err, ItemRuleError)


def expected_codes(fields: dict[str, Any]) -> dict[str, list[str | None]]:
    """`CONTEXT_RULE` on E1, and `DETECTOR_TARGET` too for target `H:authentic` (M5-05)."""
    found: dict[str, list[str | None]] = {"CONTEXT_RULE": ["E1"]}
    if fields.get("target") == "H:authentic":
        found["DETECTOR_TARGET"] = ["E1"]
    return found


def codes(run: RunDir) -> dict[str, list[str | None]]:
    result, _ = check_board(load_board(run), run)
    found: dict[str, list[str | None]] = {}
    for issue in result.issues:
        if issue.level == "violation":
            found.setdefault(issue.code, []).append(issue.evidence_id)
    return found


def restage(run: RunDir, **changes: Any) -> None:
    """Rewrite the board's last item with `changes`, as a hand edit of `board.json` would."""
    current = load_board(run)
    last = current.evidence[-1].model_copy(update=changes)
    edited = current.model_copy(update={"evidence": [*current.evidence[:-1], last]})
    save_board(run, edited, expected_revision=current.revision)


def copy_record(run: RunDir, rel: str, prefix: bytes = b"") -> str:
    """An unrecorded copy of the run's weather record at `rel` (with `prefix` before it)."""
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(prefix + (run.path / record_path(run)).read_bytes())
    return rel


def deep_record(run: RunDir, rel: str, depth: int) -> str:
    """A copy of the weather record whose result holds one more key, an array nested `depth`
    levels: an `irr.weather/1` envelope whose result does not validate."""
    doc = json.loads((run.path / record_path(run)).read_text(encoding="utf-8"))
    doc["result"]["deep"] = "@@"
    text = json.dumps(doc).replace('"@@"', "[" * depth + "1" + "]" * depth)
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return rel


def verdict_of(board: Board, run: RunDir) -> tuple[str, str, float]:
    result, tags = check_board(board, run)
    assert not result.violations
    report = derive_verdict(
        board, tags, predicate_errors=result.predicate_errors, facts=result.run_facts
    )
    return report.verdict, report.confidence, score_targets(board)["C1"].score


# --- Attacks that succeed ------------------------------------------------------------------------


@pytest.mark.parametrize("fields", FORBIDDEN, ids=FORBIDDEN_IDS)
@pytest.mark.parametrize("name", OTHER_NAMES)
def test_a_copy_of_the_record_under_another_file_name_is_held_to_the_weather_rule(
    run: RunDir, name: str, fields: dict[str, Any]
) -> None:
    """EVIDENCE-RULES section 4: an item rule "runs on the cited bytes, so a copy of a record at
    another path, recorded or not, is held to the same rule"; section 3: `cited_schema` is read
    "under any file name". A copy without a `.json` suffix keeps the schema, the declared origin
    and the group `schema:irr.weather/1`, yet `item_rule_refusal` returns None for it, so a
    weather record supports a claim or a hypothesis and contradicts a claim it was not made for.
    """
    err = refused(run, file=copy_record(run, name), **fields)
    assert held_to_the_rule(err, fields)


@pytest.mark.parametrize("name", ["notes/w.txt", "notes/w"])
def test_check_reports_a_copy_under_another_file_name_that_supports(run: RunDir, name: str) -> None:
    """EVIDENCE-RULES section 9: "a weather record cited to support" is `CONTEXT_RULE` in
    `check`. For a copy without a `.json` suffix `check` reports nothing, so `verdict` runs on
    a board where weather supports the time claim."""
    item = add(run, file=copy_record(run, name))
    assert (item.cited_schema, item.origin) == (SCHEMA, ORIGIN)
    restage(run, direction="supports")
    assert codes(run) == {"CONTEXT_RULE": ["E1"]}


def test_the_scripts_own_record_written_without_a_json_suffix_is_held_to_the_rule(
    run: RunDir, capsys: Any
) -> None:
    """EVIDENCE-RULES section 4 (context records only contradict), with no hand-made file:
    `context.py weather --out context/weather.txt` writes a recorded `irr.weather/1` output of
    this run that the item rule never sees, so the script's own record supports the claim."""
    code, _, err = weather_cli(run, capsys, "--offline", "--out", "context/weather.txt")
    assert code == 0, err
    err_add = refused(run, file="context/weather.txt", direction="supports")
    assert isinstance(err_add, ItemRuleError)


@pytest.mark.parametrize("fields", FORBIDDEN, ids=FORBIDDEN_IDS)
def test_a_copy_of_the_record_with_a_bom_is_held_to_the_weather_rule(
    run: RunDir, fields: dict[str, Any]
) -> None:
    """EVIDENCE-RULES section 3: `cited_schema` is the schema of an envelope "with or without a
    UTF-8 BOM"; section 4: a copy is held to the same rule. `envelope_schema` strips the BOM
    and `item_rule_refusal` does not (its parse fails and it returns None), so a `.json` copy
    saved with a BOM is an `irr.weather/1` item the rule never judges."""
    err = refused(run, file=copy_record(run, "notes/bom.json", BOM), **fields)
    assert held_to_the_rule(err, fields)


def test_check_reports_a_bom_copy_that_supports(run: RunDir) -> None:
    """EVIDENCE-RULES section 9 (`CONTEXT_RULE`) for the BOM copy: `check` reports nothing."""
    item = add(run, file=copy_record(run, "notes/bom.json", BOM))
    assert (item.cited_schema, item.origin) == (SCHEMA, ORIGIN)
    restage(run, direction="supports")
    assert codes(run) == {"CONTEXT_RULE": ["E1"]}


@pytest.mark.parametrize("depth", [100, MAX_JSON_DEPTH - 2])  # the record's own two levels
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_record_nested_too_deeply_for_the_rule_is_refused(
    run: RunDir, direction: str, depth: int
) -> None:
    """EVIDENCE-RULES section 4: "a record that does not validate" is refused and "a rule that
    fails refuses the item". An `irr.weather/1` envelope whose result holds a deep array, up to
    the whole file reaching `MAX_JSON_DEPTH`, parses and keeps its schema and origin; it is
    invalid (an unknown key), so it is refused in either direction. Before M5-08 a 600-level
    array parsed and made `_gate_context` raise RecursionError (the rule failed open); since
    M5-08 such a file is no envelope on every interpreter (`MAX_JSON_DEPTH`)."""
    rel = deep_record(run, "notes/deep.json", depth)
    assert envelope_schema((run.path / rel).read_bytes(), rel) == "irr.weather/1"
    err = refused(run, file=rel, direction=direction)
    assert isinstance(err, ItemRuleError)


def test_a_record_past_the_nesting_limit_is_no_envelope(run: RunDir) -> None:
    """M5-08 (N-7): one level more and the file is no envelope, on every interpreter."""
    rel = deep_record(run, "notes/deep.json", MAX_JSON_DEPTH - 1)
    assert envelope_schema((run.path / rel).read_bytes(), rel) is None


# --- Attacks that failed -------------------------------------------------------------------------


@pytest.mark.parametrize("pointer", ["", "/result", "/result/summary", "/params", "/inputs/0"])
@pytest.mark.parametrize("fields", FORBIDDEN[:3], ids=FORBIDDEN_IDS[:3])
def test_a_pointer_into_the_record_does_not_escape_the_rule(
    run: RunDir, pointer: str, fields: dict[str, Any]
) -> None:
    """Holds. Section 4: the rule judges the record whatever object the item points at."""
    assert held_to_the_rule(refused(run, pointer=pointer, **fields), fields)
    add(run, pointer=pointer)
    restage(run, **fields)
    assert codes(run) == expected_codes(fields)


def test_a_hand_edited_pointer_that_no_longer_resolves_is_still_a_violation(run: RunDir) -> None:
    """Holds. The rule is skipped for a pointer that does not resolve, which `check` reports on
    its own, so the board still has a violation and `verdict` refuses."""
    add(run)
    restage(run, direction="supports", pointer="/result/nowhere")
    assert "POINTER_UNRESOLVED" in codes(run)


@pytest.mark.parametrize("kind", ["computed", "read", "observed", "inferred"])
@pytest.mark.parametrize("name", ["notes/w.txt", "notes/w.json", "notes/bom.json"])
def test_no_copy_of_the_record_can_be_cited_as_another_kind(
    run: RunDir, name: str, kind: str
) -> None:
    """Holds. Section 5 (`DETECTOR_ONLY`, I16): the schema is read from the bytes, so a copy
    under any name, with or without a BOM, is detector-only; no weather item is a gate item."""
    rel = copy_record(run, name, BOM if "bom" in name else b"")
    fields: dict[str, Any] = {"kind": kind, "strength": 2.0}
    if kind == "read" and not name.endswith(".txt"):
        fields["quote"] = "Weather data by Open-Meteo.com"
    if kind == "computed":
        fields["family"] = "weather"
    err = refused(run, file=rel, **fields)
    if kind == "read" and name.endswith(".txt"):
        assert "quote" in err.message  # refused before the file is read: no quote given
    else:
        assert isinstance(err, DetectorRuleError)
        assert err.violation == "DETECTOR_ONLY"


@pytest.mark.parametrize("name", ["notes/w.txt", "notes/w.json", "notes/bom.json"])
@pytest.mark.parametrize("origin", ["service:open-meteo", "domain:example.org", "agent"])
def test_no_copy_of_the_record_takes_another_origin(run: RunDir, name: str, origin: str) -> None:
    """Holds. Section 5 (declared origin): a copy cannot pose as a second source."""
    rel = copy_record(run, name, BOM if "bom" in name else b"")
    assert (
        "must carry origin domain:open-meteo.com" in refused(run, file=rel, origin=origin).message
    )


def test_a_record_of_another_run_is_held_to_the_rule(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    """Holds. Section 4: the rule runs on envelopes of any run."""
    (tmp_path / "other").mkdir()
    other = make_run(tmp_path / "other", capsys, name="20260101T000000Z-0000000b")
    assert weather_cli(other, capsys, "--offline")[0] == 0
    target = run.path / "notes" / "other-run.json"
    target.parent.mkdir()
    target.write_bytes((other.path / record_path(other)).read_bytes())
    for fields in FORBIDDEN:
        assert held_to_the_rule(refused(run, file="notes/other-run.json", **fields), fields)


def test_weather_items_of_one_target_count_once_and_stay_under_the_detector_cap(
    run: RunDir,
) -> None:
    """Holds. Sections 4 and 5, I1, I3: the record, a pointer into it, an unrecorded copy and
    an edited record (other bytes) are one group; with other detector items the target loses
    at most ln 5, and the verdict is `UNVERIFIED`."""
    add(run)
    add(run, pointer="/result/summary")
    add(run, file=copy_record(run, "notes/copy.json"))
    doc = json.loads((run.path / record_path(run)).read_text(encoding="utf-8"))
    doc["result"]["radius_note"] = "another record"
    write_test_output(run, "context/second.json", doc["result"], schema=SCHEMA)
    add(run, file="context/second.json")
    score = score_targets(load_board(run))["C1"]
    assert len(score.groups) == 1
    assert math.isclose(score.score, -math.log(3.0), abs_tol=1e-9)
    # M5-05 (ADR-0025 amendment A1): other detector items reach a claim only through a schema
    # with an item rule; a permissive stand-in rule lets them, to test the cap.
    shot = permissive_detector_file(run, "notes/shot.json")
    # M6-06 (ADR-0028 Q12): `weather` is a bound family, refused on any other file.
    with pytest.raises(CitationRuleError) as caught:
        add(run, file=shot, family="weather", origin="service:other")
    assert caught.value.violation == "FAMILY_UNDECLARED"
    for family in ("shadows", "clouds"):  # ai-detector:x only supports H:ai_generated
        add(run, file=shot, family=family, origin="service:other")
    board = load_board(run)
    assert score_targets(board)["C1"].score >= -DETECTOR_AGGREGATE_CAP - 1e-9
    assert verdict_of(board, run)[:2] == ("UNVERIFIED", "none")


def permissive_detector_file(run: RunDir, rel: str) -> str:
    """An `irr.test/2` envelope whose stand-in item rule accepts every item: since ADR-0025
    amendment A1 a `detector` item reaches a claim only through a schema with an item rule."""
    register_item_rule(PERMISSIVE, lambda item, ctx, tags: None)
    write_test_output(run, rel, {}, schema=PERMISSIVE)
    return rel


def earlier_copy(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset({GateTag.EARLIER_COPY})


@pytest.mark.parametrize("gate_strength", [2.0, 4.0, 20.0])
def test_a_weather_item_moves_a_verdict_no_further_than_any_detector_item(
    run: RunDir, gate_strength: float
) -> None:
    """Holds. Sections 8.0, 8.2 and 8.4: next to a contradicting gate item with `EARLIER_COPY`,
    the weather item gives the verdict, confidence and score a plain `detector` item of
    strength 3 with the same origin gives; it is neither a gate item nor a second origin."""
    register_gate(TEST_SCHEMA, earlier_copy)
    write_test_output(run, "out/a.json", {})
    add(run, file="out/a.json", kind="computed", family="match", origin="domain:example.org",
        strength=gate_strength)  # fmt: skip
    shot = permissive_detector_file(run, "notes/shot.json")  # M5-05: see the helper
    base = load_board(run)
    with_weather, _ = add_evidence(base, run, spec(run))
    with_plain, _ = add_evidence(base, run, spec(run, file=shot, origin=ORIGIN, family="shadows"))
    assert verdict_of(with_weather, run) == verdict_of(with_plain, run)
    assert verdict_of(with_weather, run)[1] != "high"  # one origin among the gate items


def test_typed_gate_tags_on_a_weather_item_are_gates_changed(run: RunDir) -> None:
    """Holds. Section 9 (`GATES_CHANGED`), I7: the record gives no tag, so a tag written into
    `board.json` is a violation, also with the kind edited to `computed`."""
    add(run)
    restage(run, gate_tags=[GateTag.CONTEXT_CONTRA])
    assert codes(run) == {"GATES_CHANGED": ["E1"]}
    restage(run, kind="computed", strength=20.0)
    found = codes(run)
    assert {"GATES_CHANGED", "DETECTOR_ONLY"} <= set(found)


def failing(ctx: GateContext) -> frozenset[GateTag]:
    raise RuntimeError("boom")


def test_an_item_rule_does_not_hide_a_predicate_error(run: RunDir) -> None:
    """Holds. I12 (8.3 step 0): with a failing predicate and an accepting item rule on one
    schema the item keeps its predicate error and the verdict is `UNVERIFIED`; the rule sees no
    tags."""
    seen: list[frozenset[GateTag]] = []

    def rule(item: ItemView, ctx: GateContext, tags: frozenset[GateTag]) -> str | None:
        seen.append(tags)
        return None

    register_gate(TEST_SCHEMA, failing)
    register_item_rule(TEST_SCHEMA, rule)
    write_test_output(run, "out/a.json", {})
    item = add(run, file="out/a.json", kind="computed", family="match", origin="domain:example.org",
               strength=20.0)  # fmt: skip
    assert item.predicate_error_at_add
    assert seen == [frozenset()]
    board = load_board(run)
    result, tags = check_board(board, run)
    assert not result.violations
    assert result.predicate_errors == frozenset({"E1"})
    report = derive_verdict(board, tags, predicate_errors=result.predicate_errors)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")


def test_an_item_rule_cannot_change_what_the_predicate_or_the_board_sees(run: RunDir) -> None:
    """Holds. I9: the rule gets read-only views; an attempt to edit the document or the item
    raises, which refuses the item."""

    def rule(item: ItemView, ctx: GateContext, tags: frozenset[GateTag]) -> str | None:
        ctx.document["result"]["tags"] = ["C2PA_CAPTURE"]
        return None

    register_item_rule(TEST_SCHEMA, rule)
    write_test_output(run, "out/a.json", {})
    err = refused(run, file="out/a.json", origin="subject", family="pixel-stats")
    assert isinstance(err, ItemRuleError)
