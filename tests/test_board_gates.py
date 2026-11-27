"""Tests for the gate predicate registry: irr_common.board_gates (task M1-03).

One section per acceptance criterion. Predicates are registered here for the test-only schema
`irr.test/1` and removed after each test; production code registers none for it (AC7).
"""

import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import (
    GateContext,
    GateEvaluation,
    GatePredicateError,
    GateTag,
    clear_gates_for_tests,
    compute_gate_tags,
    evaluate_gates,
    register_gate,
    registered_schemas,
    strict_gates_for_tests,
)
from irr_common.board_model import Board, Evidence, Subject, TimeValue, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.cli import run_main
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir
from irr_common.textnorm import MAX_TEXT_BYTES
from pydantic import ValidationError

from tests.conftest import REPO_ROOT, SCRIPTS_DIR, record_fetched_text, record_test_file

RUN_ID = "20260304T050607Z-0123abcd"
OTHER_RUN_ID = "20260304T050607Z-ffffffff"
TEST_SCHEMA = "irr.test/1"
QUOTE = "the photo was taken on 1 March 2026"
CANDIDATES = [
    {"class": "near_duplicate", "url": "https://example.com/a"},
    {"class": "edited", "url": "https://example.com/b"},
    {"class": "different", "url": "https://example.com/c"},
]


