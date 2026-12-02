"""The benchmark scorer (`scripts/dev/score_benchmark.py`, task M7-01, AC3 to AC7).

The runs are real: the regression case `cases/ooc-0001` replayed offline by `run_case.py` gives
an `OUT_OF_CONTEXT` run (scenario `main`) and an `UNVERIFIED` run (variant
`claim-after-capture`), built once per module with the board's own scripts and no network. Each
test copies them into a runs directory under the names a benchmark uses.
"""

import copy
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import run_case
import score_benchmark
from bench_case import KNOWN_LIMITS
from irr_common.envelope import Envelope
from score_benchmark import BenchmarkResult, ItemOutcome, Rate, misses_by_limit, totals, wilson

from tests.conftest import REPO_ROOT
from tests.fixtures.make_fixtures import MediaFixtures

EXAMPLE = REPO_ROOT / "tests" / "fixtures" / "bench" / "example-case.json"
SCRIPT = REPO_ROOT / "scripts" / "dev" / "score_benchmark.py"
RUN_ID = run_case.RUN_ID
VERDICT = "report/verdict.json"


@pytest.fixture(scope="module")
def base_runs(tmp_path_factory: pytest.TempPathFactory, media: MediaFixtures) -> dict[str, Path]:
    """`ooc`: an OUT_OF_CONTEXT run; `unverified`: an UNVERIFIED run (both current)."""
    work = tmp_path_factory.mktemp("bench-base") / "runs"
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run_case, "make_all", lambda _dir: media)  # the session's media fixtures
        outcomes = run_case.run_case(REPO_ROOT / "cases" / "ooc-0001", work)
    assert [(o.scenario, o.problem) for o in outcomes] == [
        ("main", None),
        ("claim-after-capture", None),
    ]
    return {"ooc": work / "main" / RUN_ID, "unverified": work / "claim-after-capture" / RUN_ID}


def item(
    item_id: str,
    expected: str,
    *,
    also: list[str] | None = None,
    kind: str = "out_of_context",
    limits: list[str] | None = None,
) -> dict[str, Any]:
    data: dict[str, Any] = copy.deepcopy(json.loads(EXAMPLE.read_text("utf-8")))
    data["id"] = item_id
    data["split"] = item_id.split("-")[1]
    data["kind"] = kind
    data["expected"]["verdict"] = expected
    data["expected"]["also_correct"] = also or []
    data["known_limits"] = limits or []
    if kind == "video":
        data["media"][0]["type"] = "video"
    return data


def build_set(cases: Path, items: list[dict[str, Any]]) -> Path:
    entries = []
    for data in items:
        case_dir = cases / data["id"]
        case_dir.mkdir(parents=True)
        raw = (json.dumps(data, indent=2) + "\n").encode("utf-8")
        (case_dir / "case.json").write_bytes(raw)
        entries.append({"id": data["id"], "sha256": hashlib.sha256(raw).hexdigest()})
    path = cases / "bench-set.json"
    path.write_text(json.dumps({"set": "v1", "frozen_at": "2026-12-01", "items": entries}), "utf-8")
    return path


def place(source: Path, runs: Path, name: str, item_id: str | None = None) -> Path:
    """A copy of `source` at `runs/<name>` (renamed after the item, or kept under its run ID
    with `item.txt`)."""
    target = runs / name
    shutil.copytree(source, target)
    if item_id is not None:
        (target / "item.txt").write_text(item_id + "\n", encoding="utf-8")
    return target


def make_stale(run: Path) -> None:
    """Change a file the verdict cites after `board.py verdict` ran."""
    inputs = json.loads((run / VERDICT).read_text("utf-8"))["inputs"]
    cited = next(i["path"] for i in inputs if i["path"] != "board.json")
    with (run / cited).open("ab") as handle:
        handle.write(b"\n")


