"""Tests for irr_common.tools: bounded subprocesses and install hints (M2-02)."""

import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from irr_common import tools
from irr_common.tools import (
    INSTALL_HINTS,
    IncompleteOutputError,
    OutputLimitError,
    install_hint,
    run_tool,
)


def test_run_tool_returns_code_stdout_and_stderr() -> None:
    done = run_tool(
        [
            sys.executable,
            "-c",
            "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)",
        ],
        timeout_s=10,
        max_output_bytes=1024,
    )
    assert done.returncode == 3
    assert done.stdout.strip() == b"out"
    assert done.stderr.strip() == b"err"


def test_run_tool_feeds_stdin() -> None:
    code = "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read()[::-1])"
    done = run_tool(
        [sys.executable, "-c", code],
        timeout_s=10,
        max_output_bytes=1024,
        input_bytes="é\n".encode(),
    )
    assert done.stdout == "é\n".encode()[::-1]


def test_run_tool_keeps_output_up_to_the_limit_exactly() -> None:
    code = "import sys; sys.stdout.write('x' * 1000)"
    assert run_tool([sys.executable, "-c", code], timeout_s=10, max_output_bytes=1000).stdout == (
        b"x" * 1000
    )


def test_run_tool_kills_a_tool_writing_too_much() -> None:
    code = "import sys\nwhile True:\n    sys.stdout.write('x' * 65536)\n"
    start = time.monotonic()
    with pytest.raises(OutputLimitError):
        run_tool([sys.executable, "-c", code], timeout_s=30, max_output_bytes=100_000)
    assert time.monotonic() - start < 10


def test_run_tool_bounds_stderr() -> None:
    code = "import sys; sys.stderr.write('e' * 200000)"
    done = run_tool([sys.executable, "-c", code], timeout_s=10, max_output_bytes=10)
    assert len(done.stderr) == tools.STDERR_MAX_BYTES


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell script")
def test_run_tool_kills_the_process_group_on_timeout(tmp_path: Path) -> None:
    tool = tmp_path / "tool"
    # Not `exec`: the grandchild `sleep` keeps the pipe open unless the whole group is killed.
    tool.write_text("#!/bin/sh\nsleep 30\necho never\n", encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_tool([str(tool)], timeout_s=0.5, max_output_bytes=1024)
    assert time.monotonic() - start < 5


def test_run_tool_on_windows_kills_without_process_groups(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_killpg(pid: int, sig: int) -> None:
        raise AssertionError("os.killpg is POSIX-only")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "killpg", no_killpg, raising=False)
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_tool(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout_s=0.5,
            max_output_bytes=1024,
        )
    assert time.monotonic() - start < 5


def test_run_tool_times_out_a_tool_that_never_reads_its_input() -> None:
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        run_tool(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout_s=0.5,
            max_output_bytes=1024,
            input_bytes=b"x" * (8 * 1024 * 1024),  # far beyond a pipe buffer
        )
    assert time.monotonic() - start < 5


@pytest.mark.slow
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX sessions")
def test_run_tool_reports_pipes_held_open_by_a_leftover_process() -> None:
    code = (
        "import subprocess, sys\n"
        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(5)'],"
        " start_new_session=True)\n"
    )
    with pytest.raises(IncompleteOutputError):
        run_tool([sys.executable, "-c", code], timeout_s=10, max_output_bytes=1024)


def test_run_tool_raises_oserror_for_a_missing_program(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        run_tool([str(tmp_path / "missing")], timeout_s=1, max_output_bytes=10)


@pytest.mark.parametrize("platform", ["win32", "darwin", "linux"])
def test_install_hints_cover_every_tool_on_every_platform(platform: str) -> None:
    assert set(INSTALL_HINTS[platform]) == {"uv", "exiftool", "ffmpeg"}
    assert "exiftool" in install_hint("exiftool", platform)


def test_unknown_platform_gets_the_linux_hint() -> None:
    assert install_hint("ffmpeg", "freebsd14") == INSTALL_HINTS["linux"]["ffmpeg"]


def test_no_shell_true_in_tools() -> None:
    assert "shell=True" not in Path(tools.__file__).read_text(encoding="utf-8")
