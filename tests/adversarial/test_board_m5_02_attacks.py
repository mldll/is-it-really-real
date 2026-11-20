"""Adversarial tests for task M5-02 (ADR-0026 sections 1 to 4; EVIDENCE-RULES sections 3, 4, 5
and 9, invariants I13 and I19): the sun record `irr.context/1` and its item rule (`sun_rule`).

Each test is an attack on the rule that a sun record can only be cited by a `computed` item of
family `sun` that contradicts the time or place claim the record names (the claim's value still
being the recorded one), at a rule of the record with a mismatch, that such an item gives no
gate tag and decides nothing before M5-04 (since M5-04 it carries `CONTEXT_CONTRA`, recomputed
from the record's claim values; the tests that pinned "no tag" now pin the tag), and that
`context.py sun` writes no mismatch the sun does not give.

The docstring of each test names the rule. A failing test is an attack the rules forbid but the
code allows; every other test is an attack that failed ("Holds").

The record is the one `context.py sun` writes for Kyiv at 23:30 local with `direct-sunlight`
and `night-sky` (`tests/context_fixtures.py`): rule 0 holds a mismatch, rule 1 does not. Boards
are built through the library API, as `board.py` does.
"""

import json
import math
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board as board_cli
import pytest
from irr_common.board_check import check_board
from irr_common.board_evidence import (
    CitationRuleError,
    ComputedSourceError,
    EvidenceSpec,
    ItemRuleError,
    OriginRuleError,
    add_evidence,
    envelope_schema,
)
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
)
from irr_common.board_model import KIND_CAPS, Board, Evidence
from irr_common.board_rules import derive_verdict, score_targets
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError
from irr_common.envelope import MAX_JSON_DEPTH
from irr_common.hashing import sha256_file
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.conftest import write_test_output
from tests.context_fixtures import (
    CROP,
    KYIV_MORNING,
    KYIV_NIGHT,
    KYIV_PLACE,
    make_crop,
    make_run,
    run_cli,
    sun_cli,
)

SCHEMA = "irr.context/1"
TEST_SCHEMA = "irr.test/1"
WHY = "The sun was 15 degrees below the horizon; the crop shows hard shadows."
MISMATCH = "/result/rules/0"  # direct-sunlight at night
NO_MISMATCH = "/result/rules/1"  # night-sky at night
BOM = b"\xef\xbb\xbf"
# What the rule forbids on the record itself, whatever the kind.
FORBIDDEN: list[dict[str, Any]] = [
    {"direction": "supports"},
    {"target": "C2", "direction": "supports"},
    {"target": "H:authentic", "direction": "supports"},
    {"target": "H:manipulated", "direction": "supports"},
    {"target": "H:ai_generated", "direction": "supports"},
    {"target": "H:authentic"},
    {"target": "C3"},
    {"pointer": NO_MISMATCH},
    {"pointer": None},
]
FORBIDDEN_IDS = [
    "supports-C1", "supports-C2", "supports-authentic", "supports-manipulated", "supports-ai",
    "contradicts-authentic", "contradicts-C3", "no-mismatch", "no-pointer",
]  # fmt: skip
OTHER_NAMES = ["notes/s.txt", "notes/s", "notes/s.json.bak", "notes/s.jsonl", "notes/.json"]
COPY_NAMES = ["notes/s.json", "notes/bom.json", "notes/s.txt", "notes/bom.txt", "notes/s"]
OTHER_KINDS = ["read", "observed", "inferred", "detector"]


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


def records(run: RunDir) -> list[str]:
    found = sorted((run.path / "context").glob("sun-*.json"))
    return [path.relative_to(run.path).as_posix() for path in found]


def record(run: RunDir) -> str:
    """The run-relative path of the fixture's sun record (the first one written)."""
    marker = run.path / ".first-record"
    if not marker.exists():
        (only,) = records(run)
        marker.write_text(only, encoding="utf-8")
    return marker.read_text(encoding="utf-8")


def spec(run: RunDir, **fields: Any) -> EvidenceSpec:
    values: dict[str, Any] = {
        "target": "C1", "direction": "contradicts", "kind": "computed", "strength": 8.0,
        "file": None, "origin": None, "family": "sun", "why": WHY, "pointer": MISMATCH,
    }  # fmt: skip
    values.update(fields)
    if values["file"] is None:
        values["file"] = record(run)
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
    """Rewrite the board's last item with `changes`, as a hand edit of `board.json` would."""
    current = load_board(run)
    last = current.evidence[-1].model_copy(update=changes)
    edited = current.model_copy(update={"evidence": [*current.evidence[:-1], last]})
    save_board(run, edited, expected_revision=current.revision)


def restage_file(run: RunDir, rel: str, **changes: Any) -> None:
    """Point the board's last item at `rel` (with its present sha256), as a hand edit would."""
    restage(run, file=rel, file_sha256=sha256_file(run.path / rel), **changes)


def edit_claim(run: RunDir, claim_id: str, value: dict[str, Any]) -> None:
    """Change a claim's value in `board.json` by hand (the CLI has no command for it)."""
    path = run.path / "board.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    (claim,) = [c for c in doc["result"]["claims"] if c["id"] == claim_id]
    claim["value"] = value
    path.write_text(json.dumps(doc), encoding="utf-8")
    load_board(run)  # still a board


def envelope_of(run: RunDir) -> dict[str, Any]:
    doc: dict[str, Any] = json.loads((run.path / record(run)).read_text(encoding="utf-8"))
    return doc


def copy_record(run: RunDir, rel: str, prefix: bytes = b"") -> str:
    """An unrecorded copy of the run's sun record at `rel` (with `prefix` before it)."""
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(prefix + (run.path / record(run)).read_bytes())
    return rel


def copy_named(run: RunDir, rel: str) -> str:
    return copy_record(run, rel, BOM if "bom" in rel else b"")


def kind_fields(kind: str, rel: str) -> dict[str, Any]:
    """The fields an item of `kind` citing `rel` needs to get as far as the item rule."""
    fields: dict[str, Any] = {"kind": kind, "strength": 2.0}
    if kind == "read":
        fields["quote"] = "direct-sunlight"
    if kind == "detector":
        fields["family"] = "shadows"
    if Path(rel).suffix != ".json":
        fields["pointer"] = None  # a pointer is only for .json files
    return fields


def deep_record(run: RunDir, rel: str, depth: int, where: str) -> str:
    """A copy of the sun record with an array nested `depth` levels, in a new key of the
    result (`result`: the record does not validate) or in `params` (`params`)."""
    doc = envelope_of(run)
    if where == "result":
        doc["result"]["deep"] = "@@"
    else:
        doc["params"]["deep"] = "@@"
    text = json.dumps(doc).replace('"@@"', "[" * depth + "1" + "]" * depth)
    path = run.path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return rel


