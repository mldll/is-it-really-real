"""Tests for a `--pointer` that Git Bash rewrote into a Windows path (task M6-13, G1).

Git for Windows (MSYS) turns an argument that starts with `/` into a path under its install
directory: `/result/candidates/0` becomes `C:/Program Files/Git/result/candidates/0`. In M6-05
the first pointer of 15 of 16 runs was refused this way. The board reads such a value as the
pointer it was, only when the rest resolves in the cited file, and says so.
"""

from pathlib import Path

import pytest
from irr_common.board_store import load_board
from irr_common.cli import ExitCode
from irr_common.jsonpointer import msys_rewrite_candidates
from irr_common.rundir import RunDir

from tests.test_board_cli_check_verdict import (
    MERGE_FILE,
    new_run,
    registry,  # noqa: F401 - autouse fixture
)
from tests.test_board_cli_check_verdict import cli as merge_cli
from tests.test_board_evidence import (
    add_args,
    cli,
    run,  # noqa: F401 - the fixture board_run reads
)


@pytest.fixture
def board_run(request: pytest.FixtureRequest) -> RunDir:
    """test_board_evidence's run: claim C1, `match/match.json` with two candidates."""
    value = request.getfixturevalue("run")
    assert isinstance(value, RunDir)
    return value


COMPUTED = {
    "--kind": "computed",
    "--strength": "5",
    "--file": "match/match.json",
    "--family": "match",
    "--origin": "subject",
    "--quote": None,
}


def add_with_pointer(
    run_dir: RunDir, pointer: str, capsys: pytest.CaptureFixture[str]
) -> tuple[int, str, str]:
    return cli(add_args(run_dir, **COMPUTED, **{"--pointer": pointer}), capsys)


# --- AC1: the rewritten form is read as the pointer, with a note ---------------------------------


@pytest.mark.parametrize(
    ("value", "prefix"),
    [
        ("C:/Program Files/Git/result/candidates/0", "C:/Program Files/Git"),
        ("D:/Tools/Git/result/candidates/0", "D:/Tools/Git"),
        ("c:/Users/someone/AppData/Local/Programs/Git/result/candidates/0",
         "c:/Users/someone/AppData/Local/Programs/Git"),
        ("C:\\Program Files\\Git\\result\\candidates\\0", "C:/Program Files/Git"),
        ("E:/git/result/candidates/0", "E:/git"),
    ],
)  # fmt: skip
def test_a_git_bash_rewrite_is_read_as_the_pointer_with_a_note(
    value: str, prefix: str, board_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, err = add_with_pointer(board_run, value, capsys)
    assert code == ExitCode.OK, err
    [item] = load_board(board_run).evidence
    assert item.pointer == "/result/candidates/0"
    note = next(line for line in out.splitlines() if "Git Bash" in line)
    assert "/result/candidates/0" in note
    assert prefix in note
    assert "MSYS_NO_PATHCONV=1" in note


def test_a_real_pointer_gets_no_note(board_run: RunDir, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = add_with_pointer(board_run, "/result/candidates/0", capsys)
    assert code == ExitCode.OK, err
    assert "Git Bash" not in out


def test_the_first_split_that_resolves_is_taken(
    board_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    # An install under a folder named Git: `/result/...` after the second `Git` is the pointer.
    code, _, err = add_with_pointer(board_run, "C:/Git/Git/result/candidates/1", capsys)
    assert code == ExitCode.OK, err
    assert load_board(board_run).evidence[0].pointer == "/result/candidates/1"


def test_origins_merge_reads_the_rewrite_too(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    merge_run = new_run(tmp_path, capsys, "event")
    code, out, err = merge_cli(
        ["origins", "merge", "--run", str(merge_run.path), "--into", "domain:example.com", "--from",
         "domain:mirror.org", "--file", MERGE_FILE, "--pointer",
         "C:/Program Files/Git/result/items/0", "--why", "Reposts the article."],
        capsys,
    )  # fmt: skip
    assert code == ExitCode.OK, err
    assert load_board(merge_run).merges[0].pointer == "/result/items/0"
    assert any("Git Bash" in line and "/result/items/0" in line for line in out.splitlines())


# --- AC2: anything that only looks similar is still refused ---------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "C:/Program Files/Git/result/candidates/9",  # no valid pointer after the prefix
        "C:/Program Files/Git/nothing/here",
        "C:/Program Files/Git/",  # nothing after the prefix
        "C:/Program Files/Git",
        "C:/Users/someone/result/candidates/0",  # no Git install folder
        "C:/Program Files/Gitlab/result/candidates/0",
        "C:/Program Files/MyGit/result/candidates/0",
        "C:result/candidates/0",  # a drive-relative path
        "C://Git/result/candidates/0",  # an empty folder name is no install path
        "result/candidates/0",  # a relative path
        "Git/result/candidates/0",
        "./Git/result/candidates/0",
        "//server/Git/result/candidates/0",  # a network path
        "1:/Git/result/candidates/0",  # not a drive letter
    ],
)
def test_a_value_that_only_looks_similar_is_still_refused(
    value: str, board_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = add_with_pointer(board_run, value, capsys)
    assert code == ExitCode.BAD_INPUT
    assert "pointer" in err  # `//server/...` is a pointer already: it does not resolve
    assert "Git Bash" not in err
    assert load_board(board_run).evidence == []


def test_a_rewrite_into_a_file_that_is_not_json_is_still_refused(
    board_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, err = cli(
        add_args(board_run, **{"--pointer": "C:/Program Files/Git/result"}), capsys
    )  # a read item citing pages/abc.txt
    assert code == ExitCode.BAD_INPUT
    assert "invalid --pointer" in err


def test_a_rewrite_citing_a_missing_file_is_refused_as_before(
    board_run: RunDir, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = add_args(board_run, **{**COMPUTED, "--file": "match/missing.json"})
    code, _, err = cli([*argv, "--pointer", "C:/Program Files/Git/result/candidates/0"], capsys)
    assert code == ExitCode.BAD_INPUT
    assert "invalid --pointer" in err


# --- The pure part: candidates, in order ---------------------------------------------------------


def test_candidates_are_every_split_after_a_git_folder_in_order() -> None:
    assert msys_rewrite_candidates("C:/Git/a/Git/b") == [
        ("C:/Git", "/a/Git/b"),
        ("C:/Git/a/Git", "/b"),
    ]
    assert msys_rewrite_candidates("C:\\Program Files\\Git\\result\\x") == [
        ("C:/Program Files/Git", "/result/x")
    ]


@pytest.mark.parametrize("value", ["", "/result/x", "result/x", "C:/Git", "C:/Git/", "C:/x/y"])
def test_no_candidates_for_a_pointer_or_a_path_without_an_install_prefix(value: str) -> None:
    assert msys_rewrite_candidates(value) == []