@pytest.fixture
def bench(tmp_path: Path, base_runs: dict[str, Path]) -> tuple[Path, Path]:
    """A set with one item of each outcome and its runs: (set file, runs directory)."""
    cases, runs = tmp_path / "cases", tmp_path / "runs"
    runs.mkdir()
    set_path = build_set(cases, [
        item("bench-held-0001", "OUT_OF_CONTEXT"),
        item("bench-held-0002", "AI_GENERATED", also=["OUT_OF_CONTEXT"], kind="ai_generated"),
        item("bench-held-0003", "MANIPULATED", kind="edited"),
        item("bench-held-0004", "AI_GENERATED", kind="video", limits=["video-no-clean-frame"]),
        item("bench-held-0005", "OUT_OF_CONTEXT"),
        item("bench-held-0006", "OUT_OF_CONTEXT"),
        item("bench-held-0007", "OUT_OF_CONTEXT", kind="genuine"),
        item("bench-dev-0001", "OUT_OF_CONTEXT"),
    ])  # fmt: skip
    place(base_runs["ooc"], runs, "bench-held-0001")
    place(base_runs["ooc"], runs, RUN_ID, "bench-held-0002")  # kept under its run ID
    place(base_runs["ooc"], runs, "bench-held-0003")
    place(base_runs["unverified"], runs, "bench-held-0004")
    make_stale(place(base_runs["ooc"], runs, "bench-held-0005"))
    # bench-held-0006: not run
    (place(base_runs["ooc"], runs, "bench-held-0007") / VERDICT).unlink()
    place(base_runs["unverified"], runs, "bench-dev-0001")
    return set_path, runs


def scored(set_path: Path, runs: Path, split: str = "all") -> Envelope[BenchmarkResult]:
    return score_benchmark.score(set_path, runs, split)


def outcomes(doc: Envelope[BenchmarkResult]) -> dict[str, str]:
    return {r.id: r.outcome for r in doc.result.items}


def cli(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    capsys.readouterr()
    code = score_benchmark.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


# --- AC3: the six outcomes -------------------------------------------------------------------


@pytest.mark.slow
def test_each_of_the_six_outcomes(bench: tuple[Path, Path]) -> None:
    doc = scored(*bench)
    assert outcomes(doc) == {
        "bench-dev-0001": "miss",
        "bench-held-0001": "pass",
        "bench-held-0002": "pass_also",
        "bench-held-0003": "wrong",
        "bench-held-0004": "miss",
        "bench-held-0005": "invalid",
        "bench-held-0006": "not_run",
        "bench-held-0007": "invalid",
    }
    rows = {r.id: r for r in doc.result.items}
    passed = rows["bench-held-0001"]
    assert (passed.verdict, passed.confidence, passed.deciding_gates) == (
        "OUT_OF_CONTEXT", "medium", ["EARLIER_COPY"]
    )  # fmt: skip
    assert passed.run == "bench-held-0001"
    assert rows["bench-held-0002"].run == RUN_ID  # found through item.txt
    assert rows["bench-held-0004"].verdict == "UNVERIFIED"
    assert rows["bench-held-0004"].deciding_gates == []


@pytest.mark.slow
def test_a_stale_or_missing_verdict_is_invalid_with_the_reason(bench: tuple[Path, Path]) -> None:
    rows = {r.id: r for r in scored(*bench).result.items}
    stale, missing = rows["bench-held-0005"], rows["bench-held-0007"]
    assert stale.reason is not None
    assert stale.reason.startswith("report/verdict.json ")
    assert "run board.py verdict first" in stale.reason
    assert (stale.verdict, stale.deciding_gates) == (None, [])
    assert missing.reason is not None
    assert "report/verdict.json is missing" in missing.reason
    assert rows["bench-held-0006"].reason == "no run in the runs directory"
    assert str(bench[1]) not in (stale.reason + missing.reason)  # no machine path


@pytest.mark.slow
def test_two_runs_of_one_item_are_invalid(tmp_path: Path, base_runs: dict[str, Path]) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    runs = tmp_path / "runs"
    runs.mkdir()
    place(base_runs["ooc"], runs, "bench-held-0001")
    place(base_runs["ooc"], runs, RUN_ID, "bench-held-0001")
    (row,) = scored(set_path, runs).result.items
    assert row.outcome == "invalid"
    assert row.reason == f"2 runs of this item: {RUN_ID}, bench-held-0001"


@pytest.mark.slow
def test_runs_that_name_no_set_item_are_ignored_with_a_warning(
    tmp_path: Path, base_runs: dict[str, Path]
) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    runs = tmp_path / "runs"
    runs.mkdir()
    place(base_runs["ooc"], runs, "bench-held-0009")
    place(base_runs["ooc"], runs, "notes")
    (runs / "readme.txt").write_text("x", encoding="utf-8")
    doc = scored(set_path, runs)
    assert outcomes(doc) == {"bench-held-0001": "not_run"}
    assert doc.warnings == [
        "notes: neither named after an item nor holding item.txt with an item ID; ignored",
        "bench-held-0009: a run of an item not in the set; ignored",
    ]


@pytest.mark.slow
def test_the_skill_commit_is_read_when_recorded(tmp_path: Path, base_runs: dict[str, Path]) -> None:
    both = [item("bench-held-0001", "OUT_OF_CONTEXT"), item("bench-held-0002", "OUT_OF_CONTEXT")]
    set_path = build_set(tmp_path / "cases", both)
    runs = tmp_path / "runs"
    runs.mkdir()
    commit = "0123456789abcdef0123456789abcdef01234567"
    (place(base_runs["ooc"], runs, "bench-held-0001") / "skill-commit.txt").write_text(
        commit + "\n", encoding="utf-8"
    )
    (place(base_runs["ooc"], runs, "bench-held-0002") / "skill-commit.txt").write_text(
        "main\n", encoding="utf-8"
    )
    doc = scored(set_path, runs)
    rows = {r.id: r for r in doc.result.items}
    assert rows["bench-held-0001"].skill_commit == commit
    assert rows["bench-held-0002"].skill_commit is None
    assert doc.params["skill_commits"] == [commit]
    assert "bench-held-0002: skill-commit.txt holds no commit hash" in doc.warnings


# --- AC4: totals and intervals ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("k", "n", "low", "high"),
    [(7, 12, 0.3195, 0.8067), (5, 12, 0.1933, 0.6805), (0, 12, 0.0, 0.2425),
     (12, 12, 0.7575, 1.0), (1, 2, 0.0945, 0.9055), (0, 1, 0.0, 0.7935), (1, 1, 0.2065, 1.0)],
)  # fmt: skip
def test_wilson_intervals_equal_hand_computed_values(
    k: int, n: int, low: float, high: float
) -> None:
    """Hand values from the closed form (k + z²/2 ± z·sqrt(k(n-k)/n + z²/4)) / (n + z²)."""
    got = wilson(k, n)
    assert (round(got[0], 4), round(got[1], 4)) == (low, high)
    assert 0.0 <= got[0] <= k / n <= got[1] <= 1.0


