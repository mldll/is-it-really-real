"""The benchmark per judgement mode (`scripts/dev/score_benchmark.py`, task M8-05, ADR-0035
section 6), by acceptance criterion.

The runs are real: the regression case `cases/ooc-0001` replayed offline by `run_case.py`, once
as in `tests/test_score_benchmark.py` (strict) and once as an open run with an agent draft and
the agent's verdict `OUT_OF_CONTEXT`. Variants are made with the board's own scripts on copies:
`report.py` run again with another verdict or a new label, `board.py verdict` run again (the
report no longer matches the current verdict), `report/report.json` deleted or changed.
"""

import hashlib
import json
import shutil
from collections.abc import Callable
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
import run_case
import score_benchmark
from bench_case import UsageError
from irr_common import envelope, outputs
from score_benchmark import BenchmarkResult, BenchmarkResult2, RunsSource

from tests.conftest import REPO_ROOT
from tests.fixtures.make_fixtures import MediaFixtures
from tests.test_score_benchmark import (
    RUN_ID,
    base_runs,  # noqa: F401 - module fixture
    bench,  # noqa: F401 - fixture
    build_set,
    cli,
    item,
    place,
)

GOLDEN_JSON = REPO_ROOT / "tests" / "fixtures" / "bench" / "score-v1-golden.json"
GOLDEN_MD = REPO_ROOT / "tests" / "fixtures" / "bench" / "score-v1-golden.md"
GOLDEN_V2_JSON = REPO_ROOT / "tests" / "fixtures" / "bench" / "score-v2-golden.json"
GOLDEN_V2_MD = REPO_ROOT / "tests" / "fixtures" / "bench" / "score-v2-golden.md"
BENCHMARK_MD = REPO_ROOT / "docs" / "BENCHMARK.md"
RESULTS_SHA256 = "81173b21aaf2675cc809162f54affbd3287fb82da4b6602adcc2e6520d8542f2"  # before M8-05
REPORT_JSON = "report/report.json"
DRAFT = "The earlier copy in E1 shows the picture before the claimed day.\n"
SENTENCE = "The picture was online years before the day the post names."


def agent_flags(
    value: str = "OUT_OF_CONTEXT", nearest: str | None = None, why_new: str | None = None
) -> list[str]:
    flags = ["--verdict", value, "--confidence", "medium", "--verdict-sentence", SENTENCE]
    if nearest is not None:
        flags += ["--nearest", nearest, "--why-new", why_new or "A label the set has not got."]
    return flags


@pytest.fixture(scope="module")
def open_runs(tmp_path_factory: pytest.TempPathFactory, media: MediaFixtures) -> dict[str, Path]:
    """`open`: an open run of `ooc-0001` (rules OUT_OF_CONTEXT, agent OUT_OF_CONTEXT);
    `draft`: the draft its report was made from."""
    root = tmp_path_factory.mktemp("bench-open")
    case_dir = root / "case"
    shutil.copytree(REPO_ROOT / "cases" / "ooc-0001", case_dir)
    data: dict[str, Any] = json.loads((case_dir / "case.json").read_text("utf-8"))
    data["settings"] = {"report": "agent", "judgement": "open"}
    data.pop("variants", None)  # the main scenario is enough
    (case_dir / "case.json").write_text(json.dumps(data, indent=2) + "\n", "utf-8")
    (case_dir / run_case.DRAFT_FILE).write_text(DRAFT, "utf-8", newline="\n")
    work = root / "runs"
    original = run_case.report_argv
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(run_case, "make_all", lambda _dir: media)
        mp.setattr(run_case, "report_argv", lambda *a: [*original(*a), *agent_flags()])
        outcomes = run_case.run_case(case_dir, work)
    assert outcomes[0].scenario == "main"
    assert outcomes[0].verdict is not None
    assert outcomes[0].verdict["verdict"] == "OUT_OF_CONTEXT"
    run = work / "main" / RUN_ID
    report = json.loads((run / REPORT_JSON).read_text("utf-8"))["result"]
    assert report["agent_verdict"]["value"] == "OUT_OF_CONTEXT"
    return {"open": run, "draft": case_dir / run_case.DRAFT_FILE}


