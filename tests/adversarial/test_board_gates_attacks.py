"""Adversarial tests for the M1-03 gate predicate registry (evidence-auditor).

Each test is an attack on `board_gates` (as wired into `board_evidence.add_evidence`) that
succeeded against the first M1-03 implementation and is now a regression test. The docstring
names the rule of docs/EVIDENCE-RULES.md (section 7, invariant I9) or of the registry (module
docstring of `irr_common.board_gates`) it breaks. Predicates are registered for the test-only
schema `irr.test/1` and removed after each test.
"""

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common.board_evidence import EvidenceSpec, add_evidence
from irr_common.board_gates import GateContext, GateTag, clear_gates_for_tests, register_gate
from irr_common.board_model import Board, Subject, TimeValue, add_claim
from irr_common.board_store import load_board, save_board
from irr_common.cli import BadInputError, run_main
from irr_common.envelope import InputRef, UntrustedText
from irr_common.rundir import RunDir

from tests.conftest import record_test_file

RUN_ID = "20260304T050607Z-0123abcd"
TEST_SCHEMA = "irr.test/1"
CANDIDATES = [{"class": "near_duplicate", "url": "https://example.com/a"}]


def envelope_dict(**overrides: Any) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema": TEST_SCHEMA,
        "tool": "test",
        "tool_version": "0.0.0",
        "created_at": "2026-03-04T05:06:07Z",
        "run_id": RUN_ID,
        "inputs": [{"path": "input/subject.jpg", "sha256": "a" * 64}],
        "params": {},
        "result": {"candidates": CANDIDATES},
    }
    doc.update(overrides)
    return doc


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    yield
    clear_gates_for_tests()


@pytest.fixture
def run(tmp_path: Path) -> RunDir:
    """A saved board with claim C1 (time) and an `irr.test/1` envelope of this run."""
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
    save_board(run, board_, expected_revision=0)
    record_test_file(run, "match/test.json", json.dumps(envelope_dict()).encode())
    return run


def spec(**overrides: Any) -> EvidenceSpec:
    fields: dict[str, Any] = {
        "target": "C1",
        "direction": "contradicts",
        "kind": "computed",
        "strength": 8.0,
        "file": "match/test.json",
        "origin": "subject",
        "family": "match",
        "why": "An earlier near-duplicate exists.",
    }
    fields.update(overrides)
    return EvidenceSpec(**fields)


def add(run: RunDir, **overrides: Any) -> tuple[list[GateTag], list[str]]:
    _, result = add_evidence(load_board(run), run, spec(**overrides))
    return list(result.evidence.gate_tags), result.notes


def near_dup(ctx: GateContext) -> frozenset[GateTag]:
    return frozenset({GateTag.NEAR_DUP})


# --- I9: tags depend only on file content, pointer and claim values ----------------------------


def follows_agent_choices(ctx: GateContext) -> frozenset[GateTag]:
    """A predicate that reacts to everything the context shows (as any predicate may)."""
    digest = hashlib.sha256(repr(ctx).encode("utf-8")).digest()
    return frozenset(tag for tag, byte in zip(GateTag, digest, strict=False) if byte % 2)


def test_direction_and_kind_never_change_tags(run: RunDir) -> None:
    """I9: gate tags depend only on the cited file content, pointer and claim values.

    `direction` and `kind` are agent-provided fields, yet `GateContext` hands them to every
    predicate, so the same file, pointer and claims yield different tags when the agent flips
    them (AC3 only varies why/family/origin/strength). Fixed by leaving both out of the
    context; this predicate reacts to everything the context shows.
    """
    register_gate(TEST_SCHEMA, follows_agent_choices)
    baseline, _ = add(run)
    flipped, _ = add(run, direction="supports")
    observed, _ = add(run, kind="observed", family=None, strength=2.0, origin="agent")
    assert baseline[0]  # the predicate does produce tags here
    assert flipped == baseline
    assert observed == baseline


# --- Only valid irr envelopes yield tags; anything else an empty set, never a crash ------------


def test_envelope_spelled_with_schema_field_name_is_not_a_crash(run: RunDir) -> None:
    """Registry rule: only files that parse as an irr envelope can yield tags; anything else
    yields an empty set (and add_evidence refuses with exit 2 or accepts, never exit 70).

    `Envelope` has `populate_by_name=True`, so a file with the key `schema_` instead of
    `schema` passes `parse_any_envelope` (and the `computed` intake check), then
    `evaluate_gate_bytes` does `document["schema"]` and raises KeyError: `evidence add` dies
    with an internal error (exit 70) for any such .json file, even with no predicate registered.
    """
    doc = envelope_dict()
    doc["schema_"] = doc.pop("schema")
    (run.path / "match" / "alias.json").write_text(json.dumps(doc), encoding="utf-8")
    register_gate(TEST_SCHEMA, near_dup)
    for kind, extra in (("observed", {"family": None, "strength": 2.0}), ("computed", {})):
        try:
            tags, _ = add(run, file="match/alias.json", kind=kind, **{"origin": "agent", **extra})
        except BadInputError:
            continue  # refused as invalid input: acceptable
        assert tags == []


def test_alias_envelope_via_cli_exits_2_or_0_not_70(run: RunDir) -> None:
    """Same rule through `board.py evidence add`: an internal error (70) is a crash."""
    doc = envelope_dict()
    doc["schema_"] = doc.pop("schema")
    (run.path / "match" / "alias.json").write_text(json.dumps(doc), encoding="utf-8")
    argv = [
        *("evidence", "add", "--run", str(run.path), "--target", "C1"),
        *("--direction", "contradicts", "--kind", "computed", "--strength", "8"),
        *("--file", "match/alias.json", "--family", "match"),
        *("--origin", "subject", "--why", "An earlier near-duplicate exists."),
    ]
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    assert exc.value.code in (0, 2)


# --- A failing predicate: no tags and a warning, never a crash ---------------------------------


def test_predicate_calling_sys_exit_is_not_a_silent_success(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    """Registry rule: a predicate raising an exception yields an empty set and a board warning
    (never a crash, never a tag).

    `evaluate_gate_bytes` catches `Exception` only. A predicate that raises SystemExit (a stray
    `sys.exit`, argparse in a helper) escapes `add_evidence`, and `run_main` passes SystemExit
    through: `board.py evidence add` exits 0 with no summary and nothing written, so the agent
    sees success for evidence that was never added.
    """

    def exits(ctx: GateContext) -> frozenset[GateTag]:
        raise SystemExit(0)

    register_gate(TEST_SCHEMA, exits)
    argv = [
        *("evidence", "add", "--run", str(run.path), "--target", "C1"),
        *("--direction", "contradicts", "--kind", "computed", "--strength", "8"),
        *("--file", "match/test.json", "--family", "match"),
        *("--origin", "subject", "--why", "An earlier near-duplicate exists."),
    ]
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    added = load_board(run).evidence
    if exc.value.code == 0:
        assert len(added) == 1
        assert added[0].gate_tags == []
        assert f"for {TEST_SCHEMA} raised SystemExit" in capsys.readouterr().out
