"""Repository-level contracts that must hold from the first commit onwards.

These tests protect structure that agents and installers rely on:
- the product skill's SKILL.md frontmatter (Agent Skills spec limits),
- the development skills and subagents under .claude/,
- the shared package version,
- the published task specs, the document lifecycle (docs/dev/WORKFLOW.md), internal references in
  docs, and that no file names a document moved to the maintainer's planning (M7-13),
- the CI workflows' pinned images and actions, and the system tool rule (ADR-0010).
"""

import ast
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "is-it-really-real"

NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def read_frontmatter(path: Path) -> dict[str, str]:
    """Parse the simple `key: value` YAML frontmatter used by SKILL.md and agent files."""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} must start with YAML frontmatter"
    block = text.split("---\n", 2)[1]
    fields: dict[str, str] = {}
    for line in block.splitlines():
        if not line.strip() or line.startswith((" ", "\t", "#", "-")):
            continue
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip().strip('"')
    return fields


def test_tldextract_is_pinned_exactly_everywhere() -> None:
    """Its bundled suffix list decides the origin keys stored in board.json (origin.py): every
    declaration pins the same exact version, and that version is the one installed."""
    import tldextract

    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    pins = re.findall(r'"tldextract([^"]*)"', pyproject)
    for script in sorted((SKILL_DIR / "scripts").glob("*.py")):
        header = script.read_text(encoding="utf-8").split("# ///", 2)[1]
        pins += re.findall(r'"tldextract([^"]*)"', header)
    assert pins, "tldextract must be declared"
    assert all(re.fullmatch(r"==\d+(\.\d+)*", pin) for pin in pins), pins
    assert len(set(pins)) == 1, f"tldextract pins differ: {pins}"
    assert tldextract.__version__ == pins[0].removeprefix("==")


def test_irr_common_importable_with_version() -> None:
    import irr_common

    assert re.fullmatch(r"\d+\.\d+\.\d+", irr_common.__version__)


def test_product_skill_frontmatter_follows_agent_skills_spec() -> None:
    fields = read_frontmatter(SKILL_DIR / "SKILL.md")
    assert fields["name"] == SKILL_DIR.name
    assert NAME_RE.fullmatch(fields["name"])
    assert len(fields["name"]) <= 64
    assert 0 < len(fields["description"]) <= 1024


@pytest.mark.parametrize(
    "skill_md", sorted((REPO_ROOT / ".claude" / "skills").glob("*/SKILL.md")), ids=str
)
def test_dev_skills_have_name_and_description(skill_md: Path) -> None:
    fields = read_frontmatter(skill_md)
    assert fields["name"] == skill_md.parent.name
    assert fields["description"]


@pytest.mark.parametrize(
    "agent_md", sorted((REPO_ROOT / ".claude" / "agents").glob("*.md")), ids=str
)
def test_subagents_have_name_and_description(agent_md: Path) -> None:
    fields = read_frontmatter(agent_md)
    assert fields["name"] == agent_md.stem
    assert fields["description"]


TASKS_DIR = REPO_ROOT / "docs" / "dev" / "tasks"
WORKING_DIRS = (TASKS_DIR, REPO_ROOT / "docs" / "dev" / "validation")
SPEC_STATUSES = {"ready", "in-progress", "blocked", "awaiting-maintainer", "done"}


def test_published_specs_have_a_known_status_and_a_unique_id() -> None:
    """The published specs are the task list (`scripts/dev/claim.sh` reads them on origin/main)."""
    ids: list[str] = []
    for spec in sorted(TASKS_DIR.glob("M*-*.md")):
        match = re.match(r"(M\d+-\d{2})-", spec.name)
        assert match, f"spec file name must start with a task ID: {spec.name}"
        ids.append(match.group(1))
        text = spec.read_text(encoding="utf-8")
        assert text.startswith(f"# {match.group(1)}: "), (
            f"{spec.name}: first line '# <ID>: <title>'"
        )
        status = re.search(r"^- Status: (\S+)", text, flags=re.MULTILINE)
        assert status, f"{spec.name} has no '- Status:' line"
        assert status.group(1) in SPEC_STATUSES, f"{spec.name}: unknown status {status.group(1)}"
    assert len(ids) == len(set(ids)), f"duplicate task IDs: {sorted(ids)}"