def row(
    item_id: str, outcome: str, kind: str = "out_of_context", limits: list[str] | None = None
) -> ItemOutcome:
    return ItemOutcome.model_validate({
        "id": item_id, "split": "held", "kind": kind, "outcome": outcome,
        "expected": "OUT_OF_CONTEXT", "also_correct": [], "verdict": None, "confidence": None,
        "deciding_gates": [], "known_limits": limits or [], "skill_commit": None, "run": None,
        "verdict_sha256": None, "reason": None, "factchecks": [],
    })  # fmt: skip


def test_totals_of_a_fixed_small_set() -> None:
    """12 scored: 6 pass, 1 pass_also, 4 miss, 1 wrong; plus 1 invalid and 1 not_run, which
    are counted but never scored."""
    rows = (
        [row(f"p{i}", "pass") for i in range(6)] + [row("a", "pass_also")]
        + [row(f"m{i}", "miss") for i in range(4)] + [row("w", "wrong")]
        + [row("i", "invalid"), row("n", "not_run")]
    )  # fmt: skip
    t = totals(rows)
    assert t.items == 14
    assert t.counts == {"pass": 6, "pass_also": 1, "miss": 4, "wrong": 1, "invalid": 1,
                        "not_run": 1}  # fmt: skip
    assert t.scored == 12
    assert t.decided_rate == Rate(k=8, n=12, value=0.6667, low=0.3906, high=0.8619)
    assert t.pass_rate == Rate(k=7, n=12, value=0.5833, low=0.3195, high=0.8067)
    assert t.wrong_rate == Rate(k=1, n=12, value=0.0833, low=0.0149, high=0.3539)


