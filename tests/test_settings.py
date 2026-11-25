"""Tests for the skill's settings file and the report mode (task M6-08), by acceptance criterion."""

import ast
import json
import os
import sys
import tomllib
from pathlib import Path

import board
import doctor
import pytest
from irr_common import board_store
from irr_common import settings as user_settings
from irr_common.board_model import Board
from irr_common.board_store import BOARD_FILE, load_board, run_setting
from irr_common.cli import ExitCode, run_main
from irr_common.envelope import Envelope
from irr_common.rundir import RunDir

from tests.conftest import SCRIPTS_DIR
from tests.test_doctor import make_env

CONTEXT = "Flooded street in city X on 1 March 2026"
ALLOWED = "agent, noted, strict"


@pytest.fixture
def subject(tmp_path: Path) -> Path:
    path = tmp_path / "src" / "subject.jpg"
    path.parent.mkdir()
    path.write_bytes(b"fake jpeg bytes")
    return path


@pytest.fixture
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> user_settings.SettingsContext:
    """A home and working directory of this test, used by `board.py init` too."""
    home = tmp_path / "home"
    cwd = tmp_path / "work"
    home.mkdir()
    cwd.mkdir()
    environ: dict[str, str] = {}
    context = user_settings.SettingsContext(environ=environ, home=home, cwd=cwd, platform="linux")
    monkeypatch.setattr(user_settings, "default_context", lambda: context)
    return context


def user_path(ctx: user_settings.SettingsContext) -> Path:
    assert ctx.home is not None
    return ctx.home / ".config" / "is-it-really-real" / "config.toml"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def init(
    root: Path, subject: Path, capsys: pytest.CaptureFixture[str], *extra: str
) -> tuple[int, str, str]:
    return cli(
        ["init", "--run", str(root), "--subject", str(subject), "--context", CONTEXT, *extra],
        capsys,
    )


