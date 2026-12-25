"""Tests for doctor.py (task M0-06). One section per acceptance criterion."""

import json
import os
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path

import doctor
import httpx
import pytest
from irr_common.browser_find import BrowserChoice
from irr_common.envelope import Envelope

ALL_TOOLS = {
    "uv": "/usr/bin/uv",
    "exiftool": "/usr/bin/exiftool",
    "ffmpeg": "/usr/bin/ffmpeg",
    "ffprobe": "/usr/bin/ffprobe",
}
OUTPUTS = {
    "uv": "uv 0.5.0\n",
    "exiftool": "12.76\n",
    "ffmpeg": "ffmpeg version 6.1.1 Copyright (c) 2000-2023\nbuilt with gcc\n",
    "ffprobe": "ffprobe version 6.1.1 Copyright (c) 2007-2023\n",
}


def fake_which(tools: dict[str, str]) -> Callable[[str], str | None]:
    return tools.get


def fake_run(calls: list[list[str]] | None = None) -> doctor.Runner:
    def run(args: Sequence[str], timeout_s: float) -> tuple[int, str]:
        assert isinstance(args, list)
        assert timeout_s > 0
        if calls is not None:
            calls.append(list(args))
        return 0, OUTPUTS[Path(args[0]).name]

    return run


def no_network_resolver(host: str) -> list[str]:
    raise AssertionError(f"unexpected DNS lookup for {host}")


def make_env(
    tmp_path: Path,
    *,
    tools: dict[str, str] | None = None,
    run: doctor.Runner | None = None,
    environ: dict[str, str] | None = None,
    transport: httpx.BaseTransport | None = None,
    platform: str = "linux",
    browsers: list[BrowserChoice] | None = None,
) -> doctor.Environment:
    return doctor.Environment(
        which=fake_which(ALL_TOOLS if tools is None else tools),
        run=run or fake_run(),
        cwd=tmp_path,
        environ=environ or {},
        version_info=(3, 14, 6),
        transport=transport,
        resolver=lambda host: ["93.184.216.34"],
        platform=platform,
        find_browsers=lambda **kwargs: list(browsers or []),
    )


def by_id(checks: list[doctor.Check]) -> dict[str, doctor.Check]:
    return {check.id: check for check in checks}


def files_under(path: Path) -> list[Path]:
    return sorted(path.rglob("*"))


# --- AC1: all tools present -> exit 0, every required check OK -------------------------------


def test_all_tools_present_exit_0_and_required_ok(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calls: list[list[str]] = []
    env = make_env(tmp_path, run=fake_run(calls))
    result = doctor.run_checks(env, network=False, offline=False)
    assert result.required_ok
    required = [c for c in result.checks if c.required]
    assert [c.id for c in required] == [
        "python",
        "uv",
        "exiftool",
        "ffmpeg",
        "workdir",
        "settings:report",
        "settings:judgement",
        "settings:claims.report",
        "settings:claims.judgement",
    ]
    assert all(c.status == "OK" for c in required)
    checks = by_id(result.checks)
    assert checks["exiftool"].detail == "12.76"
    assert checks["ffmpeg"].detail == "ffmpeg 6.1.1, ffprobe 6.1.1"
    assert checks["offline"].required is False
    assert ["/usr/bin/exiftool", "-ver"] in calls
    assert ["/usr/bin/ffprobe", "-version"] in calls

    assert doctor.main([], env=env) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0].startswith("OK")
    assert "all required checks passed" in out


# --- AC2: exiftool missing -> exit 1, MISSING, install hint -----------------------------------


def test_missing_exiftool_exit_1_with_install_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tools = {k: v for k, v in ALL_TOOLS.items() if k != "exiftool"}
    env = make_env(tmp_path, tools=tools)
    check = by_id(doctor.run_checks(env, network=False, offline=False).checks)["exiftool"]
    assert check.status == "MISSING"
    assert check.hint is not None
    assert "apt-get install libimage-exiftool-perl" in check.hint

    assert doctor.main([], env=env) == 1
    out = capsys.readouterr().out
    assert "MISSING" in out
    assert "libimage-exiftool-perl" in out


