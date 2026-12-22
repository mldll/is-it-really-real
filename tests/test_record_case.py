"""`scripts/dev/record_case.py` (task M6-04 acceptance criterion 3) and the M6-04 additions to
`scripts/dev/run_case.py` (placed files, committed fixture files, report modes)."""

import json
import shutil
from pathlib import Path
from typing import Any

import pytest
import record_case
import run_case

from tests.conftest import REPO_ROOT

OOC = REPO_ROOT / "cases" / "ooc-0001"
RUN = run_case.RUN_ID


@pytest.fixture(autouse=True)
def offline(no_real_network: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IRR_OFFLINE", "1")


def single_scenario_copy(tmp_path: Path) -> Path:
    case = tmp_path / "source"
    shutil.copytree(OOC, case)
    data = json.loads((case / "case.json").read_text("utf-8"))
    data.pop("variants")
    (case / "case.json").write_text(json.dumps(data), "utf-8")
    return case


def kept_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: Path) -> tuple[Path, Path]:
    """Replay `case` with IRR_COMMAND_LOG set: the run and its log."""
    log = tmp_path / "commands.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    outcomes = run_case.run_case(case, tmp_path / "runs")
    monkeypatch.delenv("IRR_COMMAND_LOG")
    assert [o.problem for o in outcomes] == [None] * len(outcomes)
    return tmp_path / "runs" / "main" / RUN, log


def new_case_dir(tmp_path: Path) -> Path:
    out = tmp_path / "cases" / "ooc-9001"
    out.mkdir(parents=True)
    shutil.copytree(OOC / "recorded", out / "recorded")
    return out


def record(run: Path, log: Path, out: Path, *extra: str) -> int:
    argv = ["--run", str(run), "--log", str(log), "--fixture", "camera", "--out", str(out)]
    return record_case.main([*argv, "--title", "Recorded ooc-0001", *extra])


@pytest.mark.slow
def test_a_kept_run_of_ooc_0001_becomes_an_equivalent_case_that_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run, log = kept_run(tmp_path, monkeypatch, single_scenario_copy(tmp_path))
    out = new_case_dir(tmp_path)
    assert record(run, log, out) == 0
    made = json.loads((out / "case.json").read_text("utf-8"))
    source = json.loads((OOC / "case.json").read_text("utf-8"))
    assert made["pipeline"] == source["pipeline"]
    assert made["claims"] == source["claims"]
    assert made["evidence"] == source["evidence"]
    assert made["expected"] == source["expected"]
    assert made["settings"] == {"report": "strict"}
    assert made["claimed_context"] == source["claimed_context"]
    points = {p["pointer"]: p["equals"] for p in made["checkpoints"] if isinstance(p, dict)}
    assert set(points) == {"/result/mode", "/result/verdict/sentence", "/result/missing",
                           "/result/searches", "/result/copies"}  # fmt: skip
    assert points["/result/searches"]["reverse"][0]["copies"] == 1
    assert points["/result/copies"]["timelines"][0]["copies"][0]["archived_at"] == (
        "2015-03-01T12:00:00Z"
    )
    outcomes = run_case.run_case(out)
    assert [(o.scenario, o.problem) for o in outcomes] == [("main", None)]


@pytest.mark.slow
def test_a_log_of_two_runs_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    log = tmp_path / "commands.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    run_case.run_case(OOC, tmp_path / "runs")  # the case and its variant: two runs
    monkeypatch.delenv("IRR_COMMAND_LOG")
    assert record(tmp_path / "runs" / "main" / RUN, log, new_case_dir(tmp_path)) == 2
    assert "one log per run" in capsys.readouterr().err


@pytest.mark.slow
def test_an_answer_not_in_recorded_is_refused_and_nothing_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run, log = kept_run(tmp_path, monkeypatch, single_scenario_copy(tmp_path))
    out = new_case_dir(tmp_path)
    for entry in (out / "recorded").glob("*.json"):
        if "web.archive.org" in json.loads(entry.read_text("utf-8"))["url"]:
            entry.unlink()
            entry.with_suffix(".body").unlink()
    assert record(run, log, out) == 1
    assert "not replayed" in capsys.readouterr().err
    assert not (out / "case.json").exists()


