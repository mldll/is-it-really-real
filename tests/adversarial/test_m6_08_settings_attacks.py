"""Adversarial tests for the user settings recorded on the board (M6-08, ADR-0027 section 7).

Rules attacked (docs/dev/tasks/M6-08-settings-file.md, "Errors", "Decisions"; SCRIPT-CONTRACT
section 6): an invalid settings file is exit 2 naming the file, never a crash (exit 70);
`doctor.py` never fails because of a settings file (it reports a failed check); key names that
reach a message are stripped of control characters and bounded; the board's validator refuses
a recorded setting whose source is of another form than `board.py init` writes. Each test is
a successful attack: it fails until the implementation is fixed.
"""

import json
import time
from pathlib import Path

import board
import doctor
import pytest
from irr_common import settings as user_settings
from irr_common.board_store import BOARD_FILE, load_board
from irr_common.cli import BadInputError, ExitCode, run_main
from irr_common.rundir import RunDir

from tests.test_doctor import make_env

CONTEXT = "Flooded street in city X on 1 March 2026"

# tomllib parses a decimal integer with `int()`, which raises ValueError (not TOMLDecodeError)
# past Python's 4300-digit limit; a hexadecimal one parses, and its `repr` raises the same
# ValueError when the error message shows the value.
HUGE_DECIMAL = "[claims]\nx = " + "1" * 5000 + "\n"
HUGE_HEX_VALUE = "[media]\nreport = 0x" + "f" * 4000 + "\n"