def test_missing_ffprobe_alone_fails_ffmpeg_check(tmp_path: Path) -> None:
    tools = {k: v for k, v in ALL_TOOLS.items() if k != "ffprobe"}
    check = by_id(
        doctor.run_checks(make_env(tmp_path, tools=tools), network=False, offline=False).checks
    )["ffmpeg"]
    assert check.status == "MISSING"
    assert check.hint is not None
    assert "ffprobe" in check.detail


def test_python_3_14_is_ok(tmp_path: Path) -> None:
    """M9-03 AC3 (ADR-0037): 3.14.x is the one version the skill runs on."""
    check = by_id(doctor.run_checks(make_env(tmp_path), network=False, offline=False).checks)
    assert check["python"].status == "OK"
    assert check["python"].detail == "3.14.6"
    assert check["python"].hint is None


@pytest.mark.parametrize(
    ("version", "shown"),
    [
        ((3, 10, 4), "3.10.4"),
        ((3, 11, 9), "3.11.9"),
        ((3, 13, 18), "3.13.18"),
        ((3, 15, 0), "3.15.0"),
    ],
)
def test_any_other_python_fails(tmp_path: Path, version: tuple[int, int, int], shown: str) -> None:
    """M9-03 AC3: an older and a newer version are both reported, with the new detail."""
    env = make_env(tmp_path)
    env.version_info = version
    result = doctor.run_checks(env, network=False, offline=False)
    check = by_id(result.checks)["python"]
    assert check.status == "MISSING"
    assert check.detail == f"Python {shown} is not 3.14"
    assert check.hint is not None
    assert "uv run" in check.hint
    assert "3.14" in check.hint
    assert not result.required_ok


def test_unwritable_workdir_fails(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.access = lambda path, mode: False
    check = by_id(doctor.run_checks(env, network=False, offline=False).checks)["workdir"]
    assert check.status == "MISSING"
    assert check.hint is not None


def test_workdir_entry_that_is_a_file_fails(tmp_path: Path) -> None:
    (tmp_path / "irr-runs").write_text("not a directory", encoding="utf-8")
    check = by_id(doctor.run_checks(make_env(tmp_path), network=False, offline=False).checks)[
        "workdir"
    ]
    assert check.status == "MISSING"
    assert "irr-runs" in check.detail


def test_offline_check_is_informational(tmp_path: Path) -> None:
    for environ, expected in (({}, "not set"), ({"IRR_OFFLINE": "1"}, "IRR_OFFLINE=1")):
        env = make_env(tmp_path, environ=environ)
        check = by_id(doctor.run_checks(env, network=False, offline=False).checks)["offline"]
        assert check.required is False
        assert expected in check.detail


def test_optional_failures_never_change_exit_code(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    env = make_env(tmp_path, transport=httpx.MockTransport(handler))
    assert doctor.main(["--network"], env=env) == 0


# --- AC3: --json envelope, deterministic ordering, no files ------------------------------------


def test_json_output_is_a_valid_envelope_and_writes_no_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path)
    before = files_under(tmp_path)
    assert doctor.main(["--json"], env=env) == 0
    out = capsys.readouterr().out
    envelope = Envelope[doctor.DoctorResult].model_validate_json(out)
    assert envelope.schema_ == "irr.doctor/1"
    assert envelope.tool == "doctor"
    assert envelope.run_id is None
    assert envelope.inputs == []
    assert envelope.network.used is False
    assert files_under(tmp_path) == before
    data = json.loads(out)
    assert list(data) == sorted(data)


def test_json_result_is_deterministic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"ok")

    outputs = []
    for _ in range(2):
        env = make_env(tmp_path, transport=httpx.MockTransport(handler))
        doctor.main(["--json", "--network"], env=env)
        outputs.append(json.loads(capsys.readouterr().out)["result"])
    assert outputs[0] == outputs[1]
    ids = [c["id"] for c in outputs[0]["checks"]]
    assert ids == [
        "python",
        "uv",
        "exiftool",
        "ffmpeg",
        "workdir",
        "offline",
        "browser",
        "api keys",
        "settings:report",
        "settings:judgement",
        "settings:claims.report",
        "settings:claims.judgement",
        "settings files",
        *sorted(i for i in ids if i.startswith("net:")),
    ]


