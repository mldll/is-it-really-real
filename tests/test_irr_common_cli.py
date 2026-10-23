"""Tests for irr_common.cli (M0-03 acceptance criteria 8 and 9; M0-09 criterion 4)."""

import argparse
import io
import sys
from pathlib import Path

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
