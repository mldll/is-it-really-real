"""`scripts/dev/dogfood.py` (task M6-04 acceptance criterion 1)."""

import shutil
import subprocess
from pathlib import Path

import dogfood
import pytest

from tests.conftest import REPO_ROOT


def fake_root(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    skill = root / "skills" / "is-it-really-real"
    (skill / "scripts" / "__pycache__").mkdir(parents=True)
    (skill / "SKILL.md").write_text("---\nname: is-it-really-real\n---\n", "utf-8")
    (skill / "scripts" / "board.py").write_text("print('x')\n", "utf-8")
    (skill / "scripts" / "__pycache__" / "board.cpython-311.pyc").write_bytes(b"\0")
    shutil.copy(REPO_ROOT / ".gitignore", root / ".gitignore")
    return root


def test_install_copies_the_skill_and_remove_deletes_it(tmp_path: Path) -> None:
    root = fake_root(tmp_path)
    target = root / ".claude" / "skills" / "is-it-really-real"
    assert dogfood.main(["install", "--root", str(root)]) == 0
    assert (target / "SKILL.md").read_text("utf-8").startswith("---")
    assert (target / "scripts" / "board.py").is_file()
    assert not (target / "scripts" / "__pycache__").exists()
    assert not target.is_symlink()
    # a second install replaces the copy with the working tree's state
    (root / "skills" / "is-it-really-real" / "scripts" / "board.py").unlink()
    (target / "stale.txt").write_text("old", "utf-8")
    assert dogfood.main(["install", "--root", str(root)]) == 0
    assert not (target / "scripts" / "board.py").exists()
    assert not (target / "stale.txt").exists()
    assert dogfood.main(["remove", "--root", str(root)]) == 0
    assert not target.exists()
    assert (root / ".claude" / "skills").is_dir()  # other project skills stay
    assert dogfood.main(["remove", "--root", str(root)]) == 0  # nothing to remove


def test_the_copy_is_git_ignored(tmp_path: Path) -> None:
    git = shutil.which("git")
    if git is None:
        pytest.skip("git not installed")
    root = fake_root(tmp_path)
    subprocess.run([git, "init", "-q", str(root)], check=True)  # noqa: S603 - fixed arguments
    dogfood.install(root)
    status = subprocess.run(  # noqa: S603 - fixed arguments
        [git, "-C", str(root), "status", "--porcelain", "--untracked-files=all"],
        check=True, capture_output=True, text=True,
    ).stdout  # fmt: skip
    assert "skills/is-it-really-real/SKILL.md" in status  # the source is not ignored
    assert ".claude/skills/is-it-really-real" not in status


def test_a_missing_skill_folder_or_a_linked_target_is_refused(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert dogfood.main(["install", "--root", str(tmp_path)]) == 2
    root = fake_root(tmp_path)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / ".claude" / "skills").mkdir(parents=True)
    try:
        (root / ".claude" / "skills" / "is-it-really-real").symlink_to(elsewhere)
    except OSError:
        pytest.skip("symbolic links need a privilege on this system")
    assert dogfood.main(["install", "--root", str(root)]) == 2
    assert dogfood.main(["remove", "--root", str(root)]) == 2
    assert elsewhere.is_dir()
    assert "link" in capsys.readouterr().err
