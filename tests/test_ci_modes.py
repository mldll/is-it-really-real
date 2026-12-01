"""CI modes and the local gate (ADR-0024, docs/dev/WORKFLOW.md, "Checks").

Covers the verify tiers, the environment and main-branch checks of the session-start hook, the
hook that keeps workflow runs with the maintainer, the re-verify tier before a merge, and the
workflow files' triggers. Every test is offline: git runs on throwaway repositories and a fake
`gh` stands in for GitHub.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
DEV = REPO_ROOT / "scripts" / "dev"
HOOKS = REPO_ROOT / ".claude" / "hooks"
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
GIT = shutil.which("git") or "git"
BASH = shutil.which("bash") or "bash"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32", reason="development tooling runs on Linux/WSL2 (docs/dev/DEV-SETUP.md)"
)


def _run(
    script: Path,
    *args: str,
    env: dict[str, str] | None = None,
    stdin: str = "",
    cwd: Path = REPO_ROOT,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - fixed script path, test-controlled arguments
        [BASH, str(script), *args],
        cwd=cwd,
        env=env,
        input=stdin,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        check=False,
    )


def _env(**values: str) -> dict[str, str]:
    """The current environment without the variables these scripts read, plus `values`."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"CLAUDE_CODE_REMOTE", "IRR_REQUIRE_TOOLS", "IRR_VERIFY_DRY_RUN"}
    }
    env.update(values)
    return env


# --- verify.sh tiers ----------------------------------------------------------------------------


def _dry_run(*args: str, **env: str) -> list[str]:
    proc = _run(DEV / "verify.sh", *args, env=_env(IRR_VERIFY_DRY_RUN="1", **env))
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.splitlines()


SCRIPTS = "skills/is-it-really-real/scripts"


def _pytest_lines(lines: list[str]) -> list[str]:
    return [line for line in lines if line.startswith("uv run --frozen pytest")]


def test_full_is_the_default_and_runs_the_whole_suite() -> None:
    for lines in (_dry_run(), _dry_run("--full")):
        assert "tier=full IRR_REQUIRE_TOOLS=" in lines
        assert _pytest_lines(lines) == ["uv run --frozen pytest -q -n auto"]
        assert "uv run --frozen mypy --platform win32 --cache-dir .mypy_cache/win32" in lines
        assert lines[-1] == "verify: all checks passed (full)"
        # The installed-folder tests run the scripts offline: their cache is warmed first.
        warm = [line for line in lines if line.startswith("uv sync --quiet --script ")]
        assert sorted(warm) == sorted(f"uv sync --quiet --script {SCRIPTS}/{p.name}"
                                      for p in (REPO_ROOT / SCRIPTS).glob("*.py"))  # fmt: skip
        assert lines.index(warm[-1]) < lines.index(_pytest_lines(lines)[0])


def test_fast_and_static_do_not_warm_the_script_cache() -> None:
    for tier in ("--fast", "--static"):
        assert not any(line.startswith("uv sync") for line in _dry_run(tier))


def test_fast_excludes_slow_and_still_live_tests() -> None:
    # -m on the command line replaces addopts' `not live`, so both markers must be named.
    lines = _dry_run("--fast")
    assert _pytest_lines(lines) == ["uv run --frozen pytest -q -n auto -m not live and not slow"]


def test_static_runs_only_the_contract_tests_and_every_static_check() -> None:
    lines = _dry_run("--static")
    (pytest_line,) = _pytest_lines(lines)
    files = pytest_line.split()[5:]
    assert files
    assert all(f.startswith("tests/test_") for f in files)
    assert "tests/test_repo_contracts.py" in files
    for check in ("ruff format --check .", "ruff check .", "mypy", "check_inline_deps.py"):
        assert any(check in line for line in lines), check


def test_static_tests_need_no_system_tool() -> None:
    """The static tier runs in CI without installing exiftool or ffmpeg."""
    (pytest_line,) = _pytest_lines(_dry_run("--static"))
    for name in pytest_line.split()[5:]:
        text = (REPO_ROOT / name).read_text(encoding="utf-8")
        assert "@requires_tool(" not in text, name
        assert "need_tool(" not in text, name


