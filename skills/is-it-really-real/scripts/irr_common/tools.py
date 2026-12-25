"""Running system tools (exiftool, ffmpeg, ffprobe) and detector plugins: bounded subprocesses
and install hints.

`run_tool` runs an argument list (never a shell) with a timeout and a limit on the output it
keeps, and kills the process (its whole group on POSIX) when either is exceeded.
`install_hint` says how to install a tool on the current platform (ADR-0006).
`doctor.py`, `irr_common.metadata`, `keyframes.py` and `irr_common.detectors` (M4-05) use these
helpers, so every tool call has the same limits.

A successful run means the tool exited and its output fit the limit; it does not mean the
output is correct or that the tool understood the file.
"""

import contextlib
import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import IO

STDERR_MAX_BYTES = 64 * 1024
_CHUNK = 64 * 1024
_KILL_WAIT_S = 1.0

# Install commands by platform: "win32", "darwin", anything else is treated as Linux (ADR-0006).
INSTALL_HINTS = {
    "win32": {
        "uv": "install uv: `winget install --id astral-sh.uv -e`",
        "exiftool": "install exiftool: `winget install --id OliverBetz.ExifTool -e`",
        "ffmpeg": "install ffmpeg (includes ffprobe): `winget install --id Gyan.FFmpeg -e`,"
        " then open a new terminal so PATH updates",
    },
    "darwin": {
        "uv": "install uv: `brew install uv`",
        "exiftool": "install exiftool: `brew install exiftool`",
        "ffmpeg": "install ffmpeg (includes ffprobe): `brew install ffmpeg`",
    },
    "linux": {
        "uv": "install uv: see https://docs.astral.sh/uv/getting-started/installation/",
        "exiftool": "install exiftool: Debian/Ubuntu `sudo apt-get install libimage-exiftool-perl`",
        "ffmpeg": "install ffmpeg (includes ffprobe): Debian/Ubuntu `sudo apt-get install ffmpeg`",
    },
}


def install_hint(tool: str, platform: str | None = None) -> str:
    """How to install `tool` on `platform` (default: this one; an unknown one gets the Linux hint):
    a command, or the page that gives it. No hint pipes a download into a shell (M10-06)."""
    return INSTALL_HINTS.get(platform or sys.platform, INSTALL_HINTS["linux"])[tool]


class ToolOutputError(Exception):
    """The tool's output cannot be used (base class)."""


class OutputLimitError(ToolOutputError):
    """The tool wrote more than the allowed number of bytes to stdout; it was killed."""


class IncompleteOutputError(ToolOutputError):
    """The tool exited but its pipes stayed open (a leftover child process); output is cut."""


@dataclass(frozen=True)
class ToolResult:
    """Exit code, stdout (complete, within the limit) and the first 64 KiB of stderr."""

    returncode: int
    stdout: bytes
    stderr: bytes


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill `proc` and, on POSIX, its whole process group (started with its own session).

    Windows has no process groups to kill: only the process itself is terminated (with a
    launcher chain such as a Chocolatey shim, exiftool's launcher and perl, an inner process may
    survive); readers of
    its pipes are joined with a bounded wait, so a grandchild that keeps a pipe open cannot
    hang the caller.
    """
    if sys.platform == "win32":
        with contextlib.suppress(OSError):
            proc.kill()
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(proc.pid, signal.SIGKILL)


def _read_limited(
    stream: IO[bytes],
    limit: int,
    sink: bytearray,
    over: threading.Event,
    on_over: Callable[[], None] | None,
) -> None:
    """Read `stream` into `sink` up to `limit` bytes; past it, set `over` and call `on_over`."""
    while chunk := stream.read(_CHUNK):
        if len(sink) + len(chunk) > limit:
            sink.extend(chunk[: limit - len(sink)])
            over.set()
            if on_over is not None:
                on_over()
            # Keep draining (discarding) so the process is not blocked on a full pipe.
            while stream.read(_CHUNK):
                pass
            return
        sink.extend(chunk)


def _write_and_close(stream: IO[bytes], data: bytes) -> None:
    with contextlib.suppress(OSError):  # BrokenPipeError: the tool exited without reading
        if data:
            stream.write(data)
        stream.close()


def run_tool(
    args: Sequence[str],
    *,
    timeout_s: float,
    max_output_bytes: int,
    input_bytes: bytes = b"",
) -> ToolResult:
    """Run `args` (no shell), feed `input_bytes` on stdin, and collect its output.

    Raises subprocess.TimeoutExpired when the tool runs longer than `timeout_s`, OutputLimitError
    when it writes more than `max_output_bytes` to stdout (in both cases the process tree is
    killed first), IncompleteOutputError when the tool exited but a leftover process kept its
    pipes open, and OSError when the program cannot start. stderr beyond 64 KiB is discarded.
    """
    proc = subprocess.Popen(  # noqa: S603 - argument list from shutil.which, never a shell
        list(args),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    if proc.stdin is None or proc.stdout is None or proc.stderr is None:  # pragma: no cover
        raise RuntimeError("Popen did not create the pipes")
    out, err = bytearray(), bytearray()
    out_over, err_over = threading.Event(), threading.Event()
    readers = [
        threading.Thread(
            target=_read_limited,
            args=(proc.stdout, max_output_bytes, out, out_over, lambda: _kill_tree(proc)),
            daemon=True,
        ),
        threading.Thread(
            target=_read_limited,
            args=(proc.stderr, STDERR_MAX_BYTES, err, err_over, None),
            daemon=True,
        ),
    ]
    # stdin is written by a thread too, so a tool that never reads it cannot block the caller
    # past the timeout.
    writer = threading.Thread(target=_write_and_close, args=(proc.stdin, input_bytes), daemon=True)
    threads = [*readers, writer]
    for thread in threads:
        thread.start()
    try:
        try:
            returncode = proc.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(timeout=_KILL_WAIT_S)
            raise
    finally:
        # Bounded: a grandchild that left the group could otherwise keep a pipe open.
        for thread in threads:
            thread.join(timeout=_KILL_WAIT_S)
        if proc.poll() is None:
            _kill_tree(proc)
        unfinished = any(reader.is_alive() for reader in readers)
        # Close only pipes whose thread is done: closing one a thread still reads would block.
        for thread, stream in zip(threads, (proc.stdout, proc.stderr, proc.stdin), strict=True):
            if not thread.is_alive():
                with contextlib.suppress(OSError):
                    stream.close()
    if out_over.is_set():
        raise OutputLimitError(f"{args[0]} wrote more than {max_output_bytes} bytes to stdout")
    if unfinished:
        raise IncompleteOutputError(f"{args[0]} exited but its output pipes stayed open")
    return ToolResult(returncode=returncode, stdout=bytes(out), stderr=bytes(err))
