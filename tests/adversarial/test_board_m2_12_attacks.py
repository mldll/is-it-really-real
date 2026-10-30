"""Adversarial tests for task M2-12 (ADR-0012, ADR-0013 sections 5-8).

Each test is an attack on the updated board rules: a predicate error makes the verdict
`UNVERIFIED` (EVIDENCE-RULES 8.3 step 0, invariant I12), a pointer outside `/result` yields no
tags (section 7), the conflict check reads every item (8.0 exception, 8.1 step 1), and `META_AI`
needs a corroborating supporting gate item from a canonical origin different from that of every
`META_AI` item (8.1 step 2). The docstring names the rule. A failing test is an attack the rules
forbid but the code allows; a strict `xfail` is one the rules as written allow but that looks
wrong, and its reason names it as an `[ARCH]` question for the maintainer.

Boards are built through the CLI (`board.py`), as an agent would. `irr.test/1` declares nothing
(any family and origin); `irr.test/2` stands in for `irr.intake/1` (declared origin `subject`).
The test predicate returns the tags listed in the cited object's `tags` field and raises on an
object with a `boom` field (a predicate bug on that output).
"""

import asyncio
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import board
import pytest
from irr_common import envelope
from irr_common.board_check import check_board
from irr_common.board_gates import (
    GateContext,
    GateTag,
    clear_gates_for_tests,
    register_gate,
    register_origin,
    strict_gates_for_tests,
)
from irr_common.board_rules import VerdictReport
from irr_common.board_store import load_board
from irr_common.cli import run_main
from irr_common.rundir import RunDir

from tests.conftest import write_test_output

FIXED_NOW = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
TEST_SCHEMA = "irr.test/1"
SUBJECT_SCHEMA = "irr.test/2"  # declared origin subject, like irr.intake/1
UPSTREAM_SCHEMA = "irr.test/3"  # no predicates: an intermediate output (keyframes-like)
QUOTE = "the photo was taken on 1 March 2026"


def tags_or_boom(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags in the object's `tags` field; raises on a `boom` field."""
    obj = ctx.target_object
    if "boom" in obj:
        raise KeyError("digital_source_type")
    return frozenset(GateTag(t) for t in obj.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_or_boom)
    register_gate(SUBJECT_SCHEMA, tags_or_boom)
    register_origin(SUBJECT_SCHEMA, "subject")
    yield
    clear_gates_for_tests()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def ok(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    code, out, err = cli(argv, capsys)
    assert code == 0, err
    return out


def new_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], *claims: str) -> RunDir:
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir(parents=True, exist_ok=True)
    subject.write_bytes(b"fake jpeg bytes")
    out = ok(
        [
            "init",
            "--run",
            str(tmp_path / "irr-runs"),
            "--subject",
            str(subject),
            "--context",
            "Flood in X on 1 March 2026",
        ],
        capsys,
    )
    line = next(x for x in out.splitlines() if x.startswith("run: "))
    run = RunDir.open(Path(line.removeprefix("run: ")))
    for kind in claims:
        ok(["claim", "add", "--run", str(run.path), "--kind", kind, "--text", f"A {kind}."], capsys)
    return run


def add(run: RunDir, capsys: pytest.CaptureFixture[str], **fields: Any) -> str:
    argv = ["evidence", "add", "--run", str(run.path)]
    values: dict[str, Any] = {"why": "Test evidence.", "origin": "subject", **fields}
    for key, value in values.items():
        argv += [f"--{key}", str(value)]
    return ok(argv, capsys)


def verdict(run: RunDir, capsys: pytest.CaptureFixture[str]) -> VerdictReport:
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    return VerdictReport.model_validate(json.loads(out)["result"])


def check_codes(run: RunDir, capsys: pytest.CaptureFixture[str]) -> dict[str, list[str | None]]:
    _, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    found: dict[str, list[str | None]] = {}
    for issue in json.loads(out)["result"]["issues"]:
        found.setdefault(issue["code"], []).append(issue["evidence_id"])
    return found


