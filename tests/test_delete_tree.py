"""Tests for the helper that deletes a run folder (task M11-08, criterion 4)."""

import os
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


def make_read_only(link: Path) -> None:
    """Give a link the read-only flag itself, where the system has one for links."""
    if os.chmod in os.supports_follow_symlinks:
        link.chmod(stat.S_IREAD, follow_symlinks=False)


@needs_symlinks
@pytest.mark.parametrize("flagged", [False, True], ids=["link", "read-only-link"])
def test_what_a_symbolic_link_points_to_stays(tmp_path: Path, flagged: bool) -> None:
    target = read_only(tmp_path / "outside" / "file.txt")
    tree = tmp_path / "run"
    read_only(tree / "subject.txt")
    (tree / "file").symlink_to(target)
    (tree / "folder").symlink_to(target.parent, target_is_directory=True)
    if flagged:
        make_read_only(tree / "file")
        make_read_only(tree / "folder")
    delete_tree(tree)
    assert not tree.exists()
    assert unchanged(target)


@windows_only
@pytest.mark.parametrize("flagged", [False, True], ids=["junction", "read-only-junction"])
def test_what_a_junction_points_to_stays(tmp_path: Path, flagged: bool) -> None:
    target = read_only(tmp_path / "outside" / "file.txt")
    target.parent.chmod(stat.S_IREAD)  # a folder's flag on Windows
    tree = tmp_path / "run"
    read_only(tree / "subject.txt")
    make_junction(tree / "folder", target.parent)
    if flagged:
        make_read_only(tree / "folder")
    delete_tree(tree)
    assert not tree.exists()
    assert unchanged(target)
    assert not target.parent.stat().st_mode & stat.S_IWRITE


def test_another_failure_is_not_hidden(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        delete_tree(tmp_path / "missing")