def report_of(board: Board, run: RunDir) -> Any:
    result, tags = check_board(board, run)
    assert not result.violations, result.violations
    return derive_verdict(
        board, tags, predicate_errors=result.predicate_errors, facts=result.run_facts
    )


def sun_rules(run: RunDir, capsys: Any, *extra: str, shows: tuple[str, ...]) -> dict[str, Any]:
    """Run `context.py sun` into a scratch record and return its result."""
    code, _, err = sun_cli(run, capsys, "--out", "scratch/sun.json", *extra, shows=shows)
    assert code == 0, err
    doc = json.loads((run.path / "scratch" / "sun.json").read_text(encoding="utf-8"))
    result: dict[str, Any] = doc["result"]
    return result


def mismatches(result: dict[str, Any]) -> dict[str, bool]:
    return {rule["rule"]: rule["mismatch"] for rule in result["rules"]}


# --- Copies of the record: another name, a BOM, another run ---------------------------------------


@pytest.mark.parametrize("kind", ["computed", *OTHER_KINDS])
@pytest.mark.parametrize("name", [*COPY_NAMES, *OTHER_NAMES[2:]])
def test_no_copy_of_the_record_can_be_cited_at_all(run: RunDir, name: str, kind: str) -> None:
    """I19 ("under any file name"), section 4 ("a copy of a record at another path, recorded or
    not, is held to the same rule"): a copy is not a traced output, so it cannot be `computed`,
    and the item rule refuses every other kind. No item of any kind cites a copy, also when it
    is filed exactly as the rule asks of the real record."""
    rel = copy_named(run, name)
    fields = kind_fields(kind, rel) if kind != "computed" else {}
    err = refused(run, file=rel, **fields)
    if kind == "computed":
        assert isinstance(err, ComputedSourceError)
    elif kind == "read":
        assert isinstance(err, OriginRuleError | ItemRuleError) or "quote" in err.message
    elif kind == "observed":  # M6-06 (ADR-0028 Q1): an observed item cites a picture
        assert isinstance(err, CitationRuleError)
        assert err.violation == "OBSERVED_NOT_PICTURE"
    elif kind == "inferred" and "bom" not in name:
        assert isinstance(err, ItemRuleError)  # a BOM copy already fails its pointer


@pytest.mark.parametrize("fields", FORBIDDEN[:7], ids=FORBIDDEN_IDS[:7])
@pytest.mark.parametrize("kind", ["observed", "inferred", "detector"])
@pytest.mark.parametrize("name", COPY_NAMES)
def test_a_copy_never_supports_or_takes_another_target(
    run: RunDir, name: str, kind: str, fields: dict[str, Any]
) -> None:
    """I19: "it never supports, never targets a hypothesis or another claim", under any file
    name, with or without a BOM, as any kind."""
    rel = copy_named(run, name)
    refused(run, file=rel, **{**kind_fields(kind, rel), **fields})


@pytest.mark.parametrize("fields", [{}, *FORBIDDEN[:7]], ids=["as-allowed", *FORBIDDEN_IDS[:7]])
@pytest.mark.parametrize("name", COPY_NAMES)
def test_check_reports_an_item_moved_to_a_copy(
    run: RunDir, name: str, fields: dict[str, Any]
) -> None:
    """Section 9: on a hand-edited board, an item citing a copy of the record is a violation:
    `CONTEXT_RULE` when it is filed otherwise than the rule allows, and at least the
    `computed` source rules when it is filed as allowed (a copy is not a traced output)."""
    rel = copy_named(run, name)
    add(run)
    pointer = MISMATCH if Path(rel).suffix == ".json" else None
    restage_file(run, rel, pointer=pointer, **fields)
    found = codes(run)
    assert found, "an item citing a copy passed check"
    if fields or pointer is None:
        assert found.get("CONTEXT_RULE") == ["E1"]
    else:
        assert {"OUTPUT_UNTRACED", "COMPUTED_NOT_OUTPUT"} & set(found)


@pytest.mark.parametrize("kind", ["observed", "inferred", "detector"])
@pytest.mark.parametrize("name", COPY_NAMES)
def test_check_reports_another_kind_citing_a_copy(run: RunDir, name: str, kind: str) -> None:
    """I19: never `read`, `observed`, `inferred` or `detector` evidence, by `check` too."""
    rel = copy_named(run, name)
    add(run)
    restage_file(
        run, rel, kind=kind, strength=2.0, pointer=None,
        family="shadows" if kind == "detector" else None,
        origin="agent" if kind != "detector" else "subject",
    )  # fmt: skip
    assert codes(run).get("CONTEXT_RULE") == ["E1"]


@pytest.mark.parametrize("out", ["context/sun.txt", "context/sun", "context/sun.json.bak"])
@pytest.mark.parametrize("kind", ["computed", *OTHER_KINDS])
def test_the_scripts_own_record_without_a_json_suffix_is_held_to_the_rule(
    run: RunDir, capsys: Any, out: str, kind: str
) -> None:
    """I19 with no hand-made file: `context.py sun --out <no .json>` writes a recorded
    `irr.context/1` output of this run. It cannot be `computed` (not a `.json` envelope) and
    the item rule refuses every other kind, so the record is not citable under that name."""
    code, _, err = sun_cli(run, capsys, "--out", out, shows=("direct-sunlight", "night-sky"))
    assert code == 0, err
    fields = kind_fields(kind, out) if kind != "computed" else {"pointer": None}
    refused(run, file=out, **fields)
    for forbidden in FORBIDDEN[:7]:
        refused(run, file=out, **{**fields, **forbidden})


def test_the_scripts_own_record_under_an_upper_case_suffix_is_the_same_record(
    run: RunDir, capsys: Any
) -> None:
    """Holds. Sections 4 and 5: a recorded record at `sun.JSON` is cited like any other (same
    rule, same group); nothing forbidden gets through it."""
    out = "context/sun.JSON"
    code, _, err = sun_cli(run, capsys, "--out", out, shows=("direct-sunlight", "night-sky"))
    assert code == 0, err
    for forbidden in FORBIDDEN:
        assert isinstance(refused(run, file=out, **forbidden), ItemRuleError)
    add(run)
    add(run, file=out)
    assert codes(run) == {}
    assert len(score_targets(load_board(run))["C1"].groups) == 1


