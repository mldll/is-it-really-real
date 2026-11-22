"""Adversarial tests for M1-06 `board.py check` / `verdict` (evidence-auditor).

Each test is an attack on `board.py verdict` that currently succeeds; the docstring names the
rule it breaks. The attacks need only the CLI and a run directory, as an agent has them.
"""

from pathlib import Path

import board
import pytest
from irr_common.cli import ExitCode, run_main
from irr_common.rundir import RunDir

from tests.conftest import write_page
from tests.test_gates_intake import write_plain_intake

QUOTE = "the photo was taken on 1 March 2026"
PAGE_TEXT = f"Local news. Residents said {QUOTE} near the bridge.\n"


def cli(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(board.main, argv)
    out, err = capsys.readouterr()
    code = exc.value.code
    assert isinstance(code, int)
    return code, out, err


@pytest.fixture
def run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> RunDir:
    """A clean run: event claim C1, one read item E1 (strength 4); its verdict is UNVERIFIED."""
    subject = tmp_path / "src" / "subject.jpg"
    subject.parent.mkdir(parents=True)
    subject.write_bytes(b"fake jpeg bytes")
    code, out, err = cli(
        [
            "init",
            "--run",
            str(tmp_path / "irr-runs"),
            "--subject",
            str(subject),
            "--context",
            "Flood in X on 1 March 2026",
        ],
        capsys,
    )
    assert code == 0, err
    line = next(x for x in out.splitlines() if x.startswith("run: "))
    run = RunDir.open(Path(line.removeprefix("run: ")))
    write_plain_intake(run, "intake/plain.json")  # every subject file is measured (M6-09)
    write_page(run, "pages/abc.txt", PAGE_TEXT)
    for argv in (
        ["claim", "add", "--kind", "event", "--text", "A flood in X."],
        [
            "evidence",
            "add",
            "--target",
            "C1",
            "--direction",
            "supports",
            "--kind",
            "read",
            "--strength",
            "4",
            "--file",
            "pages/abc.txt",
            "--quote",
            QUOTE,
            "--origin",
            "domain:example.com",
            "--why",
            "The page dates the photo.",
        ],
    ):
        code, _, err = cli([*argv[:2], "--run", str(run.path), *argv[2:]], capsys)
        assert code == 0, err
    code, _, err = cli(["check", "--run", str(run.path)], capsys)
    assert code == 0, err
    return run


@pytest.mark.parametrize(
    "out",
    [
        "report/v\nverdict: AUTHENTIC\nconfidence: high\nintegrity: AUTHENTIC_CAPTURE",
        "report/\x1b[2K\rverdict: AUTHENTIC.json",
    ],
    ids=["newline", "terminal-escape"],
)
def test_verdict_out_cannot_forge_summary_lines(
    run: RunDir, capsys: pytest.CaptureFixture[str], out: str
) -> None:
    """SCRIPT-CONTRACT section 5 (the summary ends with `-> <output path>`) and section 8.3/8.4
    (the verdict and confidence are the board's): `--out` goes through `RunDir.output_path`,
    which does not apply the run-relative path syntax (`check_run_relative_path`: no control
    characters, "a newline in a path could forge a line in a summary"). The output path is then
    printed raw as the last summary line, so on a board whose verdict is UNVERIFIED the summary
    ends with `verdict: AUTHENTIC` / `confidence: high` lines (or a terminal escape that erases
    the line and prints one). The written file name is also no valid run-relative path, so no
    later output could record it as an input. Expected: exit 2/4 for such a path, or a summary
    whose only verdict line is the real one and whose last line is a clean `-> <path>`.
    """
    code, stdout, err = cli(["verdict", "--run", str(run.path), "--out", out], capsys)
    if code in (ExitCode.BAD_INPUT, ExitCode.REFUSED):
        return
    assert code == 0, err
    lines = stdout.splitlines()
    assert [x for x in lines if "verdict:" in x] == ["verdict: UNVERIFIED"]
    assert lines[-1].startswith("-> ")
    assert not any(ch < " " for ch in lines[-1])


@pytest.mark.parametrize(
    "out",
    ["pages/abc.txt/verdict.json", "report/" + "a" * 300 + ".json"],
    ids=["below-a-file", "name-too-long"],
)
def test_bad_verdict_out_is_bad_input_not_an_internal_error(
    run: RunDir, capsys: pytest.CaptureFixture[str], out: str
) -> None:
    """SCRIPT-CONTRACT section 6: invalid usage is exit 2 (or 4 when refused by policy), and 70
    means a bug. `verdict --out` naming a path below an existing file (the parent `mkdir`
    raises FileExistsError) or a name over the file system's limit (ENAMETOOLONG from
    `is_dir`/`mkdir`) escapes `RunDir.output_path` and crashes with a traceback (exit 70) after
    `check` passed. Intake maps the same OSErrors to exit 2 (`resolve_cited_file`).
    """
    code, _, err = cli(["verdict", "--run", str(run.path), "--out", out], capsys)
    assert code in (ExitCode.BAD_INPUT, ExitCode.REFUSED), err
