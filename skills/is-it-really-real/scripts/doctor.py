# /// script
# requires-python = "==3.14.*"
# dependencies = ["httpcore>=1.0.8", "httpx>=0.27", "pydantic>=2.12.2"]
# ///
"""Check whether this machine can run the is-it-really-real skill.

Checks the required tools (Python 3.14, uv, exiftool, ffmpeg/ffprobe), whether the current
directory can hold `irr-runs/` and `.irr-cache/`, whether offline mode is on, which browser
`browsersearch.py` would use (found without starting it) and whether the API keys of
`revsearch.py api` and `factcheck.py api` are set (never their values), each user setting
with its value and source (the environment, `irr.toml` in the current directory, the user's
`config.toml`, or the default) and the settings files looked for, and, with `--network`,
whether the external services the skill uses answer at all.

Output: a human summary (one line per check: OK, MISSING, WARN, SKIP, plus install hints), or
with `--json` an envelope (`irr.doctor/1`, `run_id` null) on stdout. Doctor writes no files.

Meaning: exit 0 says the required tools were found and answered; it does not say they work on
every input or that a service will accept a real request. A reachable probe means the host
returned some HTTP status; it says nothing about API keys, quotas or terms. An unreachable
probe is a warning, never a failure: those services are optional. An invalid settings file or
variable is a failed check (exit 1): `board.py init` would refuse it. Settings that conflict
(judgement `open` with report `noted` or `strict`) are a warning, never a failure: the agent asks
the person and passes `--judgement` to `board.py init`. The settings shown are what a new run
would record now; a run keeps the values recorded at its `board.py init`.

Example:
    uv run scripts/doctor.py --network
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

import httpx
import irr_common
from irr_common import browser_find, envelope, tools
from irr_common import settings as user_settings
from irr_common.cli import ExitCode, IrrError, print_summary, run_main
from irr_common.envelope import Envelope, NetworkLog
from irr_common.http import HttpClient
from irr_common.jsonio import canonical_dumps
from irr_common.tools import ToolOutputError, run_tool
from pydantic import BaseModel, ConfigDict

SCHEMA = "irr.doctor/1"
TOOL = "doctor"
# The one Python version the skill runs and is tested on (ADR-0037): `uv run` selects it from
# the scripts' `requires-python = "==3.14.*"`; any other version is reported.
REQUIRED_PYTHON = (3, 14)
TOOL_TIMEOUT_S = 30.0  # a version probe: waits only on a slow or hung start (metadata.py)
TOOL_MAX_OUTPUT_BYTES = 1024 * 1024
PROBE_TIMEOUT_S = 10.0  # network probes: a reply, not a process start (unchanged on purpose)
PROBE_MAX_BYTES = 1024 * 1024
MAX_DETAIL_CHARS = 200
WORKDIR_ENTRIES = ("irr-runs", ".irr-cache")
PROBE_URLS = (
    "https://web.archive.org/",
    "https://archive-api.open-meteo.com/v1/archive",
    "https://factchecktools.googleapis.com/",
    "https://huggingface.co/",
)

Status = Literal["OK", "MISSING", "WARN", "SKIP"]
Runner = Callable[[Sequence[str], float], tuple[int, str]]

HINTS = {
    "python": "run the scripts with `uv run`, which fetches Python 3.14 when it is not installed",
    "workdir": "run from a directory you can write to; irr-runs/ and .irr-cache/ are created there",
    "net": "check network access (in a cloud session, its allowed hosts); optional service",
}


class Check(BaseModel):
    """One check. `required` checks decide the exit code; `hint` says how to fix a failure."""

    model_config = ConfigDict(extra="forbid")

    id: str
    required: bool
    status: Status
    detail: str
    hint: str | None = None


class DoctorResult(BaseModel):
    """All checks in a fixed order. `required_ok` is true when every required check is OK.

    It means the skill's tools are present and answered a version query; it does not mean an
    analysis will succeed, and optional checks (offline mode, network probes) never affect it.
    """

    model_config = ConfigDict(extra="forbid")

    checks: list[Check]
    required_ok: bool


def default_run(args: Sequence[str], timeout_s: float) -> tuple[int, str]:
    """Run `args` (no shell) and return (exit code, stdout as text).

    Uses `irr_common.tools.run_tool`: on timeout the process tree is killed (POSIX) or the
    process itself (Windows) and subprocess.TimeoutExpired is raised; OSError if the program
    cannot start. Output beyond 1 MiB, or pipes a leftover process keeps open, count as a
    failed query (exit code -1, no output).
    """
    try:
        done = run_tool(args, timeout_s=timeout_s, max_output_bytes=TOOL_MAX_OUTPUT_BYTES)
    except ToolOutputError:
        return -1, ""
    # Universal newlines, as text-mode pipes give: Windows tools end lines with "\r\n".
    text = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n")
    return done.returncode, text


@dataclass
class Environment:
    """Everything doctor inspects, injectable so tests never depend on the real machine."""

    which: Callable[[str], str | None] = shutil.which
    run: Runner = default_run
    cwd: Path = field(default_factory=lambda: user_settings.default_context().cwd)
    home: Path | None = field(default_factory=lambda: user_settings.default_context().home)
    environ: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    version_info: tuple[int, int, int] = (
        sys.version_info.major,
        sys.version_info.minor,
        sys.version_info.micro,
    )
    access: Callable[[Path, int], bool] = os.access
    transport: httpx.BaseTransport | None = None
    resolver: Callable[[str], list[str]] | None = None
    tool_timeout_s: float = TOOL_TIMEOUT_S
    probe_timeout_s: float = PROBE_TIMEOUT_S
    platform: str = sys.platform
    find_browsers: Callable[..., list[browser_find.BrowserChoice]] = browser_find.find_browsers


def install_hint(env: Environment, tool: str) -> str:
    """The install command for `tool` on `env.platform`; unknown platforms get the Linux one."""
    return tools.install_hint(tool, env.platform)


def _query_tool(env: Environment, name: str, flag: str) -> tuple[Status, str]:
    """Find `name` on PATH and run `name flag`; return a status and the output's first line."""
    path = env.which(name)
    if path is None:
        return "MISSING", f"{name} not found on PATH"
    try:
        code, stdout = env.run([path, flag], env.tool_timeout_s)
    except subprocess.TimeoutExpired:
        return "WARN", f"{name} found at {path} but timed out after {env.tool_timeout_s:g}s"
    except OSError as err:
        return "WARN", f"{name} found at {path} but cannot run: {err.strerror or err}"
    first = stdout.strip().splitlines()[0].strip()[:MAX_DETAIL_CHARS] if stdout.strip() else ""
    if code != 0 or not first:
        return "WARN", f"{name} found at {path} but `{name} {flag}` failed (exit {code})"
    return "OK", first