def test_network_json_writes_no_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"ok")

    env = make_env(tmp_path, transport=httpx.MockTransport(handler))
    assert doctor.main(["--json", "--network"], env=env) == 0
    assert files_under(tmp_path) == []
    envelope = Envelope[doctor.DoctorResult].model_validate_json(capsys.readouterr().out)
    assert envelope.network.used is True
    assert len(envelope.network.requests) == len(doctor.PROBE_URLS)


# --- AC4: network probes ----------------------------------------------------------------------


def test_network_probes_ok_and_warn(tmp_path: Path) -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        assert request.method == "GET"
        assert request.content == b""
        if request.url.host == "huggingface.co":
            raise httpx.ConnectError("blocked", request=request)
        if request.url.host == "factchecktools.googleapis.com":
            return httpx.Response(404)
        if request.url.host == "web.archive.org":
            return httpx.Response(503)
        return httpx.Response(200)

    env = make_env(tmp_path, transport=httpx.MockTransport(handler))
    result = doctor.run_checks(env, network=True, offline=False)
    checks = by_id(result.checks)
    assert result.required_ok
    assert checks["net:archive-api.open-meteo.com"].status == "OK"
    assert checks["net:factchecktools.googleapis.com"].status == "OK"
    assert "404" in checks["net:factchecktools.googleapis.com"].detail
    assert checks["net:web.archive.org"].status == "OK"
    assert "503" in checks["net:web.archive.org"].detail
    hf = checks["net:huggingface.co"]
    assert hf.status == "WARN"
    assert hf.required is False
    assert hf.hint is not None
    assert sorted(seen) == sorted(doctor.PROBE_URLS)


@pytest.mark.parametrize(
    ("argv", "environ"), [(["--network", "--offline"], {}), (["--network"], {"IRR_OFFLINE": "1"})]
)
def test_offline_skips_probes_without_requests(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
    environ: dict[str, str],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no request may be made offline")

    env = make_env(tmp_path, environ=environ, transport=httpx.MockTransport(handler))
    env.resolver = no_network_resolver
    assert doctor.main([*argv, "--json"], env=env) == 0
    envelope = Envelope[doctor.DoctorResult].model_validate_json(capsys.readouterr().out)
    net = [c for c in envelope.result.checks if c.id.startswith("net:")]
    assert len(net) == len(doctor.PROBE_URLS)
    assert all(c.status == "SKIP" for c in net)
    assert envelope.network.used is False
    assert envelope.network.requests == []


def test_without_network_flag_no_probes(tmp_path: Path) -> None:
    result = doctor.run_checks(make_env(tmp_path), network=False, offline=False)
    assert not [c for c in result.checks if c.id.startswith("net:")]


# --- AC5: subprocess argument lists with timeouts; hangs are reported -------------------------


def test_timeout_is_reported_not_raised(tmp_path: Path) -> None:
    def run(args: Sequence[str], timeout_s: float) -> tuple[int, str]:
        if Path(args[0]).name == "exiftool":
            raise subprocess.TimeoutExpired(list(args), timeout_s)
        return 0, OUTPUTS[Path(args[0]).name]

    result = doctor.run_checks(make_env(tmp_path, run=run), network=False, offline=False)
    check = by_id(result.checks)["exiftool"]
    assert check.status == "WARN"
    assert "timed out" in check.detail
    assert not result.required_ok


def test_failing_or_unrunnable_tool_is_warn(tmp_path: Path) -> None:
    def run(args: Sequence[str], timeout_s: float) -> tuple[int, str]:
        name = Path(args[0]).name
        if name == "uv":
            raise PermissionError(13, "Permission denied")
        if name == "ffprobe":
            return 1, ""
        return 0, OUTPUTS[name]

    checks = by_id(
        doctor.run_checks(make_env(tmp_path, run=run), network=False, offline=False).checks
    )
    assert checks["uv"].status == "WARN"
    assert checks["ffmpeg"].status == "WARN"


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell script")
def test_default_runner_kills_a_hanging_tool_within_the_timeout(tmp_path: Path) -> None:
    tool = tmp_path / "exiftool"
    # Not `exec`: the grandchild `sleep` keeps the pipe open unless the whole group is killed.
    tool.write_text("#!/bin/sh\nsleep 30\necho never\n", encoding="utf-8")
    tool.chmod(tool.stat().st_mode | stat.S_IXUSR)
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        doctor.default_run([str(tool), "-ver"], 0.5)
    assert time.monotonic() - start < 5


def test_default_runner_kills_a_hanging_tool_without_process_groups_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # os.killpg and signal.SIGKILL do not exist on Windows; the runner must not reach them there.
    def no_killpg(pid: int, sig: int) -> None:
        raise AssertionError("os.killpg is POSIX-only")

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "killpg", no_killpg, raising=False)
    start = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        doctor.default_run([sys.executable, "-c", "import time; time.sleep(30)"], 0.5)
    assert time.monotonic() - start < 5