@pytest.mark.parametrize("args", [("--bogus",), ("--fast", "--static")])
def test_unknown_or_extra_arguments_are_a_usage_error(args: tuple[str, ...]) -> None:
    proc = _run(DEV / "verify.sh", *args, env=_env(IRR_VERIFY_DRY_RUN="1"))
    assert proc.returncode == 2
    assert "usage: verify.sh" in proc.stderr


def test_a_cloud_session_without_the_variable_requires_tools_anyway() -> None:
    lines = _dry_run(CLAUDE_CODE_REMOTE="true")
    assert "tier=full IRR_REQUIRE_TOOLS=1" in lines
    assert any(line.startswith("NOTE: IRR_REQUIRE_TOOLS is not set") for line in lines)


def test_an_explicit_value_and_local_runs_are_left_alone() -> None:
    assert "tier=full IRR_REQUIRE_TOOLS=0" in _dry_run(
        CLAUDE_CODE_REMOTE="true", IRR_REQUIRE_TOOLS="0"
    )
    local = _dry_run()
    assert "tier=full IRR_REQUIRE_TOOLS=" in local
    assert not any(line.startswith("NOTE:") for line in local)


def test_board_invariants_stay_in_the_fast_tier() -> None:
    """The invariants are the board's core guarantee; ADR-0024 keeps them out of `slow`."""
    text = (REPO_ROOT / "tests" / "test_board_invariants.py").read_text(encoding="utf-8")
    assert "mark.slow" not in text


# --- check_env.sh --------------------------------------------------------------------------------


def _tool_dir(tmp_path: Path, *tools: str) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in tools:
        exe = bin_dir / tool
        exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        exe.chmod(0o755)
    return bin_dir


def test_complete_environment_prints_nothing(tmp_path: Path) -> None:
    path = str(_tool_dir(tmp_path, "exiftool", "ffmpeg"))
    for extra in ({}, {"CLAUDE_CODE_REMOTE": "true", "IRR_REQUIRE_TOOLS": "1"}):
        proc = _run(DEV / "check_env.sh", env=_env(PATH=path, **extra))
        assert (proc.returncode, proc.stdout) == (0, "")


def test_missing_tools_are_named(tmp_path: Path) -> None:
    proc = _run(DEV / "check_env.sh", env=_env(PATH=str(_tool_dir(tmp_path, "ffmpeg"))))
    assert proc.returncode == 0
    assert proc.stdout.startswith("NOTE: system tools not installed: exiftool.")


@pytest.mark.parametrize("value", [None, "0"])
def test_cloud_session_without_require_tools_gets_a_note(tmp_path: Path, value: str | None) -> None:
    extra = {"CLAUDE_CODE_REMOTE": "true"} | ({} if value is None else {"IRR_REQUIRE_TOOLS": value})
    path = str(_tool_dir(tmp_path, "exiftool", "ffmpeg"))
    proc = _run(DEV / "check_env.sh", env=_env(PATH=path, **extra))
    assert proc.returncode == 0
    assert proc.stdout.startswith("NOTE: IRR_REQUIRE_TOOLS is not 1 in this cloud environment")
    assert "DEV-SETUP.md, section 1" in proc.stdout


def test_local_session_without_require_tools_gets_no_note(tmp_path: Path) -> None:
    path = str(_tool_dir(tmp_path, "exiftool", "ffmpeg"))
    proc = _run(DEV / "check_env.sh", env=_env(PATH=path))
    assert proc.stdout == ""


# --- main_check.sh -------------------------------------------------------------------------------