def rereport(draft: Path, *flags: str) -> Callable[[Path], object]:
    """A change: `report.py` run again with the agent's flags."""
    return lambda run: run_case.call(["report.py", "--run", str(run), "--text", str(draft), *flags])


def reverdict(run: Path) -> None:
    """A change: `board.py verdict` run again, after the report was made (a minute later, so the
    new verdict's bytes differ even within the second the run was made)."""
    later = envelope.utc_now() + timedelta(minutes=1)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(envelope, "utc_now", lambda: later)
        run_case.call(["board.py", "verdict", "--run", str(run)])


def forged(change: Callable[[dict[str, Any]], None]) -> Callable[[Path], None]:
    """A change: `report/report.json` rewritten by `change` and recorded in the run's ledger as
    if `report.py` had written it (what a hand edit that also forges the ledger would do)."""

    def apply(run: Path) -> None:
        doc: dict[str, Any] = json.loads((run / REPORT_JSON).read_text("utf-8"))
        change(doc["result"])
        data = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
        (run / REPORT_JSON).write_bytes(data)
        record = outputs.OutputRecord.model_validate(
            {"path": REPORT_JSON, "sha256": outputs.sha256_bytes(data), "schema": doc["schema"],
             "tool": doc["tool"], "tool_version": doc["tool_version"]}
        )  # fmt: skip
        outputs.append_record(score_benchmark.open_run(run), record)

    return apply


def staged(source: Path, runs: Path, name: str, change: Callable[[Path], object]) -> Path:
    """A copy of `source` changed by the board's scripts under its run ID, then placed at
    `runs/<name>` (the scripts take only a directory named by a run ID)."""
    stage = runs.parent / "stage" / name / RUN_ID
    shutil.copytree(source, stage)
    change(stage)
    return Path(shutil.move(stage, runs / name))


def labelled(
    set_path: Path, *sources: tuple[str | None, Path], split: str = "all"
) -> score_benchmark.Scored:
    return score_benchmark.score_runs(
        set_path, [RunsSource(label, path) for label, path in sources], split
    )


def v2(doc: score_benchmark.Scored) -> BenchmarkResult2:
    assert doc.schema_ == score_benchmark.SCHEMA_V2
    assert isinstance(doc.result, BenchmarkResult2)
    return doc.result


def normalised(doc: score_benchmark.Scored) -> dict[str, Any]:
    """The JSON with the values that change between runs replaced (as in the golden file)."""
    data: dict[str, Any] = json.loads(score_benchmark.dumps(doc))
    data["created_at"] = "<created_at>"
    data["tool_version"] = "<tool_version>"
    for row in data["result"]["items"]:
        if row["verdict_sha256"] is not None:
            row["verdict_sha256"] = "<verdict_sha256>"
    return data


# --- AC1: a set of strict runs scores as before -------------------------------------------------


@pytest.mark.slow
def test_one_unlabelled_directory_of_strict_runs_gives_the_v1_bytes(
    bench: tuple[Path, Path],  # noqa: F811 - fixture
) -> None:
    set_path, runs = bench
    doc = labelled(set_path, (None, runs))
    assert doc.schema_ == score_benchmark.SCHEMA
    assert isinstance(doc.result, BenchmarkResult)
    assert normalised(doc) == json.loads(GOLDEN_JSON.read_text("utf-8"))
    assert score_benchmark.render_markdown(doc) == GOLDEN_MD.read_text("utf-8")