def _ffmpeg_version(line: str, name: str) -> str:
    """`ffmpeg version 6.1.1 Copyright ...` -> `ffmpeg 6.1.1`; other formats are kept whole."""
    parts = line.split()
    if len(parts) >= 3 and parts[0] == name and parts[1] == "version":
        return f"{name} {parts[2]}"
    return line


def check_python(env: Environment) -> Check:
    version = ".".join(str(part) for part in env.version_info)
    required = ".".join(str(part) for part in REQUIRED_PYTHON)
    if env.version_info[:2] == REQUIRED_PYTHON:
        return Check(id="python", required=True, status="OK", detail=version)
    return Check(
        id="python",
        required=True,
        status="MISSING",
        detail=f"Python {version} is not {required}",
        hint=HINTS["python"],
    )


def check_simple_tool(env: Environment, name: str, flag: str) -> Check:
    status, detail = _query_tool(env, name, flag)
    hint = None if status == "OK" else install_hint(env, name)
    return Check(id=name, required=True, status=status, detail=detail, hint=hint)


def check_ffmpeg(env: Environment) -> Check:
    results = [(name, *_query_tool(env, name, "-version")) for name in ("ffmpeg", "ffprobe")]
    failed = [(name, status, detail) for name, status, detail in results if status != "OK"]
    if not failed:
        detail = ", ".join(_ffmpeg_version(line, name) for name, _, line in results)
        return Check(id="ffmpeg", required=True, status="OK", detail=detail)
    status: Status = "MISSING" if any(s == "MISSING" for _, s, _ in failed) else "WARN"
    detail = "; ".join(detail for _, _, detail in failed)
    return Check(
        id="ffmpeg", required=True, status=status, detail=detail, hint=install_hint(env, "ffmpeg")
    )


def check_workdir(env: Environment) -> Check:
    """Check, without writing anything, that irr-runs/ and .irr-cache/ can be used in cwd."""
    problems: list[str] = []
    for name in WORKDIR_ENTRIES:
        path = env.cwd / name
        if path.exists() or path.is_symlink():
            if not path.is_dir():
                problems.append(f"{name} exists but is not a directory")
            elif not env.access(path, os.W_OK | os.X_OK):
                problems.append(f"{name}/ is not writable")
        elif not env.access(env.cwd, os.W_OK | os.X_OK):
            problems.append(f"cannot create {name}/ (directory not writable)")
    if problems:
        return Check(
            id="workdir",
            required=True,
            status="MISSING",
            detail=f"{env.cwd}: " + "; ".join(problems),
            hint=HINTS["workdir"],
        )
    return Check(id="workdir", required=True, status="OK", detail=f"{env.cwd} is writable")