def init_run(root: Path, subject: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> RunDir:
    code, out, err = init(root, subject, capsys, *extra)
    assert code == 0, err
    line = next(line for line in out.splitlines() if line.startswith("run: "))
    return RunDir.open(Path(line.removeprefix("run: ")))


def recorded(run: RunDir) -> dict[str, object]:
    data = json.loads((run.path / BOARD_FILE).read_text(encoding="utf-8"))
    settings = data["result"]["settings"]
    assert isinstance(settings, dict)
    return settings


# --- AC1: nothing set records `report: agent (default)` ------------------------------------


def test_nothing_set_records_the_default(
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, out, err = init(tmp_path / "runs", subject, capsys)
    assert code == 0, err
    run = RunDir.open(Path(next(x for x in out.splitlines() if x.startswith("run: "))[5:]))
    assert recorded(run) == {"report": {"source": "default", "value": "agent"}}
    assert "setting: report agent (default)" in out


def test_the_default_context_of_tests_is_the_empty_sandbox(
    tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # Without the `ctx` fixture, init uses conftest's sandbox: no file, no variable.
    run = init_run(tmp_path / "runs", subject, capsys)
    assert recorded(run) == {"report": {"source": "default", "value": "agent"}}


# --- AC2: each source wins over every source below it -------------------------------------

LEVELS = ("run", "env", "project", "user", "default")


def set_level(level: str, value: str, ctx: user_settings.SettingsContext) -> list[str]:
    """Set the report mode at `level`; return the extra init arguments it needs."""
    if level == "run":
        return ["--report", value]
    if level == "env":
        assert isinstance(ctx.environ, dict)
        ctx.environ["IRR_REPORT"] = value
    elif level == "project":
        write(ctx.cwd / "irr.toml", f'[media]\nreport = "{value}"\n')
    elif level == "user":
        write(user_path(ctx), f'[media]\nreport = "{value}"\n')
    return []


@pytest.mark.parametrize("level", LEVELS)
def test_each_source_wins_over_every_source_below_it(
    level: str,
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    extra: list[str] = []
    below = LEVELS[LEVELS.index(level) + 1 : -1]
    for lower in below:
        extra += set_level(lower, "noted", ctx)
    if level != "default":
        extra += set_level(level, "strict", ctx)
    run = init_run(tmp_path / "runs", subject, capsys, *extra)
    expected_source = {
        "run": "run",
        "env": "env:IRR_REPORT",
        "project": "project:irr.toml",
        "user": "user:~/.config/is-it-really-real/config.toml",
        "default": "default",
    }[level]
    expected_value = "agent" if level == "default" else "strict"
    assert recorded(run) == {"report": {"source": expected_source, "value": expected_value}}


def test_an_empty_variable_counts_as_unset(ctx: user_settings.SettingsContext) -> None:
    assert isinstance(ctx.environ, dict)
    ctx.environ["IRR_REPORT"] = ""
    write(ctx.cwd / "irr.toml", '[media]\nreport = "noted"\n')
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert (got.value, got.source) == ("noted", "project:irr.toml")


def test_resolution_is_deterministic(ctx: user_settings.SettingsContext) -> None:
    write(user_path(ctx), '[media]\nreport = "strict"\n')
    first = user_settings.resolve_settings("media", {}, ctx)
    assert user_settings.resolve_settings("media", {}, ctx) == first


# --- AC3: invalid sources are exit 2, naming file or variable, key and allowed values ------

BAD_FILES = {
    "invalid TOML": ('[media]\nreport = "agent\n', ["irr.toml", "not valid TOML", "line 2"]),
    "unknown key": (
        '[media]\nreprot = "agent"\n',
        ["irr.toml", "line 2", "media.reprot", "report"],
    ),
    "unknown table": ('[medai]\nreport = "agent"\n', ["irr.toml", "line 1", "medai", "[media]"]),
    "key outside a table": ('report = "agent"\n', ["irr.toml", "line 1", "report", "[media]"]),
    "bad value": ('[media]\nreport = "loud"\n', ["irr.toml", "line 2", "media.report", ALLOWED]),
    "value not a string": ("[media]\nreport = 3\n", ["irr.toml", "media.report", ALLOWED]),
    "media not a table": ('media = "agent"\n', ["irr.toml", "media", "must be a table"]),
}


@pytest.mark.parametrize("case", sorted(BAD_FILES))
def test_an_invalid_project_file_is_exit_2_and_init_writes_nothing(
    case: str,
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    text, names = BAD_FILES[case]
    write(ctx.cwd / "irr.toml", text)
    root = tmp_path / "runs"
    code, out, err = init(root, subject, capsys)
    assert code == ExitCode.BAD_INPUT
    for name in names:
        assert name in err, (name, err)
    assert not root.exists()
    assert out == ""


def test_an_invalid_user_file_is_named_with_its_path(
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(user_path(ctx), '[media]\nreport = "loud"\n')
    root = tmp_path / "runs"
    code, _, err = init(root, subject, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "~/.config/is-it-really-real/config.toml" in err
    assert ALLOWED in err
    assert not root.exists()


def test_a_bad_variable_is_exit_2_naming_it(
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert isinstance(ctx.environ, dict)
    ctx.environ["IRR_REPORT"] = "Strict"
    root = tmp_path / "runs"
    code, _, err = init(root, subject, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "IRR_REPORT" in err
    assert "report" in err
    assert ALLOWED in err
    assert not root.exists()


def test_an_invalid_lower_source_is_an_error_even_when_the_run_chooses(
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    # No fallback and no silent typo: every source is validated, also below the winner.
    write(user_path(ctx), '[media]\nreport = "loud"\n')
    code, _, err = init(tmp_path / "runs", subject, capsys, "--report", "strict")
    assert code == ExitCode.BAD_INPUT
    assert "config.toml" in err


def test_a_bad_run_value_is_refused_by_the_argument_parser(
    tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = init(tmp_path / "runs", subject, capsys, "--report", "loud")
    assert code == ExitCode.BAD_INPUT
    assert "agent" in err
    assert "strict" in err
    with pytest.raises(user_settings.SettingsError, match=ALLOWED):
        user_settings.resolve_settings("media", {"report": "loud"}, user_settings.default_context())


def test_a_file_over_64_kib_is_exit_2(ctx: user_settings.SettingsContext) -> None:
    write(ctx.cwd / "irr.toml", "[media]\n" + "# padding\n" * 7000)
    with pytest.raises(user_settings.SettingsError, match="64 KiB") as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert exc.value.code == ExitCode.BAD_INPUT


def test_an_unreadable_file_is_exit_2(
    ctx: user_settings.SettingsContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(ctx.cwd / "irr.toml", '[media]\nreport = "agent"\n')

    def denied(path: Path, limit: int) -> bytes:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(user_settings, "_read_bytes", denied)
    with pytest.raises(user_settings.SettingsError, match=r"irr\.toml: cannot read") as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert exc.value.code == ExitCode.BAD_INPUT


def test_a_directory_in_place_of_the_file_is_exit_2(ctx: user_settings.SettingsContext) -> None:
    (ctx.cwd / "irr.toml").mkdir()
    with pytest.raises(user_settings.SettingsError, match="not a regular file"):
        user_settings.resolve_settings("media", {}, ctx)


def test_a_file_that_is_not_utf8_is_exit_2(ctx: user_settings.SettingsContext) -> None:
    (ctx.cwd / "irr.toml").write_bytes(b'[media]\nreport = "\xff"\n')
    with pytest.raises(user_settings.SettingsError, match="not UTF-8"):
        user_settings.resolve_settings("media", {}, ctx)


def test_a_byte_order_mark_is_accepted(ctx: user_settings.SettingsContext) -> None:
    (ctx.cwd / "irr.toml").write_bytes(b'\xef\xbb\xbf[media]\nreport = "noted"\n')
    assert user_settings.resolve_settings("media", {}, ctx).values["report"].value == "noted"


def test_the_claims_table_is_accepted_and_ignored(ctx: user_settings.SettingsContext) -> None:
    write(ctx.cwd / "irr.toml", '[claims]\nreport = "strict"\nanything = 1\n')
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert (got.value, got.source) == ("agent", "default")


def test_an_empty_file_is_valid_and_sets_nothing(ctx: user_settings.SettingsContext) -> None:
    write(ctx.cwd / "irr.toml", "# nothing yet\n")
    resolution = user_settings.resolve_settings("media", {}, ctx)
    assert resolution.values["report"].source == "default"
    assert resolution.files[0] == user_settings.FileStatus("project", "irr.toml", True)


# --- AC4: where the files are found ----------------------------------------------------------


def test_the_user_file_at_xdg_config_home(tmp_path: Path) -> None:
    xdg = tmp_path / "xdg"
    ctx = user_settings.SettingsContext(
        environ={"XDG_CONFIG_HOME": str(xdg)},
        home=tmp_path / "home",
        cwd=tmp_path / "work",
        platform="linux",
    )
    path = write(xdg / "is-it-really-real" / "config.toml", '[media]\nreport = "noted"\n')
    write(user_path(ctx), '[media]\nreport = "strict"\n')  # ~/.config is not read
    assert user_settings.user_file(ctx) == path
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert got.value == "noted"
    # The variable's name, not its value: no absolute local path in the board.
    assert got.source == "user:$XDG_CONFIG_HOME/is-it-really-real/config.toml"


def test_a_relative_xdg_config_home_is_ignored(tmp_path: Path) -> None:
    ctx = user_settings.SettingsContext(
        environ={"XDG_CONFIG_HOME": "relative/dir"},
        home=tmp_path / "home",
        cwd=tmp_path / "work",
        platform="darwin",
    )
    assert user_settings.user_file(ctx) == user_path(ctx)


def test_the_user_file_at_dot_config(ctx: user_settings.SettingsContext) -> None:
    write(user_path(ctx), '[media]\nreport = "noted"\n')
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert (got.value, got.source) == ("noted", "user:~/.config/is-it-really-real/config.toml")


def test_the_user_file_at_appdata_on_windows(tmp_path: Path) -> None:
    home = tmp_path / "home"
    appdata = home / "AppData" / "Roaming"
    ctx = user_settings.SettingsContext(
        environ={"APPDATA": str(appdata), "XDG_CONFIG_HOME": str(tmp_path / "xdg")},
        home=home,
        cwd=tmp_path / "work",
        platform="win32",
    )
    write(appdata / "is-it-really-real" / "config.toml", '[media]\nreport = "strict"\n')
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert got.value == "strict"
    assert got.source == "user:~/AppData/Roaming/is-it-really-real/config.toml"


def test_windows_without_appdata_uses_the_roaming_folder_of_home(tmp_path: Path) -> None:
    ctx = user_settings.SettingsContext(
        environ={}, home=tmp_path, cwd=tmp_path / "work", platform="win32"
    )
    assert user_settings.user_file(ctx) == (
        tmp_path / "AppData" / "Roaming" / "is-it-really-real" / "config.toml"
    )


def test_the_project_file_only_in_the_working_directory(tmp_path: Path) -> None:
    parent = tmp_path / "project"
    cwd = parent / "sub"
    cwd.mkdir(parents=True)
    write(parent / "irr.toml", '[media]\nreport = "strict"\n')
    ctx = user_settings.SettingsContext(
        environ={}, home=tmp_path / "home", cwd=cwd, platform="linux"
    )
    resolution = user_settings.resolve_settings("media", {}, ctx)
    assert resolution.values["report"].source == "default"
    assert resolution.files[0] == user_settings.FileStatus("project", "irr.toml", False)
    write(cwd / "irr.toml", '[media]\nreport = "noted"\n')
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert (got.value, got.source) == ("noted", "project:irr.toml")


def test_a_path_outside_home_and_cwd_is_shown_whole(tmp_path: Path) -> None:
    ctx = user_settings.SettingsContext(
        environ={}, home=tmp_path / "home", cwd=tmp_path / "work", platform="linux"
    )
    elsewhere = tmp_path / "etc" / "config.toml"
    assert user_settings.shown_path(elsewhere, ctx, "user") == elsewhere.as_posix()
    assert user_settings.shown_path(elsewhere, ctx, "project") == elsewhere.as_posix()


# --- AC5: a board from before settings; show prints them ------------------------------------


def test_a_board_written_before_settings_loads_with_marked_defaults(
    tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = init_run(tmp_path / "runs", subject, capsys)
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["result"]["settings"]
    path.write_text(json.dumps(data), encoding="utf-8")
    board_obj = load_board(run)
    item = board_obj.settings["report"]
    assert (item.value, item.source) == ("agent", "default (board written before settings)")
    code, out, _ = cli(["show", "--run", str(run.path)], capsys)
    assert code == 0
    assert "setting: report agent (default (board written before settings))" in out


def test_show_prints_the_recorded_settings(
    tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = init_run(tmp_path / "runs", subject, capsys, "--report", "noted")
    code, out, _ = cli(["show", "--run", str(run.path)], capsys)
    assert code == 0
    assert "setting: report noted (run)" in out


@pytest.mark.parametrize(
    "settings",
    [
        {"report": {"value": "loud", "source": "run"}},
        {"volume": {"value": "agent", "source": "run"}},
        {"report": {"value": "agent", "source": "env:IRR_OTHER"}},
        {"report": {"value": "agent", "source": "somewhere"}},
        {"report": {"value": "agent", "source": "project:a\nb"}},
    ],
)
def test_a_hand_edited_board_with_invalid_settings_does_not_load(
    settings: dict[str, object], tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run = init_run(tmp_path / "runs", subject, capsys)
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["settings"] = settings
    path.write_text(json.dumps(data), encoding="utf-8")
    code, _, err = cli(["show", "--run", str(run.path)], capsys)
    assert code == ExitCode.BAD_INPUT
    assert "settings" in err


# --- AC6: a run keeps its recorded settings ---------------------------------------------------


def report_mode_of(run: RunDir) -> str:
    """Stand-in for report.py's mode lookup (M6-02): the run's recorded value."""
    return run_setting(run, "report").value


def test_a_later_change_of_sources_does_not_change_the_run(
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert isinstance(ctx.environ, dict)
    ctx.environ["IRR_REPORT"] = "noted"
    run = init_run(tmp_path / "runs", subject, capsys)
    ctx.environ["IRR_REPORT"] = "strict"
    write(ctx.cwd / "irr.toml", '[media]\nreport = "loud"\n')  # now even invalid
    write(user_path(ctx), '[media]\nreport = "strict"\n')
    assert report_mode_of(run) == "noted"
    assert run_setting(run, "report").source == "env:IRR_REPORT"
    # A later save keeps the recorded settings.
    code, _, err = cli(
        ["claim", "add", "--run", str(run.path), "--kind", "other", "--text", "A claim."], capsys
    )
    assert code == 0, err
    assert recorded(run) == {"report": {"source": "env:IRR_REPORT", "value": "noted"}}


# --- AC7: doctor prints each setting and the files; never fails on a settings file ----------


def test_doctor_prints_each_setting_with_its_source(tmp_path: Path) -> None:
    env = make_env(tmp_path, environ={"IRR_REPORT": "noted"})
    env.home = tmp_path / "home"
    write(
        env.home / ".config" / "is-it-really-real" / "config.toml", '[media]\nreport = "strict"\n'
    )
    result = doctor.run_checks(env, network=False, offline=True)
    lines = doctor.summary_lines(result)
    assert any("settings" in line and "report: noted (IRR_REPORT)" in line for line in lines)
    files = next(c for c in result.checks if c.id == "settings files")
    assert files.detail == (
        "project irr.toml (not found); user ~/.config/is-it-really-real/config.toml (read)"
    )
    assert result.required_ok


def test_doctor_shows_a_file_source_and_the_default(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.home = tmp_path / "home"
    assert (
        next(
            c
            for c in doctor.run_checks(env, network=False, offline=True).checks
            if c.id == "settings:report"
        ).detail
        == "report: agent (default)"
    )
    write(tmp_path / "irr.toml", '[media]\nreport = "strict"\n')
    check = next(
        c
        for c in doctor.run_checks(env, network=False, offline=True).checks
        if c.id == "settings:report"
    )
    assert check.detail == "report: strict (irr.toml)"


def test_doctor_reports_an_invalid_settings_file_as_a_failed_check(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path)
    env.home = tmp_path / "home"
    write(tmp_path / "irr.toml", '[media]\nreport = "loud"\n')
    code = doctor.main(["--offline"], env=env)
    out = capsys.readouterr().out
    assert code == ExitCode.CHECK_FAILED
    assert "irr.toml" in out
    assert ALLOWED in out
    assert "required check(s) failed: settings" in out
    assert "looked for: irr.toml, ~/.config/is-it-really-real/config.toml" in out


def test_doctor_json_holds_the_settings_checks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    env = make_env(tmp_path, environ={"IRR_REPORT": "bogus"})
    env.home = tmp_path / "home"
    code = doctor.main(["--json", "--offline"], env=env)
    doc = Envelope[doctor.DoctorResult].model_validate_json(capsys.readouterr().out)
    assert code == ExitCode.CHECK_FAILED
    check = next(c for c in doc.result.checks if c.id == "settings")
    assert check.required
    assert check.status == "WARN"
    assert "IRR_REPORT" in check.detail


# --- AC8: tests never read the developer's real files ----------------------------------------


def test_the_sandbox_is_not_the_real_home_or_working_directory() -> None:
    ctx = user_settings.default_context()
    assert ctx.home is not None
    assert ctx.home != Path.home()
    assert ctx.cwd != Path.cwd()
    assert not any(ctx.home.iterdir())
    assert "IRR_REPORT" not in os.environ
    assert Path(os.environ["XDG_CONFIG_HOME"]).is_relative_to(ctx.home.parent)
    assert doctor.Environment().home == ctx.home
    assert doctor.Environment().cwd == ctx.cwd


def test_the_guard_fails_a_read_outside_the_temporary_root() -> None:
    real = Path.home() / ".config" / "is-it-really-real" / "config.toml"
    with pytest.raises(AssertionError, match="real settings file"):
        user_settings.read_settings_file(real, "~/.config/is-it-really-real/config.toml")


# --- AC9: secrets are refused ------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        '[media]\napi_key = "AIzaSECRET"\n',
        '[media]\nvision-key = "AIzaSECRET"\n',
        '[media]\naccess_token = "AIzaSECRET"\n',
        '[claims]\nclient_secret = "AIzaSECRET"\n',
        'tineye_apikey = "AIzaSECRET"\n',
        '[media.nested]\npassword = "AIzaSECRET"\n',
    ],
)
def test_a_key_that_looks_like_a_secret_is_refused_with_a_hint(
    text: str,
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    write(ctx.cwd / "irr.toml", text)
    code, _, err = init(tmp_path / "runs", subject, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "looks like a secret" in err
    assert "environment variable" in err
    assert "AIzaSECRET" not in err


# --- Never: no setting reaches a rule ---------------------------------------------------------

RULE_MODULES = (
    "board_rules.py",
    "board_gates.py",
    "board_check.py",
    "board_evidence.py",
    "board_citations.py",
    "board_timeline.py",
    "factcheck_rules.py",
    "origin.py",
)


def rule_module_paths() -> list[Path]:
    common = SCRIPTS_DIR / "irr_common"
    return [common / name for name in RULE_MODULES] + sorted((common / "gates").glob("*.py"))


@pytest.mark.parametrize("path", rule_module_paths(), ids=lambda p: p.name)
def test_no_rule_module_reads_a_setting(path: Path) -> None:
    # A setting reaches code only through the settings module, the board's `settings`,
    # `run_setting` or its variable. Its bare name is not checked: `"report"` also names the
    # board's output directory (`board_citations.REPORT_DIR`).
    names = {s.env for s in user_settings.SETTINGS}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert node.module != "irr_common.settings"
            assert "settings" not in {a.name for a in node.names}
        elif isinstance(node, ast.Import):
            assert all("settings" not in a.name for a in node.names)
        elif isinstance(node, ast.Attribute):
            assert node.attr not in {"settings", "run_setting"}, f"{path.name}:{node.lineno}"
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            assert node.value not in names, f"{path.name}:{node.lineno}"


def test_the_table_holds_no_rule_setting() -> None:
    rule_words = ("cap", "gate", "tag", "threshold", "verdict", "strength", "score")
    for setting in user_settings.SETTINGS:
        assert not any(word in setting.name for word in rule_words)
        assert setting.default in setting.allowed
        assert setting.env.startswith("IRR_")
        assert setting.doc.strip()


def test_documentation_rows_cover_every_setting() -> None:
    rows = user_settings.documentation_rows()
    assert len(rows) == len(user_settings.SETTINGS)
    assert rows[0].startswith("| `report` (`[media]`) | `agent`, `noted`, `strict` | `agent` |")
    assert "`IRR_REPORT`" in rows[0]


def test_a_board_built_without_settings_holds_the_marked_defaults() -> None:
    data = {
        "mode": "media",
        "run_id": "20260301T120000Z-0000000a",
        "revision": 1,
        "subject": {
            "files": [{"path": "input/a.jpg", "sha256": "0" * 64}],
            "claimed_context": {"text": "x", "untrusted": True},
        },
    }
    item = Board.model_validate(data).settings["report"]
    assert (item.value, item.source) == ("agent", user_settings.PRE_SETTINGS_SOURCE)
    assert board_store.run_setting.__doc__


def test_settings_module_imports_only_the_standard_library() -> None:
    tree = ast.parse((SCRIPTS_DIR / "irr_common" / "settings.py").read_text(encoding="utf-8"))
    tree.body.extend(
        ast.parse((SCRIPTS_DIR / "irr_common" / "cli.py").read_text(encoding="utf-8")).body
    )
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0] if node.module != "irr_common.cli" else "")
    assert imported - {""} <= set(sys.stdlib_module_names)


# --- Review follow-ups -----------------------------------------------------------------------


def test_a_deeply_nested_file_is_exit_2_not_a_crash(ctx: user_settings.SettingsContext) -> None:
    write(ctx.cwd / "irr.toml", "[claims]\n" + "a." * 4000 + "b = 1\n")
    with pytest.raises(user_settings.SettingsError) as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert exc.value.code == ExitCode.BAD_INPUT


def test_doctor_reports_a_deeply_nested_file_as_a_failed_check(tmp_path: Path) -> None:
    env = make_env(tmp_path)
    env.home = tmp_path / "home"
    write(tmp_path / "irr.toml", "[claims]\n" + "a." * 4000 + "b = 1\n")
    result = doctor.run_checks(env, network=False, offline=True)
    assert not result.required_ok
    assert next(c for c in result.checks if c.id == "settings").status == "WARN"


def nested(levels: int) -> str:
    """A file whose deepest value lies `levels` tables below the document (`[claims]` is 1)."""
    return "[claims]\n" + "a." * (levels - 1) + "b = 1\n"


def test_the_depth_limit_is_set_by_the_check_not_the_interpreter(
    ctx: user_settings.SettingsContext,
) -> None:
    # M6-13 (G28): Python 3.11's tomllib parses 4000 dotted keys without RecursionError, so a
    # limit read only from that error differed between interpreters.
    limit = user_settings.MAX_SETTINGS_DEPTH
    tomllib.loads(nested(limit + 1))  # parses on every supported Python: the check decides
    write(ctx.cwd / "irr.toml", nested(limit))
    assert user_settings.resolve_settings("media", {}, ctx).values["report"].value == "agent"
    write(ctx.cwd / "irr.toml", nested(limit + 1))
    with pytest.raises(user_settings.SettingsError) as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert exc.value.code == ExitCode.BAD_INPUT
    assert (
        exc.value.message == f"settings file irr.toml: nested too deeply (more than {limit} levels)"
    )


@pytest.mark.parametrize(
    "value",
    [
        "[" * 40 + "1" + "]" * 40,  # arrays count as levels
        "{a = " * 40 + "1" + "}" * 40,  # inline tables too
        "[" + "{a = [" * 20 + "1" + "]}" * 20 + "]",
    ],
)
def test_arrays_and_inline_tables_count_as_levels(
    value: str, ctx: user_settings.SettingsContext
) -> None:
    write(ctx.cwd / "irr.toml", f"[claims]\nx = {value}\n")
    with pytest.raises(user_settings.SettingsError, match="nested too deeply"):
        user_settings.resolve_settings("media", {}, ctx)


def test_arrays_at_the_limit_are_accepted(ctx: user_settings.SettingsContext) -> None:
    # `[claims]` is level 1, `x = [...]` adds one level per array.
    limit = user_settings.MAX_SETTINGS_DEPTH
    arrays = "[" * (limit - 1) + "1" + "]" * (limit - 1)
    write(ctx.cwd / "irr.toml", f"[claims]\nx = {arrays}\n")
    user_settings.resolve_settings("media", {}, ctx)
    write(ctx.cwd / "irr.toml", f"[claims]\nx = [{arrays}]\n")
    with pytest.raises(user_settings.SettingsError, match="nested too deeply"):
        user_settings.resolve_settings("media", {}, ctx)


def test_the_depth_limit_is_the_same_on_the_recursion_error_path(
    ctx: user_settings.SettingsContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    write(ctx.cwd / "irr.toml", nested(user_settings.MAX_SETTINGS_DEPTH + 1))
    with pytest.raises(user_settings.SettingsError) as checked:
        user_settings.resolve_settings("media", {}, ctx)

    def recursion(_text: str) -> object:
        raise RecursionError

    monkeypatch.setattr(tomllib, "loads", recursion)
    with pytest.raises(user_settings.SettingsError) as raised:
        user_settings.resolve_settings("media", {}, ctx)
    assert raised.value.message == checked.value.message
    assert f"more than {user_settings.MAX_SETTINGS_DEPTH} levels" in raised.value.message


@pytest.mark.parametrize(
    "text",
    [
        '[claims]\nx = [{api_key = "AIzaSECRET"}]\n',
        '[[claims.creds]]\napi_key = "AIzaSECRET"\n',
    ],
)
def test_a_secret_key_inside_an_array_is_refused(
    text: str, ctx: user_settings.SettingsContext
) -> None:
    write(ctx.cwd / "irr.toml", text)
    with pytest.raises(user_settings.SettingsError, match="looks like a secret") as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert "AIzaSECRET" not in exc.value.message


def test_a_key_name_in_a_message_is_cleaned_and_bounded(
    ctx: user_settings.SettingsContext,
) -> None:
    write(ctx.cwd / "irr.toml", '[media]\n"bad\\u001b[31m' + "x" * 500 + '" = "agent"\n')
    with pytest.raises(user_settings.SettingsError) as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert "\x1b" not in exc.value.message
    assert len(exc.value.message) < 300


def test_the_appdata_folder_outside_home_is_shown_by_its_variable(tmp_path: Path) -> None:
    appdata = tmp_path / "elsewhere"
    ctx = user_settings.SettingsContext(
        environ={"APPDATA": str(appdata)}, home=tmp_path / "home", cwd=tmp_path, platform="win32"
    )
    write(appdata / "is-it-really-real" / "config.toml", '[media]\nreport = "noted"\n')
    got = user_settings.resolve_settings("media", {}, ctx).values["report"]
    assert got.source == "user:%APPDATA%/is-it-really-real/config.toml"


def test_no_home_directory_means_no_user_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ctx = user_settings.SettingsContext(environ={}, home=None, cwd=tmp_path, platform="linux")
    assert user_settings.user_file(ctx) is None
    resolution = user_settings.resolve_settings("media", {}, ctx)
    assert [f.kind for f in resolution.files] == ["project"]
    assert resolution.values["report"].source == "default"

    def no_home() -> Path:
        raise RuntimeError("Could not determine home directory.")

    monkeypatch.setattr(Path, "home", staticmethod(no_home))
    monkeypatch.setattr(user_settings, "default_context", REAL_DEFAULT_CONTEXT)
    assert user_settings.default_context().home is None


REAL_DEFAULT_CONTEXT = user_settings.default_context


def test_a_source_too_long_to_record_is_exit_2(
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    long = user_settings.Resolution(
        values={"report": user_settings.Resolved("agent", "user:" + "x/" * 600)}, files=()
    )
    monkeypatch.setattr(user_settings, "resolve_settings", lambda *args: long)
    root = tmp_path / "runs"
    code, _, err = init(root, subject, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "cannot record the settings" in err
    assert not root.exists()


def test_verdict_and_rank_do_not_depend_on_the_report_mode(
    tmp_path: Path,
    subject: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import UTC, datetime

    from irr_common import envelope

    monkeypatch.setattr(envelope, "utc_now", lambda: datetime(2026, 3, 4, 5, 6, 7, tzinfo=UTC))
    results: dict[str, list[object]] = {}
    for mode in ("agent", "noted", "strict"):
        run = init_run(tmp_path / mode, subject, capsys, "--report", mode)
        code, _, err = cli(
            ["claim", "add", "--run", str(run.path), "--kind", "other", "--text", "A claim."],
            capsys,
        )
        assert code == 0, err
        outs: list[object] = []
        for command in ("rank", "verdict"):
            code, out, err = cli([command, "--run", str(run.path), "--json"], capsys)
            assert code == 0, err
            outs.append(json.loads(out)["result"])
        results[mode] = outs
    assert results["agent"] == results["noted"] == results["strict"]


def subprocess_calls(path: Path) -> list[ast.Call]:
    calls: list[ast.Call] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "run"
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "subprocess"
        ):
            calls.append(node)
    return calls


def runs_python_without_isolation(call: ast.Call) -> bool:
    if not call.args or not isinstance(call.args[0], ast.List):
        return False
    parts = call.args[0].elts
    first = parts[0] if parts else None
    python = (
        isinstance(first, ast.Attribute)
        and first.attr == "executable"
        and isinstance(first.value, ast.Name)
        and first.value.id == "sys"
    )
    # `-I -c` runs inline code; `-m` a tool module (ruff) that needs the checkout's config.
    isolated = any(isinstance(p, ast.Constant) and p.value in ("-I", "-m") for p in parts)
    return python and not isolated


def test_every_python_subprocess_of_the_tests_sets_its_working_directory() -> None:
    """A script run as a subprocess reads irr.toml in its working directory (criterion 8): a
    test must not leave it at pytest's (the developer's checkout)."""
    tests_dir = Path(__file__).resolve().parent
    missing = [
        f"{path.name}:{call.lineno}"
        for path in sorted(tests_dir.rglob("*.py"))
        for call in subprocess_calls(path)
        if runs_python_without_isolation(call) and not any(k.arg == "cwd" for k in call.keywords)
    ]
    assert missing == []


def test_a_link_that_leads_nowhere_is_exit_2(ctx: user_settings.SettingsContext) -> None:
    (ctx.cwd / "irr.toml").symlink_to(ctx.cwd / "missing.toml")
    with pytest.raises(user_settings.SettingsError, match="leads nowhere"):
        user_settings.resolve_settings("media", {}, ctx)