def _closed_milestones() -> list[str]:
    """Milestones `docs/VALIDATION.md` lists as closed, as `claim.sh next` reads them."""
    text = (REPO_ROOT / "docs" / "VALIDATION.md").read_text(encoding="utf-8")
    return re.findall(r"^### (M\d+) .*\(closed \d{4}-\d{2}-\d{2}\)", text, flags=re.MULTILINE)


def test_closed_milestones_have_no_working_documents() -> None:
    """After a milestone's close, its specs and runbooks must be gone (harvested)."""
    closed = _closed_milestones()
    assert "M6" in closed, closed
    leftovers = [
        str(path.relative_to(REPO_ROOT))
        for milestone in closed
        for directory in WORKING_DIRS
        for path in directory.glob(f"{milestone}-*.md")
    ]
    assert not leftovers, f"closed milestones still have working documents: {leftovers}"


# Documents moved to the maintainer's private planning in M7-13: no tracked file names them, except
# an archive reference (`git show <commit>:<path>`), the working documents of the current milestone
# (which name them until its close deletes them), and this file.
# Bare names too: "update PLAN.md" names the plan as much as its path does.
MOVED_PATHS = (
    "PLAN.md",
    "IDEAS.md",
    "docs/dev/validation/README.md",
    "close-milestone",
)
_ARCHIVE_REF_RE = re.compile(r"git show [0-9a-f]{7,40}:\S+")


def _tracked_text_files() -> list[Path]:
    proc = subprocess.run(  # noqa: S603 - fixed executable and arguments
        [shutil.which("git") or "git", "ls-files", "-z"],
        cwd=REPO_ROOT,
        check=True,
        capture_output=True,
    )
    files = [REPO_ROOT / name for name in proc.stdout.decode("utf-8").split("\0") if name]
    skipped = (*WORKING_DIRS,)
    return [
        f
        for f in files
        if f.suffix in {".md", ".py", ".sh", ".json", ".yml", ".toml", ".txt", ""}
        and f.is_file()
        and f != Path(__file__).resolve()
        and not any(d in f.parents for d in skipped)
    ]


def test_no_file_names_a_document_moved_to_the_planning_repository() -> None:
    found: list[str] = []
    for path in _tracked_text_files():
        text = _ARCHIVE_REF_RE.sub("", path.read_text(encoding="utf-8", errors="replace")).lower()
        found += [
            f"{path.relative_to(REPO_ROOT).as_posix()}: {moved}"
            for moved in MOVED_PATHS
            if moved.lower() in text
        ]
    assert not found, f"files name moved documents: {found}"


def test_sessions_select_published_tasks_through_claim_next() -> None:
    """The hook and `/next-task` select with `claim.sh next`, not from a plan file (M7-13)."""
    for path in (
        REPO_ROOT / ".claude" / "hooks" / "session-start.sh",
        REPO_ROOT / ".claude" / "skills" / "next-task" / "SKILL.md",
    ):
        assert "claim.sh next" in path.read_text(encoding="utf-8"), path.name


def test_the_moved_path_check_finds_a_mention_and_spares_an_archive_reference() -> None:
    mention = "parked in Docs/dev/IDEAS.md I-001"
    archived = "see `git show 54f5813:docs/dev/IDEAS.md`"
    assert "docs/dev/ideas.md" in _ARCHIVE_REF_RE.sub("", mention).lower()
    assert "docs/dev/ideas.md" not in _ARCHIVE_REF_RE.sub("", archived).lower()


# Documentation paths mentioned in docs, e.g. `docs/TESTING.md` or [x](../decisions/0005-x.md).
# Only docs/ and .claude/ paths are checked: code paths in docs may name planned files.
_BACKTICK_PATH_RE = re.compile(r"`((?:docs|\.claude)/[A-Za-z0-9_./-]+\.md)`")
_LINK_RE = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")


