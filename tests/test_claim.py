"""Tests for scripts/dev/claim.sh: task claims for parallel sessions (docs/dev/WORKFLOW.md).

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

PLAN = """\
# Plan

- [x] M2-07 Gate predicates
- [ ] M2-08 [MAINTAINER] Validate intake
- [ ] M3-01 `revsearch.py` manual mode
- [ ] M3-02 `fetch.py` safe page fetching
"""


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


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    """A bare `origin` whose main holds PLAN.md and a copy of claim.sh."""
    bare = tmp_path / "owner" / "repo.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
    seed = clone(bare, tmp_path / "seed", "seed")
    (seed / "docs" / "dev").mkdir(parents=True)
    (seed / "docs" / "dev" / "PLAN.md").write_text(PLAN, encoding="utf-8")
    (seed / "scripts" / "dev").mkdir(parents=True)
    shutil.copy(CLAIM, seed / "scripts" / "dev" / "claim.sh")
    git(seed, "add", ".")
    git(seed, "commit", "--quiet", "-m", "init")
    git(seed, "push", "--quiet", "origin", "HEAD:main")
    return bare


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
    proc = run(a, "take", "M3-01")
    assert proc.returncode == 0, proc.stderr
    assert git(a, "branch", "--show-current") == "task/M3-01"
    assert git(a, "log", "-1", "--format=%s") == "chore: claim M3-01"
    assert run(a, "list").stdout.split() == ["M3-01"]


def test_a_claimed_task_cannot_be_taken_again(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    b = clone(origin, tmp_path / "b", "session-b")
    assert run(a, "take", "M3-01").returncode == 0
    proc = run(b, "take", "M3-01")
    assert proc.returncode == 3
    assert "already claimed" in proc.stderr
    assert run(b, "take", "M3-02").returncode == 0
    assert run(b, "list").stdout.split() == ["M3-01", "M3-02"]


def test_losing_the_push_race_reports_claimed(origin: Path, tmp_path: Path) -> None:
    """Both sessions passed the existence check; the second push must be refused."""
    a = clone(origin, tmp_path / "a", "session-a")
    b = clone(origin, tmp_path / "b", "session-b")
    git(a, "switch", "--quiet", "-c", "task/M3-01", "origin/main")
    git(a, "commit", "--quiet", "--allow-empty", "-m", "chore: claim M3-01")
    # b checks first (branch absent), then a pushes, then b pushes its own claim commit.
    git(b, "fetch", "--quiet", "origin", "main")
    git(b, "switch", "--quiet", "-c", "task/M3-01", "origin/main")
    git(b, "commit", "--quiet", "--allow-empty", "-m", "chore: claim M3-01")
    git(a, "push", "--quiet", "origin", "HEAD:refs/heads/task/M3-01")
    push = subprocess.run(  # noqa: S603 - fixed executable, test-controlled arguments
        [GIT, "push", "--quiet", "origin", "HEAD:refs/heads/task/M3-01"],
        cwd=b,
        capture_output=True,
    )
    assert push.returncode != 0, "git must refuse a second claim commit on the same branch"


def test_only_unchecked_plan_tasks_can_be_taken(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    assert run(a, "take", "M2-07").returncode == 2  # ticked
    assert run(a, "take", "M9-01").returncode == 2  # not in the plan
    assert run(a, "take", "M3-0").returncode == 2  # not an ID
    assert run(a, "take", "M3").returncode == 2
    assert run(a, "list").stdout == ""


def test_release_frees_the_task(origin: Path, tmp_path: Path) -> None:
    a = clone(origin, tmp_path / "a", "session-a")
    b = clone(origin, tmp_path / "b", "session-b")
    assert run(a, "take", "M3-01").returncode == 0
    assert run(a, "release", "M3-01").returncode == 0
    assert run(a, "list").stdout == ""
    assert run(b, "take", "M3-01").returncode == 0
    assert run(a, "release", "M3-02").returncode == 2  # not claimed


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
    assert run(a, "frobnicate").returncode == 2


def test_a_task_near_the_top_of_a_long_plan_can_be_taken(tmp_path: Path) -> None:
    """`grep -q` stops reading at the first match; under `set -o pipefail` the `git show`
    writing the rest of a long PLAN.md then dies of SIGPIPE (141), and `take` reported the task
    as missing (found when claiming M3-20 with a 43 KB plan)."""
    bare = tmp_path / "owner" / "repo.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(bare))
    seed = clone(bare, tmp_path / "seed", "seed")
    (seed / "docs" / "dev").mkdir(parents=True)
    filler = "".join(
        f"- [x] M9-{n % 100:02d} done task with a long title {n}\n" for n in range(20000)
    )
    (seed / "docs" / "dev" / "PLAN.md").write_text(PLAN + filler, encoding="utf-8")
    (seed / "scripts" / "dev").mkdir(parents=True)
    shutil.copy(CLAIM, seed / "scripts" / "dev" / "claim.sh")
    git(seed, "add", ".")
    git(seed, "commit", "--quiet", "-m", "init")
    git(seed, "push", "--quiet", "origin", "HEAD:main")
    a = clone(bare, tmp_path / "a", "session-a")
    proc = run(a, "take", "M3-01")
    assert proc.returncode == 0, proc.stderr
    assert git(a, "branch", "--show-current") == "task/M3-01"