def test_a_record_of_another_run_is_held_to_the_rule(
    run: RunDir, tmp_path: Path, capsys: Any
) -> None:
    """I19 ("of any run"): a record another run wrote, copied into this run, is not a traced
    output here and no other kind may cite it."""
    (tmp_path / "other").mkdir()
    other = make_run(
        tmp_path / "other", capsys, KYIV_NIGHT, KYIV_PLACE, name="20260101T000000Z-0000000b"
    )
    make_crop(other)
    assert sun_cli(other, capsys, shows=("direct-sunlight", "night-sky"))[0] == 0
    (theirs,) = sorted((other.path / "context").glob("sun-*.json"))
    target = run.path / "context" / "other-run.json"
    target.write_bytes(theirs.read_bytes())
    rel = "context/other-run.json"
    err = refused(run, file=rel)
    assert isinstance(err, ComputedSourceError)
    assert err.violation == "OUTPUT_UNTRACED"
    for kind in ("observed", "inferred", "detector"):
        assert isinstance(
            refused(run, file=rel, **kind_fields(kind, rel)), ItemRuleError | BadInputError
        )
        for forbidden in FORBIDDEN[:7]:
            refused(run, file=rel, **{**kind_fields(kind, rel), **forbidden})
    # The same envelope recorded in this run's ledger keeps the other run's ID.
    doc = json.loads(theirs.read_text(encoding="utf-8"))
    write_test_output(run, "context/relabelled.json", doc["result"], schema=SCHEMA,
                      run_id=other.run_id)  # fmt: skip
    err = refused(run, file="context/relabelled.json")
    assert isinstance(err, ComputedSourceError)
    add(run)
    restage_file(run, rel)
    assert "OUTPUT_UNTRACED" in codes(run)


def test_a_symlink_or_hard_link_to_the_record_is_not_cited(run: RunDir) -> None:
    """Holds. Section 4 (file rules): a link to the record is refused before any rule."""
    (run.path / "notes").mkdir()
    (run.path / "notes" / "sym.json").symlink_to(run.path / record(run))
    refused(run, file="notes/sym.json")
    refused(run, file="notes/sym.json", direction="supports", kind="observed", strength=2.0)
    os.link(run.path / record(run), run.path / "notes" / "hard.json")
    refused(run, file="notes/hard.json", direction="supports", kind="observed", strength=2.0)


# --- Hand-written records and records that do not validate ---------------------------------------


def test_a_hand_written_envelope_without_a_ledger_line_is_not_computed(run: RunDir) -> None:
    """Section 4 (traced output): an `irr.context/1` envelope typed by hand, valid and with a
    mismatch, in the script's own directory, is not a measurement."""
    doc = envelope_of(run)
    doc["result"]["shadow_azimuth_deg"] = 12.0  # other bytes than the recorded record
    path = run.path / "context" / "sun-00000000.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    err = refused(run, file="context/sun-00000000.json")
    assert isinstance(err, ComputedSourceError)
    assert err.violation == "OUTPUT_UNTRACED"
    for kind in ("observed", "inferred", "detector"):
        refused(run, file="context/sun-00000000.json", **kind_fields(kind, "x.json"))


def test_an_edited_record_is_a_changed_file(run: RunDir) -> None:
    """Section 9 (`FILE_CHANGED`): the cited record edited after the citation (night-sky
    dropped, so the remaining rule still validates) is reported; its tags and rule are moot."""
    add(run)
    doc = envelope_of(run)
    doc["result"]["shadow_azimuth_deg"] = 12.0
    (run.path / record(run)).write_text(json.dumps(doc), encoding="utf-8")
    assert codes(run) == {"FILE_CHANGED": ["E1"]}
    # and re-citing the edited bytes is not a traced output
    assert isinstance(refused(run), ComputedSourceError)


def test_a_recorded_record_that_does_not_trace_to_the_subject_is_refused(run: RunDir) -> None:
    """Section 4: a recorded `irr.context/1` output whose inputs name no subject file (only
    the crop) is not a traced output."""
    doc = envelope_of(run)
    write_test_output(run, "context/untraced.json", doc["result"], schema=SCHEMA, inputs=[])
    err = refused(run, file="context/untraced.json")
    assert isinstance(err, ComputedSourceError)
    assert err.violation == "OUTPUT_UNTRACED"


def invalid_results(result: dict[str, Any]) -> dict[str, Any]:
    """Results that must not validate as `irr.context/1`, each still holding rule 0."""
    rule0, rule1 = result["rules"]
    elevation = result["elevation"]
    day = {**elevation, "min_deg": 40.0, "max_deg": 55.0}
    return {
        "mismatch-flipped-on": {**result, "rules": [rule0, {**rule1, "mismatch": True}]},
        "mismatch-without-numbers": {
            **result, "elevation": day,
            "rules": [{**rule0, "extreme_deg": 55.0}, {**rule1, "extreme_deg": 40.0}],
        },
        "extreme-not-the-stored-one": {**result, "rules": [{**rule0, "extreme_deg": -80.0}, rule1]},
        "threshold-moved": {
            **result, "elevation": {**elevation, "max_deg": 30.0, "min_deg": -15.2},
            "rules": [{**rule0, "threshold_deg": 45.0, "extreme_deg": 30.0}, rule1],
        },
        "rule-for-an-observation-not-given": {**result, "observations": ["night-sky"]},
        "rule-of-a-recorded-only-word": {
            **result, "observations": ["direct-sunlight", "night-sky", "wet-ground"],
            "rules": [rule0, rule1, {**rule0, "rule": "wet-ground", "observation": "wet-ground"}],
        },
        "rule-twice": {**result, "rules": [rule0, rule0]},
        "rules-reordered": {**result, "rules": [rule1, rule0]},
        "min-above-max": {**result, "elevation": {**elevation, "min_deg": 5.0}},
        "elevation-out-of-range": {
            **result, "elevation": {**elevation, "max_deg": -120.0, "min_deg": -130.0},
            "rules": [{**rule0, "extreme_deg": -120.0}, {**rule1, "extreme_deg": -130.0}],
        },
        "interval-not-the-claim-value": {
            **result, "interval": {**result["interval"], "start": "2025-07-15T09:00:00Z",
                                   "end": "2025-07-15T09:00:00Z"},
        },
        "place-not-the-claim-value": {**result, "place": {**result["place"], "lat": 10.0}},
        "unknown-key": {**result, "note": "trust me"},
        "check-renamed": {**result, "check": "weather"},
        "observations-unsorted": {**result, "observations": ["night-sky", "direct-sunlight"]},
        "claims-a-hypothesis": {**result, "claims": {"time": "H:authentic", "place": "C2"}},
        "no-claim-values": {k: v for k, v in result.items() if k != "claim_values"},
        "rules-an-object": {**result, "rules": {"0": rule0}},
    }  # fmt: skip


INVALID_IDS = sorted(invalid_results({"rules": [{}, {}], "elevation": {}, "interval": {},
                                      "place": {}}))  # fmt: skip


@pytest.mark.parametrize("name", INVALID_IDS)
def test_a_recorded_record_that_does_not_validate_cannot_be_cited(run: RunDir, name: str) -> None:
    """Section 4: "the record validates (its rules are the ones its stored observations and
    extremes give)"; a record that does not is refused at add time and reported by `check`,
    also when it is a recorded output that traces to the subject (a forged ledger line)."""
    content = invalid_results(envelope_of(run)["result"])[name]
    rel = f"context/invalid-{name}.json"
    write_test_output(run, rel, content, schema=SCHEMA)
    for target in ("C1", "C2"):
        err = refused(run, file=rel, target=target)
        if name != "rules-an-object":  # there the pointer does not resolve, an earlier refusal
            assert isinstance(err, ItemRuleError), err.message
    add(run)
    restage_file(run, rel)
    assert "CONTEXT_RULE" in codes(run)


