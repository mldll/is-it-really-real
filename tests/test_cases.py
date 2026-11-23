"""Regression cases replayed offline by `scripts/dev/run_case.py` (task M3-07).

One test per `cases/*/case.json` marked `"offline": true`, so a later case needs no new test
code; then the runner's own behaviour on the first case: what a pass checks, how a failed
checkpoint is reported, and that a case reaches no network.
"""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import run_case

from tests.conftest import REPO_ROOT

CASES = REPO_ROOT / "cases"
OFFLINE = sorted(
    p.parent for p in CASES.glob("*/case.json") if json.loads(p.read_text("utf-8")).get("offline")
)
OOC = CASES / "ooc-0001"


@pytest.fixture(autouse=True)
def offline(no_real_network: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """AC5: sockets and DNS fail, and the scripts run with IRR_OFFLINE=1."""
    monkeypatch.setenv("IRR_OFFLINE", "1")


def copy_case(tmp_path: Path) -> Path:
    target = tmp_path / "case"
    shutil.copytree(OOC, target)
    return target


def edit_case(case: Path, change: Any) -> None:
    path = case / "case.json"
    data = json.loads(path.read_text("utf-8"))
    change(data)
    path.write_text(json.dumps(data), "utf-8")


@pytest.mark.slow
@pytest.mark.parametrize("case", OFFLINE, ids=[p.name for p in OFFLINE])
def test_every_offline_case_reaches_its_expected_outcome(case: Path) -> None:
    outcomes = run_case.run_case(case)
    assert outcomes
    assert [(o.scenario, o.problem) for o in outcomes] == [(o.scenario, None) for o in outcomes]


@pytest.mark.slow
def test_ooc_0001_is_out_of_context_through_earlier_copy_and_its_variant_is_unverified() -> None:
    assert OOC in OFFLINE
    main, late = run_case.run_case(OOC)
    assert main.verdict is not None
    assert late.verdict is not None
    # AC1
    assert (main.verdict["verdict"], main.verdict["confidence"]) == ("OUT_OF_CONTEXT", "medium")
    assert [g["tag"] for g in main.verdict["deciding_gates"]] == ["EARLIER_COPY"]
    assert main.verdict["deciding_gates"][0]["origins"] == ["domain:example.org"]
    # AC3: the claim starts less than 24 hours after the archived copy
    assert late.scenario == "claim-after-capture"
    assert late.verdict["verdict"] == "UNVERIFIED"
    assert "EARLIER_COPY" not in [g["tag"] for g in late.verdict["deciding_gates"]]


def test_the_case_checks_the_ac2_checkpoints() -> None:
    case = run_case.load_case(OOC)
    points = {(p.file, p.pointer): p.equals for p in case.checkpoints if not isinstance(p, str)}
    assert points[("match/match.json", "/result/candidates/1/class")] == "recompressed"
    assert points[("timeline/firstseen.json", "/result/earliest/candidate")] == "M2"
    assert points[("timeline/firstseen.json", "/result/candidates/0/archived_at")] == (
        "2015-03-01T12:00:00Z"
    )
    assert points[("board.json", "/result/evidence/0/origin")] == "domain:example.org"
    assert all(item.origin is None for item in case.evidence)  # derived, not declared


@pytest.mark.slow
def test_a_failed_checkpoint_names_the_file_and_pointer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case = copy_case(tmp_path)

    def wrong_date(data: dict[str, Any]) -> None:
        for point in data["checkpoints"]:
            if isinstance(point, dict) and point["pointer"].endswith("/archived_at"):
                point["equals"] = "2016-01-01T00:00:00Z"

    edit_case(case, wrong_date)
    assert run_case.main([str(case)]) == 1
    out = capsys.readouterr().out
    assert "[main]" in out
    assert "FAIL" in out
    assert "timeline/firstseen.json /result/candidates/0/archived_at" in out
    assert "expected '2016-01-01T00:00:00Z', found '2015-03-01T12:00:00Z'" in out
    assert "[claim-after-capture]: UNVERIFIED: ok" in out


@pytest.mark.slow
def test_a_pointer_that_does_not_resolve_is_a_mismatch(tmp_path: Path) -> None:
    case = copy_case(tmp_path)
    edit_case(case, lambda d: d["checkpoints"].append(
        {"file": "board.json", "pointer": "/result/nothing", "equals": 1}))  # fmt: skip
    main, _ = run_case.run_case(case)
    assert main.problem is not None
    assert "board.json /result/nothing" in main.problem
    assert "does not resolve" in main.problem


@pytest.mark.slow
def test_a_wrong_verdict_is_a_mismatch(tmp_path: Path) -> None:
    case = copy_case(tmp_path)
    edit_case(case, lambda d: d["expected"].update(verdict="AUTHENTIC"))
    main, _ = run_case.run_case(case)
    assert main.problem == "verdict: expected 'AUTHENTIC', found 'OUT_OF_CONTEXT'"


@pytest.mark.slow
def test_a_missing_recording_fails_the_case_without_network(tmp_path: Path) -> None:
    case = copy_case(tmp_path)
    for body in (case / "recorded").glob("*.json"):
        if "web.archive.org" in body.read_text("utf-8"):
            body.unlink()
    main, _ = run_case.run_case(case)
    assert main.problem is not None
    assert main.problem.startswith("no recording for GET https://web.archive.org/cdx/search/cdx")


@pytest.mark.slow
@pytest.mark.parametrize(
    "url", ["https://example.net/gallery/rivers", "url=https%3A%2F%2Fwww.example.org%2F2015"]
)
def test_any_missing_recording_fails_even_when_the_verdict_holds(tmp_path: Path, url: str) -> None:
    """A miss that leaves the verdict unchanged (a page of the unrelated result, the earlier
    page's own archive lookup) still fails the scenario."""
    case = copy_case(tmp_path)
    removed = 0
    for entry in (case / "recorded").glob("*.json"):
        if url in json.loads(entry.read_text("utf-8"))["url"]:
            entry.unlink()
            removed += 1
    assert removed == 1
    for outcome in run_case.run_case(case):
        assert outcome.problem is not None
        assert outcome.problem.startswith("no recording for GET ")
        assert outcome.verdict is not None


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.pop("expected"),
        lambda d: d.update(offline=False),
        lambda d: d.update(media=[{"url": "https://example.org/a.jpg", "license": "unknown"}]),
        lambda d: d.update(unknown_field=1),
    ],
    ids=["no-expected", "not-offline", "no-fixture", "unknown-field"],
)
def test_a_malformed_case_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], change: Any
) -> None:
    case = copy_case(tmp_path)
    edit_case(case, change)
    assert run_case.main([str(case)]) == 2
    assert "case.json" in capsys.readouterr().err


