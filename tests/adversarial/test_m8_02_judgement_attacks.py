"""Adversarial tests for the `judgement` setting recorded on the board (M8-02, ADR-0035 section 1).

Rules attacked (ADR-0035 section 1, `docs/ARCHITECTURE.md` "Settings"): the open judgement needs
report `agent`, and a conflict is never resolved silently: `board.py init` either refuses it or
records report `agent` with source `run (judgement open)`, and only when the run itself chose
`--judgement open`. M8-02 decided that sources are checked against their values, and that a
hand-edited board that breaks this does not load (exit 2). `board_model.checked_settings` checks
each recorded setting on its own; it never checks the two against each other, so a board holding a
pair `board.py init` can never record (the override's source beside a judgement that is not the
run's `open`, or `open` beside report `noted`/`strict`) loads, and `board.py show` prints it as the
run's settings. Each test is a successful attack: it fails until the implementation is fixed.
"""

import json
from collections.abc import Mapping
from pathlib import Path

import board
import pytest
from irr_common import settings as user_settings
from irr_common.board_model import RecordedSetting, checked_settings
from irr_common.board_store import BOARD_FILE
from irr_common.cli import ExitCode, run_main
from irr_common.rundir import RunDir

CONTEXT = "Flooded street in city X on 1 March 2026"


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


def edit_settings(run: RunDir, settings: Mapping[str, object]) -> None:
    path = run.path / BOARD_FILE
    data = json.loads(path.read_text(encoding="utf-8"))
    data["result"]["settings"] = dict(settings)
    path.write_text(json.dumps(data), encoding="utf-8")


OVERRIDE = {"value": "agent", "source": "run (judgement open)"}

# Pairs `board.py init` never records: each entry passes the per-setting check on its own.
FORGED_PAIRS = {
    # The report's source says the run chose `--judgement open`; the judgement says otherwise.
    "override-beside-strict-run": {
        "report": OVERRIDE,
        "judgement": {"value": "strict", "source": "run"},
    },
    "override-beside-missing-judgement": {"report": OVERRIDE},
    "override-beside-default-open": {
        "report": OVERRIDE,
        "judgement": {"value": "open", "source": "default"},
    },
    "override-beside-env-open": {
        "report": OVERRIDE,
        "judgement": {"value": "open", "source": "env:IRR_JUDGEMENT"},
    },
    # The conflict itself, which init refuses or overrides but never records.
    "open-run-with-strict-run": {
        "report": {"value": "strict", "source": "run"},
        "judgement": {"value": "open", "source": "run"},
    },
    "open-default-with-noted-env": {
        "report": {"value": "noted", "source": "env:IRR_REPORT"},
        "judgement": {"value": "open", "source": "default"},
    },
}
# A pair `init --judgement open` does record (open with agent): it must keep loading.
CONTROL = {
    "report": {"value": "agent", "source": "default"},
    "judgement": {"value": "open", "source": "run"},
}


@pytest.mark.parametrize("name", sorted(FORGED_PAIRS))
def test_m8_02_a_board_with_a_pair_init_never_records_does_not_load(
    name: str,
    ctx: user_settings.SettingsContext,
    tmp_path: Path,
    subject: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Invariant (M8-02 conflict rule, D2): the recorded settings hold no conflict `init` would
    refuse, and the source `run (judgement open)` stands only beside the run's own judgement
    `open`. A hand-edited `board.json` holding such a pair loads today: `board.py show` exits 0
    and prints it as the run's settings."""
    run = init_run(tmp_path / "runs", subject, capsys)
    edit_settings(run, FORGED_PAIRS[name])
    code, out, err = cli(["show", "--run", str(run.path)], capsys)
    assert code == ExitCode.BAD_INPUT, f"forged settings loaded:\n{out}"
    assert "settings" in err


def test_m8_02_the_consistent_control_pair_loads(
    ctx: user_settings.SettingsContext,
    tmp_path: Path,
    subject: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Control for the test above: judgement `open` (run) with report `agent` (default) is a
    pair `init --judgement open` records, and it must keep loading."""
    run = init_run(tmp_path / "runs", subject, capsys)
    edit_settings(run, CONTROL)
    code, _, err = cli(["show", "--run", str(run.path)], capsys)
    assert code == ExitCode.OK, err


def test_m8_02_the_shared_check_refuses_the_override_source_beside_a_strict_judgement() -> None:
    """Invariant (D2, shared by `Board` and `board_store.InitRecord`): `checked_settings` holds
    the rule for both files, so `board/init.json` is held to it too. The override's source
    beside judgement `strict` is accepted today."""
    with pytest.raises(ValueError, match="judgement"):
        checked_settings(
            {
                "report": RecordedSetting(value="agent", source="run (judgement open)"),
                "judgement": RecordedSetting(value="strict", source="run"),
            }
        )