@pytest.mark.parametrize("depth", [100, MAX_JSON_DEPTH - 2])  # the record's own two levels
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_a_record_nested_too_deeply_for_the_rule_is_refused(
    run: RunDir, direction: str, depth: int
) -> None:
    """Section 4: "a rule that fails ... refuses the item". An `irr.context/1` envelope with an
    array nested deeply in its result (an unknown key: it does not validate) is not citable as
    any kind, in either direction, whether the nesting breaks the pointer walk, the read-only
    view or the model; nor does it pass `check` on a hand-edited board. Past `MAX_JSON_DEPTH`
    the file is no envelope on every interpreter (M5-08): that case is
    test_a_file_that_is_no_envelope_is_never_a_sun_record's."""
    rel = deep_record(run, "notes/deep.json", depth, "result")
    assert envelope_schema((run.path / rel).read_bytes(), rel) == SCHEMA
    for kind in ("observed", "inferred", "detector"):
        for pointer in (None, MISMATCH):
            fields = {**kind_fields(kind, rel), "pointer": pointer}
            err = refused(run, file=rel, direction=direction, **fields)  # no RecursionError
            expected = CitationRuleError if kind == "observed" else ItemRuleError  # Q1
            assert kind == "detector" or isinstance(err, expected)
    refused(run, file=rel, direction=direction)
    add(run)
    restage_file(run, rel, direction=direction)
    assert "CONTEXT_RULE" in codes(run)


@pytest.mark.parametrize(("where", "depth"), [("params", 300), ("params", 3000),
                                              ("result", MAX_JSON_DEPTH - 1), ("result", 3000),
                                              ("result", 100_000)])  # fmt: skip
def test_a_file_that_is_no_envelope_is_never_a_sun_record(
    run: RunDir, where: str, depth: int
) -> None:
    """Holds, by definition (section 3: `cited_schema` is that of an `irr` envelope). The sun
    record with an array nested 300 levels or more in `params` fails the envelope model, and one
    nested 100,000 levels is not JSON the board parses, so the board reads no schema from
    either: it is an ordinary hand-made file. It is never `computed`
    (so never a sun item, never `subject`, never in the group of the sun records) and an
    `inferred` item citing it is the agent's own note under the cap of 2, as for a text file
    with the same words (an `observed` item cites a picture, ADR-0028 Q1). Stated here so
    that a change of the envelope model's depth limit does not silently turn such a file into
    a record the rule misses."""
    rel = deep_record(run, "notes/deep.json", depth, where)
    assert envelope_schema((run.path / rel).read_bytes(), rel) is None
    refused(run, file=rel)
    for pointer in (None, MISMATCH):
        err = refused(run, file=rel, origin="subject", pointer=pointer)
        assert isinstance(err, ComputedSourceError)
        assert err.violation == "COMPUTED_NOT_OUTPUT"
    refused(run, file=rel, kind="read", quote="direct-sunlight", strength=5.0)
    err = refused(run, file=rel, kind="observed", strength=3.0, direction="supports", pointer=None)
    assert isinstance(err, CitationRuleError)
    item = add(run, file=rel, kind="inferred", strength=2.0, direction="supports", pointer=None)
    assert (item.cited_schema, item.origin, item.gate_tags) == (None, "agent", [])
    assert item.strength == KIND_CAPS["inferred"]
    assert codes(run) == {}
    report = report_of(load_board(run), run)
    assert (report.verdict, report.confidence) == ("UNVERIFIED", "none")


# --- Kinds, families, origins ---------------------------------------------------------------------


@pytest.mark.parametrize("family", ["sun", "weather", "shadows", "clouds", "ela", "watermark",
                                    "ai-detector:x", "exif", "match"])  # fmt: skip
@pytest.mark.parametrize("target", ["C1", "C2", "H:manipulated", "H:ai_generated"])
@pytest.mark.parametrize("direction", ["supports", "contradicts"])
def test_the_record_is_never_detector_evidence(
    run: RunDir, direction: str, target: str, family: str
) -> None:
    """I19 ("never ... `detector` evidence"), section 5 (the schema declares no detector
    families): no detector family, target or direction files the record as `detector`; nor is
    any of those families accepted on a `computed` item."""
    refused(run, kind="detector", family=family, target=target, direction=direction, strength=3.0)
    if family != "sun":
        refused(run, family=family, target=target, direction=direction)
    add(run)
    restage(run, kind="detector", family=family, target=target, direction=direction, strength=3.0)
    assert "CONTEXT_RULE" in codes(run)


@pytest.mark.parametrize("quote", ["direct-sunlight", "night-sky", "irr.context/1",
                                   "crops/street.png", "mismatch"])  # fmt: skip
@pytest.mark.parametrize("pointer", [None, MISMATCH, "/result/observations", "/params"])
def test_the_record_is_never_quoted(run: RunDir, pointer: str | None, quote: str) -> None:
    """I13: a `read` item never cites an `irr.context/1` output, whatever it quotes and
    wherever it points (the words are the agent's own)."""
    err = refused(run, kind="read", quote=quote, pointer=pointer, strength=5.0)
    assert isinstance(err, OriginRuleError)
    assert err.violation == "READ_NOT_FETCHED"
    add(run)
    restage(run, kind="read", quote=quote, pointer=pointer, strength=5.0, family=None)
    found = codes(run)
    assert "READ_NOT_FETCHED" in found
    assert "CONTEXT_RULE" in found


@pytest.mark.parametrize("origin", ["agent", "domain:noaa.gov", "service:sun", "domain:example.org",
                                    "account:x/someone"])  # fmt: skip
def test_the_record_takes_no_other_origin(run: RunDir, origin: str) -> None:
    """Section 5 (declared origin `subject`): a sun item cannot pose as an outside source, at
    add time or by a hand edit."""
    assert "must carry origin subject" in refused(run, origin=origin).message
    add(run)
    restage(run, origin=origin)
    assert "ORIGIN_MISMATCH" in codes(run)


def test_an_observed_or_inferred_reading_of_the_record_is_refused(run: RunDir) -> None:
    """I19: the agent's own reading of the record ("the numbers look like night") is not
    evidence either, for any target or direction, with or without a pointer."""
    for kind in ("observed", "inferred"):
        for pointer in (None, MISMATCH, "/result/elevation"):
            for forbidden in ({}, *FORBIDDEN[:7]):
                err = refused(run, kind=kind, strength=2.0, pointer=pointer, **forbidden)
                # M6-06 (ADR-0028 Q1): an observed item cites a picture, so it is refused first
                assert isinstance(err, CitationRuleError if kind == "observed" else ItemRuleError)