def check_offline(env: Environment) -> Check:
    if env.environ.get("IRR_OFFLINE") == "1":
        detail = "IRR_OFFLINE=1 is set: scripts replay recorded responses only"
    else:
        detail = "IRR_OFFLINE is not set: network-using scripts may make requests"
    return Check(id="offline", required=False, status="OK", detail=detail)


def probe_network(env: Environment, *, offline: bool) -> tuple[list[Check], NetworkLog]:
    """GET each probe URL once; any HTTP status counts as reachable.

    Offline, every probe is SKIP and no client is created. Responses are cached only in a
    temporary directory that is deleted afterwards, so nothing is reused or left behind.
    """
    urls = sorted(PROBE_URLS, key=lambda url: urlsplit(url).hostname or url)
    if offline:
        skipped = [
            Check(
                id=f"net:{urlsplit(url).hostname}",
                required=False,
                status="SKIP",
                detail="offline mode: probe not sent",
            )
            for url in urls
        ]
        return skipped, NetworkLog()
    checks: list[Check] = []
    # HttpClient caches live responses even with ttl_s=0; a throwaway cache keeps doctor from
    # writing files (nothing in the working directory or .irr-cache/).
    with (
        tempfile.TemporaryDirectory(prefix="irr-doctor-") as cache,
        HttpClient(
            Path(cache),
            offline=False,
            timeout_s=env.probe_timeout_s,
            max_bytes=PROBE_MAX_BYTES,
            max_retries=0,
            transport=env.transport,
            resolver=env.resolver,
        ) as client,
    ):
        for url in urls:
            check_id = f"net:{urlsplit(url).hostname}"
            logged_before = len(client.log.requests)
            try:
                response = client.get(url, ttl_s=0)
                status: int | None = response.status
                error = ""
            except IrrError as err:
                # A 5xx raises after logging its status: the host answered, so it is reachable.
                new = client.log.requests[logged_before:]
                status = new[-1].status if new else None
                error = err.message
            if status is not None:
                checks.append(
                    Check(
                        id=check_id,
                        required=False,
                        status="OK",
                        detail=f"reachable (HTTP {status})",
                    )
                )
            else:
                checks.append(
                    Check(
                        id=check_id,
                        required=False,
                        status="WARN",
                        detail=f"unreachable: {error}",
                        hint=HINTS["net"],
                    )
                )
        log = client.log
    return checks, log


# revsearch.py api (M3-05), factcheck.py api (M5-03)
API_KEYS = ("IRR_TINEYE_API_KEY", "IRR_GOOGLE_VISION_API_KEY", "IRR_FACTCHECK_API_KEY")


def check_browser(env: Environment) -> Check:
    """The browser `browsersearch.py` would use (ADR-0019 section 10), informational."""
    found = env.find_browsers(platform=env.platform, env=env.environ, which=env.which)
    for channel in browser_find.CHANNELS:
        for choice in found:
            if choice.channel == channel:
                version = choice.version or "version unknown"
                return Check(
                    id="browser",
                    required=False,
                    status="OK",
                    detail=f"{channel} {version} ({choice.executable})",
                )
    return Check(
        id="browser",
        required=False,
        status="WARN",
        detail="none: browsersearch.py cannot run",
        hint=browser_find.INSTALL_HINT,
    )


def check_api_keys(env: Environment) -> Check:
    """Whether each API key variable is set; never its value. Informational."""
    parts = [
        f"{name} {'set' if env.environ.get(name, '').strip() else 'not set'}" for name in API_KEYS
    ]
    return Check(id="api keys", required=False, status="OK", detail="; ".join(parts))


