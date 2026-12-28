"""Tests for the helper that deletes a run folder (task M11-08, criterion 4)."""

import stat
from pathlib import Path

import pytest

from tests.delete_tree import delete_tree
from tests.test_irr_common_rundir import make_junction, needs_symlinks, windows_only


def read_only(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"kept")
    path.chmod(stat.S_IREAD)
    return path


@pytest.mark.parametrize("name", ["subject.txt", "input/deeper/subject.txt"])
def test_a_read_only_file_is_deleted(tmp_path: Path, name: str) -> None:
    tree = tmp_path / "run"
    read_only(tree / name)
    (tree / "board.json").write_text("{}", encoding="utf-8")
    delete_tree(tree)
    assert not tree.exists()


def unchanged(target: Path) -> bool:
    return target.read_bytes() == b"kept" and not target.stat().st_mode & stat.S_IWRITE


@needs_symlinks
def test_what_a_symbolic_link_points_to_stays(tmp_path: Path) -> None:
    target = read_only(tmp_path / "outside" / "file.txt")
    tree = tmp_path / "run"
    read_only(tree / "subject.txt")
    (tree / "file").symlink_to(target)
    (tree / "folder").symlink_to(target.parent, target_is_directory=True)
    delete_tree(tree)
    assert not tree.exists()
    assert unchanged(target)


@windows_only
def test_what_a_junction_points_to_stays(tmp_path: Path) -> None:
    target = read_only(tmp_path / "outside" / "file.txt")
    tree = tmp_path / "run"
    read_only(tree / "subject.txt")
    make_junction(tree / "folder", target.parent)
    delete_tree(tree)
    assert not tree.exists()
    assert unchanged(target)


def test_another_failure_is_not_hidden(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        delete_tree(tmp_path / "missing")