@pytest.fixture
def ctx(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> user_settings.SettingsContext:
    home = tmp_path / "home"
    cwd = tmp_path / "work"
    home.mkdir()
    cwd.mkdir()
    context = user_settings.SettingsContext(environ={}, home=home, cwd=cwd, platform="linux")
    monkeypatch.setattr(user_settings, "default_context", lambda: context)
    return context


@pytest.fixture
def subject(tmp_path: Path) -> Path:
    path = tmp_path / "src" / "subject.jpg"
    path.parent.mkdir()
    path.write_bytes(b"fake jpeg bytes")
    return path


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


def init_run(root: Path, subject: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    code, out, err = cli(
        ["init", "--run", str(root), "--subject", str(subject), "--context", CONTEXT], capsys
    )
    assert code == 0, err
    line = next(line for line in out.splitlines() if line.startswith("run: "))
    return RunDir.open(Path(line.removeprefix("run: ")))


def edit_settings(run: RunDir, settings: dict[str, object]) -> None:
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["settings"] = settings
    path.write_text(json.dumps(data), encoding="utf-8")


# --- 1. A settings file crashes init and doctor instead of exit 2 / a failed check ---------


@pytest.mark.parametrize("text", [HUGE_DECIMAL, HUGE_HEX_VALUE], ids=["decimal", "hex-value"])
def test_a_huge_integer_in_a_settings_file_is_exit_2_not_a_crash(
    text: str, ctx: user_settings.SettingsContext
) -> None:
    """Invariant: a settings file that is not valid TOML or holds a bad value is a SettingsError
    (exit 2) naming the file (task "Errors"). A 5000-digit integer makes `tomllib.loads` raise
    ValueError (settings.py:212, only TOMLDecodeError and RecursionError are caught); a
    4000-hex-digit value makes `_shown_value`'s `repr` raise it (settings.py:264)."""
    (ctx.cwd / "irr.toml").write_text(text, encoding="utf-8")
    with pytest.raises(user_settings.SettingsError) as exc:
        user_settings.resolve_settings("media", {}, ctx)
    assert "irr.toml" in exc.value.message


@pytest.mark.parametrize("text", [HUGE_DECIMAL, HUGE_HEX_VALUE], ids=["decimal", "hex-value"])
def test_init_with_a_huge_integer_in_irr_toml_exits_2_and_writes_nothing(
    text: str,
    tmp_path: Path,
    subject: Path,
    ctx: user_settings.SettingsContext,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invariant: an invalid settings source makes `board.py init` exit 2 and write nothing
    (criterion 3); today it is a traceback and exit 70 (INTERNAL)."""
    (ctx.cwd / "irr.toml").write_text(text, encoding="utf-8")
    root = tmp_path / "runs"
    code, _, err = cli(
        ["init", "--run", str(root), "--subject", str(subject), "--context", CONTEXT], capsys
    )
    assert code == ExitCode.BAD_INPUT, err[-300:]
    assert not root.exists()


@pytest.mark.parametrize("text", [HUGE_DECIMAL, HUGE_HEX_VALUE], ids=["decimal", "hex-value"])
def test_doctor_reports_a_huge_integer_as_a_failed_check(text: str, tmp_path: Path) -> None:
    """Invariant: `doctor.py` never fails because of a settings file; it reports the error as
    the failed check `settings` (criterion 7). doctor.py check_settings catches only
    SettingsError, so the ValueError escapes run_checks (exit 70 from the CLI)."""
    env = make_env(tmp_path)
    env.home = tmp_path / "home"
    (tmp_path / "irr.toml").write_text(text, encoding="utf-8")
    result = doctor.run_checks(env, network=False, offline=True)
    assert not result.required_ok
    assert next(c for c in result.checks if c.id == "settings").status == "WARN"


# --- 2. Naming the line of an error is quadratic in the line length ------------------------


def test_naming_the_line_of_a_bad_value_is_not_quadratic(
    ctx: user_settings.SettingsContext,
) -> None:
    """Invariant: an invalid settings file is a prompt exit 2 (task "Errors"); the project file
    `irr.toml` may come with a cloned repository. `_key_pattern` (settings.py:231),
    `^\\s*(?:[^=\\[]*\\.)?\\s*["']?KEY`, backtracks quadratically over a long whitespace line:
    about 4 s for 12 000 spaces here, about 2 minutes for a 64 KiB file, before the error is
    raised (init and doctor hang that long). A linear search takes milliseconds."""
    text = " " * 12000 + '\n[media]\nreport = "loud"\n'
    (ctx.cwd / "irr.toml").write_text(text, encoding="utf-8")
    start = time.perf_counter()
    with pytest.raises(user_settings.SettingsError):
        user_settings.resolve_settings("media", {}, ctx)
    assert time.perf_counter() - start < 1.0


# --- 3. A hand-edited board's setting name reaches the terminal raw and unbounded ----------


def test_an_unknown_setting_name_in_board_json_is_cleaned_and_bounded_in_the_error(
    tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Invariant: external or hand-edited text never reaches the terminal with control
    characters, and names in messages are bounded (task "Decisions", Robustness; CLAUDE.md
    rule 6). board_model.py:439 raises `unknown setting {name}` with the raw key, which
    load_board puts into `error:` on stderr: a terminal escape and 5000 characters pass."""
    run = init_run(tmp_path / "runs", subject, capsys)
    name = "\x1b]0;owned\x07\x1b[2J" + "A" * 5000
    edit_settings(run, {name: {"value": "agent", "source": "run"}})
    with pytest.raises(BadInputError) as exc:
        load_board(run)
    assert "\x1b" not in exc.value.message
    assert "\x07" not in exc.value.message
    assert len(exc.value.message) < 2000


# --- 4. A recorded setting whose source contradicts its value or form loads ----------------


@pytest.mark.parametrize(
    "item",
    [
        {"value": "strict", "source": "default"},
        {"value": "noted", "source": "default (board written before settings)"},
    ],
    ids=["default-not-default", "pre-settings-not-default"],
)
def test_a_default_source_with_a_value_other_than_the_default_does_not_load(
    item: dict[str, str], tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Invariant: the board's validator refuses a recorded setting that `board.py init` cannot
    have written (task "Decisions", Board model: "a source of another form"). A `default`
    source, or the mark of a board from before settings, always holds the setting's default;
    `{"value": "strict", "source": "default"}` is self-contradictory and still loads
    (board_model.py:436-445 checks the value set and env names only)."""
    run = init_run(tmp_path / "runs", subject, capsys)
    edit_settings(run, {"report": item})
    with pytest.raises(BadInputError):
        load_board(run)


@pytest.mark.parametrize(
    "source",
    ["project:/home/someone/private/irr.toml", "project:../../elsewhere/irr.toml"],
    ids=["absolute", "parent"],
)
def test_a_project_source_other_than_irr_toml_does_not_load(
    source: str, tmp_path: Path, subject: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Invariant: the project file is only `irr.toml` in the working directory, shown relative
    to it ("always `irr.toml`"), so the board holds no absolute local path (task "Decisions",
    Shown paths; SCRIPT-CONTRACT section 11). SETTING_SOURCE_RE (board_model.py:385) accepts
    any `project:<text>`, so a hand-edited absolute or parent path loads."""
    run = init_run(tmp_path / "runs", subject, capsys)
    edit_settings(run, {"report": {"value": "agent", "source": source}})
    with pytest.raises(BadInputError):
        load_board(run)