def check_settings(env: Environment) -> list[Check]:
    """Each user setting as a new run would record it, and the settings files looked for.

    One check `settings:<name>` per setting of a media run (detail `report: noted (IRR_REPORT)`),
    then one `settings:claims.<name>` per setting of a claims run (detail `claims report: noted
    (IRR_CLAIMS_REPORT)`; the `[claims]` table, M9-08). Required: an
    invalid file or variable is one failed check `settings` (status WARN, exit 1), never an
    exception, since `board.py init` would refuse it (exit 2). Settings that conflict add one
    check `settings conflict` (a media run's) or `settings:claims conflict` (a claims run's), not
    required, status WARN: `board.py init --judgement` settles
    it, so it does not change the exit code.
    """
    ctx = user_settings.SettingsContext(
        environ=env.environ, home=env.home, cwd=env.cwd, platform=env.platform
    )
    try:
        media = user_settings.resolve_settings("media", {}, ctx)
        claims = user_settings.resolve_settings("claims", {}, ctx)
    except user_settings.SettingsError as err:
        looked = ", ".join(
            user_settings.shown_path(path, ctx, kind)
            for kind, path in user_settings.candidate_files(ctx)
        )
        return [
            Check(id="settings", required=True, status="WARN", detail=err.message, hint=err.hint),
            Check(id="settings files", required=False, status="OK", detail=f"looked for: {looked}"),
        ]
    checks: list[Check] = []
    for resolution, prefix, words in (
        (media, "settings:", ""),
        (claims, "settings:claims.", "claims "),
    ):
        checks.extend(
            Check(
                id=f"{prefix}{name}",
                required=True,
                status="OK",
                detail=f"{words}{name}: {item.value} ({user_settings.shown_source(item.source)})",
            )
            for name, item in resolution.values.items()
        )
    for resolution, check_id, words in (
        (media, "settings conflict", ""),
        (claims, "settings:claims conflict", "claims runs: "),
    ):
        conflict = user_settings.conflict_warning(resolution)
        if conflict is not None:
            checks.append(
                Check(id=check_id, required=False, status="WARN", detail=f"{words}{conflict}")
            )
    files = "; ".join(
        f"{f.kind} {f.shown} ({'read' if f.found else 'not found'})" for f in media.files
    )
    checks.append(Check(id="settings files", required=False, status="OK", detail=files))
    return checks


def run_checks(env: Environment, *, network: bool, offline: bool) -> DoctorResult:
    """Run every check in a fixed order and return the result (no output, no files)."""
    result, _ = _run_checks(env, network=network, offline=offline)
    return result


def _run_checks(
    env: Environment, *, network: bool, offline: bool
) -> tuple[DoctorResult, NetworkLog]:
    checks = [
        check_python(env),
        check_simple_tool(env, "uv", "--version"),
        check_simple_tool(env, "exiftool", "-ver"),
        check_ffmpeg(env),
        check_workdir(env),
        check_offline(env),
        check_browser(env),
        check_api_keys(env),
        *check_settings(env),
    ]
    log = NetworkLog()
    if network:
        net_checks, log = probe_network(env, offline=offline)
        checks.extend(net_checks)
    required_ok = all(c.status == "OK" for c in checks if c.required)
    return DoctorResult(checks=checks, required_ok=required_ok), log


def summary_lines(result: DoctorResult) -> list[str]:
    width = max(len(c.id) for c in result.checks)
    lines: list[str] = []
    for check in result.checks:
        lines.append(f"{check.status:<8}{check.id:<{width + 2}}{check.detail}")
        if check.hint and check.status != "OK":
            lines.append(f"{'':<8}hint: {check.hint}")
    failed = [c.id for c in result.checks if c.required and c.status != "OK"]
    if failed:
        lines.append(f"doctor: required check(s) failed: {', '.join(failed)}")
    else:
        lines.append("doctor: all required checks passed")
    return lines


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="doctor.py",
        description=(
            "Check whether this machine can run the is-it-really-real skill: Python, uv, "
            "exiftool, ffmpeg/ffprobe, a writable working directory and, with --network, "
            "whether the optional external services answer. Doctor never uploads media or "
            "sends personal data: network probes are plain GET requests to public service "
            "URLs, without keys. It writes no files."
        ),
        epilog=(
            "Exit 0 when every required check is OK, 1 otherwise; optional checks never change "
            "the exit code. OK means a tool was found and answered a version query, not that "
            "it handles every file; a reachable probe means the host answered with some HTTP "
            "status, not that requests to its API will succeed."
        ),
    )
    parser.add_argument(
        "--network", action="store_true", help="also probe the external services (GET only)"
    )
    parser.add_argument(
        "--json", action="store_true", help="print an irr.doctor/1 envelope on stdout instead"
    )
    parser.add_argument(
        "--offline", action="store_true", help="never use the network (same as IRR_OFFLINE=1)"
    )
    return parser


def main(argv: list[str] | None = None, *, env: Environment | None = None) -> int:
    args = build_parser().parse_args(argv)
    env = env or Environment()
    offline = bool(args.offline) or env.environ.get("IRR_OFFLINE") == "1"
    result, log = _run_checks(env, network=args.network, offline=offline)
    if args.json:
        doc = Envelope[DoctorResult](
            schema_=SCHEMA,
            tool=TOOL,
            tool_version=irr_common.__version__,
            created_at=envelope.utc_now(),
            run_id=None,
            inputs=[],
            params={"network": bool(args.network), "offline": offline},
            network=log,
            warnings=[],
            result=result,
        )
        sys.stdout.write(canonical_dumps(doc.model_dump(mode="json", by_alias=True)))
    else:
        print_summary(summary_lines(result), None)
    return int(ExitCode.OK if result.required_ok else ExitCode.CHECK_FAILED)


if __name__ == "__main__":
    run_main(main)