# --- The pointer ----------------------------------------------------------------------------------

POINTERS = [
    "", "/", "/result", "/result/rules", "/result/rules/", "/result/rules/1", "/result/rules/2",
    "/result/rules/00", "/result/rules/01", "/result/rules/-", "/result/rules/-1",
    "/result/rules/+0", "/result/rules/0/", "/result/rules/0/mismatch", "/result/rules/0/rule",
    "/result/rules/0\n", " /result/rules/0", "/result/rules/0 ", "/result/rules/" + chr(0x660),
    "/result/rules/0.0", "/result/rules/1e0", "/result/observations/0", "/result/elevation",
    "/result/claims", "/params", "/params/shows/0", "/inputs/0", "/schema",
    "/result/rules/99999999999999999999999999",
]  # fmt: skip


@pytest.mark.parametrize("pointer", POINTERS)
@pytest.mark.parametrize("target", ["C1", "C2"])
def test_only_a_rule_with_a_mismatch_can_be_pointed_at(
    run: RunDir, target: str, pointer: str
) -> None:
    """Section 4: "its pointer is a rule of the record (`/result/rules/<i>`) whose `mismatch`
    is true". Other spellings of an index, objects inside or around a rule, the rule without
    a mismatch and anything else in the envelope are refused, and never pass `check`."""
    refused(run, target=target, pointer=pointer)
    add(run, target=target)
    try:
        restage(run, pointer=pointer)
        found = codes(run)
    except (BadInputError, ValidationError):
        return  # not a JSON pointer: with it `board.json` is no board, and no command reads it
    assert "CONTEXT_RULE" in found or "POINTER_UNRESOLVED" in found


def test_a_record_with_only_recorded_words_has_no_rule_to_cite(run: RunDir, capsys: Any) -> None:
    """Section 4: every other observation "is recorded and has no rule"; a record holding
    only such words (and a shadow azimuth) supports and contradicts nothing."""
    words = ("clear-sky", "overcast", "rain-falling", "wet-ground", "snow-falling", "snow-lying",
             "flooding")  # fmt: skip
    out = "context/words.json"
    code, _, err = sun_cli(run, capsys, "--out", out, "--shadow-azimuth", "200", shows=words)
    assert code == 0, err
    doc = json.loads((run.path / out).read_text(encoding="utf-8"))
    assert doc["result"]["rules"] == []
    for pointer in (None, "/result", "/result/rules", "/result/rules/0", "/result/observations/0",
                    "/result/shadow_azimuth_deg"):  # fmt: skip
        for target in ("C1", "C2", "C3", "H:authentic"):
            for direction in ("supports", "contradicts"):
                refused(run, file=out, pointer=pointer, target=target, direction=direction)


def test_a_record_without_a_mismatch_is_no_evidence(
    run: RunDir, capsys: Any, tmp_path: Path
) -> None:
    """Section 4: "a rule without a mismatch" is refused; the sun being up is not support and
    not a contradiction. Kyiv at 09:00 UTC with `direct-sunlight` and `night-sky`: rule 0 has
    none, rule 1 has one, and only rule 1 can be cited, against C1 or C2."""
    (tmp_path / "day").mkdir()
    day = make_run(tmp_path / "day", capsys, KYIV_MORNING, KYIV_PLACE)
    make_crop(day)
    assert sun_cli(day, capsys, shows=("direct-sunlight", "night-sky"))[0] == 0
    assert [r["mismatch"] for r in envelope_of(day)["result"]["rules"]] == [False, True]
    for target in ("C1", "C2"):
        for direction in ("supports", "contradicts"):
            assert isinstance(refused(day, target=target, direction=direction), ItemRuleError)
        assert isinstance(
            refused(day, target=target, direction="supports", pointer=NO_MISMATCH), ItemRuleError
        )
    add(day, pointer=NO_MISMATCH)
    assert codes(day) == {}
    restage(day, pointer=MISMATCH)  # the stored CONTEXT_CONTRA is no longer shown (M5-04)
    assert codes(day) == {"CONTEXT_RULE": ["E1"], "GATES_CHANGED": ["E1"]}


# --- The target claim and its value ---------------------------------------------------------------

TIME_EDITS: list[dict[str, Any]] = [
    KYIV_MORNING,
    {"start": "2025-07-15T20:30:01Z", "end": "2025-07-15T20:30:01Z"},
    {"start": "2025-07-15T20:30:00.000001Z", "end": "2025-07-15T20:30:00.000001Z"},
    {"start": "2025-07-15T20:30Z", "end": "2025-07-15T20:31Z"},
    {"start": "2025-07-15T09:00Z", "end": "2025-07-15T20:30Z"},
    {"start": "2025-07-15T20:30+03:00", "end": "2025-07-15T20:30+03:00"},
    {"start": "2024-07-15T20:30Z", "end": "2024-07-15T20:30Z"},
]
PLACE_EDITS: list[dict[str, Any]] = [
    {"lat": -33.87, "lon": 151.21, "radius_m": 5000.0},  # Sydney, where it is day
    {**KYIV_PLACE, "radius_m": 5000.000001},
    {**KYIV_PLACE, "radius_m": 3.0e7},  # the whole earth: never a mismatch
    {**KYIV_PLACE, "lat": 50.45000000000001},
    {**KYIV_PLACE, "lon": -30.52},
    {"lat": 30.52, "lon": 50.45, "radius_m": 5000.0},
    {"name": "Kyiv"},
]


@pytest.mark.parametrize("value", TIME_EDITS)
def test_a_time_claim_changed_after_the_check_is_not_contradicted(
    run: RunDir, value: dict[str, Any]
) -> None:
    """Section 4: "the claim's value still being the recorded one (`result.claim_values`: the
    interval ...)". The record was made for 20:30 UTC; with the time claim rewritten the item
    is refused at add time and a stored item is reported by `check`."""
    add(run)
    assert codes(run) == {}
    edit_claim(run, "C1", value)  # and the recomputed tags lose CONTEXT_CONTRA (M5-04, AC3)
    assert codes(run) == {"CONTEXT_RULE": ["E1"], "GATES_CHANGED": ["E1"]}
    err = refused(run)
    assert isinstance(err, ItemRuleError)
    assert "another value of time claim C1" in err.message


@pytest.mark.parametrize("value", PLACE_EDITS)
def test_a_place_claim_changed_after_the_check_is_not_contradicted(
    run: RunDir, value: dict[str, Any]
) -> None:
    """Section 4: "... or the circle's `lat`, `lon` and `radius_m`". With the place claim
    rewritten (another city, another radius, coordinates swapped, a name only) the item is
    refused at add time and a stored item is reported by `check`."""
    add(run, target="C2")
    assert codes(run) == {}
    edit_claim(run, "C2", value)  # and the recomputed tags lose CONTEXT_CONTRA (M5-04, AC3)
    assert codes(run) == {"CONTEXT_RULE": ["E1"], "GATES_CHANGED": ["E1"]}
    assert isinstance(refused(run, target="C2"), ItemRuleError)