def _documentation_files() -> list[Path]:
    files = [
        *REPO_ROOT.glob("*.md"),
        *REPO_ROOT.glob("docs/**/*.md"),
        *REPO_ROOT.glob(".claude/**/*.md"),
        *REPO_ROOT.glob("skills/**/*.md"),
        *REPO_ROOT.glob("cases/**/*.md"),
    ]
    # Working documents may refer to each other and to files they plan to create; the
    # git-ignored copy of the skill for dogfooding sessions (scripts/dev/dogfood.py, M6-04) is
    # not a document of the repository.
    skipped = (*WORKING_DIRS, REPO_ROOT / ".claude" / "skills" / "is-it-really-real")
    return sorted(f for f in files if not any(d in f.parents for d in skipped))


@pytest.mark.parametrize("doc", _documentation_files(), ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_documentation_references_existing_files(doc: Path) -> None:
    """Durable and process docs must not point at deleted specs, runbooks or renamed files."""
    text = doc.read_text(encoding="utf-8")
    missing: list[str] = []
    for match in _BACKTICK_PATH_RE.finditer(text):
        ref = match.group(1)
        if not (REPO_ROOT / ref).exists():
            missing.append(ref)
    # A fenced code block shows Markdown as text (e.g. a rendered report): its links lead nowhere.
    prose = re.sub(r"^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", "", text, flags=re.MULTILINE | re.DOTALL)
    for match in _LINK_RE.finditer(prose):
        target = match.group(1)
        if "://" in target or target.startswith("mailto:"):
            continue
        if not (doc.parent / target).exists():
            missing.append(target)
    assert not missing, f"{doc.relative_to(REPO_ROOT)} references missing files: {missing}"


# --- CI system tools (ADR-0010, task M2-09) ---------------------------------------------------

SYSTEM_TOOLS = {"exiftool", "ffmpeg", "ffprobe"}
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
# A moving major tag where the action publishes one; setup-uv publishes only full versions.
EXPECTED_ACTIONS = {
    "actions/checkout": "v7",
    "astral-sh/setup-uv": "v10.3.2",
    "actions/cache/restore": "v6",
    "actions/cache/save": "v6",
}
_USES_RE = re.compile(r"^\s*(?:-\s+)?uses:\s*([\w./-]+)@(\S+)", re.MULTILINE)


def _which_tool_calls(path: Path) -> list[str]:
    """`shutil.which("<system tool>")` calls in a Python file, as `line: tool`."""
    found: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        arg = node.args[0]
        if name == "which" and isinstance(arg, ast.Constant) and arg.value in SYSTEM_TOOLS:
            found.append(f"{node.lineno}: {arg.value}")
    return found


def test_tests_check_system_tools_only_through_the_conftest_helper() -> None:
    """A test that looks a tool up itself would skip in CI instead of failing (ADR-0010), so only
    the helper in conftest.py and the fixture generator (which degrades without ffmpeg and is
    tested both ways) may call `shutil.which` for exiftool, ffmpeg or ffprobe."""
    tests_dir = REPO_ROOT / "tests"
    allowed = {tests_dir / "conftest.py", tests_dir / "fixtures" / "make_fixtures.py"}
    offenders = {
        str(path.relative_to(REPO_ROOT)): calls
        for path in sorted(tests_dir.rglob("*.py"))
        if path not in allowed and (calls := _which_tool_calls(path))
    }
    assert not offenders, f"use requires_tool/need_tool from tests/conftest.py: {offenders}"


def test_which_tool_call_detection_finds_direct_and_imported_calls(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "import shutil\nfrom shutil import which\n"
        'a = shutil.which("ffprobe")\nb = which("exiftool")\nc = shutil.which("git")\n',
        encoding="utf-8",
    )
    assert _which_tool_calls(sample) == ["3: ffprobe", "4: exiftool"]


# ADR-0011 decision 1: outputs are written through RunDir.write_output, which records them in
# the output ledger. Only these files may call write_envelope: its definition, write_output, and
# the board store (board.json is not an output to cite).
WRITE_ENVELOPE_ALLOWED = {
    "scripts/irr_common/envelope.py",
    "scripts/irr_common/rundir.py",
    "scripts/irr_common/board_store.py",
}


def _calls_named(path: Path, name: str) -> list[int]:
    """Lines that refer to `name`: calls, bare or attribute references (`f = m.name`), imports."""
    lines: set[int] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if (
            (isinstance(node, ast.Name) and node.id == name)
            or (isinstance(node, ast.Attribute) and node.attr == name)
            or (isinstance(node, ast.ImportFrom) and any(a.name == name for a in node.names))
        ):
            lines.add(node.lineno)
    return sorted(lines)


def test_skill_outputs_are_written_through_the_output_ledger() -> None:
    offenders = {
        rel: lines
        for path in sorted(SKILL_DIR.rglob("*.py"))
        if (rel := path.relative_to(SKILL_DIR).as_posix()) not in WRITE_ENVELOPE_ALLOWED
        and (lines := _calls_named(path, "write_envelope"))
    }
    assert not offenders, f"write outputs with RunDir.write_output: {offenders}"
    for rel in sorted(WRITE_ENVELOPE_ALLOWED - {"scripts/irr_common/envelope.py"}):
        assert _calls_named(SKILL_DIR / rel, "write_envelope"), f"stale allowlist entry: {rel}"


def test_write_envelope_call_detection_finds_calls_and_imports(tmp_path: Path) -> None:
    sample = tmp_path / "sample.py"
    sample.write_text(
        "from irr_common.envelope import write_envelope\nfrom irr_common import envelope\n"
        "write_envelope(p, e)\nenvelope.write_envelope(p, e)\nwrite_output(p, e)\n"
        "w = envelope.write_envelope\n",
        encoding="utf-8",
    )
    assert _calls_named(sample, "write_envelope") == [1, 3, 4, 6]


@pytest.mark.parametrize(
    ("workflow", "image"), [("ci.yml", "ubuntu-24.04"), ("windows.yml", "windows-2025")]
)
def test_workflows_pin_images_and_node24_actions_and_require_tools(
    workflow: str, image: str
) -> None:
    text = (WORKFLOWS / workflow).read_text(encoding="utf-8")
    runs_on = re.findall(r"^\s*runs-on:\s*(\S+)", text, re.MULTILINE)
    assert runs_on == [image]
    uses = _USES_RE.findall(text)
    assert uses, workflow
    for action, ref in uses:
        assert EXPECTED_ACTIONS.get(action) == ref, f"{workflow}: {action}@{ref}"
    assert re.search(r'^\s*IRR_REQUIRE_TOOLS:\s*"1"\s*$', text, re.MULTILINE), workflow
    assert "0010-ci-system-tools-restored.md" in text
    for tool in ("exiftool -ver", "ffmpeg -version", "ffprobe -version"):
        assert tool in text, f"{workflow} must print the version: {tool}"


# --- One Python version (ADR-0037, task M9-03) -------------------------------------------------


def test_the_suite_runs_on_the_pinned_python() -> None:
    """M9-03 AC2: `uv run` selects 3.14 from the pin, whatever newer Python the machine has, so
    the suite itself runs on 3.14 (verify.sh and ci.yml pass no version flag)."""
    assert sys.version_info[:2] == (3, 14)
    for script in (REPO_ROOT / "scripts" / "dev" / "verify.sh", WORKFLOWS / "ci.yml"):
        text = script.read_text(encoding="utf-8")
        assert "--python" not in text, script.name
        assert "python-version" not in text, script.name


def test_windows_workflow_is_one_job_on_3_14_with_xdist() -> None:
    """M9-03 AC4: one Windows job on 3.14, no matrix, with the test command of ADR-0037."""
    text = (WORKFLOWS / "windows.yml").read_text(encoding="utf-8")
    assert "matrix" not in text
    assert re.findall(r"^\s*python-version:\s*(\S+)\s*$", text, re.MULTILINE) == ['"3.14"']
    commands = re.findall(r"^\s*run:\s*(uv run .*pytest.*)$", text, re.MULTILINE)
    assert commands == ["uv run --frozen pytest -q -n auto"]
    assert re.findall(r"^  (\S+):\s*$", text.split("\njobs:\n", 1)[1], re.MULTILINE) == [
        "test-windows"
    ]


@pytest.mark.parametrize(
    "adr", ["0006-windows-runtime-support.md", "0024-ci-modes-and-local-gate.md"]
)
def test_amended_adrs_name_adr_0037(adr: str) -> None:
    """M9-03 AC6: the ADRs whose Windows and release checks ADR-0037 changes say so."""
    head = (REPO_ROOT / "docs" / "decisions" / adr).read_text(encoding="utf-8").split("\n## ")[0]
    amended = [line for line in head.splitlines() if line.startswith("- Amended:")]
    assert any("0037-one-python-version.md" in line for line in amended), adr
    index = (REPO_ROOT / "docs" / "decisions" / "README.md").read_text(encoding="utf-8")
    assert "(0037-one-python-version.md)" in index
    status = (REPO_ROOT / "docs" / "decisions" / "0037-one-python-version.md").read_text(
        encoding="utf-8"
    )
    assert "- Status: accepted" in status


_TEXT_SUFFIXES = {".md", ".py", ".sh", ".json", ".toml", ".yml", ".yaml", ".txt"}


def _current_text_files() -> list[Path]:
    """Tracked text files that state how the skill works now: docs (not ADRs, whose history
    stays as decided, and not task specs), CLAUDE.md, .claude/ and the skill folder."""
    tracked = subprocess.run(  # noqa: S603 - fixed executable and arguments
        [shutil.which("git") or "git", "ls-files", "docs", "CLAUDE.md", ".claude", "skills"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    skip = ("docs/decisions/", "docs/dev/tasks/")
    return [
        REPO_ROOT / name
        for name in tracked
        if not name.startswith(skip) and Path(name).suffix in _TEXT_SUFFIXES
    ]


def test_no_current_document_names_python_3_11() -> None:
    """M9-03 AC5: only past results (VALIDATION.md's "Results by milestone") and the ADRs'
    history name 3.11; everything else says 3.14 (ADR-0037)."""
    found: list[str] = []
    for path in _current_text_files():
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        if path.name == "VALIDATION.md":
            text = text.split("\n## Results by milestone\n", 1)[0]
        found += [
            f"{path.relative_to(REPO_ROOT).as_posix()}:{number}"
            for number, line in enumerate(text.splitlines(), 1)
            if re.search(r"(?<![\d.])3\.11(?![\d])", line)
        ]
    assert found == []


# --- No code for a Python before 3.14, and tested lower bounds (M11-06) -------------------------


def test_no_fallback_for_an_older_python_is_left() -> None:
    """ADR-0037: type parameters are written as PEP 695 has them (ruff's UP046 and UP047 are on),
    and what 3.14 always has is called directly."""
    lint = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["ruff"]["lint"]
    assert not {"UP046", "UP047"} & set(lint.get("ignore", []))
    fallback = re.compile(
        r"\bTypeVar\b|\bGeneric\[|getattr\([^)]*(?:is_?junction|process_cpu_count)"
    )
    for folder in (SKILL_DIR / "scripts", REPO_ROOT / "scripts" / "dev"):
        for path in sorted(folder.rglob("*.py")):
            assert not fallback.search(path.read_text("utf-8")), path.name


def test_every_script_header_has_the_project_s_lower_bounds() -> None:
    """`uv sync --resolution lowest-direct` tests the bounds of `pyproject.toml`
    (`docs/TESTING.md`, "Dependency versions"); a header must not promise less."""
    project = set(
        tomllib.loads((REPO_ROOT / "pyproject.toml").read_text("utf-8"))["project"]["dependencies"]
    )
    scripts = sorted((SKILL_DIR / "scripts").glob("*.py"))
    assert scripts
    for script in scripts:
        head = script.read_text("utf-8").split("# /// script\n", 1)[1].split("# ///\n", 1)[0]
        header = tomllib.loads("".join(ln[2:] for ln in head.splitlines(keepends=True)))
        assert set(header["dependencies"]) <= project, script.name


def test_the_testing_document_names_the_lowest_versions_command() -> None:
    assert "uv sync --resolution lowest-direct" in (REPO_ROOT / "docs" / "TESTING.md").read_text(
        "utf-8"
    )
