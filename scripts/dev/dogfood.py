"""Load the skill from the working tree into Claude Code sessions of this repository (M6-04).

`install` copies `skills/is-it-really-real/` to `.claude/skills/is-it-really-real/`, where a
Claude Code session started in the repository finds it as a project skill; `remove` deletes
the copy. It is a copy, not a link, so it works on Windows without developer mode; refresh it
(`install` again) after every change to the skill folder. The copy is git-ignored and leaves
out caches (`__pycache__`, `.mypy_cache`, `.ruff_cache`, `.pytest_cache`) and compiled files.

To record what the session runs, start it with `IRR_COMMAND_LOG=<file>` set
(`docs/dev/DEV-SETUP.md`, "Dogfooding"); `scripts/dev/record_case.py` turns the run and the log
into a regression case.

Exit codes: 0 done (also `remove` without a copy); 2 the skill folder is missing, or the
target is a link or not a directory.

Example:
    uv run python scripts/dev/dogfood.py install
    uv run python scripts/dev/dogfood.py remove
"""

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKILL = "is-it-really-real"
IGNORED = shutil.ignore_patterns(
    "__pycache__", "*.pyc", "*.pyo", ".mypy_cache", ".ruff_cache", ".pytest_cache"
)


class DogfoodError(Exception):
    """The copy cannot be made or removed (exit 2)."""


def source_dir(root: Path) -> Path:
    return root / "skills" / SKILL


def target_dir(root: Path) -> Path:
    return root / ".claude" / "skills" / SKILL


def _check_target(target: Path) -> None:
    if target.is_symlink():
        raise DogfoodError(f"{target} is a link; remove it by hand")
    if target.exists() and not target.is_dir():
        raise DogfoodError(f"{target} exists and is not a directory")


def install(root: Path = ROOT) -> Path:
    """Replace the copy with the working tree's skill folder; return the copy's path."""
    source, target = source_dir(root), target_dir(root)
    if not (source / "SKILL.md").is_file():
        raise DogfoodError(f"no skill folder at {source}")
    _check_target(target)
    if target.exists():
        shutil.rmtree(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, ignore=IGNORED)
    return target


def remove(root: Path = ROOT) -> bool:
    """Delete the copy; False when there was none."""
    target = target_dir(root)
    _check_target(target)
    if not target.exists():
        return False
    shutil.rmtree(target)
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dogfood.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("command", choices=["install", "remove"])
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.command == "install":
            target = install(args.root)
            print(f"installed the skill for this repository's sessions: {target}")
            print("start a new Claude Code session here; run install again after a change")
        elif remove(args.root):
            print(f"removed {target_dir(args.root)}")
        else:
            print("no copy to remove")
    except (DogfoodError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