def test_totals_at_the_edges() -> None:
    all_pass = totals([row(f"p{i}", "pass") for i in range(9)])
    assert all_pass.pass_rate == Rate(k=9, n=9, value=1.0, low=0.7009, high=1.0)
    assert all_pass.wrong_rate == Rate(k=0, n=9, value=0.0, low=0.0, high=0.2991)
    none_scored = totals([row("i", "invalid"), row("n", "not_run")])
    assert none_scored.scored == 0
    assert (none_scored.decided_rate, none_scored.pass_rate, none_scored.wrong_rate) == (
        None, None, None
    )  # fmt: skip
    assert totals([]).items == 0


@pytest.mark.slow
def test_totals_per_split_and_kind_are_never_mixed(bench: tuple[Path, Path]) -> None:
    res = scored(*bench).result
    held, dev = res.totals["held"], res.totals["dev"]
    assert (held.all.items, held.all.scored, dev.all.items, dev.all.scored) == (7, 4, 1, 1)
    assert held.all.pass_rate == Rate(k=2, n=4, value=0.5, low=0.15, high=0.85)
    assert list(held.kinds) == ["out_of_context", "ai_generated", "edited", "video", "genuine"]
    assert held.kinds["edited"].counts["wrong"] == 1
    assert held.kinds["genuine"].scored == 0
    assert list(dev.kinds) == ["out_of_context"]
    only_held = scored(*bench, split="held").result
    assert only_held.splits == ["held"]
    assert {r.split for r in only_held.items} == {"held"}
    assert list(only_held.totals) == ["held"]


# --- AC5: misses by known limit --------------------------------------------------------------


def test_misses_are_grouped_by_each_known_limit_or_none() -> None:
    rows = [
        row("a", "miss", limits=["video-no-clean-frame"]),
        row("b", "miss"),
        row("c", "miss", limits=["rendition-mismatch", "video-no-clean-frame"]),
        row("d", "pass", limits=["rendition-mismatch"]),
        row("e", "wrong"),
    ]
    assert misses_by_limit(rows) == {
        "none": ["b"],
        "rendition-mismatch": ["c"],
        "video-no-clean-frame": ["a", "c"],
    }


@pytest.mark.slow
def test_a_video_without_a_clean_frame_that_ends_unverified_is_a_miss_under_its_limit(
    bench: tuple[Path, Path],
) -> None:
    """B-258: such an item expects the fact-check's verdict like any other item."""
    res = scored(*bench).result
    (video,) = [r for r in res.items if r.id == "bench-held-0004"]
    assert (video.expected, video.verdict, video.outcome) == ("AI_GENERATED", "UNVERIFIED", "miss")
    assert res.misses_by_limit == {
        "dev": {"none": ["bench-dev-0001"]},
        "held": {"video-no-clean-frame": ["bench-held-0004"]},
    }


# --- AC6: determinism and the model ----------------------------------------------------------


@pytest.mark.slow
def test_the_output_is_byte_identical_across_runs_and_hash_seeds(
    bench: tuple[Path, Path], tmp_path: Path
) -> None:
    set_path, runs = bench
    outputs = []
    for seed in ("0", "1", "12345"):
        out, md = tmp_path / f"b-{seed}.json", tmp_path / f"b-{seed}.md"
        env = {**os.environ, "PYTHONHASHSEED": seed}
        done = subprocess.run(  # noqa: S603 - fixed interpreter and script path
            [sys.executable, str(SCRIPT), "--set", str(set_path), "--runs", str(runs),
             "--out", str(out), "--markdown", str(md)],
            cwd=tmp_path, env=env, capture_output=True, text=True, encoding="utf-8",
            timeout=300, check=False,
        )  # fmt: skip
        assert done.returncode == 0, done.stderr
        outputs.append((out.read_bytes(), md.read_bytes()))
    assert outputs[0] == outputs[1] == outputs[2]
    doc = Envelope[BenchmarkResult].model_validate_json(outputs[0][0])
    assert doc.schema_ == "irr.benchmark/1"
    assert doc.run_id is None
    assert doc.network.used is False
    assert doc == scored(set_path, runs)