@pytest.mark.slow
def test_the_cli_writes_v1_for_one_unlabelled_directory(
    bench: tuple[Path, Path],  # noqa: F811 - fixture
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_path, runs = bench
    out, md = tmp_path / "b.json", tmp_path / "b.md"
    code, stdout, _ = cli(
        capsys, "--set", str(set_path), "--runs", str(runs), "--out", str(out), "--markdown",
        str(md),
    )  # fmt: skip
    assert code == 0
    assert json.loads(out.read_text("utf-8"))["schema"] == "irr.benchmark/1"
    assert md.read_text("utf-8") == GOLDEN_MD.read_text("utf-8")
    assert stdout.splitlines()[0].startswith("benchmark: held 7 items: ")


@pytest.mark.slow
def test_score_refuses_a_directory_with_an_open_run(
    tmp_path: Path, open_runs: dict[str, Path]
) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    runs = tmp_path / "runs"
    runs.mkdir()
    place(open_runs["open"], runs, "bench-held-0001")
    with pytest.raises(UsageError, match="open runs"):
        score_benchmark.score(set_path, runs)


# --- AC2: an open run is scored by the rules and by the agent -----------------------------------


@pytest.fixture
def open_bench(
    tmp_path: Path,
    base_runs: dict[str, Path],  # noqa: F811 - module fixture
    open_runs: dict[str, Path],
) -> tuple[Path, Path]:
    """One directory: strict and open runs, and open runs whose report does not count."""
    set_path = build_set(tmp_path / "cases", [
        item("bench-held-0001", "OUT_OF_CONTEXT"),  # open, agent agrees: pass / pass
        item("bench-held-0002", "OUT_OF_CONTEXT"),  # open, new label nearest MANIPULATED
        item("bench-held-0003", "MANIPULATED", kind="edited"),  # open, agent MANIPULATED
        item("bench-held-0004", "OUT_OF_CONTEXT"),  # open, the verdict made again: stale report
        item("bench-held-0005", "OUT_OF_CONTEXT"),  # open, report.json missing
        item("bench-held-0006", "OUT_OF_CONTEXT"),  # open, report.json changed
        item("bench-held-0007", "OUT_OF_CONTEXT"),  # strict
        item("bench-held-0008", "OUT_OF_CONTEXT"),  # open, forged: a strict report
        item("bench-held-0009", "OUT_OF_CONTEXT"),  # open, forged: no nearest value
    ])  # fmt: skip
    runs = tmp_path / "runs"
    runs.mkdir()
    draft = open_runs["draft"]
    place(open_runs["open"], runs, "bench-held-0001")
    new_label = agent_flags("STAGED_SCENE", nearest="MANIPULATED", why_new="It was staged.")
    staged(open_runs["open"], runs, "bench-held-0002", rereport(draft, *new_label))
    staged(open_runs["open"], runs, "bench-held-0003", rereport(draft, *agent_flags("MANIPULATED")))
    staged(open_runs["open"], runs, "bench-held-0004", reverdict)
    (place(open_runs["open"], runs, "bench-held-0005") / REPORT_JSON).unlink()
    with (place(open_runs["open"], runs, "bench-held-0006") / REPORT_JSON).open("ab") as handle:
        handle.write(b" ")
    place(base_runs["ooc"], runs, "bench-held-0007")
    no_verdict = forged(lambda result: result.update(judgement="strict", agent_verdict=None))
    staged(open_runs["open"], runs, "bench-held-0008", no_verdict)
    no_nearest = forged(lambda result: result["agent_verdict"].pop("nearest"))
    staged(open_runs["open"], runs, "bench-held-0009", no_nearest)
    return set_path, runs


@pytest.mark.slow
def test_an_open_run_is_scored_by_the_rules_and_by_the_agent(
    open_bench: tuple[Path, Path],
) -> None:
    res = v2(labelled(open_bench[0], (None, open_bench[1])))
    assert res.labels == ["run"]
    rows = {r.id: r for r in res.items}
    agreed = rows["bench-held-0001"]
    assert (agreed.label, agreed.judgement, agreed.outcome) == ("run", "open", "pass")
    assert (agreed.agent_verdict, agreed.agent_nearest, agreed.agent_new_label) == (
        "OUT_OF_CONTEXT", "OUT_OF_CONTEXT", False
    )  # fmt: skip
    assert (agreed.agent_confidence, agreed.agent_outcome, agreed.differs) == (
        "medium", "pass", False
    )  # fmt: skip
    assert agreed.agent_reason is None
    differs = rows["bench-held-0003"]
    assert (differs.outcome, differs.agent_outcome, differs.differs) == ("wrong", "pass", True)
    strict = rows["bench-held-0007"]
    assert (strict.judgement, strict.outcome, strict.agent_outcome) == ("strict", "pass", None)
    assert (strict.agent_verdict, strict.differs, strict.agent_reason) == (None, None, None)


@pytest.mark.slow
def test_a_new_label_is_scored_by_its_nearest_value(open_bench: tuple[Path, Path]) -> None:
    res = v2(labelled(open_bench[0], (None, open_bench[1])))
    row = next(r for r in res.items if r.id == "bench-held-0002")
    assert (row.agent_verdict, row.agent_nearest, row.agent_new_label) == (
        "STAGED_SCENE", "MANIPULATED", True
    )  # fmt: skip
    assert (row.outcome, row.agent_outcome, row.differs) == ("pass", "wrong", True)


@pytest.mark.slow
@pytest.mark.parametrize(
    ("item_id", "reason"),
    [
        ("bench-held-0004", "was made from another verdict than the current one"),
        ("bench-held-0005", "report/report.json is missing"),
        ("bench-held-0006", "is not the file report.py last recorded"),
        ("bench-held-0008", "report/report.json records no agent verdict"),
        ("bench-held-0009", "report/report.json cannot be read (ValidationError)"),
    ],
)
def test_a_report_that_does_not_count_gives_an_invalid_agent_outcome_with_the_reason(
    open_bench: tuple[Path, Path], item_id: str, reason: str
) -> None:
    res = v2(labelled(open_bench[0], (None, open_bench[1])))
    row = next(r for r in res.items if r.id == item_id)
    assert row.outcome == "pass"  # the rules' outcome stands
    assert row.verdict == "OUT_OF_CONTEXT"
    assert row.agent_outcome == "invalid"
    assert row.agent_reason is not None
    assert reason in row.agent_reason
    assert str(open_bench[1]) not in row.agent_reason  # no machine path
    assert (row.agent_verdict, row.agent_nearest, row.differs) == (None, None, None)


@pytest.mark.slow
def test_a_stale_rules_verdict_makes_both_outcomes_invalid(
    tmp_path: Path, open_runs: dict[str, Path]
) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    runs = tmp_path / "runs"
    runs.mkdir()
    run = place(open_runs["open"], runs, "bench-held-0001")
    inputs = json.loads((run / "report/verdict.json").read_text("utf-8"))["inputs"]
    cited = next(i["path"] for i in inputs if i["path"] != "board.json")
    with (run / cited).open("ab") as handle:
        handle.write(b"\n")
    (row,) = v2(labelled(set_path, (None, runs))).items
    assert (row.outcome, row.judgement, row.agent_outcome) == ("invalid", "open", "invalid")
    assert row.agent_reason == "the rules' verdict is not current, so the report cannot be checked"


@pytest.mark.slow
def test_totals_and_misses_per_mode(open_bench: tuple[Path, Path]) -> None:
    res = v2(labelled(open_bench[0], (None, open_bench[1])))
    rules, agent = res.totals["run"]["held"].rules.all, res.totals["run"]["held"].agent.all
    assert rules.items == 9
    assert (rules.counts["pass"], rules.counts["wrong"]) == (8, 1)
    assert agent.items == 8  # the open runs only
    assert (agent.counts["pass"], agent.counts["wrong"], agent.counts["invalid"]) == (2, 1, 5)
    assert agent.scored == 3
    assert res.misses_by_limit["run"]["held"].agent == {}
    assert [(d.id, d.agent_verdict, d.agent_nearest) for d in res.disagreements] == [
        ("bench-held-0002", "STAGED_SCENE", "MANIPULATED"),
        ("bench-held-0003", "MANIPULATED", "MANIPULATED"),
    ]
    assert res.spread == []  # one label


@pytest.mark.slow
def test_the_v2_markdown_shows_both_modes_and_the_disagreements(
    open_bench: tuple[Path, Path],
) -> None:
    doc = labelled(open_bench[0], (None, open_bench[1]))
    md = score_benchmark.render_markdown(doc)
    assert "#### Label `run`" in md
    assert "### Disagreements" in md
    assert "STAGED_SCENE" in md
    assert "Scored by" in md
    assert "### Spread" not in md  # one label
    assert md == score_benchmark.render_markdown(labelled(open_bench[0], (None, open_bench[1])))


@pytest.mark.slow
def test_the_v2_output_is_byte_identical_across_runs(open_bench: tuple[Path, Path]) -> None:
    first = score_benchmark.dumps(labelled(open_bench[0], (None, open_bench[1])))
    second = score_benchmark.dumps(labelled(open_bench[0], (None, open_bench[1])))
    assert first == second
    assert json.loads(first)["schema"] == "irr.benchmark/2"


# --- AC3: labels, spread and usage --------------------------------------------------------------


@pytest.fixture
def two_labels(
    tmp_path: Path,
    base_runs: dict[str, Path],  # noqa: F811 - module fixture
    open_runs: dict[str, Path],
) -> tuple[Path, Path, Path]:
    """Two runs directories of one set: `model-a` (open, agrees with the rules) and `model-b`
    (open on 0001 with another verdict, strict on 0002, none on 0003)."""
    set_path = build_set(tmp_path / "cases", [
        item("bench-held-0001", "OUT_OF_CONTEXT"),
        item("bench-held-0002", "OUT_OF_CONTEXT"),
        item("bench-held-0003", "OUT_OF_CONTEXT"),
    ])  # fmt: skip
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for item_id in ("bench-held-0001", "bench-held-0002", "bench-held-0003"):
        place(open_runs["open"], a, item_id)
    change = rereport(open_runs["draft"], *agent_flags("AI_GENERATED"))
    staged(open_runs["open"], b, "bench-held-0001", change)
    place(base_runs["ooc"], b, "bench-held-0002")
    return set_path, a, b


@pytest.mark.slow
def test_two_labels_give_totals_per_label_disagreements_and_spread(
    two_labels: tuple[Path, Path, Path],
) -> None:
    set_path, a, b = two_labels
    res = v2(labelled(set_path, ("model-a", a), ("model-b", b)))
    assert res.labels == ["model-a", "model-b"]
    assert [(r.id, r.label) for r in res.items] == [
        ("bench-held-0001", "model-a"), ("bench-held-0001", "model-b"),
        ("bench-held-0002", "model-a"), ("bench-held-0002", "model-b"),
        ("bench-held-0003", "model-a"), ("bench-held-0003", "model-b"),
    ]  # fmt: skip
    ta, tb = res.totals["model-a"]["held"], res.totals["model-b"]["held"]
    assert (ta.rules.all.counts["pass"], ta.agent.all.counts["pass"]) == (3, 3)
    assert (tb.rules.all.counts["pass"], tb.rules.all.counts["not_run"]) == (2, 1)
    assert (tb.agent.all.items, tb.agent.all.counts["wrong"]) == (1, 1)
    assert [(d.id, d.label, d.agent_verdict) for d in res.disagreements] == [
        ("bench-held-0001", "model-b", "AI_GENERATED")
    ]
    spread = {row.id: row for row in res.spread}
    first = spread["bench-held-0001"]
    assert {k: (v.value, v.source) for k, v in first.values.items()} == {
        "model-a": ("OUT_OF_CONTEXT", "agent"),
        "model-b": ("AI_GENERATED", "agent"),
    }
    assert first.distinct == 2
    second = spread["bench-held-0002"]
    assert second.values["model-b"].source == "rules"
    assert second.distinct == 1
    third = spread["bench-held-0003"]
    assert (third.values["model-b"].value, third.values["model-b"].source) == (None, None)
    assert third.distinct == 1


@pytest.mark.slow
def test_the_two_label_markdown_and_summary(
    two_labels: tuple[Path, Path, Path],
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_path, a, b = two_labels
    out, md = tmp_path / "o.json", tmp_path / "o.md"
    code, stdout, _ = cli(
        capsys, "--set", str(set_path), "--runs", f"model-a={a}", "--runs", f"model-b={b}",
        "--out", str(out), "--markdown", str(md),
    )  # fmt: skip
    assert code == 0
    doc = json.loads(out.read_text("utf-8"))
    assert doc["schema"] == "irr.benchmark/2"
    assert doc["params"]["labels"] == ["model-a", "model-b"]
    lines = stdout.splitlines()
    assert lines[0].startswith("benchmark: model-a held 3 items: rules ")
    assert "; agent (3 open) " in lines[0]
    assert "disagreements: 1" in lines
    text = md.read_text("utf-8")
    for heading in ("#### Label `model-a`", "#### Label `model-b`", "### Disagreements",
                    "### Spread"):  # fmt: skip
        assert heading in text
    assert "(rules)" in text


@pytest.mark.slow
def test_a_media_set_gives_the_v2_bytes_of_before_claims_items(
    two_labels: tuple[Path, Path, Path],
) -> None:
    """M9-10: the goldens were written by the scorer before it knew claims items."""
    set_path, a, b = two_labels
    doc = labelled(set_path, ("model-a", a), ("model-b", b))
    assert normalised(doc) == json.loads(GOLDEN_V2_JSON.read_text("utf-8"))
    assert score_benchmark.render_markdown(doc) == GOLDEN_V2_MD.read_text("utf-8")


@pytest.mark.slow
def test_a_strict_directory_with_a_label_gives_v2(
    bench: tuple[Path, Path],  # noqa: F811 - fixture
) -> None:
    res = v2(labelled(bench[0], ("model-a", bench[1])))
    assert res.labels == ["model-a"]
    assert all(r.agent_outcome is None for r in res.items)
    assert res.totals["model-a"]["held"].agent.all.items == 0
    assert res.disagreements == []


@pytest.mark.parametrize(
    ("arg", "label", "path"),
    [
        ("runs", None, "runs"),
        ("model-a=runs", "model-a", "runs"),
        ("m.1_x=/abs/runs", "m.1_x", "/abs/runs"),
        ("./a=b", None, "./a=b"),  # a path separator before `=`: a directory
        ("C:\\x=y", None, "C:\\x=y"),
        ("a=~/runs", "a", str(Path.home() / "runs")),  # the shell leaves `~` after `=`
    ],
)
def test_parse_runs(arg: str, label: str | None, path: str) -> None:
    src = score_benchmark.parse_runs(arg)
    assert (src.label, src.path) == (label, Path(path))


@pytest.mark.parametrize("arg", ["Model=runs", "-a=runs", "a" * 41 + "=runs", "a b=runs", "a="])
def test_parse_runs_refuses_a_bad_label(arg: str) -> None:
    with pytest.raises(UsageError):
        score_benchmark.parse_runs(arg)


@pytest.mark.parametrize(
    ("runs", "message"),
    [
        (["x={a}", "x={b}"], "given twice"),
        (["{a}", "{b}"], "at most one directory"),
        (["run={a}", "{b}"], "given twice"),
        (["Bad={a}"], "label"),
    ],
)
def test_exit_2_for_a_duplicate_second_unlabelled_or_bad_label(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], runs: list[str], message: str
) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    argv = ["--set", str(set_path)]
    for spec in runs:
        argv += ["--runs", spec.format(a=a, b=b)]
    code, _, err = cli(capsys, *argv)
    assert code == 2
    assert message in err


# --- AC4: the benchmark page ----------------------------------------------------------------


def test_the_benchmark_page_describes_the_scoring_per_mode() -> None:
    text = " ".join(BENCHMARK_MD.read_text("utf-8").split())
    for phrase in (
        "irr.benchmark/2",
        "--runs model-a=",
        "agent_outcome",
        "nearest",
        "disagreements",
        "spread",
        "made from another verdict than the current one",
    ):
        assert phrase in text, phrase


def test_the_v1_results_on_the_benchmark_page_are_unchanged() -> None:
    """The page's "Results" section, up to the next level-2 heading, as it was before this task.

    A section after it (the M8-06 pilot) does not change the pin; an edit inside it does.
    """
    text = BENCHMARK_MD.read_text("utf-8")
    start = text.index("\n## Results\n")
    end = text.find("\n## ", start + 1)
    results = text[start:] if end == -1 else text[start:end]
    assert results.endswith("\n")
    assert hashlib.sha256(results.encode("utf-8")).hexdigest() == RESULTS_SHA256


@pytest.mark.slow
def test_v2_warnings_carry_their_label_even_for_the_unlabelled_directory(
    tmp_path: Path, open_runs: dict[str, Path]
) -> None:
    set_path = build_set(tmp_path / "cases", [item("bench-held-0001", "OUT_OF_CONTEXT")])
    runs = tmp_path / "runs"
    runs.mkdir()
    place(open_runs["open"], runs, "bench-held-0001")
    place(open_runs["open"], runs, "bench-held-0099")  # an item not in the set
    doc = labelled(set_path, (None, runs))
    assert doc.schema_ == score_benchmark.SCHEMA_V2
    assert doc.warnings == ["run: bench-held-0099: a run of an item not in the set; ignored"]
