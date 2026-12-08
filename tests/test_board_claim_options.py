"""Tests for task M7-07: a claim value given as plain options, without JSON quoting.

Windows PowerShell 5.1 drops the inner double quotes of an argument passed to a native program,
so `--value '{"start": ...}'` reached `board.py` as `{start: ...}` (M7-06, Codex on Windows).
`--start`/`--end` and `--lat`/`--lon`/`--radius-m`/`--name` carry the same value without JSON.
"""

import json
import re
from pathlib import Path

import board
import pytest
from irr_common.board_store import BOARD_FILE
from irr_common.cli import ExitCode, run_main
from irr_common.rundir import RunDir

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO_ROOT / "skills" / "is-it-really-real"

START = "2024-05-17T00:00:00+02:00"
END = "2024-05-17T23:59:59+02:00"


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    """Run board.py through run_main, as the script entry point does; return code, out, err."""
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir()
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        ["init", "--run", str(tmp_path / "irr-runs"), "--subject", str(subject),
         "--context", "A photo said to be from 17 May 2024 in Geneva."],
        capsys,
    )  # fmt: skip
    assert code == 0, err
    run_line = next(line for line in out.splitlines() if line.startswith("run: "))
    return RunDir.open(Path(run_line.removeprefix("run: ")))


def add(run: RunDir, capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    return cli(["claim", "add", "--run", str(run.path), *args], capsys)


def claims(run: RunDir) -> list[dict[str, object]]:
    board_json = json.loads((run.path / BOARD_FILE).read_text(encoding="utf-8"))
    result: list[dict[str, object]] = board_json["result"]["claims"]
    return result


def stored_without_id(run: RunDir) -> list[dict[str, object]]:
    return [{k: v for k, v in claim.items() if k != "id"} for claim in claims(run)]


# --- AC1: the options store what the same value as --value JSON stores ----------------------


def test_time_options_store_the_value_and_offset_of_the_json_form(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    value = json.dumps({"start": START, "end": END})
    code, _, err = add(run, capsys, "--kind", "time", "--text", "On 17 May.", "--value", value)
    assert code == 0, err
    code, _, err = add(
        run, capsys, "--kind", "time", "--text", "On 17 May.", "--start", START, "--end", END
    )
    assert code == 0, err
    by_json, by_options = stored_without_id(run)
    assert by_options == by_json
    assert by_options["offset"] == "+02:00"
    assert by_options["value"] == {"start": "2024-05-16T22:00:00Z", "end": "2024-05-17T21:59:59Z"}


@pytest.mark.parametrize(
    ("options", "json_value"),
    [
        (["--lat", "46.2", "--lon", "6.15", "--radius-m", "15000", "--name", "Geneva"],
         {"lat": 46.2, "lon": 6.15, "radius_m": 15000, "name": "Geneva"}),
        (["--lat", "46.2", "--lon", "6.15", "--radius-m", "15000"],
         {"lat": 46.2, "lon": 6.15, "radius_m": 15000}),
        (["--name", "Geneva"], {"name": "Geneva"}),
        (["--lat", "39.47", "--lon", "-0.376", "--radius-m", "15000"],
         {"lat": 39.47, "lon": -0.376, "radius_m": 15000}),
    ],
    ids=["circle-and-name", "circle", "name", "negative-longitude"],
)  # fmt: skip
def test_place_options_store_the_value_of_the_json_form(
    run: RunDir,
    capsys: pytest.CaptureFixture[str],
    options: list[str],
    json_value: dict[str, object],
) -> None:
    code, _, err = add(
        run, capsys, "--kind", "place", "--text", "In X.", "--value", json.dumps(json_value)
    )
    assert code == 0, err
    code, _, err = add(run, capsys, "--kind", "place", "--text", "In X.", *options)
    assert code == 0, err
    by_json, by_options = stored_without_id(run)
    assert by_options == by_json
    assert "offset" not in by_options


# --- AC2: incomplete or wrong-kind options exit 2, naming the option -------------------------


@pytest.mark.parametrize(
    ("kind", "options", "named"),
    [
        ("time", ["--start", START], "--end"),
        ("time", ["--end", END], "--start"),
        ("place", ["--lat", "46.2"], "--lon"),
        ("place", ["--lat", "46.2", "--lon", "6.15"], "--radius-m"),
        ("place", ["--lon", "6.15", "--radius-m", "100", "--name", "X"], "--lat"),
        ("place", ["--start", START, "--end", END], "--start"),
        ("time", ["--start", START, "--end", END, "--name", "Geneva"], "--name"),
        ("time", ["--lat", "46.2", "--lon", "6.15", "--radius-m", "100"], "--lat"),
        ("event", ["--start", START, "--end", END], "--start"),
        ("other", ["--name", "Geneva"], "--name"),
    ],
)
def test_incomplete_or_wrong_kind_options_exit_2_naming_the_option(
    run: RunDir, capsys: pytest.CaptureFixture[str], kind: str, options: list[str], named: str
) -> None:
    before = (run.path / BOARD_FILE).read_bytes()
    code, _, err = add(run, capsys, "--kind", kind, "--text", "A claim.", *options)
    assert code == ExitCode.BAD_INPUT
    assert named in err
    assert (run.path / BOARD_FILE).read_bytes() == before


@pytest.mark.parametrize("option", ["--lat", "--lon", "--radius-m"])
def test_a_coordinate_that_is_not_a_number_exits_2(
    run: RunDir, capsys: pytest.CaptureFixture[str], option: str
) -> None:
    values = {"--lat": "46.2", "--lon": "6.15", "--radius-m": "100"} | {option: "north"}
    argv = [part for pair in values.items() for part in pair]
    code, _, err = add(run, capsys, "--kind", "place", "--text", "In X.", *argv)
    assert code == ExitCode.BAD_INPUT
    assert option in err


def test_option_values_go_through_the_same_checks_as_json(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = add(
        run, capsys, "--kind", "time", "--text", "A time.",
        "--start", "2024-05-17T00:00:00", "--end", END,
    )  # fmt: skip
    assert code == ExitCode.BAD_INPUT
    assert "timezone" in err
    code, _, err = add(
        run, capsys, "--kind", "place", "--text", "In X.",
        "--lat", "95", "--lon", "0", "--radius-m", "10",
    )  # fmt: skip
    assert code == ExitCode.BAD_INPUT
    assert "lat" in err


# --- AC3: --value cannot be combined with the options ---------------------------------------


@pytest.mark.parametrize(
    ("kind", "options"),
    [
        ("time", ["--start", START, "--end", END]),
        ("time", ["--start", START]),
        ("place", ["--name", "Geneva"]),
        ("place", ["--lat", "46.2", "--lon", "6.15", "--radius-m", "100"]),
    ],
)
def test_value_with_any_option_exits_2_naming_both(
    run: RunDir, capsys: pytest.CaptureFixture[str], kind: str, options: list[str]
) -> None:
    value = json.dumps({"start": START, "end": END} if kind == "time" else {"name": "Geneva"})
    code, _, err = add(
        run, capsys, "--kind", kind, "--text", "A claim.", "--value", value, *options
    )
    assert code == ExitCode.BAD_INPUT
    assert "--value" in err
    assert options[0] in err
    assert claims(run) == []


# --- AC4: --value with its quotes removed (as PowerShell 5.1 passes it) ----------------------


def test_value_without_its_inner_quotes_exits_2_and_names_the_options(
    run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    mangled = f"{{start: {START}, end: {END}}}"
    code, _, err = add(run, capsys, "--kind", "time", "--text", "On 17 May.", "--value", mangled)
    assert code == ExitCode.BAD_INPUT
    assert "--value is not valid JSON" in err
    assert "--start" in err
    assert "--end" in err
    assert "--lat" in err
    assert "--name" in err
    assert "quotes" in err
    assert claims(run) == []


# --- AC5: the documented commands hold no JSON value ----------------------------------------


def skill_docs() -> list[Path]:
    return [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]


def test_no_skill_doc_adds_a_claim_with_a_json_value() -> None:
    offenders = [
        f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
        for path in skill_docs()
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if re.search(r"--value\s+['\"]?\{", line)
    ]
    assert offenders == []


def test_skill_md_shows_the_value_options() -> None:
    text = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    time_line = next(
        line for line in text.splitlines() if "claim add" in line and "--kind time" in line
    )
    place_line = next(
        line for line in text.splitlines() if "claim add" in line and "--kind place" in line
    )
    assert "--start " in time_line
    assert "--end " in time_line
    for option in ("--lat ", "--lon ", "--radius-m ", "--name "):
        assert option in place_line


def test_help_and_docstring_name_the_options(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = cli(["claim", "add", "--help"], capsys)
    assert code == 0
    for option in ("--start", "--end", "--lat", "--lon", "--radius-m", "--name", "--value"):
        assert option in out
    doc = board.__doc__ or ""
    assert "--start" in doc
    assert "--lat" in doc
    assert "--value '{" not in doc


def test_init_points_to_the_value_options(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    subject = tmp_path / "subject.jpg"
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        ["init", "--run", str(tmp_path / "irr-runs"), "--subject", str(subject), "--context", "X"],
        capsys,
    )
    assert code == 0, err
    next_line = next(line for line in out.splitlines() if line.startswith("next: "))
    assert "--start" in next_line
    assert "--lat" in next_line
    assert "--value" not in next_line


@pytest.mark.parametrize("number", ["nan", "inf"])
def test_a_coordinate_that_is_not_finite_exits_2(
    run: RunDir, capsys: pytest.CaptureFixture[str], number: str
) -> None:
    code, _, err = add(
        run, capsys, "--kind", "place", "--text", "In X.",
        "--lat", number, "--lon", "6.15", "--radius-m", "100",
    )  # fmt: skip
    assert code == ExitCode.BAD_INPUT
    assert "lat" in err