@pytest.mark.slow
def test_the_envelope_names_the_set_and_its_hash(bench: tuple[Path, Path]) -> None:
    set_path, runs = bench
    doc = scored(set_path, runs)
    sha = hashlib.sha256(set_path.read_bytes()).hexdigest()
    assert [(i.path, i.sha256) for i in doc.inputs] == [("bench-set.json", sha)]
    assert doc.params == {"split": "all", "set_sha256": sha, "skill_commits": []}
    newest = max(
        json.loads((runs / n / VERDICT).read_text("utf-8"))["created_at"]
        for n in ("bench-held-0001", "bench-held-0004")
    )
    assert score_benchmark.dumps(doc).count(newest) == 1  # created_at: the newest verdict's
    assert json.loads(score_benchmark.dumps(doc))["created_at"] == newest


def test_with_no_run_created_at_is_the_freeze_date(tmp_path: Path) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    (tmp_path / "runs").mkdir()
    doc = scored(set_path, tmp_path / "runs")
    assert json.loads(score_benchmark.dumps(doc))["created_at"] == "2026-12-01T00:00:00Z"
    assert outcomes(doc) == {"bench-held-0001": "not_run"}


# --- AC7: exit codes and summary -------------------------------------------------------------


@pytest.mark.slow
def test_exit_0_with_one_summary_line_per_split(
    bench: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_path, runs = bench
    out_file, md_file = tmp_path / "out" / "b.json", tmp_path / "b.md"
    out_file.parent.mkdir()
    code, out, err = cli(capsys, "--set", str(set_path), "--runs", str(runs), "--out",
                         str(out_file), "--markdown", str(md_file))  # fmt: skip
    assert code == 0, err
    lines = out.splitlines()
    assert lines[:2] == [
        "benchmark: held 7 items: 1 pass, 1 pass_also, 1 miss, 1 wrong, 2 invalid, 1 not_run",
        "benchmark: dev 1 items: 0 pass, 0 pass_also, 1 miss, 0 wrong, 0 invalid, 0 not_run",
    ]
    assert lines[-2:] == [f"-> {out_file.as_posix()}", f"-> {md_file.as_posix()}"]
    assert len(lines) <= 25
    code, out, _ = cli(capsys, "--set", str(set_path), "--runs", str(runs), "--split", "dev")
    assert code == 0
    assert out.splitlines() == [
        "benchmark: dev 1 items: 0 pass, 0 pass_also, 1 miss, 0 wrong, 0 invalid, 0 not_run"
    ]


def test_exit_1_when_the_set_fails_its_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cases = tmp_path / "cases"
    set_path = build_set(cases, [item("bench-held-0001", "OUT_OF_CONTEXT")])
    (cases / "bench-held-0001" / "case.json").write_text("{}", encoding="utf-8")
    (tmp_path / "runs").mkdir()
    code, out, err = cli(capsys, "--set", str(set_path), "--runs", str(tmp_path / "runs"))
    assert code == 1
    assert out == ""
    assert "differs from the set's hash" in err
    assert "the set fails its check" in err


@pytest.mark.parametrize(
    "argv",
    [
        ["--runs", "runs"],  # no --set
        ["--set", "cases/bench-set.json"],  # no --runs
        ["--set", "cases/bench-set.json", "--runs", "runs", "--split", "test"],
        ["--set", "cases/none.json", "--runs", "runs"],  # a missing set
        ["--set", "cases/bench-set.json", "--runs", "none"],  # a missing runs directory
    ],
    ids=["no-set", "no-runs", "bad-split", "missing-set", "missing-runs"],
)
def test_exit_2_for_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
) -> None:  # fmt: skip
    build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    (tmp_path / "runs").mkdir()
    monkeypatch.chdir(tmp_path)
    try:
        code, _, _ = cli(capsys, *argv)
    except SystemExit as exc:  # argparse
        code = int(str(exc.code))
    assert code == 2


# --- Markdown --------------------------------------------------------------------------------