def git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(  # noqa: S603 - fixed executable, test-controlled arguments
        [GIT, *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8"
    )
    return proc.stdout.strip()


def _repo_with_script(tmp_path: Path, script: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts" / "dev").mkdir(parents=True)
    shutil.copy(script, repo / "scripts" / "dev" / script.name)
    git(repo, "init", "--quiet", "--initial-branch=main")
    git(repo, "remote", "add", "origin", "https://github.com/owner/project.git")
    return repo


def _fake_gh(tmp_path: Path, output: str, status: int = 0) -> Path:
    bin_dir = tmp_path / "gh-bin"
    bin_dir.mkdir()
    (bin_dir / "args").write_text("", encoding="utf-8")
    gh = bin_dir / "gh"
    script = (
        f'#!/bin/sh\nprintf "%s\\n" "$@" > "{bin_dir}/args"\n'
        f'cat <<"OUT"\n{output}\nOUT\nexit {status}\n'
    )
    gh.write_text(script, encoding="utf-8")
    gh.chmod(0o755)
    return bin_dir


def _main_check(tmp_path: Path, output: str, status: int = 0) -> tuple[str, Path]:
    repo = _repo_with_script(tmp_path, DEV / "main_check.sh")
    bin_dir = _fake_gh(tmp_path, output, status)
    env = _env(PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    proc = _run(repo / "scripts" / "dev" / "main_check.sh", env=env, cwd=repo)
    assert proc.returncode == 0, proc.stderr
    return proc.stdout, bin_dir


SHA = "0123456789abcdef0123456789abcdef01234567"


def test_failed_checks_on_main_are_named(tmp_path: Path) -> None:
    output = (
        f"verify\tcompleted\tfailure\t{SHA}\n"
        f"test-windows (3.11)\tcompleted\tsuccess\t{SHA}\n"
        f"test-windows (3.14)\tcompleted\ttimed_out\t{SHA}"
    )
    stdout, bin_dir = _main_check(tmp_path, output)
    assert stdout.startswith("NOTE: checks failed on main (0123456): verify, test-windows (3.14).")
    assert "repos/owner/project/commits/main/check-runs" in (bin_dir / "args").read_text(
        encoding="utf-8"
    )


@pytest.mark.parametrize(
    "output",
    [
        f"verify\tcompleted\tsuccess\t{SHA}",
        f"verify\tin_progress\t\t{SHA}",
        f"verify\tcompleted\tskipped\t{SHA}",
        "",
    ],
)
def test_passing_running_skipped_or_no_checks_print_nothing(tmp_path: Path, output: str) -> None:
    assert _main_check(tmp_path, output)[0] == ""


def test_an_unreachable_github_prints_nothing(tmp_path: Path) -> None:
    assert _main_check(tmp_path, "error", status=1)[0] == ""


# --- guard-workflow-runs.sh ----------------------------------------------------------------------


def _guard(tool_name: str, tool_input: dict[str, object]) -> subprocess.CompletedProcess[str]:
    payload = json.dumps({"tool_name": tool_name, "tool_input": tool_input})
    return _run(HOOKS / "guard-workflow-runs.sh", stdin=payload, env=_env())


@pytest.mark.parametrize(
    "command",
    [
        "gh workflow run windows.yml --ref main",
        "gh  workflow enable ci.yml",
        "gh run rerun 123",
        "gh -R o/r workflow run windows.yml",
        "gh --repo o/r run rerun 5",
        "gh --repo=o/r variable set CI_MODE --body public",
        "gh api repos/o/r/actions/jobs/99/rerun -X POST",
        "gh variable set CI_MODE --body public",
        "gh api -X POST repos/o/r/actions/workflows/windows.yml/dispatches -f ref=main",
        "gh api --method POST repos/o/r/actions/runs/42/rerun",
        "gh api -X PUT repos/o/r/actions/workflows/ci.yml/enable",
        "gh api repos/o/r/actions/variables/CI_MODE -X PATCH -f value=public",
        "curl -X POST https://api.github.com/repos/o/r/actions/workflows/7/dispatches",
    ],
)
def test_workflow_runs_and_actions_variables_are_blocked(command: str) -> None:
    proc = _guard("Bash", {"command": command})
    assert proc.returncode == 2
    assert "only the maintainer" in proc.stderr


@pytest.mark.parametrize(
    "tool_name",
    [
        "mcp__github__actions_run_trigger",
        "mcp__github__run_workflow",
        "mcp__github__rerun_workflow_run",
        "mcp__github__rerun_failed_jobs",
    ],
)
def test_github_mcp_tools_that_run_workflows_are_blocked(tool_name: str) -> None:
    proc = _guard(tool_name, {"method": "run_workflow", "workflow_id": "windows.yml"})
    assert proc.returncode == 2


@pytest.mark.parametrize(
    ("tool_name", "tool_input"),
    [
        ("Bash", {"command": "gh api repos/o/r/commits/abc/check-runs --jq '.check_runs[]'"}),
        ("Bash", {"command": "gh api repos/o/r/pulls -f title=x -f head=b -f base=main"}),
        ("Bash", {"command": "gh api repos/o/r/actions/runs?per_page=5"}),
        ("Bash", {"command": "bash scripts/dev/verify.sh --static"}),
        ("mcp__github__get_workflow_run", {"run_id": 1}),
    ],
)
def test_reading_runs_and_other_commands_pass(
    tool_name: str, tool_input: dict[str, object]
) -> None:
    proc = _guard(tool_name, tool_input)
    assert (proc.returncode, proc.stdout, proc.stderr) == (0, "", "")


def test_settings_register_the_guard_and_deny_workflow_commands() -> None:
    settings = json.loads((REPO_ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    pre = settings["hooks"]["PreToolUse"]
    guards = [
        entry
        for entry in pre
        if any("guard-workflow-runs.sh" in h["command"] for h in entry["hooks"])
    ]
    assert len(guards) == 1
    matcher = re.compile(guards[0]["matcher"])
    assert matcher.fullmatch("Bash")
    assert matcher.fullmatch("mcp__github__actions_run_trigger")
    deny = settings["permissions"]["deny"]
    assert "Bash(gh workflow run:*)" in deny
    assert "Bash(gh run rerun:*)" in deny
    allow = settings["permissions"]["allow"]
    assert "Bash(bash scripts/dev/verify.sh:*)" in allow


# --- reverify_tier.sh ----------------------------------------------------------------------------


def _commit(repo: Path, files: dict[str, str], message: str) -> None:
    for name, text in files.items():
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    git(repo, "add", ".")
    git(repo, "commit", "--quiet", "-m", message)


@pytest.fixture
def branched(tmp_path: Path) -> Path:
    """A repository with `main` and a task branch `task` checked out, both at the same commit."""
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "--quiet", "--initial-branch=main")
    git(repo, "config", "user.name", "t")
    git(repo, "config", "user.email", "t@example.invalid")
    _commit(repo, {"docs/dev/PLAN.md": "plan\n", "skills/a.py": "A = 1\n"}, "init")
    git(repo, "switch", "--quiet", "-c", "task")
    return repo


def _tier(repo: Path, *args: str) -> str:
    proc = _run(DEV / "reverify_tier.sh", *args, cwd=repo, env=_env())
    assert proc.returncode == 0, proc.stderr
    return proc.stdout.strip()


def _on_main(repo: Path, files: dict[str, str]) -> None:
    git(repo, "switch", "--quiet", "main")
    _commit(repo, files, "main moves")
    git(repo, "switch", "--quiet", "task")


def test_main_not_moved_needs_nothing(branched: Path) -> None:
    _commit(branched, {"skills/a.py": "A = 2\n"}, "task work")
    assert _tier(branched, "main") == "none"


def test_two_code_changes_meeting_need_the_full_suite(branched: Path) -> None:
    _commit(branched, {"skills/a.py": "A = 2\n", "docs/dev/PLAN.md": "ticked\n"}, "task work")
    _on_main(branched, {"tests/test_b.py": "B = 1\n"})
    assert _tier(branched, "main") == "full"


@pytest.mark.parametrize(
    ("ours", "theirs"),
    [
        ({"docs/decisions/0099-x.md": "adr\n"}, {"skills/b.py": "B = 1\n"}),
        ({"skills/a.py": "A = 2\n"}, {"docs/dev/PLAN.md": "ticked elsewhere\n"}),
    ],
)
def test_a_docs_only_side_needs_only_the_static_tier(
    branched: Path, ours: dict[str, str], theirs: dict[str, str]
) -> None:
    _commit(branched, ours, "task work")
    _on_main(branched, theirs)
    assert _tier(branched, "main") == "static"


def test_a_main_already_merged_into_the_branch_counts_from_the_merge(branched: Path) -> None:
    _commit(branched, {"skills/a.py": "A = 2\n"}, "task work")
    _on_main(branched, {"skills/b.py": "B = 1\n"})
    git(branched, "merge", "--quiet", "--no-edit", "main")
    assert _tier(branched, "main") == "none"
    _on_main(branched, {"docs/dev/PLAN.md": "ticked\n"})
    assert _tier(branched, "main") == "static"


def test_unknown_ref_and_extra_arguments_fail(branched: Path) -> None:
    assert _run(DEV / "reverify_tier.sh", "nope", cwd=branched, env=_env()).returncode == 1
    assert _run(DEV / "reverify_tier.sh", "a", "b", cwd=branched, env=_env()).returncode == 2


# --- workflow triggers ---------------------------------------------------------------------------


def _on_block(text: str) -> str:
    match = re.search(r"^on:\n((?:[ \t]+.*\n|\n)+)", text, re.MULTILINE)
    assert match, "workflow has no `on:` block"
    return match.group(1)


def test_ci_skips_pull_requests_unless_the_mode_is_public() -> None:
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    triggers = set(re.findall(r"^  (\w+):", _on_block(text), re.MULTILINE))
    assert triggers == {"push", "pull_request", "workflow_dispatch"}
    assert re.search(
        r"^\s+if: github\.event_name != 'pull_request' \|\| vars\.CI_MODE == 'public'$",
        text,
        re.MULTILINE,
    )
    options = re.search(r"options:\s*\[([^\]]*)\]", text)
    assert options
    assert {o.strip() for o in options.group(1).split(",")} == {
        "full",
        "fast",
        "static",
    }
    assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in text
    assert 'bash scripts/dev/verify.sh "--$TIER"' in text


def test_ci_tier_follows_the_event_and_the_mode() -> None:
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    script = re.search(r"- name: Tier\n(?:.*\n)*?\s+run: \|\n((?:\s{10}.*\n)+)", text)
    assert script, "ci.yml needs a `Tier` step with a run block"
    body = "\n".join(line[10:] for line in script.group(1).splitlines())

    def tier(event: str, mode: str, given: str = "") -> str:
        out = subprocess.run(  # noqa: S603 - fixed executable, the workflow's own script
            [BASH, "-c", body],
            env=_env(EVENT=event, CI_MODE=mode, INPUT_TIER=given, GITHUB_OUTPUT="/dev/stdout"),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        ).stdout
        found = re.search(r"^tier=(\w+)$", out, re.MULTILINE)
        assert found, out
        return found.group(1)

    assert tier("push", "") == "static"
    assert tier("push", "private") == "static"
    assert tier("push", "public") == "fast"
    assert tier("pull_request", "public") == "fast"
    assert tier("workflow_dispatch", "private", "full") == "full"
    assert tier("workflow_dispatch", "public", "static") == "static"


def test_system_tools_are_installed_only_for_test_tiers() -> None:
    text = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    steps = re.split(r"^      - ", text, flags=re.MULTILINE)
    tool_steps = [
        s for s in steps if re.match(r"name: (Restore|Download|Save|Install) system tools", s)
    ]
    assert len(tool_steps) == 4
    for step in tool_steps:
        assert "steps.tier.outputs.tier != 'static'" in step, step.splitlines()[0]


def test_windows_runs_only_when_the_maintainer_starts_it() -> None:
    text = (WORKFLOWS / "windows.yml").read_text(encoding="utf-8")
    assert set(re.findall(r"^  (\w+):", _on_block(text), re.MULTILINE)) == {"workflow_dispatch"}