# --- I12 / 8.3 step 0: a predicate error on any item yields UNVERIFIED --------------------------


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-063, I12, 8.3 step 0, ADR-0012): a predicate "
    "error "
    "reported since the item was added disappears when an upstream output is re-run and the "
    "cited envelope stops tracing; check then reports UNTRACED_ENVELOPE (tags 'known to be "
    "none') and the verdict is released, while a working predicate with tags on the same file "
    "would have been GATES_CHANGED (verdict refused). Decide whether an item whose stored tags "
    "were unknown may become 'known none' without a new run",
)
def test_upstream_rerun_turns_a_predicate_error_into_an_untraced_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """I12 (a board with a predicate error on any item yields `UNVERIFIED`) and section 7
    (`UNTRACED_ENVELOPE` is for an envelope that is not a traced output; its tags are known to
    be none).

    Attack, with skill scripts only (no hand edit, no forged ledger line): `pages/b.json` is a
    traced output whose input is the intermediate output `frames/a.json`; its predicate raises
    (its tags could include the `C2PA_CAPTURE` that conflicts with E1's `C2PA_AI`). E2 quotes it
    as `read`, so `check` reports `PREDICATE_ERROR` and the verdict is `UNVERIFIED`. Re-running
    the script that wrote `frames/a.json` (new bytes, a new ledger line) breaks the trace of
    `pages/b.json` without touching any cited file: E2's stored tags (none) still equal the
    recomputed ones (none, untraced), the predicate error becomes `UNTRACED_ENVELOPE`, and the
    verdict is `AI_GENERATED`.
    """
    run = new_run(tmp_path, capsys, "event")
    write_test_output(run, "intake/ai.json", {"tags": ["C2PA_AI"], "note": "ai"})
    add(run, capsys, target="H:ai_generated", direction="supports", kind="computed",
        strength=20, file="intake/ai.json", family="c2pa")  # fmt: skip
    frames = write_test_output(run, "frames/a.json", {"frames": 1}, schema=UPSTREAM_SCHEMA)
    write_test_output(
        run,
        "pages/b.json",
        {"boom": True, "tags": ["C2PA_CAPTURE"], "note": QUOTE},
        inputs=[frames],
    )
    add(run, capsys, target="H:authentic", direction="supports", kind="read", strength=4,
        file="pages/b.json", quote=QUOTE, origin="domain:example.com")  # fmt: skip
    assert check_codes(run, capsys).get("PREDICATE_ERROR") == ["E2"]
    assert verdict(run, capsys).verdict == "UNVERIFIED"

    write_test_output(run, "frames/a.json", {"frames": 2}, schema=UPSTREAM_SCHEMA)  # a re-run

    codes = check_codes(run, capsys)
    report = verdict(run, capsys)
    assert codes.get("PREDICATE_ERROR") == ["E2"], codes
    assert report.verdict == "UNVERIFIED", (report.verdict, codes)


class _HiddenTags(frozenset):  # type: ignore[type-arg]
    """A frozenset whose iteration shows nothing: `set |= it` still merges its elements."""

    def __iter__(self) -> Iterator[Any]:
        return iter(())


def test_wrong_return_type_hidden_in_a_frozenset_subclass_is_a_predicate_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 7 / ADR-0012: a predicate that "returns something other than a set of tags" has
    a predicate error (`PREDICATE_ERROR`, verdict `UNVERIFIED`); I12.

    Attack (low severity: needs a pathological predicate): the predicate returns a `frozenset`
    subclass holding the plain string "LOCAL_EDIT" (not a `GateTag`) whose `__iter__` yields
    nothing. `_is_tag_set` iterates (nothing to reject), `tags |= result` merges the hidden
    element at C level, and the string equals `GateTag.LOCAL_EDIT`, so the item counts as a
    LOCAL_EDIT gate: no `PREDICATE_ERROR`, verdict `MANIPULATED`. Fixed in M2-12:
    `_is_tag_set` requires the exact types `frozenset` and `GateTag`. Strict mode is off, as at
    runtime (in strict mode the wrong type raises).
    """

    def hidden(ctx: GateContext) -> frozenset[GateTag]:
        return _HiddenTags({"LOCAL_EDIT"})

    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, hidden)
    run = new_run(tmp_path, capsys, "event")
    write_test_output(run, "match/m.json", {"class": "near_duplicate"})
    strict_gates_for_tests(False)
    try:
        add(run, capsys, target="H:manipulated", direction="supports", kind="computed",
            strength=20, file="match/m.json", family="match")  # fmt: skip
        codes = check_codes(run, capsys)
        report = verdict(run, capsys)
    finally:
        strict_gates_for_tests(True)
    assert codes.get("PREDICATE_ERROR") == ["E1"], codes
    assert report.verdict == "UNVERIFIED", report.verdict


def test_predicate_raising_a_base_exception_is_reported_as_a_predicate_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Section 7 / ADR-0012: when a predicate fails ("it raises"), the item has a predicate error
    (`PREDICATE_ERROR`), `check` exits 0 and `verdict` writes `UNVERIFIED`; I12.

    Attack (fail-closed, low severity): a predicate that raises `asyncio.CancelledError` (a
    `BaseException`, as are `GeneratorExit` and some library exceptions) escapes the
    `except (Exception, SystemExit)` of `evaluate_gate_bytes`; `check_board` and `board.py
    check` crash with the exception instead of reporting a predicate error, so no verdict file
    is written and the report cannot say why. Fixed in M2-12: every exception but
    `KeyboardInterrupt` is a predicate error.
    """

    def cancelled(ctx: GateContext) -> frozenset[GateTag]:
        raise asyncio.CancelledError

    run = new_run(tmp_path, capsys, "event")
    write_test_output(run, "match/m.json", {"tags": []})
    add(run, capsys, target="H:manipulated", direction="supports", kind="computed",
        strength=20, file="match/m.json", family="match")  # fmt: skip
    register_gate(TEST_SCHEMA, cancelled)
    try:
        result, _ = check_board(load_board(run), run)
    except BaseException as err:  # the attack is that it propagates
        pytest.fail(f"check_board raised {type(err).__name__} instead of PREDICATE_ERROR")
    assert result.predicate_errors == frozenset({"E1"})


