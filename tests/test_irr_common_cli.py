"""Tests for irr_common.cli (M0-03 acceptance criteria 8 and 9; M0-09 criterion 4)."""

import argparse
import io
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest
from irr_common.cli import (
    BadInputError,
    ExitCode,
    IrrError,
    RefusedError,
    UnavailableError,
    add_run_arguments,
    print_summary,
    run_main,
)
from irr_common.rundir import PathOutsideRunError
from PIL import Image


def test_exit_code_values_match_contract() -> None:
    assert {c.name: int(c) for c in ExitCode} == {
        "OK": 0,
        "CHECK_FAILED": 1,
        "BAD_INPUT": 2,
        "UNAVAILABLE": 3,
        "REFUSED": 4,
        "INTERNAL": 70,
    }


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (BadInputError("bad file", hint="check the path"), 2),
        (UnavailableError("exiftool not found", hint="install it"), 3),
        (RefusedError("upload not allowed", hint="pass --allow-upload"), 4),
        (PathOutsideRunError("path escapes run", hint="use a relative path"), 4),
        (IrrError("check failed", hint="see board", code=ExitCode.CHECK_FAILED), 1),
    ],
)
def test_run_main_maps_irr_errors(
    error: IrrError, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    def main(argv: list[str] | None) -> int:
        raise error

    with pytest.raises(SystemExit) as info:
        run_main(main, [])
    assert info.value.code == code
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"error: {error.message}\nhint: {error.hint}\n"


def test_run_main_without_hint(capsys: pytest.CaptureFixture[str]) -> None:
    def main(argv: list[str] | None) -> int:
        raise UnavailableError("offline cache miss")

    with pytest.raises(SystemExit) as info:
        run_main(main, [])
    assert info.value.code == 3
    assert capsys.readouterr().err == "error: offline cache miss\n"


def test_run_main_unexpected_exception_exits_70_with_traceback(
    capsys: pytest.CaptureFixture[str],
) -> None:
    def main(argv: list[str] | None) -> int:
        raise KeyError("boom")

    with pytest.raises(SystemExit) as info:
        run_main(main, [])
    assert info.value.code == 70
    err = capsys.readouterr().err
    assert "Traceback (most recent call last)" in err
    assert "KeyError: 'boom'" in err


def test_run_main_passes_argv_and_returns_main_code() -> None:
    seen: list[list[str] | None] = []

    def main(argv: list[str] | None) -> int:
        seen.append(argv)
        return 1

    with pytest.raises(SystemExit) as info:
        run_main(main, ["--x"])
    assert info.value.code == 1
    assert seen == [["--x"]]


def test_run_main_lets_argparse_usage_errors_exit_2(capsys: pytest.CaptureFixture[str]) -> None:
    def main(argv: list[str] | None) -> int:
        parser = argparse.ArgumentParser(prog="demo")
        add_run_arguments(parser, out_default=None)
        parser.parse_args(argv)
        return 0

    with pytest.raises(SystemExit) as info:
        run_main(main, [])
    assert info.value.code == 2
    assert "--run" in capsys.readouterr().err


def test_add_run_arguments() -> None:
    parser = argparse.ArgumentParser()
    add_run_arguments(parser, out_default="match/match.json")
    ns = parser.parse_args(["--run", "irr-runs/x"])
    assert ns.run == Path("irr-runs/x")
    assert ns.out == "match/match.json"
    ns = parser.parse_args(["--run", "r", "--out", "other.json"])
    assert ns.out == "other.json"

    parser = argparse.ArgumentParser()
    add_run_arguments(parser, out_default=None)
    assert parser.parse_args(["--run", "r"]).out is None


def test_print_summary_short(capsys: pytest.CaptureFixture[str]) -> None:
    print_summary(["one", "two"], Path("irr-runs/r/match/match.json"))
    assert capsys.readouterr().out == "one\ntwo\n-> irr-runs/r/match/match.json\n"


def test_print_summary_without_path(capsys: pytest.CaptureFixture[str]) -> None:
    print_summary(["one"], None)
    assert capsys.readouterr().out == "one\n"


def test_print_summary_truncates(capsys: pytest.CaptureFixture[str]) -> None:
    lines = [f"line {i}" for i in range(40)]
    print_summary(lines, Path("out.json"))
    out = capsys.readouterr().out.splitlines()
    assert len(out) == 25
    assert out[:23] == lines[:23]
    assert out[23] == "... (17 more lines)"
    assert out[24] == "-> out.json"


def test_print_summary_custom_max_and_embedded_newlines(
    capsys: pytest.CaptureFixture[str],
) -> None:
    print_summary(["a\nb", "c", "d", "e"], None, max_lines=3)
    assert capsys.readouterr().out.splitlines() == ["a", "b", "... (3 more lines)"]
    print_summary(["a", "b", "c"], None, max_lines=3)
    assert capsys.readouterr().out.splitlines() == ["a", "b", "c"]


# --- M0-09 AC4: UTF-8 output on streams that are not UTF-8 (Windows pipes) -------------------


def _summary_main(argv: list[str] | None) -> int:
    print_summary(["title: Жизнь", "ok"], None)
    return 0


def test_run_main_writes_utf8_on_a_cp1252_stdout(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(SystemExit) as excinfo:
        run_main(_summary_main, [])
    stream.flush()
    assert excinfo.value.code == 0
    assert raw.getvalue() == "title: Жизнь\nok\n".encode()


def test_run_main_writes_utf8_errors_on_a_cp1252_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252", newline="\n")
    monkeypatch.setattr(sys, "stderr", stream)

    def main(argv: list[str] | None) -> int:
        raise BadInputError("unreadable: Жизнь.jpg")

    with pytest.raises(SystemExit) as excinfo:
        run_main(main, [])
    stream.flush()
    assert excinfo.value.code == 2
    assert raw.getvalue() == "error: unreadable: Жизнь.jpg\n".encode()


def test_run_main_leaves_utf8_streams_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", errors="strict")
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(SystemExit):
        run_main(_summary_main, [])
    assert sys.stdout is stream
    assert stream.errors == "strict"


def test_run_main_leaves_streams_without_reconfigure_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = io.StringIO()
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(SystemExit):
        run_main(_summary_main, [])
    assert sys.stdout is stream
    assert stream.getvalue() == "title: Жизнь\nok\n"


def test_run_main_reconfigures_a_stream_with_an_unknown_encoding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class OddStream(io.StringIO):
        encoding = "x-unknown-codec"

        def __init__(self) -> None:
            super().__init__()
            self.reconfigured: dict[str, str] = {}

        def reconfigure(self, **kwargs: str) -> None:
            self.reconfigured = kwargs

    stream = OddStream()
    monkeypatch.setattr(sys, "stdout", stream)
    with pytest.raises(SystemExit) as excinfo:
        run_main(_summary_main, [])
    assert excinfo.value.code == 0
    assert stream.reconfigured == {"encoding": "utf-8", "errors": "replace"}


# --- IRR_COMMAND_LOG (M6-04 acceptance criterion 2) -----------------------------------------


def _run(main: Any, argv: list[str]) -> int:
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    code = exc.value.code
    assert isinstance(code, int)
    return code


def _log_lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines()]


def test_the_command_log_gets_one_line_per_call_of_two_scripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import board
    import intake

    log = tmp_path / "commands.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    monkeypatch.setenv("IRR_GOOGLE_VISION_API_KEY", "secret-value-123")
    subject = tmp_path / "pic.png"
    Image.new("RGB", (32, 32), (10, 20, 30)).save(subject)
    run = tmp_path / "runs" / "20260101T000000Z-0000000a"
    assert _run(board.main, ["init", "--run", str(run), "--subject", str(subject),
                             "--context", "A flood"]) == 0  # fmt: skip
    assert _run(intake.main, ["--run", str(run), "--out", "intake/other.json"]) == 0
    assert _run(intake.main, ["--run", str(run), "--file", "input/missing.png"]) == 2
    assert _run(board.main, ["claim", "add", "--run", str(run), "--kind", "nonsense",
                             "--text", "x"]) == 2  # fmt: skip
    capsys.readouterr()

    lines = _log_lines(log)
    assert [(entry["script"], entry["exit_code"]) for entry in lines] == [
        ("board.py", 0),
        ("intake.py", 0),
        ("intake.py", 2),
        ("board.py", 2),
    ]
    assert all(set(entry) == {"script", "argv", "exit_code"} for entry in lines)
    # the run directory and paths inside it are relative to it; other paths absolute
    assert lines[0]["argv"] == ["init", "--run", "{run}", "--subject", subject.as_posix(),
                                "--context", "A flood"]  # fmt: skip
    assert lines[1]["argv"] == ["--run", "{run}", "--out", "intake/other.json"]
    assert lines[2]["argv"] == ["--run", "{run}", "--file", "input/missing.png"]
    text = log.read_text("utf-8")
    assert "secret-value-123" not in text
    for name, value in os.environ.items():
        if len(value) >= 8 and value not in (str(subject), str(run), str(tmp_path)):
            assert value not in text.replace(tmp_path.as_posix(), ""), name
    # canonical JSON: sorted keys, no spaces
    first = text.splitlines()[0]
    assert first == json.dumps(lines[0], sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def test_without_the_variable_nothing_is_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import board
    import intake

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("IRR_COMMAND_LOG", raising=False)
    subject = tmp_path / "pic.png"
    Image.new("RGB", (32, 32), (10, 20, 30)).save(subject)
    run = tmp_path / "runs" / "20260101T000000Z-0000000a"
    before = set(tmp_path.rglob("*"))
    assert _run(board.main, ["init", "--run", str(run), "--subject", str(subject),
                             "--context", "A flood"]) == 0  # fmt: skip
    assert _run(intake.main, ["--run", str(run)]) == 0
    capsys.readouterr()
    written = set(tmp_path.rglob("*")) - before
    assert written
    assert all(p == run or run in p.parents or p == run.parent for p in written)


def test_paths_inside_the_run_named_absolutely_are_logged_relative_to_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from irr_common.cli import command_argv

    run = tmp_path / "run"
    (run / "search").mkdir(parents=True)
    (run / "board.json").write_text("{}", "utf-8")
    (run / "search" / "page.html").write_text("x", "utf-8")
    outside = tmp_path / "results.txt"
    outside.write_text("x", "utf-8")
    monkeypatch.chdir(run)
    argv = ["--run", str(run), f"--from-page={run / 'search' / 'page.html'}",
            "--results", "../results.txt", "--why", "The picture shows a river",
            "--pointer", "/result/candidates/0", "--candidates", "search/x.json"]  # fmt: skip
    assert command_argv(argv) == [
        "--run", "{run}", "--from-page={run}/search/page.html", "--results", outside.as_posix(),
        "--why", "The picture shows a river", "--pointer", "/result/candidates/0",
        "--candidates", "search/x.json",
    ]  # fmt: skip


def test_a_log_that_cannot_be_written_does_not_change_the_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("IRR_COMMAND_LOG", str(tmp_path / "missing-dir" / "log.jsonl"))
    assert _run(lambda argv: 0, []) == 0
    assert "warning: cannot write IRR_COMMAND_LOG" in capsys.readouterr().err


def test_an_argument_that_is_not_utf8_neither_fails_nor_changes_the_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Review finding (M6-04): a file name read with surrogateescape on Linux."""
    log = tmp_path / "log.jsonl"
    monkeypatch.setenv("IRR_COMMAND_LOG", str(log))
    assert _run(lambda argv: 3, ["--why", "caf\udcff"]) == 3
    lines = _log_lines(log)
    assert lines[0]["exit_code"] == 3
    assert lines[0]["argv"][0] == "--why"
    capsys.readouterr()


def test_a_log_error_inside_argv_handling_keeps_the_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import irr_common.cli as cli

    def broken(argv: Any) -> list[str]:
        raise PermissionError("denied")

    monkeypatch.setenv("IRR_COMMAND_LOG", str(tmp_path / "log.jsonl"))
    monkeypatch.setattr(cli, "command_argv", broken)
    assert _run(lambda argv: 4, ["--run", "x"]) == 4
    assert "warning: cannot write IRR_COMMAND_LOG" in capsys.readouterr().err
