"""Tests for board.py check, rank and verdict (task M1-06), by acceptance criterion.

Boards are built through the CLI. Gate tags come from a test-only predicate for `irr.test/1`
that returns the tags listed in the cited object's `tags` field, so a file "shows" exactly the
tags written into it.
"""

import hashlib
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import board
import irr_common
import pytest
from irr_common import envelope
from irr_common.board_check import CheckIssue, CheckResult, check_board
from irr_common.board_gates import GateContext, GateTag, clear_gates_for_tests, register_gate
from irr_common.board_rules import RankResult, VerdictReport
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.cli import ExitCode, run_main
from irr_common.envelope import Envelope
from irr_common.outputs import read_ledger, recorded_output
from irr_common.rundir import RunDir
from pydantic import ValidationError

from tests.conftest import record_fetch, record_fetched_text, write_test_output
from tests.test_gates_intake import write_plain_intake

FIXED_NOW = datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC)
TEST_SCHEMA = "irr.test/1"
MERGE_FILE = "fetch/mirror.json"
QUOTE = "the photo was taken on 1 March 2026"
PAGE_TEXT = f"Local news. Residents said {QUOTE} near the bridge.\n"
VERDICT_FILE = "report/verdict.json"


def tags_from_file(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate: the tags listed in the cited object's `tags` field."""
    return frozenset(GateTag(t) for t in ctx.target_object.get("tags", ()))


@pytest.fixture(autouse=True)
def registry() -> Iterator[None]:
    clear_gates_for_tests()
    register_gate(TEST_SCHEMA, tags_from_file)
    yield
    clear_gates_for_tests()


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(envelope, "utc_now", lambda: FIXED_NOW)


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Run board.py through run_main, as the script entry point does; return code, out, err."""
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


def write_envelope_file(run: RunDir, rel: str, result: dict[str, Any]) -> None:
    """A recorded `irr.test/1` output of the run that traces to the subject (ADR-0011)."""
    write_test_output(run, rel, result)


def new_run(tmp_path: Path, capsys: pytest.CaptureFixture[str], *claims: str) -> RunDir:
    """A run with the given claim kinds (C1, C2, ...) and a few citable files."""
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
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    run = RunDir.open(Path(run_line.removeprefix("run: ")))
    for kind in claims:
        ok(
            ["claim", "add", "--run", str(run.path), "--kind", kind, "--text", f"A {kind} claim."],
            capsys,
        )
    write_plain_intake(run)  # every subject file is measured (ADR-0028 Q3 (b) 1, M6-09)
    record_fetched_text(run, "https://example.com/news", PAGE_TEXT, rel="pages/abc.txt")
    record_fetched_text(run, "https://b.org/mirror", PAGE_TEXT, rel="pages/mirror.txt")
    # mirror.org redirects to the example.com page: the object an origin merge cites.
    record_fetch(
        run,
        "https://example.com/news",
        PAGE_TEXT,
        rel="pages/redirected.txt",
        requested_url="https://mirror.org/news",
        fetch_rel=MERGE_FILE,
    )
    (run.path / "crops").mkdir()
    (run.path / "crops" / "c1.png").write_bytes(b"\x89PNG\r\n\x1a\n fake crop")
    return run


def add(run: RunDir, capsys: pytest.CaptureFixture[str], **fields: Any) -> None:
    argv = ["evidence", "add", "--run", str(run.path)]
    defaults: dict[str, Any] = {"why": "Test evidence.", "origin": "subject"}
    for key, value in {**defaults, **fields}.items():
        argv += [f"--{key}", str(value)]
    ok(argv, capsys)


def add_read(run: RunDir, capsys: pytest.CaptureFixture[str], **fields: Any) -> None:
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "supports",
        "kind": "read",
        "strength": 4,
        "file": "pages/abc.txt",
        "quote": QUOTE,
        "origin": "domain:example.com",
    }
    add(run, capsys, **{**values, **fields})


def add_computed(
    run: RunDir, capsys: pytest.CaptureFixture[str], rel: str, tags: list[str], **fields: Any
) -> None:
    write_envelope_file(run, rel, {"tags": tags, "output": rel})  # distinct bytes per output
    values: dict[str, Any] = {
        "target": "C1",
        "direction": "contradicts",
        "kind": "computed",
        "strength": 20,
        "file": rel,
        "family": "firstseen",
    }
    add(run, capsys, **{**values, **fields})


def edit_board(run: RunDir, change: Any) -> None:
    """Edit board.json by hand, as an agent could."""
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data["result"])
    path.write_text(json.dumps(data), encoding="utf-8")


def issues(out: str) -> dict[str, list[dict[str, Any]]]:
    doc = json.loads(out)
    by_code: dict[str, list[dict[str, Any]]] = {}
    for issue in doc["result"]["issues"]:
        by_code.setdefault(issue["code"], []).append(issue)
    return by_code


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# --- AC1: a deleted or edited cited file fails check and refuses verdict (I5) ------------------


@pytest.mark.parametrize("change", ["delete", "edit"])
def test_changed_cited_file_fails_check_and_refuses_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: str
) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    cited = run.path / "pages" / "abc.txt"
    if change == "delete":
        cited.unlink()
    else:
        cited.write_text(PAGE_TEXT + "Edited later.\n", encoding="utf-8")
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    expected = "FILE_MISSING" if change == "delete" else "FILE_CHANGED"
    assert [i["evidence_id"] for i in issues(out)[expected]] == ["E1"]

    code, out, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert expected in out
    assert not (run.path / VERDICT_FILE).exists()


def test_changed_merge_file_fails_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "event")
    ok(
        [
            "origins",
            "merge",
            "--run",
            str(run.path),
            "--into",
            "domain:example.com",
            "--from",
            "domain:mirror.org",
            "--file",
            MERGE_FILE,
            "--pointer",
            "/result/items/0",
            "--why",
            "Reposts the article.",
        ],
        capsys,
    )
    (run.path / MERGE_FILE).write_text("changed", encoding="utf-8")
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert "MERGE_FILE_CHANGED" in issues(out)
    (run.path / MERGE_FILE).unlink()
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert issues(out)["MERGE_FILE_MISSING"][0]["evidence_id"] is None


def test_hard_linked_cited_file_is_outside_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    cited = run.path / "pages" / "abc.txt"
    outside = tmp_path / "outside.txt"
    os.link(cited, outside)
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert "FILE_OUTSIDE_RUN" in issues(out)


def test_unknown_target_is_a_violation(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    edit_board(run, lambda b: b["evidence"][0].update(target="C9"))
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert [i["evidence_id"] for i in issues(out)["TARGET_UNKNOWN"]] == ["E1"]


def test_pointer_that_no_longer_resolves_is_a_violation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time")
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"], pointer="/result")
    edit_board(run, lambda b: b["evidence"][0].update(pointer="/result/missing"))
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert "POINTER_UNRESOLVED" in issues(out)


def test_computed_item_must_cite_an_output_of_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A read item relabelled `computed` by hand would escape the read cap (10 -> 20)."""
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    edit_board(
        run, lambda b: b["evidence"][0].update(kind="computed", family="match", strength=20.0)
    )
    code, _, err = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.BAD_INPUT  # a computed item without cited_schema does not load
    assert "cited_schema" in err
    edit_board(run, lambda b: b["evidence"][0].update(cited_schema=TEST_SCHEMA))
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert [i["evidence_id"] for i in issues(out)["COMPUTED_NOT_OUTPUT"]] == ["E1"]
    assert [i["evidence_id"] for i in issues(out)["SCHEMA_CHANGED"]] == ["E1"]


def test_hand_written_gate_tags_are_a_violation(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys, target="H:authentic")
    edit_board(run, lambda b: b["evidence"][0].update(gate_tags=["C2PA_CAPTURE"]))
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert [i["evidence_id"] for i in issues(out)["GATES_CHANGED"]] == ["E1"]
    _, tags = check_board(load_board(run), run)
    assert tags["E1"] == frozenset()


# --- AC2: a hand-edited quote absent from its file is QUOTE_MISSING ----------------------------


def test_hand_edited_quote_absent_from_file_is_quote_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    edit_board(run, lambda b: b["evidence"][0].update(quote="the photo was taken in 2019"))
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert [i["evidence_id"] for i in issues(out)["QUOTE_MISSING"]] == ["E1"]
    code, _, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert not (run.path / VERDICT_FILE).exists()


# --- AC3: a clean board: check exit 0, verdict writes a valid envelope with all inputs ----------


def test_clean_board_check_passes_and_verdict_records_inputs(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time")
    add_read(run, capsys, direction="contradicts")
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"])
    add(
        run,
        capsys,
        target="H:authentic",
        direction="supports",
        kind="observed",
        strength=2,
        file="crops/c1.png",
        origin="agent",
    )
    ok(
        [
            "origins",
            "merge",
            "--run",
            str(run.path),
            "--into",
            "domain:example.com",
            "--from",
            "domain:mirror.org",
            "--file",
            MERGE_FILE,
            "--pointer",
            "/result/items/0",
            "--why",
            "Reposts the article.",
        ],
        capsys,
    )
    code, out, err = cli(["check", "--run", str(run.path)], capsys)
    assert code == 0, out + err

    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert out.rstrip().endswith(f"-> {(run.path / VERDICT_FILE).as_posix()}")
    doc = Envelope[VerdictReport].model_validate_json(
        (run.path / VERDICT_FILE).read_text(encoding="utf-8")
    )
    assert doc.schema_ == "irr.verdict/1"
    assert doc.tool == "board"
    assert doc.run_id == run.run_id
    assert doc.result.verdict == "OUT_OF_CONTEXT"
    expected = {
        rel: sha(run.path / rel)
        for rel in (
            BOARD_FILE,
            "pages/abc.txt",
            "timeline/firstseen.json",
            "crops/c1.png",
            MERGE_FILE,
        )
    }
    assert {ref.path: ref.sha256 for ref in doc.inputs} == expected
    assert [ref.path for ref in doc.inputs] == sorted(expected)


def test_verdict_summary_lists_statuses_gates_and_notes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time", "place")
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"])
    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert "verdict: OUT_OF_CONTEXT" in out
    assert "confidence: medium" in out
    assert "integrity: UNKNOWN" in out
    assert "C1 (time): CONTRADICTED" in out
    assert "C2 (place): UNVERIFIED" in out
    assert "EARLIER_COPY" in out
    assert "E1" in out
    assert len(out.splitlines()) <= 25


def test_verdict_out_is_refused_under_input_and_outside_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """B-001: outputs never go into input/ (read-only subject copies) or outside the run."""
    run = new_run(tmp_path, capsys, "event")
    for out_path in ("input/verdict.json", "Input/x/verdict.json", str(tmp_path / "v.json")):
        code, _, err = cli(["verdict", "--run", str(run.path), "--out", out_path], capsys)
        assert code == ExitCode.REFUSED, err
    assert not (run.path / "input" / "verdict.json").exists()
    assert not (tmp_path / "v.json").exists()
    code, _, _ = cli(["verdict", "--run", str(run.path), "--out", BOARD_FILE], capsys)
    assert code == ExitCode.REFUSED
    assert load_board(run).revision == 2
    ok(["verdict", "--run", str(run.path), "--out", "report/other.json"], capsys)
    assert (run.path / "report" / "other.json").is_file()


def test_verdict_out_never_overwrites_a_cited_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "time")
    add_read(run, capsys)
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"])
    for cited in ("pages/abc.txt", "timeline/firstseen.json", "Pages/ABC.txt"):
        before = {p: sha(run.path / p) for p in ("pages/abc.txt", "timeline/firstseen.json")}
        code, _, err = cli(["verdict", "--run", str(run.path), "--out", cited], capsys)
        assert code == ExitCode.REFUSED, err
        assert {p: sha(run.path / p) for p in before} == before
    assert cli(["check", "--run", str(run.path)], capsys)[0] == 0


def test_refused_verdict_creates_no_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    (run.path / "pages" / "abc.txt").unlink()
    code, _, _ = cli(["verdict", "--run", str(run.path), "--out", "newdir/v.json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert not (run.path / "newdir").exists()


def test_verdict_is_recorded_in_the_output_ledger(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M2-10 criterion 6: the verdict is recorded like any output; ADR-0011 decision 2 keeps it
    out of evidence by schema, and a refused --out under .irr/ writes nothing."""
    run = new_run(tmp_path, capsys, "event")
    code, _, _ = cli(["verdict", "--run", str(run.path), "--out", ".IRR/v.json"], capsys)
    assert code == ExitCode.REFUSED
    fetches = read_ledger(run)  # init's record, the fixture's intake record, fetched pages
    assert {r.schema_ for r in fetches} == {"irr.board-init/1", "irr.fetch/1", "irr.intake/1"}
    ok(["verdict", "--run", str(run.path)], capsys)
    path = run.path / VERDICT_FILE
    [record] = read_ledger(run)[len(fetches) :]
    assert (record.path, record.sha256, record.schema_) == (
        VERDICT_FILE,
        sha(path),
        "irr.verdict/1",
    )
    assert (record.tool, record.tool_version) == ("board", irr_common.__version__)
    assert recorded_output(run, VERDICT_FILE, sha(path), "irr.verdict/1") is None


def test_hard_linked_merge_file_is_outside_the_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event")
    ok(
        ["origins", "merge", "--run", str(run.path), "--into", "domain:example.com", "--from",
         "domain:mirror.org", "--file", MERGE_FILE, "--pointer", "/result/items/0", "--why",
         "Reposts the article."],
        capsys,
    )  # fmt: skip
    os.link(run.path / MERGE_FILE, tmp_path / "elsewhere.txt")
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert [i["evidence_id"] for i in issues(out)["FILE_OUTSIDE_RUN"]] == [None]


# --- AC4: rank --json and verdict --json are deterministic and validate ------------------------


def scored_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    run = new_run(tmp_path, capsys, "time", "event")
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"])
    add_read(run, capsys, target="C2", strength=3)
    add_read(run, capsys, target="C2", strength=5, file="pages/mirror.txt", origin="domain:b.org")
    add(
        run,
        capsys,
        target="H:ai_generated",
        direction="supports",
        kind="detector",
        family="ai-detector:x",
        strength=3,
        file="crops/c1.png",
    )
    return run


def test_rank_json_is_sorted_deterministic_and_valid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = scored_run(tmp_path, capsys)
    first = ok(["rank", "--run", str(run.path), "--json"], capsys)
    assert ok(["rank", "--run", str(run.path), "--json"], capsys) == first
    doc = Envelope[RankResult].model_validate_json(first)
    assert doc.schema_ == "irr.rank/1"
    targets = [t.target for t in doc.result.targets]
    # |ln 20| > ln 15 > ln 3 > 0 (ties in claim, hypothesis order)
    assert targets == ["C1", "C2", "H:ai_generated", "H:authentic", "H:manipulated"]
    # Ties keep target order: hypotheses in EVIDENCE-RULES order, not alphabetical.
    tied = ok(["rank", "--run", str(new_run(tmp_path / "t", capsys).path), "--json"], capsys)
    assert [t.target for t in Envelope[RankResult].model_validate_json(tied).result.targets] == [
        "H:authentic",
        "H:manipulated",
        "H:ai_generated",
    ]
    scores = [abs(t.score) for t in doc.result.targets]
    assert scores == sorted(scores, reverse=True)
    assert doc.result.targets[1].groups[0].evidence_ids == ["E3"]  # domain:b.org first


def test_rank_summary_lists_targets(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = scored_run(tmp_path, capsys)
    out = ok(["rank", "--run", str(run.path)], capsys)
    lines = out.splitlines()
    assert lines[1].startswith("C1 -2.996")
    assert "E1" in lines[1]
    assert not out.rstrip().splitlines()[-1].startswith("->")


def test_verdict_json_is_deterministic_and_valid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = scored_run(tmp_path, capsys)
    first = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    stored = (run.path / VERDICT_FILE).read_text(encoding="utf-8")
    assert first == stored
    assert ok(["verdict", "--run", str(run.path), "--json"], capsys) == first
    doc = Envelope[VerdictReport].model_validate_json(first)
    assert doc.result.verdict == "OUT_OF_CONTEXT"
    assert doc.result.claims == {"C1": "CONTRADICTED", "C2": "SUPPORTED"}


def test_check_json_is_sorted_and_valid(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "source", "other")
    add_read(run, capsys, strength=40)
    add_read(run, capsys, target="C2", strength=12, file="pages/mirror.txt", origin="domain:b.org")
    (run.path / "pages" / "abc.txt").unlink()
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    result = Envelope[CheckResult].model_validate_json(out).result
    keys = [(i.level, i.code, i.evidence_id or "") for i in result.issues]
    assert keys == sorted(keys)
    assert keys[0][0] == "violation"
    assert keys[-1][0] == "warning"
    code2, out2, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert (code2, out2) == (code, out)


def test_check_issue_codes_match_their_level() -> None:
    with pytest.raises(ValidationError, match="not a warning code"):
        CheckIssue(level="warning", code="FILE_CHANGED", evidence_id=None, message="x")
    with pytest.raises(ValidationError, match="code"):
        CheckIssue.model_validate(
            {"level": "violation", "code": "NOT_A_CODE", "evidence_id": None, "message": "x"}
        )


# --- AC5: warnings never change the exit code ---------------------------------------------------


def test_board_without_context_claim_warns_and_passes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "source", "other")
    add_read(run, capsys, strength=40)  # clamped to 10
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    found = issues(out)
    assert set(found) == {"NO_CONTEXT_CLAIM", "CLAIM_UNTESTED", "STRENGTH_CLAMPED"}
    assert all(i["level"] == "warning" for group in found.values() for i in group)
    assert "C2" in found["CLAIM_UNTESTED"][0]["message"]
    assert found["STRENGTH_CLAMPED"][0]["evidence_id"] == "E1"


def test_context_claim_silences_no_context_claim(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for kind in ("time", "place", "event"):
        run = new_run(tmp_path / kind, capsys, kind)
        _, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
        assert "NO_CONTEXT_CLAIM" not in issues(out)


def test_weak_only_counts_strength_one_as_weak(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event", "time")
    add(run, capsys, target="C1", direction="supports", kind="observed", strength=3,
        file="crops/c1.png", origin="agent")  # fmt: skip
    add_read(run, capsys, target="C1", strength=1)
    add_read(run, capsys, target="C2", strength=2)  # a gate item: not weak
    add(run, capsys, target="H:ai_generated", direction="supports", kind="detector",
        family="ai-detector:x", strength=3, file="crops/c1.png")  # fmt: skip
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    weak = [i["message"] for i in issues(out)["WEAK_ONLY"]]
    assert len(weak) == 2
    assert weak[0].startswith("C1 ")
    assert "E1, E2" in weak[0]
    assert weak[1].startswith("H:ai_generated ")


def test_integrity_conflict_is_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = new_run(tmp_path, capsys, "event")
    add_computed(run, capsys, "intake/a.json", ["C2PA_CAPTURE"], target="H:authentic",
                 direction="supports", family="c2pa")  # fmt: skip
    add_computed(run, capsys, "intake/b.json", ["META_AI"], target="H:ai_generated",
                 direction="supports", family="exif")  # fmt: skip
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    assert issues(out)["INTEGRITY_CONFLICT"][0]["message"].startswith("conflict: ")
    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert "verdict: UNVERIFIED" in out


def test_predicate_error_is_a_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "event")
    write_envelope_file(run, "match/m.json", {"tags": []})
    add(run, capsys, target="C1", direction="supports", kind="computed", strength=5,
        family="match", file="match/m.json")  # fmt: skip
    clear_gates_for_tests()

    def always_fails(ctx: GateContext) -> frozenset[GateTag]:
        raise RuntimeError("bug")

    register_gate(TEST_SCHEMA, always_fails)
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    assert issues(out)["PREDICATE_ERROR"][0]["evidence_id"] == "E1"


def raises_on_meta_ai(ctx: GateContext) -> frozenset[GateTag]:
    """Test predicate with a bug: it fails on every object listing META_AI."""
    if "META_AI" in ctx.target_object.get("tags", ()):
        raise KeyError("digital_source_type")
    return frozenset()


def authentic_board(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A board that is AUTHENTIC: a signed capture for H:authentic and the time claim C1."""
    run = new_run(tmp_path, capsys, "time")
    add_computed(run, capsys, "intake/a.json", ["C2PA_CAPTURE"], target="H:authentic",
                 direction="supports", family="c2pa")  # fmt: skip
    add_computed(run, capsys, "intake/b.json", ["C2PA_CAPTURE"], target="C1",
                 direction="supports", family="c2pa-time")  # fmt: skip
    assert "verdict: AUTHENTIC" in ok(["verdict", "--run", str(run.path)], capsys)
    return run


def test_predicate_error_since_add_gives_unverified_and_writes_the_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M2-12 AC1 (ADR-0012): a META_AI item whose predicate raises on a board that would
    otherwise be AUTHENTIC; check exits 0 and verdict writes UNVERIFIED."""
    run = authentic_board(tmp_path, capsys)
    register_gate(TEST_SCHEMA, raises_on_meta_ai)
    add_computed(run, capsys, "intake/c.json", ["META_AI"], target="H:ai_generated",
                 direction="supports", family="exif", strength=5)  # fmt: skip
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    assert [i["evidence_id"] for i in issues(out)["PREDICATE_ERROR"]] == ["E3"]
    result, _ = check_board(load_board(run), run)
    assert result.predicate_errors == frozenset({"E3"})
    out = ok(["verdict", "--run", str(run.path), "--json"], capsys)
    report = VerdictReport.model_validate(json.loads(out)["result"])
    assert (report.verdict, report.confidence, report.integrity) == (
        "UNVERIFIED",
        "none",
        "AUTHENTIC_CAPTURE",
    )
    assert report.claims == {"C1": "SUPPORTED"}
    assert (
        "predicate error: E3 (intake/c.json): gate tags unknown (irr.test/1); the verdict is "
        "UNVERIFIED until the error is fixed" in report.notes
    )
    assert any(
        f.startswith("the computed tags alone give AUTHENTIC") for f in report.secondary_findings
    )
    written = json.loads((run.path / VERDICT_FILE).read_text(encoding="utf-8"))
    assert written["result"]["verdict"] == "UNVERIFIED"
    assert any(w.startswith("PREDICATE_ERROR E3: ") for w in written["warnings"])


def test_predicate_error_after_add_is_gates_changed_naming_a_skill_update(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ADR-0012, ADR-0013 section 8 (B-035, M2-12 AC6): an item tagged while its predicate
    worked; a later failure (a skill update under the run) changes the recomputed tags, so
    verdict refuses and the message names the cause and the remedy."""
    run = authentic_board(tmp_path, capsys)
    add_computed(run, capsys, "intake/c.json", ["META_AI"], target="H:ai_generated",
                 direction="supports", family="exif", strength=5)  # fmt: skip
    register_gate(TEST_SCHEMA, raises_on_meta_ai)
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == ExitCode.CHECK_FAILED
    [changed] = issues(out)["GATES_CHANGED"]
    assert changed["evidence_id"] == "E3"
    assert changed["message"].endswith(  # the two remedies of ADR-0031 section 1
        "if the skill was updated during this run, predicates or their data changed: run the "
        "script that wrote intake/c.json again onto a new path (--out), withdraw E3 and add it "
        "again citing the new record, or start a new run (ADR-0031 section 1)"
    )
    code, _, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED


def test_untraced_envelope_note_is_not_a_predicate_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """M2-11, M2-12: a read item quoting an envelope that no script of this run wrote has no
    tags, known to be none: the warning UNTRACED_ENVELOPE, and the verdict still holds."""
    run = authentic_board(tmp_path, capsys)
    doc = {
        "schema": TEST_SCHEMA,
        "tool": "test",
        "tool_version": "0.0.0",
        "created_at": "2026-03-04T05:06:07Z",
        "run_id": run.run_id,
        "inputs": [ref.model_dump() for ref in load_board(run).subject_files],
        "params": {},
        "result": {"tags": ["META_AI"], "note": QUOTE},
    }
    (run.path / "pages" / "copy.json").write_text(json.dumps(doc), encoding="utf-8")
    # An untraced envelope cited as inferred: read items may not quote it (READ_NOT_FETCHED).
    add(run, capsys, target="H:authentic", direction="supports", kind="inferred", strength=2,
        file="pages/copy.json", origin="agent")  # fmt: skip
    code, out, _ = cli(["check", "--run", str(run.path), "--json"], capsys)
    assert code == 0
    found = issues(out)
    assert [i["evidence_id"] for i in found["UNTRACED_ENVELOPE"]] == ["E3"]
    assert "PREDICATE_ERROR" not in found
    assert "verdict: AUTHENTIC" in ok(["verdict", "--run", str(run.path)], capsys)


# --- AC6: end-to-end scenarios from irr.test/1 files -------------------------------------------


def test_scenario_out_of_context(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "time", "place")
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"], strength=20)
    add_computed(run, capsys, "timeline/wayback.json", ["EARLIER_COPY"], strength=10,
                 family="wayback", origin="service:wayback")  # fmt: skip
    add_read(run, capsys, target="C2", direction="supports", strength=3)
    assert cli(["check", "--run", str(run.path)], capsys)[0] == 0
    ok(["verdict", "--run", str(run.path)], capsys)
    report = (
        Envelope[VerdictReport]
        .model_validate_json((run.path / VERDICT_FILE).read_text(encoding="utf-8"))
        .result
    )
    assert report.verdict == "OUT_OF_CONTEXT"
    assert report.confidence == "high"  # two origins, ratio 1/200
    assert [(g.target, g.tag, g.evidence_ids) for g in report.deciding_gates] == [
        ("C1", GateTag.EARLIER_COPY, ["E1", "E2"])
    ]
    assert report.claims == {"C1": "CONTRADICTED", "C2": "UNVERIFIED"}


def test_scenario_weak_only(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "event")
    write_envelope_file(run, "intake/i.json", {"tags": ["C2PA_CAPTURE"]})
    add(run, capsys, target="H:authentic", direction="supports", kind="inferred", strength=2,
        file="crops/c1.png", origin="agent")  # fmt: skip
    # M5-05 (ADR-0025 section 1): a detector item never targets H:authentic, so the weak item
    # citing the capture tag is an inferred one.
    add(run, capsys, target="H:authentic", direction="supports", kind="inferred", strength=2,
        file="intake/i.json", origin="agent")  # fmt: skip
    add(run, capsys, target="C1", direction="supports", kind="inferred", strength=2,
        file="crops/c1.png", origin="agent")  # fmt: skip
    code, out, _ = cli(["check", "--run", str(run.path)], capsys)
    assert code == 0
    assert "WEAK_ONLY" in out
    out = ok(["verdict", "--run", str(run.path)], capsys)
    assert "verdict: UNVERIFIED" in out
    report = (
        Envelope[VerdictReport]
        .model_validate_json((run.path / VERDICT_FILE).read_text(encoding="utf-8"))
        .result
    )
    assert report.verdict == "UNVERIFIED"
    assert report.confidence == "none"
    assert any(n.startswith("not counted: E2 carries C2PA_CAPTURE") for n in report.notes)
    assert any(n.startswith("missing: ") for n in report.notes)
    doc = json.loads((run.path / VERDICT_FILE).read_text(encoding="utf-8"))
    assert any(w.startswith("WEAK_ONLY: ") for w in doc["warnings"])


def test_scenario_tampered_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run = new_run(tmp_path, capsys, "time")
    add_computed(run, capsys, "timeline/firstseen.json", ["EARLIER_COPY"])
    ok(["verdict", "--run", str(run.path)], capsys)
    (run.path / VERDICT_FILE).unlink()
    write_envelope_file(run, "timeline/firstseen.json", {"tags": ["EARLIER_COPY"], "x": 1})
    code, out, _ = cli(["check", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert "FILE_CHANGED" in out
    code, out, _ = cli(["verdict", "--run", str(run.path)], capsys)
    assert code == ExitCode.CHECK_FAILED
    assert "refused" in out
    assert not (run.path / VERDICT_FILE).exists()


# --- Script contract: usage errors, help ---------------------------------------------------------


@pytest.mark.parametrize("command", ["check", "rank", "verdict"])
def test_missing_run_or_board_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], command: str
) -> None:
    code, _, _ = cli([command, "--run", str(tmp_path / "missing")], capsys)
    assert code == ExitCode.BAD_INPUT
    empty = tmp_path / "20260101T000000Z-deadbeef"
    empty.mkdir()
    code, _, err = cli([command, "--run", str(empty)], capsys)
    assert code == ExitCode.BAD_INPUT
    assert "no board" in err


def test_non_canonical_origin_in_board_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An origin whose canonical form differs (hand edit or another suffix list) is refused."""
    run = new_run(tmp_path, capsys, "event")
    add_read(run, capsys)
    edit_board(run, lambda b: b["evidence"][0].update(origin="domain:www.example.com"))
    code, _, err = cli(["check", "--run", str(run.path)], capsys)
    assert code == ExitCode.BAD_INPUT
    assert "not normalised" in err


@pytest.mark.parametrize(
    ("command", "phrase"),
    [
        ("check", "does not mean"),
        ("rank", "not a verdict"),
        ("verdict", "does not mean"),
    ],
)
def test_help_states_what_results_do_not_mean(
    capsys: pytest.CaptureFixture[str], command: str, phrase: str
) -> None:
    code, out, _ = cli([command, "--help"], capsys)
    assert code == 0
    assert phrase in " ".join(out.split())