@pytest.mark.slow
def test_an_unknown_script_fails_the_case(tmp_path: Path) -> None:
    case = copy_case(tmp_path)
    edit_case(case, lambda d: d["pipeline"].append(["curl.py", "--run", "{run}"]))
    main, _ = run_case.run_case(case)
    assert main.problem is not None
    assert "unknown script 'curl.py'" in main.problem


def test_an_unknown_placeholder_is_a_malformed_case(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    case = copy_case(tmp_path)
    edit_case(case, lambda d: d["pipeline"][0].append("{subject}"))
    assert run_case.main([str(case)]) == 2
    assert "placeholder" in capsys.readouterr().err


@pytest.mark.slow
def test_checkpoints_compare_types(tmp_path: Path) -> None:
    case = copy_case(tmp_path)
    edit_case(case, lambda d: d["checkpoints"].append(
        {"file": "board.json", "pointer": "/result/revision", "equals": True}))  # fmt: skip
    main, _ = run_case.run_case(case)
    assert main.problem is not None
    assert "/result/revision" in main.problem


def test_a_used_keep_directory_is_refused(tmp_path: Path) -> None:
    keep = tmp_path / "runs"
    keep.mkdir()
    (keep / "old").write_text("x", "utf-8")
    with pytest.raises(run_case.CaseError):
        run_case.run_case(OOC, keep)


@pytest.mark.slow
def test_keep_leaves_the_runs(tmp_path: Path) -> None:
    keep = tmp_path / "runs"
    run_case.run_case(OOC, keep)
    assert (keep / "main" / run_case.RUN_ID / "board.json").is_file()
    assert (keep / "claim-after-capture" / run_case.RUN_ID / "board.json").is_file()


def recorded_urls(case: Path) -> set[str]:
    """The URLs of the case's recorded HTTP answers (its input files are not answers)."""
    urls = set()
    for entry in (case / "recorded").glob("*.json"):
        data = json.loads(entry.read_text("utf-8"))
        if isinstance(data, dict) and data.get("format") == "irr.http-entry/1":
            urls.add(data["url"])
    return urls


@pytest.mark.slow
@pytest.mark.parametrize("case", OFFLINE, ids=[p.name for p in OFFLINE])
def test_the_recorded_requests_are_all_used(case: Path, tmp_path: Path) -> None:
    """Every recording is replayed by the case: none is stale after a script change
    (M6-04 criterion 4: every recording used)."""
    keep = tmp_path / "runs"
    run_case.run_case(case, keep)
    used: set[str] = set()
    for envelope in (keep / "main" / run_case.RUN_ID).rglob("*.json"):
        data = json.loads(envelope.read_text("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("network"), dict):
            used |= {r["url"] for r in data["network"].get("requests", [])}
    assert recorded_urls(case) <= used


# --- the dogfooding cases (M6-04) -----------------------------------------------------------

E2E = [p for p in OFFLINE if p.name.startswith("e2e-")]
E2E_EXPECTED = {
    "e2e-0001": ("OUT_OF_CONTEXT", "EARLIER_COPY"),
    "e2e-0002": ("AI_GENERATED", "WATERMARK_AI"),
    "e2e-0003": ("UNVERIFIED", None),
}


def test_the_three_dogfooding_cases_exist() -> None:
    assert sorted(p.name for p in E2E) == sorted(E2E_EXPECTED)


@pytest.mark.parametrize("case", E2E, ids=[p.name for p in E2E])
def test_a_dogfooding_case_reaches_its_answer_and_checks_its_report(case: Path) -> None:
    """Criterion 4: the expected outcome of each case, its report.json checkpoints (verdict
    sentence, searches, copies), its recorded origin and the agent's answer for a person."""
    data = json.loads((case / "case.json").read_text("utf-8"))
    verdict, gate = E2E_EXPECTED[case.name]
    assert data["expected"]["verdict"] == verdict
    if gate is not None:
        assert gate in data["expected"]["key_gates"]
    pointers = {p["pointer"] for p in data["checkpoints"]
                if isinstance(p, dict) and p["file"] == "report/report.json"}  # fmt: skip
    assert {
        "/result/verdict/sentence",
        "/result/missing",
        "/result/searches",
        "/result/copies",
    } <= pointers
    assert "dogfooding" in data["title"]
    assert (case / "answer.md").is_file()


def test_the_dogfooding_cases_use_every_report_mode() -> None:
    modes = {}
    for case in E2E:
        data = json.loads((case / "case.json").read_text("utf-8"))
        modes[data.get("settings", {}).get("report", "agent")] = case
    assert set(modes) == {"agent", "noted", "strict"}
    assert (modes["agent"] / run_case.DRAFT_FILE).is_file()
    assert (modes["noted"] / run_case.NOTE_FILE).is_file()


def test_the_case_without_a_search_gives_the_declined_skip_notice() -> None:
    data = json.loads((CASES / "e2e-0003" / "case.json").read_text("utf-8"))
    assert data["search_skipped"] == "declined"
    searches = next(p["equals"] for p in data["checkpoints"]
                    if isinstance(p, dict) and p["pointer"] == "/result/searches")  # fmt: skip
    assert searches["skip_reason"] == "declined"
    assert searches["skip_notice"].startswith("Reverse image search was not run")


# --- M6-10 (ADR-0029): two-origin AI corroboration and open notes on the cases ----------------


def test_the_ai_case_variants_show_that_adding_an_item_keeps_ai_generated() -> None:
    """M6-10 criterion 1: the watermark with any second origin is AI_GENERATED, and adding the
    timeline's ORIGIN_AI to the gallery quote keeps it (it gave OUT_OF_CONTEXT before)."""
    data = json.loads((CASES / "e2e-0002" / "case.json").read_text("utf-8"))
    expected = {v["id"]: v["expected"]["verdict"] for v in data["variants"]}
    assert expected == {
        "watermark-only": "OUT_OF_CONTEXT",
        "watermark-origin-ai": "AI_GENERATED",
        "watermark-gallery-quote": "AI_GENERATED",
        "all-gallery": "AI_GENERATED",
    }
    by_id = {v["id"]: v for v in data["variants"]}
    quote_files = {e["file"] for e in by_id["watermark-gallery-quote"]["evidence"]}
    assert quote_files <= {e["file"] for e in by_id["all-gallery"]["evidence"]}


@pytest.mark.slow
@pytest.mark.parametrize(
    ("case", "claims"),
    [("e2e-0001", ["C2", "C3"]), ("e2e-0002", ["C2", "C3"]), ("e2e-0003", ["C1", "C2"])],
)
def test_every_mode_shows_the_open_claims_under_what_is_missing(
    case: str, claims: list[str], tmp_path: Path
) -> None:
    """M6-10 criteria 3 and 5: the open claims are `open:` notes of the verdict, rows of
    `/result/missing` with their hint in every mode, and lines of report.md's "What is missing"
    in modes noted and strict (in mode agent that section is the agent's draft, ADR-0027)."""
    keep = tmp_path / "runs"
    outcomes = run_case.run_case(CASES / case, keep)
    assert all(o.problem is None for o in outcomes)
    run = keep / "main" / run_case.RUN_ID
    verdict = json.loads((run / "report" / "verdict.json").read_text("utf-8"))["result"]
    opened = [n for n in verdict["notes"] if n.startswith("open: C")]
    assert [n.split(" ")[1] for n in opened] == claims
    report = json.loads((run / "report" / "report.json").read_text("utf-8"))["result"]
    rows = [m for m in report["missing"] if m["note"].startswith("open: C")]
    assert [r["note"].split(" ")[1] for r in rows] == claims
    assert all(
        r["hint"].startswith("An earlier copy archived before the claimed time") for r in rows
    )
    md = (run / "report" / "report.md").read_text("utf-8")
    mode = json.loads((CASES / case / "case.json").read_text("utf-8"))["settings"]["report"]
    if mode == "agent":  # the draft covers sections 1-4; the appendix starts at section 5
        assert "## 4. What is missing" not in md
        return
    for claim in claims:
        assert f"open: {claim} (" in md
