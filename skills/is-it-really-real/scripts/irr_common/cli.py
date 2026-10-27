"""Command-line helpers shared by all scripts: exit codes, errors, arguments, summaries.

Exit codes and message formats follow docs/SCRIPT-CONTRACT.md sections 5 and 6.
"""

import argparse
import codecs
import sys
import traceback
from collections.abc import Callable, Sequence
from enum import IntEnum
from pathlib import Path
from typing import ClassVar, NoReturn, TextIO


class ExitCode(IntEnum):
    """Process exit codes defined by the script contract."""

    OK = 0
    CHECK_FAILED = 1
    BAD_INPUT = 2
    UNAVAILABLE = 3
    REFUSED = 4
    INTERNAL = 70


class IrrError(Exception):
    """An expected failure with an actionable message and the exit code it maps to.

    Subclasses fix the code; the base class defaults to INTERNAL and accepts an explicit
    `code` (for example CHECK_FAILED). Raising an IrrError means "the script cannot continue
    for a known reason", not that the subject media is suspicious.
    """

    default_code: ClassVar[ExitCode] = ExitCode.INTERNAL

    def __init__(self, message: str, hint: str | None = None, *, code: ExitCode | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint
        self.code: ExitCode = code if code is not None else self.default_code


class BadInputError(IrrError):
    """Invalid usage or input: bad arguments, unreadable or unsupported file (exit 2)."""

    default_code = ExitCode.BAD_INPUT


class UnavailableError(IrrError):
    """A dependency or service is unavailable: missing tool, network blocked (exit 3)."""

    default_code = ExitCode.UNAVAILABLE


class RefusedError(IrrError):
    """Refused by policy: upload not allowed, path outside the run, size limits (exit 4)."""

    default_code = ExitCode.REFUSED


def add_run_arguments(parser: argparse.ArgumentParser, *, out_default: str | None) -> None:
    """Add the standard `--run DIR` (required) and `--out PATH` arguments to `parser`.

    `--out` is returned as given (a string); the script must resolve it with
    `RunDir.output_path`, which refuses paths outside the run directory and under `input/`.
    """
    parser.add_argument(
        "--run", type=Path, required=True, metavar="DIR", help="run directory for outputs"
    )
    default_note = f" (default: {out_default})" if out_default else ""
    parser.add_argument(
        "--out",
        default=out_default,
        metavar="PATH",
        help=f"output path inside the run directory{default_note}",
    )


def run_main(main: Callable[[list[str] | None], int], argv: list[str] | None = None) -> NoReturn:
    """Run a script's `main(argv)` and exit the process with the contract's exit code.

    An IrrError prints `error: <message>` (and `hint: <hint>`) on stderr and exits with its
    code. Any other exception prints the traceback on stderr and exits 70: it signals a bug in
    the script, never a finding about the media. SystemExit (for example argparse usage
    errors, exit 2) and KeyboardInterrupt pass through unchanged.

    stdout and stderr are switched to UTF-8 first (see `_ensure_utf8`), so external text in a
    summary or error message never fails to print on Windows.
    """
    _ensure_utf8(sys.stdout)
    _ensure_utf8(sys.stderr)
    try:
        code = main(argv)
    except IrrError as err:
        print(f"error: {err.message}", file=sys.stderr)
        if err.hint:
            print(f"hint: {err.hint}", file=sys.stderr)
        sys.exit(int(err.code))
    except Exception:
        traceback.print_exc(file=sys.stderr)
        sys.exit(int(ExitCode.INTERNAL))
    sys.exit(int(code))


def _ensure_utf8(stream: TextIO) -> None:
    """Reconfigure `stream` to UTF-8 (unencodable characters replaced) if it is not UTF-8.

    On Windows, Python before 3.15 encodes piped stdout and stderr with the ANSI code page (for
    example cp1252), so printing text outside it raised UnicodeEncodeError. Streams that are
    already UTF-8, or cannot be reconfigured (for example `io.StringIO` in tests), are left as
    they are. This does not change how the reader decodes the bytes.
    """
    encoding = getattr(stream, "encoding", None)
    reconfigure = getattr(stream, "reconfigure", None)
    if reconfigure is None or not encoding:
        return
    try:
        if codecs.lookup(encoding).name == "utf-8":
            return
    except LookupError:  # an encoding Python does not know: UTF-8 is still the safe choice
        pass
    reconfigure(encoding="utf-8", errors="replace")


def print_summary(lines: Sequence[str], out_path: Path | None, max_lines: int = 25) -> None:
    """Print a human summary of at most `max_lines` lines on stdout.

    Embedded newlines count as separate lines. Overflow is replaced by `... (N more lines)`.
    When `out_path` is given, the final line is `-> <out_path>` and counts towards the limit.
    The path is printed with `/` separators on every platform: Git Bash on Windows treats `\\`
    as an escape, while `/` works there, in PowerShell and in Python alike.
    """
    body = [part for line in lines for part in (line.splitlines() or [""])]
    budget = max_lines - (1 if out_path is not None else 0)
    if budget < 1 or (len(body) > budget and budget < 2):
        raise ValueError(f"max_lines={max_lines} is too small for a summary")
    if len(body) > budget:
        hidden = len(body) - (budget - 1)
        body = [*body[: budget - 1], f"... ({hidden} more lines)"]
    if out_path is not None:
        body.append(f"-> {out_path.as_posix()}")
    for line in body:
        print(line)