def test_the_same_instant_in_another_spelling_is_the_same_value(run: RunDir) -> None:
    """Holds. The value is compared as the board stores it (UTC), so 23:30+03:00 is the
    recorded 20:30Z and a place name added to the same circle changes nothing."""
    add(run)
    add(run, target="C2")
    edit_claim(run, "C1", {"start": "2025-07-15T23:30+03:00", "end": "2025-07-15T23:30:00+03:00"})
    edit_claim(run, "C2", {**KYIV_PLACE, "name": "Kyiv"})
    assert codes(run) == {}


@pytest.mark.parametrize(("claims", "targets"), [
    ({"time": "C3", "place": "C2"}, ["C3"]),
    ({"time": "C1", "place": "C3"}, ["C3"]),
    ({"time": "C2", "place": "C1"}, ["C1", "C2"]),
    ({"time": "C9", "place": "C8"}, ["C1", "C2", "C3"]),
    ({"time": "C1", "place": "C1"}, ["C2", "C3"]),
    ({"time": "C2", "place": "C2"}, ["C1", "C3"]),
])  # fmt: skip
def test_a_record_naming_other_claims_cannot_reach_a_claim_of_another_kind(
    run: RunDir, claims: dict[str, str], targets: list[str]
) -> None:
    """Section 4: the target is "the time claim or the place claim the record names". A
    recorded record renamed to an event claim, to claims that do not exist, or with time and
    place swapped contradicts none of them: a time claim is only reached as `claims.time`
    with a time value, a place claim as `claims.place` with a circle."""
    result = {**envelope_of(run)["result"], "claims": claims}
    write_test_output(run, "context/renamed.json", result, schema=SCHEMA)
    for target in targets:
        assert isinstance(refused(run, file="context/renamed.json", target=target), ItemRuleError)
        for hypothesis in ("H:authentic", "H:manipulated", "H:ai_generated"):
            refused(run, file="context/renamed.json", target=hypothesis)


# --- Counting, strength, tags and the verdict -----------------------------------------------------


def test_sun_items_count_once_per_target_and_direction(run: RunDir, capsys: Any) -> None:
    """Section 5, I1: "the items citing sun records count once per target and direction",
    whatever records they cite: the record twice, a second record of another crop, one with
    other words and one at another path are one group, and the score is the strongest item's."""
    add(run, strength=4.0)
    add(run, strength=6.0)
    make_crop(run, "crops/second.png", shade=30)
    assert sun_cli(run, capsys, crop="crops/second.png")[0] == 0
    assert (
        sun_cli(run, capsys, "--shadow-azimuth", "10", shows=("direct-sunlight", "overcast"))[0]
        == 0
    )
    assert sun_cli(run, capsys, "--out", "elsewhere/sun.json")[0] == 0
    others = [rel for rel in records(run) if rel != record(run)]
    assert len(others) == 2
    for rel in (*others, "elsewhere/sun.json"):
        add(run, file=rel, strength=5.0)
    board = load_board(run)
    assert codes(run) == {}
    score = score_targets(board)["C1"]
    assert len(score.groups) == 1
    assert math.isclose(score.score, -math.log(6.0), abs_tol=1e-9)
    assert "C2" not in score_targets(board) or score_targets(board)["C2"].score == 0.0
    add(run, target="C2", strength=20.0)
    add(run, target="C2", file=others[0], strength=20.0)
    scores = score_targets(load_board(run))
    assert len(scores["C2"].groups) == 1
    assert math.isclose(scores["C2"].score, -math.log(20.0), abs_tol=1e-9)
    assert math.isclose(scores["C1"].score, -math.log(6.0), abs_tol=1e-9)


@pytest.mark.parametrize("strength", [math.nan, math.inf, -math.inf, -8.0, 0.0, 0.5])
def test_a_sun_item_takes_no_strength_outside_the_rules(run: RunDir, strength: float) -> None:
    """Section 6 (caps): NaN, infinities, negative values and values below 1 are refused."""
    refused(run, strength=strength)


def test_a_sun_item_is_clamped_to_the_computed_cap(run: RunDir) -> None:
    """Section 6: a strength above the cap of `computed` is clamped; a hand edit above it is
    not a board."""
    item = add(run, strength=1e9)
    assert item.strength == KIND_CAPS["computed"]
    assert item.strength_requested == 1e9
    assert math.isclose(score_targets(load_board(run))["C1"].score, -math.log(20.0), abs_tol=1e-9)
    path = run.path / "board.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    doc["result"]["evidence"][0].update(strength=21.0, strength_requested=None)
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(BadInputError):
        load_board(run)


@pytest.mark.parametrize("tag", sorted(GateTag))
def test_a_typed_gate_tag_on_a_sun_item_is_gates_changed(run: RunDir, tag: GateTag) -> None:
    """Section 9 (`GATES_CHANGED`), I7: the record gives `CONTEXT_CONTRA` only (M5-04), so any
    other tag written into `board.json`, beside it or instead of it, is a violation, and so is
    removing it."""
    item = add(run)
    assert item.gate_tags == [GateTag.CONTEXT_CONTRA]
    restage(run, gate_tags=sorted({tag, GateTag.CONTEXT_CONTRA}))
    expected = {} if tag == GateTag.CONTEXT_CONTRA else {"GATES_CHANGED": ["E1"]}
    assert codes(run) == expected
    restage(run, gate_tags=[tag] if tag != GateTag.CONTEXT_CONTRA else [])
    assert codes(run) == {"GATES_CHANGED": ["E1"]}


def test_sun_items_decide_only_through_context_contra(run: RunDir, capsys: Any) -> None:
    """Sections 4 and 8.2 since M5-04: an accepted sun item carries `CONTEXT_CONTRA` and so
    can contradict the claim it targets; several records and items count as one group (origin
    `subject`), so the confidence stays `medium` (one origin) and the verdict note names the
    crop. (Before M5-04 the same board decided nothing.)"""
    make_crop(run, "crops/second.png", shade=30)
    assert sun_cli(run, capsys, crop="crops/second.png")[0] == 0
    for rel in records(run):
        for target in ("C1", "C2"):
            tags = add(run, file=rel, target=target, strength=20.0).gate_tags
            assert tags == [GateTag.CONTEXT_CONTRA]
    board = load_board(run)
    report = report_of(board, run)
    assert (report.verdict, report.confidence) == ("OUT_OF_CONTEXT", "medium")
    assert report.claims == {"C1": "CONTRADICTED", "C2": "CONTRADICTED", "C3": "UNVERIFIED"}
    assert {u.tag for u in report.deciding_gates} == {GateTag.CONTEXT_CONTRA}
    assert all(u.origins == ["subject"] for u in report.deciding_gates)
    shown = [n for n in report.notes if n.startswith("CONTEXT_CONTRA (")]
    assert len(shown) == 4
    assert all("shows direct-sunlight" in n for n in shown)
    code, out, _ = run_cli(board_cli, ["verdict", "--run", str(run.path)], capsys)
    assert code == 0
    assert out.splitlines()[0].startswith("verdict: OUT_OF_CONTEXT")


