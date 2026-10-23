"""Command-line helpers shared by all scripts: exit codes, errors, arguments, summaries.

Exit codes and message formats follow docs/SCRIPT-CONTRACT.md sections 5 and 6.
"""

import argparse
import sys
import traceback
from collections.abc import Callable, Sequence
from enum import IntEnum
from pathlib import Path
from typing import ClassVar, NoReturn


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
    `RunDir.resolve_inside`, which refuses paths outside the run directory.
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
    """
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


def print_summary(lines: Sequence[str], out_path: Path | None, max_lines: int = 25) -> None:
    """Print a human summary of at most `max_lines` lines on stdout.

    Embedded newlines count as separate lines. Overflow is replaced by `... (N more lines)`.
    When `out_path` is given, the final line is `-> <out_path>` and counts towards the limit.
    """
    body = [part for line in lines for part in (line.splitlines() or [""])]
    budget = max_lines - (1 if out_path is not None else 0)
    if budget < 1 or (len(body) > budget and budget < 2):
        raise ValueError(f"max_lines={max_lines} is too small for a summary")
    if len(body) > budget:
        hidden = len(body) - (budget - 1)
        body = [*body[: budget - 1], f"... ({hidden} more lines)"]
    if out_path is not None:
        body.append(f"-> {out_path}")
    for line in body:
        print(line)