@pytest.mark.slow
def test_the_markdown_tables(bench: tuple[Path, Path]) -> None:
    md = score_benchmark.render_markdown(scored(*bench))
    assert "### Held-out set (`held`)" in md
    assert "### Development set (`dev`)" in md
    assert (
        "| bench-held-0001 | out_of_context | OUT_OF_CONTEXT | - | OUT_OF_CONTEXT | medium | pass "
        "| EARLIER_COPY | - | [Example Fact Check]"
        "(<https://factcheck.example.org/2026/03/valencia-flood-photo>) |"
    ) in md
    assert "| all | 7 | 1 | 1 | 1 | 1 | 2 | 1 | 3/4 = 75 % (30-95 %) | 2/4 = 50 % (15-85 %) " in md
    assert "| video-no-clean-frame | 1 | bench-held-0004 |" in md
    assert "skill commit(s): not recorded." in md


def test_a_table_cell_cannot_break_the_table() -> None:
    assert score_benchmark._cell("A | B\nC") == "A \\| B C"


def test_the_scorer_makes_no_network_call_and_starts_no_agent() -> None:
    source = SCRIPT.read_text("utf-8")
    for name in ("irr_common.http", "HttpClient", "subprocess", "socket", "urllib", "anthropic"):
        assert name not in source


@pytest.mark.slow
def test_an_unreadable_board_is_invalid_without_a_machine_path_under_every_seed(
    tmp_path: Path, base_runs: dict[str, Path]
) -> None:
    """A relative `--runs` and an error that names the absolute path: the reason names the run
    directory only, and is the same under every hash seed (AC6)."""
    build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    runs = tmp_path / "runs"
    runs.mkdir()
    run = place(base_runs["ooc"], runs, RUN_ID, "bench-held-0001")
    (run / "board.json").write_text("{", encoding="utf-8")  # its error names the full path
    reasons = set()
    for seed in ("0", "1", "2", "3", "4", "5"):
        out = tmp_path / f"b-{seed}.json"
        done = subprocess.run(  # noqa: S603 - fixed interpreter and script path
            [sys.executable, str(SCRIPT), "--set", "cases/bench-set.json", "--runs", "runs",
             "--out", str(out)],
            cwd=tmp_path, env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True,
            text=True, encoding="utf-8", timeout=300, check=False,
        )  # fmt: skip
        assert done.returncode == 0, done.stderr
        (row,) = json.loads(out.read_text("utf-8"))["result"]["items"]
        assert row["outcome"] == "invalid"
        reasons.add(row["reason"])
    (reason,) = reasons
    assert str(tmp_path) not in reason
    assert reason.startswith(f"{RUN_ID}/board.json"), reason


def test_help_says_what_a_score_does_not_mean(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        score_benchmark.main(["--help"])
    out = capsys.readouterr().out
    assert "does\nnot measure the keyed search path" in out or "not measure the keyed" in out
    assert "never a miss" in out


def test_an_output_that_cannot_be_written_is_usage(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    (tmp_path / "runs").mkdir()
    code, _, err = cli(capsys, "--set", str(set_path), "--runs", str(tmp_path / "runs"),
                       "--out", str(tmp_path / "missing" / "b.json"))  # fmt: skip
    assert code == 2
    assert "cannot write" in err


def test_the_benchmark_page_names_every_outcome_and_known_limit() -> None:
    """AC9: `docs/BENCHMARK.md` describes the scorer's outcomes, its closed list of limits, the
    reproduction steps and the stated limits of the measure."""
    page = (REPO_ROOT / "docs" / "BENCHMARK.md").read_text("utf-8")
    for name in (*score_benchmark.OUTCOMES, *KNOWN_LIMITS):
        assert f"| `{name}` |" in page, name
    phrases = (
        "## Reproducing a score",
        "score_benchmark.py --set",
        "bench_case.py check",
        "The set is small",
        "keyed path",
        "The runs are not committed",
        "## Results",
    )
    for phrase in phrases:
        assert phrase in page, phrase


def test_a_windows_path_below_the_run_is_written_with_slashes() -> None:
    """Only the path that starts at the run directory changes; other text is kept (Windows)."""
    name = "20260101T000000Z-0000000a"
    reason = name + r"\report\verdict.json: not valid JSON; see C:\elsewhere and a\b"
    assert score_benchmark._posix_after(reason, name) == (
        name + r"/report/verdict.json: not valid JSON; see C:\elsewhere and a\b"
    )
