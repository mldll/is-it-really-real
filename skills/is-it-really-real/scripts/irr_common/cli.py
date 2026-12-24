"""Command-line helpers shared by all scripts: exit codes, errors, arguments, summaries.

Exit codes and message formats follow docs/SCRIPT-CONTRACT.md sections 5 and 6.
"""

import argparse
import codecs
import json
import os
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


COMMAND_LOG_ENV = "IRR_COMMAND_LOG"


def run_main(main: Callable[[list[str] | None], int], argv: list[str] | None = None) -> NoReturn:
    """Run a script's `main(argv)` and exit the process with the contract's exit code.

    An IrrError prints `error: <message>` (and `hint: <hint>`) on stderr and exits with its
    code. Any other exception prints the traceback on stderr and exits 70: it signals a bug in
    the script, never a finding about the media. SystemExit (for example argparse usage
    errors, exit 2) and KeyboardInterrupt pass through unchanged.

    stdout and stderr are switched to UTF-8 first (see `_ensure_utf8`), so external text in a
    summary or error message never fails to print on Windows.

    With `IRR_COMMAND_LOG` set to a file, the call is appended to it as one line
    (`log_command`); unset, nothing is written. A log that cannot be written gives a warning
    on stderr and never changes the exit code.
    """
    _ensure_utf8(sys.stdout)
    _ensure_utf8(sys.stderr)
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        code = int(main(argv))
    except IrrError as err:
        print(f"error: {err.message}", file=sys.stderr)
        if err.hint:
            print(f"hint: {err.hint}", file=sys.stderr)
        code = int(err.code)
    except SystemExit as exc:
        log_command(main, args, _exit_status(exc.code))
        raise
    except KeyboardInterrupt:
        raise
    except Exception:
        traceback.print_exc(file=sys.stderr)
        code = int(ExitCode.INTERNAL)
    log_command(main, args, code)
    sys.exit(code)


def _exit_status(code: object) -> int:
    """The process status `sys.exit(code)` gives: None 0, an int itself, anything else 1."""
    if code is None:
        return 0
    if isinstance(code, int):
        return code
    return 1


def log_command(main: Callable[..., object], argv: Sequence[str], exit_code: int) -> None:
    """Append one script call to the file named by `IRR_COMMAND_LOG` (task M6-04).

    The line is canonical JSON with exactly `script` (the file name of the module defining
    `main`), `argv` (`command_argv`) and `exit_code`; nothing else (no environment, no time,
    no output). It records what an agent ran so a session can become an offline regression
    case (`scripts/dev/record_case.py`); it is not an output of the run, never read by the
    board, and the variable is unset by default. argv holds no secrets: keys come from the
    environment only.
    """
    target = os.environ.get(COMMAND_LOG_ENV)
    if not target:
        return
    try:
        module = sys.modules.get(getattr(main, "__module__", ""))
        source = str(getattr(module, "__file__", None) or getattr(main, "__name__", "unknown"))
        line = json.dumps(
            {"argv": command_argv(argv), "exit_code": exit_code, "script": Path(source).name},
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        # An argument that is not valid UTF-8 (a file name read with surrogateescape) is
        # written escaped rather than refused.
        with Path(target).open("a", encoding="utf-8", errors="backslashreplace",
                               newline="\n") as log:  # fmt: skip
            log.write(line + "\n")
    except (OSError, ValueError) as err:  # the log never changes the script's exit code
        print(f"warning: cannot write {COMMAND_LOG_ENV} {target}: {err}", file=sys.stderr)


def command_argv(argv: Sequence[str]) -> list[str]:
    """`argv` with the run's paths made relative to the run directory, for the command log.

    The run directory is the value of `--run` when it holds a `board.json` (after the call;
    `board.py init --run <dir of runs>` names no run yet). An argument (or the value of
    `--flag=value`) that is the run directory becomes `{run}`, an existing path inside it
    `{run}/<relative path>`; another existing path becomes absolute, so the log can be read
    from any directory. Everything else, paths relative to the run included, is kept as
    given. A path is only recognised when it exists, so text arguments stay as they are; a text
    argument that happens to name an existing path (a `--query` word equal to a folder name in
    the working directory) is written as that path, which only the log sees.
    """
    run = _run_dir(argv)
    return [_logged_arg(arg, run) for arg in argv]


def _run_dir(argv: Sequence[str]) -> Path | None:
    for index, arg in enumerate(argv):
        value: str | None = None
        if arg == "--run" and index + 1 < len(argv):
            value = argv[index + 1]
        elif arg.startswith("--run="):
            value = arg.removeprefix("--run=")
        if value:
            try:
                path = Path(value).resolve()
            except OSError, RuntimeError, ValueError:
                return None
            return path if (path / "board.json").is_file() else None
    return None


def _logged_arg(arg: str, run: Path | None) -> str:
    if arg.startswith("--") and "=" in arg:
        flag, value = arg.split("=", 1)
        return f"{flag}={_logged_path(value, run)}"
    if arg.startswith("-"):
        return arg
    return _logged_path(arg, run)


def _logged_path(value: str, run: Path | None) -> str:
    if not value or "\0" in value:
        return value
    try:
        path = Path(value).resolve()
        if run is not None and path == run:
            return "{run}"
        if not path.exists():
            return value
    except OSError, RuntimeError, ValueError:
        return value
    if run is not None and path.is_relative_to(run):
        return "{run}/" + path.relative_to(run).as_posix()
    return path.as_posix()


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


SUMMARY_MAX_LINES = 25  # docs/SCRIPT-CONTRACT.md section 5


def print_summary(
    lines: Sequence[str], out_path: Path | None, max_lines: int = SUMMARY_MAX_LINES
) -> None:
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