# --- 8.1 step 2 / ADR-0013 section 7: META_AI corroboration from another origin ---------------


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-064, 8.1 step 2, ADR-0013 section 7): the "
    "corroborating item only needs a canonical origin other than every META_AI item's; origin "
    "`agent` (the agent's own observations and inferences, section 5) qualifies, so a `read` "
    "item quoting a note the agent wrote into the run corroborates unsigned AI metadata. "
    "ADR-0013 says 'a page, account or service can'; decide whether `agent` (or any origin "
    "the agent can satisfy with its own file) may corroborate META_AI",
)
def test_meta_ai_corroborated_by_the_agents_own_note(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """8.1 step 2 (`META_AI` plus a supporting gate item whose canonical origin differs from
    that of every `META_AI` item; "a page, account or service can"), ADR-0013 section 7 ("only
    with a source outside the file, for example the generator's or creator's page").

    Attack: E1 is the subject's AI metadata (`irr.test/2`, origin `subject`, `META_AI`,
    strength 20). The agent writes `notes/mine.txt` with its own opinion and cites it as `read`
    (strength 2, origin `agent`). `agent` is a canonical origin other than `subject`, so E2
    corroborates and the verdict is `AI_GENERATED` from the file's own metadata plus the
    agent's say-so.
    """
    run = new_run(tmp_path, capsys, "event")
    write_test_output(
        run, "intake/intake.json", {"tags": ["META_AI"], "note": "ai"}, schema=SUBJECT_SCHEMA
    )
    add(run, capsys, target="H:ai_generated", direction="supports", kind="computed",
        strength=20, file="intake/intake.json", family="exif")  # fmt: skip
    note = run.path / "notes" / "mine.txt"
    note.parent.mkdir()
    note.write_text("My own assessment: the picture looks AI-generated to me.\n", "utf-8")
    add(run, capsys, target="H:ai_generated", direction="supports", kind="read", strength=2,
        file="notes/mine.txt", quote="the picture looks AI-generated",
        origin="agent")  # fmt: skip
    report = verdict(run, capsys)
    assert report.verdict != "AI_GENERATED", report.deciding_gates


@pytest.mark.xfail(
    strict=True,
    reason="[ARCH] question for the maintainer (B-064, 8.1 step 2, ADR-0013 section 7, ADR-0011 "
    "decision 6): the declared origin binds only a cited file that is itself an envelope of the "
    "schema; the subject's intake envelope wrapped in another JSON object is not one, so a "
    "`read` item quoting it may carry any origin and corroborates META_AI with the file's own "
    "metadata. A plain-text restatement cannot be detected either, so decide together with "
    "test_meta_ai_corroborated_by_the_agents_own_note whether corroboration needs a source "
    "the board can attribute (a traced fetch output) rather than an agent-typed origin",
)
def test_meta_ai_corroborated_by_a_wrapped_copy_of_the_intake_envelope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """8.1 step 2 ("a second reading of the file (a `read` item quoting `intake.json`) cannot
    corroborate it"), section 5 (an item of any kind citing an envelope of a schema with a
    declared origin carries that origin).

    Attack: copy the `irr.test/2` envelope (origin `subject`, `META_AI`) into
    `notes/w.json` as `{"copy": <envelope>}` and quote its note as `read` (strength 10,
    origin `domain:example.com`). The byte copy and the `.txt` copy are refused
    (`ORIGIN_MISMATCH`), but the wrapped copy has no `cited_schema`, so any origin is
    accepted and the subject's own metadata corroborates itself: `AI_GENERATED`, `high`.
    """
    run = new_run(tmp_path, capsys, "event")
    write_test_output(
        run, "intake/intake.json", {"tags": ["META_AI"], "note": QUOTE}, schema=SUBJECT_SCHEMA
    )
    add(run, capsys, target="H:ai_generated", direction="supports", kind="computed",
        strength=20, file="intake/intake.json", family="exif")  # fmt: skip
    doc = json.loads((run.path / "intake" / "intake.json").read_text(encoding="utf-8"))
    wrapped = run.path / "notes" / "w.json"
    wrapped.parent.mkdir()
    wrapped.write_text(json.dumps({"copy": doc}), encoding="utf-8")
    add(run, capsys, target="H:ai_generated", direction="supports", kind="read", strength=10,
        file="notes/w.json", quote=QUOTE, origin="domain:example.com")  # fmt: skip
    report = verdict(run, capsys)
    assert report.verdict != "AI_GENERATED", (report.confidence, report.deciding_gates)