@pytest.mark.slow
def test_an_offline_miss_of_the_session_is_refused_through_the_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A miss leaves no request in the envelopes; the replay of the new case finds it."""
    source = single_scenario_copy(tmp_path)
    for entry in (source / "recorded").glob("*.json"):
        if "example.net/gallery/rivers" in json.loads(entry.read_text("utf-8"))["url"]:
            entry.unlink()
    log = tmp_path / "commands.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    run_case.run_case(source, tmp_path / "runs")  # fails on the miss, but keeps the run
    monkeypatch.delenv("IRR_COMMAND_LOG")
    out = new_case_dir(tmp_path)
    shutil.rmtree(out / "recorded")
    shutil.copytree(source / "recorded", out / "recorded")
    assert record(tmp_path / "runs" / "main" / RUN, log, out) == 1
    assert "no recording for GET https://example.net/gallery/rivers" in capsys.readouterr().err
    assert not (out / "case.json").exists()


@pytest.mark.slow
def test_an_existing_case_needs_force(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run, log = kept_run(tmp_path, monkeypatch, single_scenario_copy(tmp_path))
    out = new_case_dir(tmp_path)
    (out / "case.json").write_text("{}", "utf-8")
    assert record(run, log, out) == 2
    assert "--force" in capsys.readouterr().err
    assert record(run, log, out, "--force") == 0


@pytest.mark.slow
def test_a_subject_other_than_the_fixture_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    run, log = kept_run(tmp_path, monkeypatch, single_scenario_copy(tmp_path))
    out = new_case_dir(tmp_path)
    assert record_case.main(["--run", str(run), "--log", str(log), "--fixture", "resized",
                             "--out", str(out), "--title", "t"]) == 2  # fmt: skip
    assert "is not the fixture resized" in capsys.readouterr().err


def ledgered_run(tmp_path: Path) -> Path:
    run = tmp_path / "run"
    (run / ".irr").mkdir(parents=True)
    (run / "board.json").write_text("{}", "utf-8")
    (run / ".irr" / "outputs.jsonl").write_text(
        json.dumps({"path": "search/written.json"}) + "\n", "utf-8"
    )
    return run


def test_a_file_the_agent_put_in_the_run_becomes_a_placed_file(tmp_path: Path) -> None:
    run = ledgered_run(tmp_path)
    recorded = tmp_path / "recorded"
    recorded.mkdir()
    (recorded / "bing-results.html").write_text("<html>saved</html>", "utf-8")
    (run / "search" / "browser").mkdir(parents=True)
    (run / "search" / "browser" / "bing.html").write_text("<html>saved</html>", "utf-8")
    (run / "search" / "written.json").write_text("<html>saved</html>", "utf-8")
    outside = tmp_path / "results.txt"
    (recorded / "results.txt").write_text("https://example.org/a\n", "utf-8")
    outside.write_text("https://example.org/a\n", "utf-8")
    mapper = record_case.Mapper(run, recorded)
    argv = ["--run", "{run}", "--from-page", "search/browser/bing.html", "--results",
            outside.as_posix(), "--x", "{run}/search/written.json"]  # fmt: skip
    assert mapper.argv(argv) == ["--run", "{run}", "--from-page", "search/browser/bing.html",
                                 "--results", "{recorded}/results.txt", "--x",
                                 "{run}/search/written.json"]  # fmt: skip
    assert mapper.files == {"search/browser/bing.html": "bing-results.html"}  # not the output


def test_an_absolute_path_outside_the_run_and_recorded_is_refused(tmp_path: Path) -> None:
    run = ledgered_run(tmp_path)
    recorded = tmp_path / "recorded"
    recorded.mkdir()
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("not recorded", "utf-8")
    with pytest.raises(record_case.RecordError, match="neither in the run nor in recorded"):
        record_case.Mapper(run, recorded).argv(["--results", str(elsewhere)])


# --- run_case.py additions ------------------------------------------------------------------


def copy_case(tmp_path: Path, change: Any) -> Path:
    case = tmp_path / "case"
    shutil.copytree(OOC, case)
    data = json.loads((case / "case.json").read_text("utf-8"))
    data.pop("variants")
    change(data)
    (case / "case.json").write_text(json.dumps(data), "utf-8")
    return case


@pytest.mark.parametrize(
    ("mode", "needed"), [("agent", "report-draft.md"), ("noted", "report-note.txt")]
)
def test_a_mode_without_its_draft_or_note_is_a_malformed_case(
    tmp_path: Path, mode: str, needed: str
) -> None:
    case = copy_case(tmp_path, lambda d: d.update(settings={"report": mode}))
    with pytest.raises(run_case.CaseError, match=needed):
        run_case.load_case(case)


@pytest.mark.parametrize(
    "to", ["input/x.html", "board.json", "report/x.json", ".irr/outputs.jsonl", "a/../b.html",
           "/abs.html"],
)  # fmt: skip
def test_a_placed_file_may_not_land_on_the_runs_own_files(tmp_path: Path, to: str) -> None:
    case = copy_case(tmp_path, lambda d: d.update(files=[{"from": "results.txt", "to": to}]))
    with pytest.raises(run_case.CaseError):
        run_case.load_case(case)


def test_a_committed_fixture_file_can_be_the_subject(tmp_path: Path) -> None:
    case = copy_case(tmp_path, lambda d: d["media"][0].update(
        fixture="watermarks/sdxl-diffusers.png"))  # fmt: skip
    loaded = run_case.load_case(case)
    subject = run_case.subject_file(loaded, case, tmp_path / "media")
    assert subject.name == "sdxl-diffusers.png"
    for bad in ("watermarks/../make_fixtures.py", "watermarks/none.png", "nothing"):
        bad_case = copy_case(tmp_path / bad.replace("/", "_"),
                             lambda d, b=bad: d["media"][0].update(fixture=b))  # fmt: skip
        with pytest.raises(run_case.CaseError):
            run_case.load_case(bad_case)


@pytest.mark.slow
def test_a_noted_case_passes_its_note_and_the_report_checkpoint_holds(tmp_path: Path) -> None:
    def noted(data: dict[str, Any]) -> None:
        data["settings"] = {"report": "noted"}
        data["checkpoints"].append(
            {"file": "report/report.json", "pointer": "/result/agent_text/text",
             "equals": "The earlier page was dated by its archive capture."})  # fmt: skip
        data["expected"]["image"] = "report/evidence.jpg"

    case = copy_case(tmp_path, noted)
    (case / "report-note.txt").write_text(
        "The earlier page was dated by its archive capture.", "utf-8"
    )
    outcomes = run_case.run_case(case, tmp_path / "runs")
    assert [o.problem for o in outcomes] == [None]
    assert (tmp_path / "runs" / "main" / RUN / "report" / "evidence.jpg").is_file()


def test_help_calls_are_not_counted_as_board_calls() -> None:
    calls = [
        record_case.Call("board.py", ["init", "--help"], 0),
        record_case.Call("board.py", ["init", "--run", "irr-runs", "--subject", "a.jpg"], 0),
        record_case.Call("board.py", ["evidence", "add", "--help"], 0),
        record_case.Call("board.py", ["evidence", "add", "--run", "{run}", "--target", "C1"], 0),
    ]
    assert len(record_case.board_calls(calls, "init")) == 1
    assert len(record_case.board_calls(calls, "evidence", "add")) == 1


@pytest.mark.slow
def test_a_dogfooding_case_round_trips_with_its_note_image_and_timeline_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding (M6-04): record_case.py rebuilds e2e-0002 from a replay of it, with the
    note of mode `noted`, `expected.image` and the firstseen call pinned to the session's
    `--out` (the log line loses it, as a session's default-named call would)."""
    source = tmp_path / "source" / "e2e-0002"
    shutil.copytree(REPO_ROOT / "cases" / "e2e-0002", source)
    data = json.loads((source / "case.json").read_text("utf-8"))
    data.pop("variants", None)  # one run, one log
    (source / "case.json").write_text(json.dumps(data), "utf-8")
    log = tmp_path / "commands.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    run_case.run_case(source, tmp_path / "runs")
    monkeypatch.delenv("IRR_COMMAND_LOG")
    lines = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    for entry in lines:
        if entry["script"] == "firstseen.py":
            index = entry["argv"].index("--out")
            del entry["argv"][index : index + 2]
    log.write_text("".join(json.dumps(e) + "\n" for e in lines), "utf-8")
    out = tmp_path / "cases" / "e2e-9002"
    out.mkdir(parents=True)
    shutil.copytree(source / "recorded", out / "recorded")
    made_title = "round trip"
    argv = ["--run", str(tmp_path / "runs" / "main" / RUN), "--log", str(log), "--fixture",
            "watermarks/sdxl-diffusers.png", "--out", str(out), "--title", made_title]  # fmt: skip
    assert record_case.main(argv) == 0
    made = json.loads((out / "case.json").read_text("utf-8"))
    want = json.loads((source / "case.json").read_text("utf-8"))
    for key in ("id", "title"):
        made.pop(key)
        want.pop(key)
    want.pop("variants", None)  # written by hand after recording (M6-10)
    assert made == want
    assert (out / run_case.NOTE_FILE).read_text("utf-8") == (
        (source / run_case.NOTE_FILE).read_text("utf-8")
    )
