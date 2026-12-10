"""Tests for scripts/dev/claim.sh: claims and selection of published tasks (docs/dev/WORKFLOW.md).

Each test runs the script in a throwaway clone whose `origin` is a local bare repository, so no
network is used. A fake `gh` on PATH stands in for the GitHub login.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
CLAIM = REPO_ROOT / "scripts" / "dev" / "claim.sh"
GIT = shutil.which("git") or "git"
BASH = shutil.which("bash") or "bash"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="development tooling runs on Linux/WSL2 (docs/dev/DEV-SETUP.md)"
)

# Published specs on `origin/main`: what `take` accepts and `next` selects (decided in M7-12:
# published specs are the public task list; done means a `done` spec or a closed milestone).
SPECS = {
    "M7-01": ("done", "none"),
    "M7-02": ("ready", "M7-01"),
    "M7-03": ("ready", "M7-02"),
    "M7-04": ("outline", "none"),
    "M7-05": ("ready (starts when M6-01 is merged)", "M6-01 (a closed milestone)"),
    "M7-06": ("ready", "M7-01, M7-50 (never published)"),
    "M7-07": ("done", "none"),
    "M10-01": ("ready", "M7-01,\n  M6-02 (wrapped onto a second line)"),
}
VALIDATION = """\
# Real-data validation

## Results by milestone

### M6 Agent integration (closed 2026-11-30)