def earlier_copy(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset({GateTag.EARLIER_COPY})


@pytest.mark.parametrize("gate_strength", [2.0, 4.0, 20.0])
@pytest.mark.parametrize("target", ["C1", "C2"])
def test_a_sun_item_is_a_gate_item_of_its_own_origin_and_no_more(
    run: RunDir, target: str, gate_strength: float
) -> None:
    """Sections 8.0, 8.2 and 8.4 since M5-04: next to a contradicting gate item with
    `EARLIER_COPY`, a sun item gives the scores and claim statuses an ungated `computed` item
    of the same strength and origin (`subject`, own group) gives; it adds `CONTEXT_CONTRA` to
    the deciding gates (origin `subject`), and nothing else. (Before M5-04 it was no gate item
    at all.)"""
    register_gate(TEST_SCHEMA, earlier_copy)
    write_test_output(run, "out/a.json", {})
    write_test_output(run, "out/plain.json", {}, schema="irr.test/2")
    add(run, file="out/a.json", family="match", origin="domain:example.org", pointer=None,
        strength=gate_strength)  # fmt: skip
    base = load_board(run)
    with_sun, _ = add_evidence(base, run, spec(run, target=target, strength=20.0))
    with_plain, _ = add_evidence(
        base, run,
        spec(run, target=target, strength=20.0, file="out/plain.json", family="pixel-stats",
             origin="subject", pointer=None),
    )  # fmt: skip
    seen = []
    for board in (with_sun, with_plain):
        result, tags = check_board(board, run)
        assert not result.violations
        report = derive_verdict(board, tags, predicate_errors=result.predicate_errors,
                                facts=result.run_facts)  # fmt: skip
        seen.append((report.verdict, report.claims, report.deciding_gates,
                     score_targets(board)[target].score))  # fmt: skip
    sun_board, plain_board = seen
    assert sun_board[3] == plain_board[3]  # the same weight as any subject item
    assert sun_board[1][target] == "CONTRADICTED"  # strength 20: the sun item decides alone
    assert sun_board[0] == "OUT_OF_CONTEXT"
    assert [u for u in sun_board[2] if u.tag != GateTag.CONTEXT_CONTRA] == [
        u for u in plain_board[2] if plain_board[1][u.target] == "CONTRADICTED"
    ]
    sun_uses = [u for u in sun_board[2] if u.tag == GateTag.CONTEXT_CONTRA]
    assert [(u.evidence_ids, u.origins) for u in sun_uses] == [(["E2"], ["subject"])]


# --- `context.py sun`: no traced record with a false mismatch ------------------------------------


def test_the_crop_cannot_be_the_subject_a_ledger_file_or_a_file_outside(
    run: RunDir, capsys: Any, tmp_path: Path
) -> None:
    """Task spec, "Crop rules": a path under `input/` or `.irr/` is exit 2, a path outside the
    run exit 4, also through a link or another spelling; nothing is written."""
    from PIL import Image

    before = records(run)
    subject = load_board(run).subject.files[0].path
    assert subject.startswith("input/")
    outside = tmp_path / "outside.png"
    Image.new("RGB", (8, 8)).save(outside)
    inside = run.path / "input" / "extra.png"
    inside.parent.chmod(0o700)
    Image.new("RGB", (8, 8)).save(inside)
    (run.path / "crops" / "to-input.png").symlink_to(inside)
    (run.path / "crops" / "to-outside.png").symlink_to(outside)
    (run.path / "crops" / "dir-link").symlink_to(run.path / "input")
    expected = {
        subject: 2, "input/extra.png": 2, "INPUT/extra.png": 2, "crops/../input/extra.png": 2,
        "crops/to-input.png": 2, "crops/dir-link/extra.png": 2, ".irr/outputs.jsonl": 2,
        "crops/to-outside.png": 4, str(outside): 4, "../outside.png": 4, "crops": 2,
        "crops/none.png": 2, "board.json": 2, record(run): 2,
    }  # fmt: skip
    for crop, code in expected.items():
        if crop.startswith("INPUT") and not (run.path / crop).exists():
            code = 2  # a case-sensitive file system: no such file
        got, _, err = sun_cli(run, capsys, crop=crop)
        assert got == code, (crop, got, err)
    assert records(run) == before


def test_the_record_is_never_written_over_a_file_it_depends_on(run: RunDir, capsys: Any) -> None:
    """Holds. Task spec, "Crop rules" and the output rules: `--out` equal to the crop (in any
    spelling, or through a link), under `input/` or `.irr/` or outside the run is refused,
    and the crop, the board and the ledger keep their bytes."""
    (run.path / "crops" / "link.png").symlink_to(run.path / CROP)
    kept = {rel: sha256_file(run.path / rel) for rel in (CROP, "board.json", ".irr/outputs.jsonl")}
    for out in (CROP, "crops/../crops/street.png", str(run.path / CROP), "crops/link.png",
                "input/sun.json", "Input/sun.json", ".irr/outputs.jsonl", ".irr/sun.json",
                "../sun.json", "crops"):  # fmt: skip
        code, _, err = sun_cli(run, capsys, "--out", out)
        assert code in (2, 4), (out, code, err)
        assert kept == {rel: sha256_file(run.path / rel) for rel in kept}, out


@pytest.mark.parametrize("out", ["board.json", "crops/../board.json"])
def test_the_record_is_never_written_over_the_board_it_reads(
    run: RunDir, capsys: Any, out: str
) -> None:
    """`RunDir.output_path`: "a script must also refuse paths it reads as inputs"; task spec,
    "Envelope inputs": `board.json` is an input of the record (the claims are read from it),
    like the crop, whose path `--out` refuses. `context.py sun --out board.json` exits 0 and
    replaces the board by the sun record: the claims, the evidence and the subject reference
    of the run are gone (no verdict comes of it; the run is lost)."""
    add(run)
    before = sha256_file(run.path / "board.json")
    code, _, err = sun_cli(run, capsys, "--out", out)
    assert sha256_file(run.path / "board.json") == before, "the board was overwritten"
    assert code in (2, 4), (code, err)


def test_a_record_rewritten_after_its_citation_is_a_changed_file(run: RunDir, capsys: Any) -> None:
    """Section 9 (`FILE_CHANGED`): a later check written over the cited record with `--out`
    (other words, so other bytes) does not inherit the item."""
    add(run)
    code, _, err = sun_cli(run, capsys, "--out", record(run), shows=("night-sky",))
    assert code == 0, err
    assert codes(run) == {"FILE_CHANGED": ["E1"]}
    # cited anew, the rewritten record has only the rule without a mismatch
    assert isinstance(refused(run), ItemRuleError)


@pytest.mark.parametrize("radius", [1e-300, 1e-9, 1.0, 5000.0, 1.0e5, 1.2e6, 1.5e6, 5.0e6, 1.0e7,
                                    2.0e7, 2.1e7, 4.1e7, 1e12, 1e300])  # fmt: skip
def test_a_wider_circle_never_gains_a_mismatch(tmp_path: Path, capsys: Any, radius: float) -> None:
    """ADR-0026 section 2 (the rule holds "for every point of the circle"): Kyiv at 23:30 with
    `direct-sunlight` (centre about -15 degrees). The highest elevation in the circle is the
    centre's plus the angular radius, at most +90; the mismatch is true only while that is at
    or below -2, so no extreme radius produces one the centre does not carry."""
    place = {**KYIV_PLACE, "radius_m": radius}
    run = make_run(tmp_path, capsys, KYIV_NIGHT, place)
    make_crop(run)
    result = sun_rules(run, capsys, shows=("direct-sunlight", "night-sky"))
    centre = result["centre"][0]["elevation_deg"]
    assert -15.5 < centre < -14.5
    reach = math.degrees(radius / 6371008.8)
    highest = min(90.0, centre + reach)
    lowest = max(-90.0, centre - reach)
    assert math.isclose(result["elevation"]["max_deg"], highest, abs_tol=0.002)
    assert math.isclose(result["elevation"]["min_deg"], lowest, abs_tol=0.002)
    assert mismatches(result) == {"direct-sunlight": highest <= -2.0, "night-sky": False}


@pytest.mark.parametrize(("start", "end", "expected"), [
    ("2025-07-15T20:30Z", "2025-07-15T20:30Z", True),
    ("2025-07-15T20:30:00Z", "2025-07-15T20:30:59Z", True),
    ("2025-07-15T19:30Z", "2025-07-15T23:30Z", True),  # the whole interval is night
    ("2025-07-15T20:30Z", "2025-07-16T02:30Z", False),  # until after sunrise (01:56 UTC)
    ("2025-07-15T16:00Z", "2025-07-15T20:30Z", False),  # from before sunset (18:03 UTC)
    ("2025-07-15T20:30Z", "2025-07-16T20:30Z", False),
    ("2025-07-15T20:30Z", "2025-07-22T20:30Z", False),  # 7 days, both ends at night
    ("2025-07-15T20:29:59Z", "2025-07-16T20:30:01Z", False),
    ("2025-07-15T23:30+03:00", "2025-07-15T23:30+03:00", True),
    ("2025-07-15T13:30-07:00", "2025-07-15T22:30+02:00", True),
])  # fmt: skip
def test_a_longer_interval_never_gains_a_mismatch(
    tmp_path: Path, capsys: Any, start: str, end: str, expected: bool
) -> None:
    """ADR-0026 section 2 (the rule holds "for every minute of the interval"): an interval
    that contains daylight has no `direct-sunlight` mismatch, however its ends are placed
    (both at night, seven days apart, off the minute grid, in another timezone)."""
    run = make_run(tmp_path, capsys, {"start": start, "end": end}, KYIV_PLACE)
    make_crop(run)
    result = sun_rules(run, capsys, shows=("direct-sunlight",))
    assert mismatches(result) == {"direct-sunlight": expected}
    if not expected:
        assert result["elevation"]["max_deg"] > 0.0


def test_an_interval_over_seven_days_writes_no_record(tmp_path: Path, capsys: Any) -> None:
    """Task spec: an interval longer than 7 days is exit 2 (one second is enough)."""
    time = {"start": "2025-07-15T20:30:00Z", "end": "2025-07-22T20:30:01Z"}
    run = make_run(tmp_path, capsys, time, KYIV_PLACE)
    make_crop(run)
    assert sun_cli(run, capsys)[0] == 2
    assert not (run.path / "context").exists()


@pytest.mark.parametrize(("place", "time"), [
    ({"lat": 90.0, "lon": 0.0, "radius_m": 1.0}, "2025-06-21T12:00Z"),
    ({"lat": -90.0, "lon": 180.0, "radius_m": 1.0}, "2025-06-21T12:00Z"),
    ({"lat": 0.0, "lon": 180.0, "radius_m": 1000.0}, "2025-03-20T00:00Z"),
    ({"lat": 0.0, "lon": -180.0, "radius_m": 1000.0}, "2025-03-20T00:00Z"),
    ({"lat": 0.0, "lon": 0.0, "radius_m": 1000.0}, "2025-03-20T12:00Z"),
    ({"lat": 0.0, "lon": 0.0, "radius_m": 1000.0}, "2025-03-20T00:00Z"),
])  # fmt: skip
def test_poles_and_the_antimeridian_give_the_suns_own_answer(
    tmp_path: Path, capsys: Any, place: dict[str, float], time: str
) -> None:
    """ADR-0026 section 2: at the poles, on the antimeridian (either sign) and under the sun
    the rules read the true elevation: day is day, night is night."""
    run = make_run(tmp_path, capsys, {"start": time, "end": time}, place)
    make_crop(run)
    result = sun_rules(run, capsys, shows=("direct-sunlight", "night-sky"))
    high = result["elevation"]["max_deg"]
    north_summer = place["lat"] == 90.0
    noon_there = (place["lon"] in (180.0, -180.0)) == time.endswith("00:00Z")
    is_day = north_summer if abs(place["lat"]) == 90.0 else noon_there
    assert (high > 20.0) == is_day, high
    assert mismatches(result) == {"direct-sunlight": not is_day, "night-sky": is_day}


def test_words_and_claims_cannot_be_given_in_a_way_that_changes_the_rules(
    run: RunDir, capsys: Any
) -> None:
    """Task spec: the vocabulary is closed and the claims are read by kind. A word outside it,
    the claims swapped, an event claim or a claim that does not exist is exit 2; a word given
    twice or in another order gives the same rules."""
    before = records(run)
    for words in (("sunlight",), ("direct-sunlight ",), ("Direct-Sunlight",), ("mismatch",), ("",)):
        assert sun_cli(run, capsys, shows=words)[0] == 2
    base = ["sun", "--run", str(run.path), "--crop", CROP, "--shows", "direct-sunlight"]
    for time, place in (("C2", "C1"), ("C3", "C2"), ("C1", "C3"), ("C1", "C1"), ("C9", "C2"),
                        ("H:authentic", "C2")):  # fmt: skip
        import context

        assert run_cli(context, [*base, "--time", time, "--place", place], capsys)[0] == 2
    assert records(run) == before
    first = sun_rules(run, capsys, shows=("night-sky", "direct-sunlight", "night-sky"))
    assert first["rules"] == envelope_of(run)["result"]["rules"]
    for azimuth in ("-1", "360.5", "nan", "inf"):
        assert sun_cli(run, capsys, "--shadow-azimuth", azimuth)[0] == 2