def envelope(schema: str = TEST_SCHEMA, run_id: str | None = RUN_ID, **result: Any) -> str:
    return json.dumps(
        {
            "schema": schema,
            "tool": "test",
            "tool_version": "0.0.0",
            "created_at": "2026-03-04T05:06:07Z",
            "run_id": run_id,
            "inputs": [{"path": "input/subject.jpg", "sha256": "a" * 64}],
            "params": {},
            "result": result or {"candidates": CANDIDATES},
        }
    )


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A saved board with claims C1 (time) and C2 (event) and files of several types."""
    path = tmp_path / RUN_ID
    path.mkdir()
    run = RunDir.open(path)
    board_ = Board(
        mode="media",
        run_id=RUN_ID,
        revision=0,
        subject=Subject(
            files=[InputRef(path="input/subject.jpg", sha256="a" * 64)],
            claimed_context=UntrustedText(text="Flood in X on 1 March 2026"),
        ),
    )
    value = TimeValue.model_validate({"start": "2026-03-01T00:00Z", "end": "2026-03-01T23:59Z"})
    board_, _ = add_claim(board_, "time", "The photo was taken on 1 March 2026.", value)
    board_, _ = add_claim(board_, "event", "A flood in X.", None)
    save_board(run, board_, expected_revision=0)
    files = {
        "match/test.json": envelope(),
        "match/other-schema.json": envelope(schema="irr.test/2"),
        "match/other-run.json": envelope(run_id=OTHER_RUN_ID),
        "match/plain.json": json.dumps({"schema": TEST_SCHEMA, "result": {"note": QUOTE}}),
        "pages/abc.txt": f"Residents said {QUOTE}.\n",
    }
    for rel, text in files.items():  # envelopes are recorded outputs that trace (ADR-0011)
        record_test_file(run, rel, text.encode())
    record_fetched_text(run, "https://example.com/a", rel="pages/abc.txt")
    (path / "crops").mkdir()
    (path / "crops" / "c1.png").write_bytes(b"\x89PNG\r\n\x1a\n fake crop")
    return run


AGENT = {"origin": "agent"}  # the agent's own observations carry agent (ADR-0015 section 4)


def spec(**overrides: Any) -> EvidenceSpec:
    fields: dict[str, Any] = {
        "target": "C1",
        "direction": "contradicts",
        "kind": "computed",
        # 2: a tagless match item on the time claim C1 is clamped above it (ADR-0030 s7).
        "strength": 2.0,
        "file": "match/test.json",
        "origin": "subject",
        "family": "match",
        "why": "An earlier near-duplicate exists.",
    }
    fields.update(overrides)
    return EvidenceSpec(**fields)


def add(run: RunDir, **overrides: Any) -> tuple[Evidence, list[str]]:
    _, result = add_evidence(load_board(run), run, spec(**overrides))
    return result.evidence, result.notes


def near_dup(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset({GateTag.NEAR_DUP})


def local_edit(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset({GateTag.LOCAL_EDIT})


def by_class(ctx: GateContext) -> frozenset[GateTag]:
    """Tags from the class of the object at the pointer (a candidate of a match output)."""
    obj = ctx.target_object
    cls = str(obj.get("class")) if hasattr(obj, "get") else ""
    return frozenset(
        {"near_duplicate": {GateTag.NEAR_DUP}, "edited": {GateTag.LOCAL_EDIT}}.get(cls, set())
    )


# --- AC1: a registered predicate tags irr.test/1 evidence; nothing else is tagged -------------


def test_registered_predicate_tags_evidence_citing_its_schema(run: RunDir) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    item, notes = add(run)
    assert item.gate_tags == [GateTag.NEAR_DUP]
    assert notes == []
    assert compute_gate_tags(item, run, load_board(run)) == {GateTag.NEAR_DUP}


@pytest.mark.parametrize(
    "overrides",
    [
        {"file": "pages/abc.txt", "kind": "read", "quote": QUOTE, "family": None, "origin": None},
        {"file": "crops/c1.png", "kind": "observed", "family": None, "strength": 2.0, **AGENT},
        {"file": "match/plain.json", "kind": "inferred", "family": None, "strength": 2.0, **AGENT},
        {"file": "match/other-schema.json"},
    ],
    ids=["txt", "png", "json-not-envelope", "unregistered-schema"],
)
def test_no_tags_from_non_envelopes_or_unregistered_schemas(
    run: RunDir, overrides: dict[str, Any]
) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    item, notes = add(run, **overrides)
    assert item.gate_tags == []
    assert notes == []
    assert evaluate_gates(item, run, load_board(run)).tags == frozenset()


def test_envelope_of_another_run_yields_no_tags_and_a_warning(run: RunDir) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    item, notes = add(
        run, file="match/other-run.json", kind="inferred", family=None, strength=2.0, **AGENT
    )
    assert item.gate_tags == []
    assert notes == ["E1: match/other-run.json is the output of another run; no gate tags"]


def test_tags_are_stored_on_the_saved_board_and_shown(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    register_gate(TEST_SCHEMA, by_class)
    argv = [
        *("evidence", "add", "--run", str(run.path), "--target", "C1"),
        *("--direction", "contradicts", "--kind", "computed", "--strength", "8"),
        *("--file", "match/test.json", "--pointer", "/result/candidates/0", "--family", "match"),
        *("--origin", "subject", "--why", "An earlier near-duplicate exists."),
    ]
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    assert exc.value.code == 0
    assert "gates NEAR_DUP" in capsys.readouterr().out
    assert load_board(run).evidence[0].gate_tags == [GateTag.NEAR_DUP]


def test_recomputation_follows_the_current_file(run: RunDir) -> None:
    register_gate(TEST_SCHEMA, by_class)
    item, _ = add(run, pointer="/result/candidates/0")
    edited = [{**CANDIDATES[0], "class": "edited"}, *CANDIDATES[1:]]
    record_test_file(run, "match/test.json", envelope(candidates=edited).encode())
    assert item.gate_tags == [GateTag.NEAR_DUP]
    assert compute_gate_tags(item, run, load_board(run)) == {GateTag.LOCAL_EDIT}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ("delete", "cited file is missing"),
        ("shorten", "no gate tags"),
    ],
)
def test_recomputation_on_an_unreadable_file_or_pointer_yields_a_warning(
    run: RunDir, change: str, message: str
) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    item, _ = add(run, pointer="/result/candidates/2")
    target = run.path / "match" / "test.json"
    if change == "delete":
        target.unlink()
    else:
        record_test_file(run, "match/test.json", envelope(candidates=CANDIDATES[:1]).encode())
    result = evaluate_gates(item, run, load_board(run))
    assert result.tags == frozenset()
    assert len(result.warnings) == 1
    assert result.warnings[0].startswith("E1: ")
    assert message in result.warnings[0]


def test_recomputation_never_reads_non_json_files(run: RunDir) -> None:
    """A large video is cited by inferred evidence (an observed item cites a picture,
    ADR-0028 Q1): no tags, and no warning either."""
    register_gate(TEST_SCHEMA, near_dup)
    big = run.path / "crops" / "big.mp4"
    with big.open("wb") as handle:
        handle.truncate(MAX_TEXT_BYTES + 1)
    item, notes = add(
        run, file="crops/big.mp4", kind="inferred", family=None, strength=2.0, **AGENT
    )
    assert (item.gate_tags, notes) == ([], [])
    assert evaluate_gates(item, run, load_board(run)) == GateEvaluation(frozenset())


def test_gate_tags_are_exactly_the_rules_table() -> None:
    rules = (REPO_ROOT / "docs" / "EVIDENCE-RULES.md").read_text(encoding="utf-8")
    section = rules.split("## 7. Gate tags", 1)[1].split("\n## ", 1)[0]
    table = re.findall(r"^\| `([A-Z0-9_]+)` \|", section, flags=re.MULTILINE)
    assert [tag.value for tag in GateTag] == table


def test_stored_gate_tags_must_be_known_tags() -> None:
    fields: dict[str, Any] = {
        "id": "E1",
        "target": "C1",
        "direction": "supports",
        "kind": "observed",
        "strength": 2.0,
        "file": "crops/c1.png",
        "file_sha256": "b" * 64,
        "cited_schema": None,
        "origin": "agent",
        "why": "Seen in the crop.",
    }
    loaded = Evidence.model_validate({**fields, "gate_tags": ["NEAR_DUP"]})
    assert loaded.gate_tags == [GateTag.NEAR_DUP]
    with pytest.raises(ValidationError):
        Evidence.model_validate({**fields, "gate_tags": ["AUTHENTIC"]})


def test_register_gate_refuses_invalid_schema_names() -> None:
    with pytest.raises(ValueError, match="invalid schema name"):
        register_gate("intake", near_dup)


# --- AC2: several predicates per schema contribute the union ---------------------------------


def test_two_predicates_for_one_schema_give_the_union(run: RunDir) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    register_gate(TEST_SCHEMA, local_edit)
    register_gate(TEST_SCHEMA, near_dup)  # registered once only
    item, _ = add(run)
    assert item.gate_tags == [GateTag.LOCAL_EDIT, GateTag.NEAR_DUP]


def test_predicates_of_other_schemas_do_not_apply(run: RunDir) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    register_gate("irr.test/2", local_edit)
    item, _ = add(run)
    assert item.gate_tags == [GateTag.NEAR_DUP]


# --- AC3: why, family, origin and strength never change tags (I9) ----------------------------

ALL_TAGS = list(GateTag)


def everything_visible(ctx: GateContext) -> frozenset[GateTag]:
    """A predicate whose tags depend on every value the context exposes."""
    digest = hashlib.sha256(repr(ctx).encode("utf-8")).digest()
    return frozenset(tag for tag, byte in zip(ALL_TAGS, digest, strict=False) if byte % 2)


def test_context_has_no_agent_chosen_fields() -> None:
    fields = set(GateContext.__dataclass_fields__)
    # The pointer is not agent wording: I9 lets tags depend on it (ADR-0013 section 5, M2-07).
    # subject_files: the board's subject files, fixed at init, not the agent's choice after it
    # (ADR-0030 section 14.1, B-247; I9)
    assert fields == {
        "schema", "document", "target_object", "pointer", "target", "claim_value", "subject_files"
    }  # fmt: skip


@settings(
    max_examples=40, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)
@given(
    why=st.text(alphabet="abcXYZ .,!", min_size=1, max_size=500).filter(lambda s: s.strip()),
    family=st.from_regex(r"[a-z0-9]{1,8}(-[a-z0-9]{1,4})?", fullmatch=True),
    origin=st.sampled_from(
        ["subject", "agent", "domain:example.com", "service:open-meteo", "account:x/someone"]
    ),
    strength=st.floats(min_value=1.0, max_value=1e9),
)
def test_agent_fields_never_change_tags(
    run: RunDir, why: str, family: str, origin: str, strength: float
) -> None:
    register_gate(TEST_SCHEMA, everything_visible)
    baseline, _ = add(run, pointer="/result/candidates/1")
    varied, _ = add(
        run,
        pointer="/result/candidates/1",
        why=why,
        family=family,
        origin=origin,
        strength=strength,
    )
    assert baseline.gate_tags  # the predicate does produce tags here
    assert varied.gate_tags == baseline.gate_tags
    assert compute_gate_tags(varied, run, load_board(run)) == set(baseline.gate_tags)


def test_content_sensitive_predicate_sees_the_file_and_claim_value(run: RunDir) -> None:
    """Control for AC3: the same predicate does react to what it is allowed to see."""
    register_gate(TEST_SCHEMA, everything_visible)
    tags = {
        tuple(add(run, pointer=f"/result/candidates/{i}", target=t)[0].gate_tags)
        for i in range(3)
        for t in ("C1", "C2")
    }
    assert len(tags) > 1


# --- AC4: the predicate receives the object at the pointer -----------------------------------


def test_predicate_receives_the_object_at_the_pointer(run: RunDir) -> None:
    seen: list[Any] = []

    def record(ctx: GateContext) -> frozenset[GateTag]:
        seen.append(ctx.target_object)
        return by_class(ctx)

    register_gate(TEST_SCHEMA, record)
    first, _ = add(run, pointer="/result/candidates/0")
    second, _ = add(run, pointer="/result/candidates/1")
    third, _ = add(run, pointer="/result/candidates/2")
    whole, _ = add(run)
    assert first.gate_tags == [GateTag.NEAR_DUP]
    assert second.gate_tags == [GateTag.LOCAL_EDIT]
    assert third.gate_tags == []
    assert whole.gate_tags == []
    assert [dict(obj)["url"] for obj in seen[:3]] == [c["url"] for c in CANDIDATES]
    assert set(seen[3]) == {"candidates"}  # no pointer: the envelope's result


@pytest.mark.parametrize("pointer", ["/params", "", "/inputs/0", "/schema", "/run_id"])
def test_pointer_outside_result_yields_no_tags_and_no_warning(run: RunDir, pointer: str) -> None:
    """ADR-0013 section 5 (B-016): only the envelope's result can be a measurement; a pointer
    at its parameters, inputs or the whole envelope yields no tags, for every schema."""
    calls: list[GateContext] = []

    def tagging(ctx: GateContext) -> frozenset[GateTag]:
        calls.append(ctx)
        return frozenset({GateTag.NEAR_DUP})

    register_gate(TEST_SCHEMA, tagging)
    item, notes = add(run, pointer=pointer)
    assert (item.gate_tags, notes) == ([], [])
    result = evaluate_gates(item, run, load_board(run))
    assert (result.tags, result.warnings, result.notes) == (frozenset(), (), ())
    assert calls == []  # the predicate never sees such an object


@pytest.mark.parametrize("pointer", [None, "/result", "/result/x", "/result/x/y"])
def test_pointer_at_or_under_result_yields_tags(run: RunDir, pointer: str | None) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    record_test_file(run, "match/x.json", envelope(x={"y": {"class": "near_duplicate"}}).encode())
    item, notes = add(run, file="match/x.json", pointer=pointer)
    assert (item.gate_tags, notes) == ([GateTag.NEAR_DUP], [])


def test_context_carries_target_and_claim_value(run: RunDir) -> None:
    seen: list[GateContext] = []

    def record(ctx: GateContext) -> frozenset[GateTag]:
        seen.append(ctx)
        return frozenset()

    register_gate(TEST_SCHEMA, record)
    add(run, target="C2", direction="supports", kind="computed", family="pixel-stats")
    add(run, target="C1")
    add(run, target="H:authentic", direction="supports")
    on_c2, on_c1, on_hypothesis = seen
    assert (on_c2.schema, on_c2.target) == (TEST_SCHEMA, "C2")
    assert on_c2.document["schema"] == TEST_SCHEMA
    # Only the target claim's value (I9): C1's time value cannot change the tags of an item for
    # the event claim C2, which has no value.
    assert on_c2.claim_value is None
    value = on_c1.claim_value
    assert isinstance(value, TimeValue)
    assert value.start.isoformat() == "2026-03-01T00:00:00+00:00"
    assert (on_hypothesis.target, on_hypothesis.claim_value) == ("H:authentic", None)


# --- AC5: a failing predicate yields no tags and a warning naming the schema ------------------


def test_exception_in_predicate_yields_no_tags_and_a_warning(run: RunDir) -> None:
    def broken(ctx: GateContext) -> frozenset[GateTag]:
        raise KeyError("missing")

    register_gate(TEST_SCHEMA, near_dup)
    register_gate(TEST_SCHEMA, broken)
    item, notes = add(run)
    assert item.gate_tags == []  # also the working predicate's tag: no partial result
    assert len(notes) == 1
    assert TEST_SCHEMA in notes[0]
    assert "raised KeyError" in notes[0]
    assert "broken" in notes[0]
    result = evaluate_gates(item, run, load_board(run))
    assert result.tags == frozenset()
    assert result.warnings == tuple(notes)


@pytest.mark.parametrize(
    "value",
    [{GateTag.NEAR_DUP}, frozenset({"NEAR_DUP"}), None, [GateTag.NEAR_DUP]],
    ids=["set", "frozenset-of-str", "none", "list"],
)
def test_wrong_return_type_fails_fast_in_tests(run: RunDir, value: object) -> None:
    def wrong(ctx: GateContext) -> Any:
        return value

    register_gate(TEST_SCHEMA, wrong)
    with pytest.raises(GatePredicateError, match=re.escape(TEST_SCHEMA)):
        add(run)


def test_wrong_return_type_yields_no_tags_at_runtime(run: RunDir) -> None:
    def wrong(ctx: GateContext) -> Any:
        return {GateTag.NEAR_DUP}

    register_gate(TEST_SCHEMA, wrong)
    strict_gates_for_tests(False)
    try:
        item, notes = add(run)
    finally:
        strict_gates_for_tests(True)
    assert item.gate_tags == []
    assert len(notes) == 1
    assert "returned set, not frozenset[GateTag]" in notes[0]
    assert TEST_SCHEMA in notes[0]


def test_failing_predicate_warning_is_printed_by_the_cli(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(ctx: GateContext) -> frozenset[GateTag]:
        raise RuntimeError("boom")

    register_gate(TEST_SCHEMA, broken)
    argv = [
        *("evidence", "add", "--run", str(run.path), "--target", "C1"),
        *("--direction", "contradicts", "--kind", "computed", "--strength", "8"),
        *("--file", "match/test.json", "--family", "match"),
        *("--origin", "subject", "--why", "An earlier near-duplicate exists."),
    ]
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    assert exc.value.code == 0  # a warning, never a crash
    out = capsys.readouterr().out
    assert f"for {TEST_SCHEMA} raised RuntimeError" in out
    assert load_board(run).evidence[0].gate_tags == []


# --- AC6: document and claims are read-only for predicates -----------------------------------


def test_predicates_cannot_mutate_document_or_claim_value(run: RunDir) -> None:
    seen: list[GateContext] = []

    def record(ctx: GateContext) -> frozenset[GateTag]:
        seen.append(ctx)
        return frozenset()

    register_gate(TEST_SCHEMA, record)
    add(run, pointer="/result/candidates/0")
    (ctx,) = seen
    doc: Any = ctx.document
    value: Any = ctx.claim_value
    target: Any = ctx.target_object
    with pytest.raises(TypeError):
        doc["schema"] = "irr.intake/1"
    with pytest.raises(TypeError):
        del doc["result"]
    with pytest.raises(TypeError):
        doc["result"]["candidates"][0]["class"] = "identical"
    with pytest.raises((TypeError, AttributeError)):
        doc["result"]["candidates"].append({"class": "identical"})
    with pytest.raises(TypeError):
        target["class"] = "identical"
    with pytest.raises(ValidationError):
        value.start = value.end
    with pytest.raises((AttributeError, TypeError)):
        ctx.target = "H:authentic"  # type: ignore[misc]
    assert load_board(run).claims[0].text == "The photo was taken on 1 March 2026."


def test_mutation_attempt_inside_a_predicate_yields_no_tags(run: RunDir) -> None:
    def mutate(ctx: GateContext) -> frozenset[GateTag]:
        ctx.document["result"]["candidates"][0]["class"] = "identical"
        return frozenset({GateTag.NEAR_DUP})

    register_gate(TEST_SCHEMA, mutate)
    item, notes = add(run)
    assert item.gate_tags == []
    assert "raised TypeError" in notes[0]


# --- AC7: production code registers no predicates for irr.test/1 ------------------------------


def test_production_code_registers_no_test_predicates() -> None:
    code = (
        "import json, sys\n"
        f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})\n"
        "import board\n"
        "import irr_common.gates\n"
        "from irr_common import board_gates\n"
        "print(json.dumps(board_gates.registered_schemas()))\n"
    )
    done = subprocess.run(  # noqa: S603 - fixed argument list
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    schemas = json.loads(done.stdout)
    assert [s for s in schemas if s.startswith("irr.test/")] == []


def test_registry_after_cleanup_holds_no_test_schemas(run: RunDir) -> None:
    register_gate(TEST_SCHEMA, near_dup)
    assert TEST_SCHEMA in registered_schemas()
    clear_gates_for_tests()
    assert [s for s in registered_schemas() if s.startswith("irr.test/")] == []
    item, _ = add(run)
    assert item.gate_tags == []


def test_skill_source_never_names_the_test_schema_in_a_registration() -> None:
    skill = REPO_ROOT / "skills" / "is-it-really-real"
    offenders = [
        path.relative_to(skill).as_posix()
        for path in sorted(skill.rglob("*.py"))
        if re.search(r"register_gate\(\s*[\"']irr\.test/", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