def test_default_runner_returns_code_and_stdout() -> None:
    assert doctor.default_run([sys.executable, "-c", "print('hi')"], 10) == (0, "hi\n")


def test_default_runner_gives_universal_newlines() -> None:
    code = "import sys; sys.stdout.buffer.write(b'a\\r\\nb\\rc\\n')"
    assert doctor.default_run([sys.executable, "-c", code], 10) == (0, "a\nb\nc\n")


def test_no_shell_true_in_doctor() -> None:
    source = Path(doctor.__file__).read_text(encoding="utf-8")
    assert "shell=True" not in source


# --- AC6: --help states the privacy guarantee --------------------------------------------------


def test_help_says_no_uploads_or_personal_data(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        doctor.main(["--help"])
    assert exc.value.code == 0
    text = " ".join(capsys.readouterr().out.split())
    assert "never uploads media" in text
    assert "personal data" in text


def test_bad_argument_exits_2() -> None:
    with pytest.raises(SystemExit) as exc:
        doctor.main(["--bogus"])
    assert exc.value.code == 2


def test_cli_runs_as_a_script(tmp_path: Path) -> None:
    script = Path(doctor.__file__)
    proc = subprocess.run(  # noqa: S603
        [sys.executable, str(script), "--json", "--offline"],
        capture_output=True,
        text=True,
        timeout=60,
        cwd=tmp_path,
        env={**os.environ, "IRR_OFFLINE": "1"},
        check=False,
    )
    assert proc.returncode in (0, 1), proc.stderr
    envelope = Envelope[doctor.DoctorResult].model_validate_json(proc.stdout)
    assert envelope.schema_ == "irr.doctor/1"
    assert files_under(tmp_path) == []


def test_long_tool_output_is_capped(tmp_path: Path) -> None:
    def run(args: Sequence[str], timeout_s: float) -> tuple[int, str]:
        name = Path(args[0]).name
        return 0, ("x" * 5000 + "\n") if name == "exiftool" else OUTPUTS[name]

    check = by_id(
        doctor.run_checks(make_env(tmp_path, run=run), network=False, offline=False).checks
    )["exiftool"]
    assert len(check.detail) == doctor.MAX_DETAIL_CHARS


# --- M0-09 AC9: install hints by platform ------------------------------------------------------


def hints_for(tmp_path: Path, platform: str) -> dict[str, str]:
    env = make_env(tmp_path, tools={}, platform=platform)
    checks = by_id(doctor.run_checks(env, network=False, offline=False).checks)
    hints = {name: checks[name].hint for name in ("uv", "exiftool", "ffmpeg")}
    assert all(hint is not None for hint in hints.values())
    return {name: hint for name, hint in hints.items() if hint is not None}


def test_windows_hints_are_winget_commands(tmp_path: Path) -> None:
    hints = hints_for(tmp_path, "win32")
    assert "winget install --id OliverBetz.ExifTool -e" in hints["exiftool"]
    assert "winget install --id Gyan.FFmpeg -e" in hints["ffmpeg"]
    assert "winget install --id astral-sh.uv -e" in hints["uv"]
    for hint in hints.values():
        assert "apt-get" not in hint
        assert "brew" not in hint


def test_macos_hints_are_brew_commands(tmp_path: Path) -> None:
    hints = hints_for(tmp_path, "darwin")
    assert "brew install exiftool" in hints["exiftool"]
    assert "brew install ffmpeg" in hints["ffmpeg"]
    assert "brew install uv" in hints["uv"]
    for hint in hints.values():
        assert "apt-get" not in hint
        assert "winget" not in hint


def test_linux_hints_are_apt_commands_and_uvs_installation_page(tmp_path: Path) -> None:
    hints = hints_for(tmp_path, "linux")
    assert "sudo apt-get install libimage-exiftool-perl" in hints["exiftool"]
    assert "sudo apt-get install ffmpeg" in hints["ffmpeg"]
    # No command that pipes a download into a shell (B-387, M10-06).
    assert hints["uv"] == (
        "install uv: see https://docs.astral.sh/uv/getting-started/installation/"
    )
    for hint in hints.values():
        assert "brew" not in hint
        assert "winget" not in hint


def test_environment_platform_defaults_to_sys_platform() -> None:
    assert doctor.Environment().platform == sys.platform


def test_platform_hints_keep_schema_and_are_deterministic(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, tools={}, platform="win32")
    outputs = []
    for _ in range(2):
        assert doctor.main(["--json"], env=env) == 1
        outputs.append(capsys.readouterr().out)
    first, second = (Envelope[doctor.DoctorResult].model_validate_json(o) for o in outputs)
    assert first.schema_ == "irr.doctor/1"
    assert first.result == second.result


# --- browser and API keys (M3-15, ADR-0019 section 10) ---------------------------------------


@pytest.mark.parametrize(
    ("browsers", "expected"),
    [
        ([], None),
        ([BrowserChoice("chromium", "131.0", Path("/c/chrome"))], "chromium 131.0"),
        (
            [
                BrowserChoice("chromium", "131.0", Path("/c/chrome")),
                BrowserChoice("msedge", None, Path("/e/msedge")),
            ],
            "msedge version unknown",
        ),
    ],
    ids=["none", "chromium", "edge-before-chromium"],
)
def test_browser_line_names_the_browser_or_none_with_the_hint(
    tmp_path: Path, browsers: list[BrowserChoice], expected: str | None
) -> None:
    result = doctor.run_checks(make_env(tmp_path, browsers=browsers), network=False, offline=False)
    check = by_id(result.checks)["browser"]
    assert not check.required
    if expected is None:
        assert check.status == "WARN"
        assert check.detail.startswith("none")
        assert check.hint is not None
        assert "uvx playwright==" in check.hint
    else:
        assert check.status == "OK"
        assert check.detail.startswith(expected)
    assert result.required_ok  # informational: never decides the exit code


def test_browser_finder_gets_the_environment(tmp_path: Path) -> None:
    seen: dict[str, object] = {}

    def finder(**kwargs: object) -> list[BrowserChoice]:
        seen.update(kwargs)
        return []

    env = make_env(tmp_path, platform="win32", environ={"LOCALAPPDATA": "C:/x"})
    env.find_browsers = finder
    doctor.check_browser(env)
    assert seen["platform"] == "win32"
    assert seen["env"] == {"LOCALAPPDATA": "C:/x"}


def test_api_keys_line_says_set_or_not_set_never_the_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    secret = "secret-key-0123456789"  # noqa: S105 - a test value
    env = make_env(tmp_path, environ={"IRR_TINEYE_API_KEY": secret})
    check = by_id(doctor.run_checks(env, network=False, offline=False).checks)["api keys"]
    assert check.detail == (
        "IRR_TINEYE_API_KEY set; IRR_GOOGLE_VISION_API_KEY not set; IRR_FACTCHECK_API_KEY not set"
    )
    assert not check.required
    for flags in ([], ["--json"]):
        code = doctor.main(flags, env=env)
        out = capsys.readouterr().out
        assert secret not in out
        assert code == 0