Text.
"""


def spec_text(task_id: str, status: str, depends: str, filler: str = "") -> str:
    return (
        f"# {task_id}: Task {task_id}\n\n- Status: {status}\n- Tags: none\n"
        f"- Depends on: {depends}\n- Read first: nothing\n\n## Goal\n\nText.\n{filler}"
    )


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(  # noqa: S603 - fixed executable, test-controlled arguments
        [GIT, *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return proc.stdout.strip()


def clone(origin: Path, dest: Path, user: str) -> Path:
    git(origin.parent, "clone", "--quiet", str(origin), str(dest))
    git(dest, "config", "user.name", user)
    git(dest, "config", "user.email", f"{user}@example.invalid")
    return dest


def seed_origin(tmp_path: Path, specs: dict[str, tuple[str, str]], filler: str = "") -> Path:
    """A bare `origin` whose main holds published specs, VALIDATION.md and a copy of claim.sh."""
    bare = tmp_path / "owner" / "repo.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
    seed = clone(bare, tmp_path / "seed", "seed")
    tasks = seed / "docs" / "dev" / "tasks"
    tasks.mkdir(parents=True)
    for task_id, (status, depends) in specs.items():
        text = spec_text(task_id, status, depends, filler)
        (tasks / f"{task_id}-task.md").write_text(text, encoding="utf-8")
    (tasks / "README.md").write_text("# Task specs\n", encoding="utf-8")
    (seed / "docs" / "VALIDATION.md").write_text(VALIDATION, encoding="utf-8")
    (seed / "scripts" / "dev").mkdir(parents=True)
    shutil.copy(CLAIM, seed / "scripts" / "dev" / "claim.sh")
    git(seed, "add", ".")
    git(seed, "commit", "--quiet", "-m", "init")
    git(seed, "push", "--quiet", "origin", "HEAD:main")
    return bare


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    return seed_origin(tmp_path, SPECS)


def run(repo: Path, *args: str, login: str | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    fake_bin = repo.parent / f"bin-{repo.name}"
    fake_bin.mkdir(exist_ok=True)
    gh = fake_bin / "gh"
    gh.write_text(
        "#!/usr/bin/env bash\n" + (f"echo {login}\n" if login else "exit 1\n"), encoding="utf-8"
    )
    gh.chmod(0o755)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"
    return subprocess.run(  # noqa: S603 - fixed script path
        [BASH, "scripts/dev/claim.sh", *args],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def test_take_creates_the_claim_branch_and_list_shows_it(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    proc = run(a, "take", "M7-02")
    assert proc.returncode == 0, proc.stderr
    assert git(a, "branch", "--show-current") == "task/M7-02"
    assert git(a, "log", "-1", "--format=%s") == "chore: claim M7-02"
    assert run(a, "list").stdout.split() == ["M7-02"]


def test_a_claimed_task_cannot_be_taken_again(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    b = clone(origin, tmp_path / "b", "session-b")
    assert run(a, "take", "M7-02").returncode == 0
    proc = run(b, "take", "M7-02")
    assert proc.returncode == 3
    assert "already claimed" in proc.stderr
    assert run(b, "take", "M7-05").returncode == 0
    assert run(b, "list").stdout.split() == ["M7-02", "M7-05"]


def test_losing_the_push_race_reports_claimed(origin: Path, tmp_path: Path) -> None:
    """Both sessions passed the existence check; the second push must be refused."""
    a = clone(origin, tmp_path / "a", "session-a")
    b = clone(origin, tmp_path / "b", "session-b")
    git(a, "switch", "--quiet", "-c", "task/M7-02", "origin/main")
    git(a, "commit", "--quiet", "--allow-empty", "-m", "chore: claim M7-02")
    # b checks first (branch absent), then a pushes, then b pushes its own claim commit.
    git(b, "fetch", "--quiet", "origin", "main")
    git(b, "switch", "--quiet", "-c", "task/M7-02", "origin/main")
    git(b, "commit", "--quiet", "--allow-empty", "-m", "chore: claim M7-02")
    git(a, "push", "--quiet", "origin", "HEAD:refs/heads/task/M7-02")
    push = subprocess.run(  # noqa: S603 - fixed executable, test-controlled arguments
        [GIT, "push", "--quiet", "origin", "HEAD:refs/heads/task/M7-02"],
        cwd=b,
        capture_output=True,
    )
    assert push.returncode != 0, "git must refuse a second claim commit on the same branch"


def test_only_ready_published_specs_can_be_taken(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    for task_id in ("M7-01", "M7-04", "M9-01"):  # done, outline, not published
        proc = run(a, "take", task_id)
        assert proc.returncode == 2, (task_id, proc.stderr)
        assert "not a published, ready task" in proc.stderr
    assert run(a, "take", "M7-0").returncode == 2  # not an ID
    assert run(a, "take", "M7").returncode == 2
    assert run(a, "list").stdout == ""
    assert run(a, "take", "M7-05").returncode == 0  # a status with a note after it


def test_release_frees_the_task(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    b = clone(origin, tmp_path / "b", "session-b")
    assert run(a, "take", "M7-02").returncode == 0
    assert run(a, "release", "M7-02").returncode == 0
    assert run(a, "list").stdout == ""
    assert run(b, "take", "M7-02").returncode == 0
    assert run(a, "release", "M7-05").returncode == 2  # not claimed


def test_next_selects_the_first_ready_unclaimed_spec_whose_dependencies_are_done(
    origin: Path, tmp_path: Path
) -> None:
    """M7-02 (its dependency done) first; M7-03 waits for M7-02; M7-04 is an outline; M7-05
    depends on a task of a closed milestone; M7-06 on one never published; M10-01 sorts after M7."""
    a = clone(origin, tmp_path / "a", "session-a")
    proc = run(a, "next")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "M7-02: Task M7-02"
    assert run(a, "take", "M7-02").returncode == 0
    assert run(a, "next").stdout.strip() == "M7-05: Task M7-05"
    assert run(a, "take", "M7-05").returncode == 0
    assert run(a, "next").stdout.strip() == "M10-01: Task M10-01"
    assert run(a, "take", "M10-01").returncode == 0
    proc = run(a, "next")
    assert proc.returncode == 0
    assert proc.stdout == ""


def test_next_reads_a_dependency_wrapped_onto_a_second_line(tmp_path: Path) -> None:
    specs = {"M7-01": ("ready", "none"), "M7-02": ("ready", "M6-01,\n  M7-01")}
    a = clone(seed_origin(tmp_path, specs), tmp_path / "a", "session-a")
    assert run(a, "take", "M7-01").returncode == 0
    assert run(a, "next").stdout == ""  # M7-02 waits for M7-01 on its second line


def test_role_compares_the_github_login_with_the_repository_owner(
    origin: Path, tmp_path: Path
) -> None:
    a = clone(origin, tmp_path / "a", "session-a")  # origin path ends in owner/repo.git
    assert run(a, "role", login="owner").stdout.strip() == "maintainer"
    assert run(a, "role", login="Owner").stdout.strip() == "maintainer"
    assert run(a, "role", login="contributor").stdout.strip() == "contributor"
    assert run(a, "role", login=None).stdout.strip() == "contributor"  # gh unavailable


def test_usage_errors_exit_2(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    assert run(a).returncode == 2
    assert run(a, "take").returncode == 2
    assert run(a, "next", "M7-02").returncode == 2
    assert run(a, "frobnicate").returncode == 2


def test_a_long_spec_can_be_taken_and_selected(tmp_path: Path) -> None:
    """`grep -q` stops reading at the first match; under `set -o pipefail` the `git show`
    writing the rest of a long file then dies of SIGPIPE (141), and `take` reported the task
    as missing (found when claiming M3-20 with a 43 KB plan)."""
    filler = "".join(f"- a long line of the spec, number {n}\n" for n in range(20000))
    a = clone(seed_origin(tmp_path, {"M7-01": ("ready", "none")}, filler), tmp_path / "a", "s-a")
    assert run(a, "next").stdout.strip() == "M7-01: Task M7-01"
    proc = run(a, "take", "M7-01")
    assert proc.returncode == 0, proc.stderr
    assert git(a, "branch", "--show-current") == "task/M7-01"
