"""The installed-folder contract (M7-03, ADR-0033 section 5).

A person installs only `skills/is-it-really-real/`, with `npx skills add` (a copy, or a symlink to
a copy) or by hand, into whatever folder their agent reads (`.claude/skills/`,
`.agents/skills/`, a global folder). These tests check that such a folder works on its own:

1. the skill's frontmatter meets the Agent Skills specification, and the development skills
   under `.claude/skills/` are marked internal, so the `skills` CLI does not offer them;
2. in a copy outside the repository (and through a symlink to it), every script's `--help`
   exits 0 run as `SKILL.md` runs it (`uv run`, offline, the uv cache warm), `doctor.py` runs,
   and no script opens, lists or imports anything from the repository;
3. every command the skill's documents tell the agent to run names its script as
   `${CLAUDE_SKILL_DIR}/scripts/<name>.py` and no repository path;
4. the folder holds no file the CLI leaves out when copying, and none over 10 MiB.

Passing says the folder is self-contained at these paths on this machine; it does not say that a
given agent finds it, resolves `${CLAUDE_SKILL_DIR}` or runs it (checked by hand in M7-06).
"""

import json
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml
from markdown_it import MarkdownIt

from tests.conftest import REPO_ROOT, REQUIRE_TOOLS_ENV, SKILL_DIR, requires_tool

SKILL_NAME = "is-it-really-real"
DEV_SKILLS_DIR = REPO_ROOT / ".claude" / "skills"
DEV_SKILLS = sorted(p.parent.name for p in DEV_SKILLS_DIR.glob("*/SKILL.md"))
SCRIPT_NAMES = sorted(p.stem for p in (SKILL_DIR / "scripts").glob("*.py"))
AGENT_DOCS = [SKILL_DIR / "SKILL.md", *sorted((SKILL_DIR / "references").glob("*.md"))]

# The Agent Skills specification (github.com/agentskills/agentskills, docs/specification.mdx at
# 83021e2, read 2026-12-01): the frontmatter fields and their limits.
SPEC_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
SPEC_NAME_RE = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
SPEC_NAME_MAX = 64
SPEC_DESCRIPTION_MAX = 1024
SPEC_COMPATIBILITY_MAX = 500
# The `skills` CLI 1.9.1 (github.com/vercel-labs/skills at 6de9f49): `isInternalSkill` accepts
# `true`, "true" and "1"; the string keeps `metadata` a map of strings, as the specification asks.
INTERNAL_VALUE = "true"
# What the CLI's copy leaves out (`src/skills/hash.ts`, `isExcluded`; links are copied only when
# they stay inside the skill, `src/agents/installer.ts`), and its download limit (10 MiB).
CLI_EXCLUDED_DIRS = {".git", "__pycache__", "__pypackages__"}
CLI_EXCLUDED_FILES = {"metadata.json"}
MAX_FILE_BYTES = 10 * 1024 * 1024
# Fence kinds that hold no command: the checklist (text) and example records (json).
NON_COMMAND_FENCES = {"text", "json"}
COMMAND_RE = re.compile(
    r"(?:[A-Z_][A-Z0-9_]*=\S*\s+)*uv run \$\{CLAUDE_SKILL_DIR\}/scripts/[a-z_]+\.py(?=\s|$)"
)
SCRIPT_REF_RE = re.compile(r"\S*\.py\b")
REPO_PATH_RE = re.compile(
    r"skills/is-it-really-real|scripts/dev|(?<![\w.])(tests|docs|cases|\.claude|\.github)/"
    r"|validation-media|pyproject\.toml|uv\.lock|\.\./\.\."
)
# uv's words when the cache cannot satisfy a script's dependencies offline.
COLD_CACHE_RE = re.compile(r"network (connectivity )?(was|is) disabled", re.IGNORECASE)
# uv's words when Windows refuses it a file, before the script starts (B-397).
ACCESS_DENIED = "Access is denied. (os error 5)"
TIMEOUT_S = 600


# --- 1. Frontmatter ---------------------------------------------------------------------------


def frontmatter(path: Path) -> dict[str, Any]:
    """The YAML frontmatter of a `SKILL.md`, as a YAML parser reads it."""
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\n"), f"{path} starts with YAML frontmatter"
    head = text[4:].split("\n---\n", 1)[0]
    data = yaml.safe_load(head)
    assert isinstance(data, dict), path
    return data


def spec_problems(data: dict[str, Any], folder: str) -> list[str]:
    """Where `data` breaks the specification's frontmatter rules; empty when it meets them."""
    problems = [
        f"field {key!r} is not in the specification" for key in data if key not in SPEC_FIELDS
    ]
    name = data.get("name")
    if not isinstance(name, str) or not SPEC_NAME_RE.fullmatch(name) or len(name) > SPEC_NAME_MAX:
        problems.append(f"name {name!r} breaks the pattern or length")
    elif name != folder:
        problems.append(f"name {name!r} is not the folder name {folder!r}")
    description = data.get("description")
    if not isinstance(description, str) or not 1 <= len(description) <= SPEC_DESCRIPTION_MAX:
        problems.append("description is missing, empty or too long")
    if "compatibility" in data:
        value = data["compatibility"]
        if not isinstance(value, str) or not 1 <= len(value) <= SPEC_COMPATIBILITY_MAX:
            problems.append("compatibility is empty or too long")
    if "metadata" in data:
        meta = data["metadata"]
        if not isinstance(meta, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in meta.items()
        ):
            problems.append("metadata is not a map of strings to strings")
    return problems


def test_the_skill_frontmatter_meets_the_specification() -> None:
    data = frontmatter(SKILL_DIR / "SKILL.md")
    assert spec_problems(data, SKILL_DIR.name) == []
    assert data["name"] == SKILL_NAME


@pytest.mark.parametrize(
    ("change", "problem"),
    [({"name": "Is-It"}, "pattern"), ({"name": "a--b"}, "pattern"), ({"name": "-a"}, "pattern"),
     ({"name": "a" * 65}, "pattern"), ({"name": "other"}, "folder name"),
     ({"description": ""}, "description"), ({"description": "x" * 1025}, "description"),
     ({"compatibility": "x" * 501}, "compatibility"), ({"version": "1"}, "'version'"),
     ({"metadata": {"internal": True}}, "metadata"), ({"metadata": "x"}, "metadata")],
)  # fmt: skip
def test_a_frontmatter_that_breaks_the_specification_is_caught(
    change: dict[str, Any], problem: str
) -> None:
    data = {**frontmatter(SKILL_DIR / "SKILL.md"), **change}
    assert any(problem in p for p in spec_problems(data, SKILL_DIR.name))


def test_the_skill_is_not_marked_internal() -> None:
    assert "internal" not in (frontmatter(SKILL_DIR / "SKILL.md").get("metadata") or {})


def test_there_are_four_development_skills() -> None:
    """The milestone close moved to the maintainer's planning in M7-13."""
    assert DEV_SKILLS == ["finish-task", "new-script", "next-task", "verify"]


@pytest.mark.parametrize("name", DEV_SKILLS)
def test_each_development_skill_is_marked_internal(name: str) -> None:
    data = frontmatter(DEV_SKILLS_DIR / name / "SKILL.md")
    assert data["name"] == name
    assert data.get("metadata") == {"internal": INTERNAL_VALUE}


# --- 4. The tracked files the CLI copies ------------------------------------------------------


def tracked_files() -> list[tuple[str, str]]:
    """(mode, path relative to the skill folder) of every file git tracks in it."""
    if shutil.which("git") is None or not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    out = subprocess.run(  # noqa: S603 - fixed argument list
        ["git", "ls-files", "-s", "-z", "--", SKILL_DIR.relative_to(REPO_ROOT).as_posix()],  # noqa: S607
        cwd=REPO_ROOT, capture_output=True, check=True,
    ).stdout.decode("utf-8")  # fmt: skip
    prefix = SKILL_DIR.relative_to(REPO_ROOT).as_posix() + "/"
    found = []
    for entry in filter(None, out.split("\0")):
        meta, path = entry.split("\t", 1)
        found.append((meta.split()[0], path.removeprefix(prefix)))
    assert found, "the skill folder has tracked files"
    return found


def excluded_by_the_cli(rel: str, mode: str) -> str | None:
    """Why the CLI would not copy the tracked file `rel` as it is, or None."""
    parts = rel.split("/")
    if any(part in CLI_EXCLUDED_DIRS for part in parts[:-1]):
        return "inside a folder the CLI leaves out"
    if parts[-1] in CLI_EXCLUDED_FILES:
        return "a file name the CLI leaves out"
    if mode == "120000":
        return "a symlink"
    return None


def test_the_skill_folder_holds_nothing_the_cli_leaves_out() -> None:
    bad = {rel: why for mode, rel in tracked_files() if (why := excluded_by_the_cli(rel, mode))}
    assert bad == {}
    assert "SKILL.md" in {rel for _, rel in tracked_files()}


# A download run as it arrives: `curl ... | sh`, `irm ... | iex`, `sh -c "$(curl ...)"` (B-387).
PIPED_DOWNLOAD_RE = re.compile(
    r"\\?\|\s*(?:sudo\s+)?(?:/bin/)?(?:ba|z|da)?sh\b|\|\s*iex\b|\|\s*Invoke-Expression\b"
    r"|\b(?:sh|iex)\b[^\n]*\$?\((?:curl|wget|irm|iwr)\b",
    re.IGNORECASE,
)


def test_no_file_of_the_skill_pipes_a_download_into_a_shell() -> None:
    files = [p for p in sorted(SKILL_DIR.rglob("*")) if p.is_file() and p.suffix != ".pyc"]
    assert len(files) > 50
    for path in files:
        found = PIPED_DOWNLOAD_RE.search(path.read_bytes().decode("utf-8", errors="replace"))
        assert found is None, (path.relative_to(SKILL_DIR).as_posix(), found and found.group(0))


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("curl -LsSf https://astral.sh/uv/install.sh | sh", True),
        ("curl -LsSf https://astral.sh/uv/install.sh \\| sh", True),
        ("wget -qO- https://example.org/x | sudo bash", True),
        ("irm https://astral.sh/uv/install.ps1 | iex", True),
        ('sh -c "$(curl -fsSL https://example.org/x)"', True),
        ("| shows | a table cell |", False),
        ("install uv: see https://docs.astral.sh/uv/getting-started/installation/", False),
    ],
)
def test_a_piped_download_is_recognised(text: str, found: bool) -> None:
    assert bool(PIPED_DOWNLOAD_RE.search(text)) is found


def test_the_install_document_says_what_the_scanners_ratings_are() -> None:
    """B-387: which texts of the skill a rating can point to, and no rating as a value."""
    text = (REPO_ROOT / "docs" / "INSTALL.md").read_text(encoding="utf-8")
    section = text.split("## 2. Install", 1)[1].split("## 3.", 1)[0]
    passage = " ".join(section.split("**Ratings of third-party scanners.**", 1)[1].split())
    for phrase in (
        "read the skill's text automatically",
        "not a review by this project",
        "runs local scripts through `uv`",
        "reads web pages other people wrote",
        "treated as data",
        "What you can check",
    ):
        assert phrase in passage, phrase
    assert not re.search(
        r"\b(?:high|medium|low|critical|pass(?:es|ed)?|fail(?:s|ed)?)\b", passage, re.I
    )


def test_no_tracked_file_is_over_10_mib() -> None:
    sizes = {rel: (SKILL_DIR / rel).stat().st_size for _, rel in tracked_files()}
    assert {rel: size for rel, size in sizes.items() if size > MAX_FILE_BYTES} == {}


@pytest.mark.parametrize(
    ("rel", "mode", "left_out"),
    [("scripts/__pycache__/x.pyc", "100644", True), ("data/metadata.json", "100644", True),
     ("a/.git/config", "100644", True), ("x/__pypackages__/y", "100644", True),
     ("data/link", "120000", True), ("data/metadata.json.txt", "100644", False),
     ("scripts/board.py", "100755", False)],
)  # fmt: skip
def test_the_cli_exclusions_are_read_as_the_cli_reads_them(
    rel: str, mode: str, left_out: bool
) -> None:
    assert (excluded_by_the_cli(rel, mode) is not None) == left_out


# --- 3. Commands in the agent's documents -----------------------------------------------------


def fences(path: Path) -> list[tuple[str, str]]:
    """(info, content) of every fenced or indented code block of a Markdown file."""
    return [
        (token.info.strip(), token.content)
        for token in MarkdownIt().parse(path.read_text(encoding="utf-8"))
        if token.type in ("fence", "code_block")
    ]


def command_problems(info: str, content: str) -> list[str]:
    """Where a code block breaks criterion 3: a command line that does not run a skill script
    as `uv run ${CLAUDE_SKILL_DIR}/scripts/<name>.py`, a `.py` path written another way, or a
    repository path in any block."""
    problems = [f"repository path: {m.group(0)}" for m in REPO_PATH_RE.finditer(content)]
    if info in NON_COMMAND_FENCES:
        return problems
    for line in content.replace("\\\n", " ").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if not COMMAND_RE.match(line):
            problems.append(f"not a skill command: {line[:80]}")
        for ref in SCRIPT_REF_RE.findall(line):
            name = ref.removeprefix("${CLAUDE_SKILL_DIR}/scripts/").removesuffix(".py")
            if not ref.startswith("${CLAUDE_SKILL_DIR}/scripts/") or name not in SCRIPT_NAMES:
                problems.append(f"script not named by ${{CLAUDE_SKILL_DIR}}: {ref}")
    return problems


@pytest.mark.parametrize("path", AGENT_DOCS, ids=lambda p: p.name)
def test_every_command_names_its_script_through_the_skill_folder(path: Path) -> None:
    blocks = fences(path)
    assert {info for info, _ in blocks} <= {"bash", *NON_COMMAND_FENCES}, "a new kind of block"
    assert [p for info, content in blocks for p in command_problems(info, content)] == []


def test_the_documents_hold_commands() -> None:
    commands = [b for p in AGENT_DOCS for b in fences(p) if b[0] == "bash"]
    assert len(commands) >= 10


@pytest.mark.parametrize(
    ("info", "content", "problem"),
    [("bash", "uv run skills/is-it-really-real/scripts/board.py init\n", "repository path"),
     ("bash", "uv run scripts/board.py init\n", "not a skill command"),
     ("bash", "python ${CLAUDE_SKILL_DIR}/scripts/board.py\n", "not a skill command"),
     ("bash", "uv run ${CLAUDE_SKILL_DIR}/scripts/nothing.py\n", "script not named"),
     ("bash", "uv run ${CLAUDE_SKILL_DIR}/scripts/board.py --x ../dev/x.py\n", "script not named"),
     ("bash", "uv run ${CLAUDE_SKILL_DIR}/scripts/board.py --f docs/x.md\n", "repository path"),
     ("bash", "uv run ${CLAUDE_SKILL_DIR}/scripts/board init\n", "not a skill command"),
     ("bash", "uv run ${CLAUDE_SKILL_DIR}/../../pyproject.toml\n", "repository path"),
     ("text", "see scripts/dev/verify.sh\n", "repository path")],
)  # fmt: skip
def test_a_wrong_command_is_caught(info: str, content: str, problem: str) -> None:
    assert any(problem in p for p in command_problems(info, content))


def test_a_right_command_passes() -> None:
    line = "MSYS_NO_PATHCONV=1 uv run ${CLAUDE_SKILL_DIR}/scripts/board.py check --run <run>\n"
    assert command_problems("bash", line) == []


# --- 2. A copy outside the repository runs on its own -----------------------------------------

# Loaded through PYTHONPATH by every script's interpreter: records each file the script opens or
# lists under the forbidden root (the repository) and writes them to the log when it exits.
AUDIT_HOOK = """\
import atexit, os, sys
_root = os.path.normcase(os.path.realpath(os.environ["IRR_AUDIT_ROOT"])) + os.sep
_seen = []
def _hook(event, args):
    if event in ("open", "os.listdir", "os.scandir") and args and args[0] is not None:
        try:
            path = os.path.normcase(os.path.realpath(os.fsdecode(args[0])))
        except (TypeError, ValueError):
            return
        if (path + os.sep).startswith(_root):
            _seen.append(event + " " + path)
def _write():
    with open(os.environ["IRR_AUDIT_LOG"], "a", encoding="utf-8") as log:
        log.writelines(line + "\\n" for line in _seen)
sys.addaudithook(_hook)
atexit.register(_write)
"""


def install_copy(dest: Path) -> Path:
    """Copy the skill's tracked files to `dest/<name>` as the CLI copies them."""
    target = dest / SKILL_NAME
    for mode, rel in tracked_files():
        if excluded_by_the_cli(rel, mode) is None:
            (target / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SKILL_DIR / rel, target / rel)
    return target


@pytest.fixture(scope="module")
def installed(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """A project outside the repository with the skill copied to `.agents/skills/` and, where
    the platform allows it, `.claude/skills/<name>` a link to that copy (the CLI's layout: a
    symlink, a directory junction on Windows)."""
    base = tmp_path_factory.mktemp("installed")
    project = base / "project"
    copy = install_copy(project / ".agents" / "skills")
    folders = {"copy": copy}
    link = project / ".claude" / "skills" / SKILL_NAME
    link.parent.mkdir(parents=True)
    try:
        if sys.platform == "win32":  # the CLI links with a junction there (installer.ts)
            import _winapi

            _winapi.CreateJunction(str(copy), str(link))
        else:
            link.symlink_to(copy, target_is_directory=True)
        folders["symlink"] = link
    except OSError:
        pass  # no links on this machine: the copy alone is checked
    hook = base / "hook"
    hook.mkdir()
    (hook / "sitecustomize.py").write_text(AUDIT_HOOK, encoding="utf-8")
    folders["project"] = project
    folders["hook"] = hook
    return folders


def run_script(
    installed: dict[str, Path],
    folder: Path,
    script: str,
    *args: str,
    uv: Sequence[str] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Run `uv run --offline --script <folder>/scripts/<script>.py <args>` from the project
    folder, with nothing of the repository in the environment; return the process and the
    repository paths it opened or listed. `uv` is the command in place of the machine's uv (a
    stand-in, in the tests of this function).

    A call in which uv fails before the script starts (no audit log) fails the test with uv's
    exit code and message; the one that says `ACCESS_DENIED` is repeated once first. A script
    that started and failed is returned as it is: its exit code is the caller's to judge."""
    log = installed["hook"] / f"audit-{script}-{folder.parent.parent.name}.log"
    env = {k: v for k, v in os.environ.items()
           if k not in {"VIRTUAL_ENV", "PYTHONPATH", "PYTHONHOME", "UV_PROJECT_ENVIRONMENT",
                        "PYTHONSTARTUP"} and not k.startswith("PYTEST")}  # fmt: skip
    # The repository's .venv/bin, which `uv run pytest` puts first, is no part of an install.
    env["PATH"] = os.pathsep.join(
        p for p in env.get("PATH", "").split(os.pathsep)
        if p and not Path(p).resolve().is_relative_to(REPO_ROOT)
    )  # fmt: skip
    # Bytecode goes to the hook folder: a script never reads a repository __pycache__.
    env.update(PYTHONPATH=str(installed["hook"]), IRR_AUDIT_ROOT=str(REPO_ROOT),
               IRR_AUDIT_LOG=str(log), IRR_OFFLINE="1",
               PYTHONPYCACHEPREFIX=str(installed["hook"] / "pycache"))  # fmt: skip
    if uv is None:
        found = shutil.which("uv")
        assert found is not None
        uv = [found]
    for last in (False, True):
        log.unlink(missing_ok=True)
        proc = subprocess.run(  # noqa: S603 - fixed argument list
            [*uv, "run", "--offline", "--quiet", "--script",
             str(folder / "scripts" / f"{script}.py"), *args],
            cwd=installed["project"], env=env, capture_output=True, text=True, encoding="utf-8",
            timeout=TIMEOUT_S,
        )  # fmt: skip
        if last or proc.returncode == 0 or log.is_file() or ACCESS_DENIED not in proc.stderr:
            break
    if proc.returncode != 0 and COLD_CACHE_RE.search(proc.stderr):
        message = (
            f"the uv cache cannot run {script}.py offline; warm it once online with "
            "`uv sync --script skills/is-it-really-real/scripts/<name>.py` (verify.sh does), "
            "with `--python <version>` for each Python the tests run with"
        )
        if os.environ.get(REQUIRE_TOOLS_ENV) == "1":
            pytest.fail(message)
        pytest.skip(message)
    if proc.returncode != 0 and not log.is_file():
        pytest.fail(f"uv exited {proc.returncode} before {script}.py ran: {proc.stderr[-2000:]}")
    assert log.is_file(), f"the audit hook did not run for {script}.py"
    seen = log.read_text(encoding="utf-8").splitlines()
    return proc, seen


# A stand-in for uv: takes the next line of its plan ("<exit code> <message>"), writes the
# message to stderr, and writes the audit log only when the plan says the script started ("ran").
STAND_IN_UV = """\
import os, sys
from pathlib import Path
plan = Path(sys.argv[1])
line, _, rest = plan.read_text(encoding="utf-8").partition("\\n")
plan.write_text(rest, encoding="utf-8")
code, _, message = line.partition(" ")
if message.startswith("ran"):
    Path(os.environ["IRR_AUDIT_LOG"]).write_text("", encoding="utf-8")
print(message, file=sys.stderr)
raise SystemExit(int(code))
"""


def stand_in(tmp_path: Path, *plan: str) -> Callable[[], subprocess.CompletedProcess[str]]:
    """`run_script` with a uv that answers its calls with the lines of `plan`, in order; the
    lines it did not use stay in `tmp_path/plan.txt`."""
    (tmp_path / "uv.py").write_text(STAND_IN_UV, encoding="utf-8")
    (tmp_path / "plan.txt").write_text("".join(f"{p}\n" for p in plan), encoding="utf-8")
    uv = [sys.executable, str(tmp_path / "uv.py"), str(tmp_path / "plan.txt")]
    folders = {"hook": tmp_path, "project": tmp_path}
    folder = tmp_path / "a" / "b" / SKILL_NAME
    return lambda: run_script(folders, folder, "doctor", uv=uv)[0]


def test_a_failure_of_uv_is_shown_with_its_exit_code_and_message(tmp_path: Path) -> None:
    call = stand_in(tmp_path, "2 error: no such option", "0 ran")
    with pytest.raises(pytest.fail.Exception) as failed:
        call()
    assert "uv exited 2 before doctor.py ran: error: no such option" in str(failed.value)
    assert "audit hook" not in str(failed.value)
    assert (tmp_path / "plan.txt").read_text("utf-8") == "0 ran\n", "only the one is repeated"


def test_one_access_denied_from_uv_is_repeated(tmp_path: Path) -> None:
    proc = stand_in(tmp_path, f"2 error: {ACCESS_DENIED}", "0 ran")()
    assert (proc.returncode, proc.stderr.strip()) == (0, "ran")


def test_a_second_access_denied_from_uv_is_reported(tmp_path: Path) -> None:
    call = stand_in(tmp_path, f"2 error: {ACCESS_DENIED}", f"2 again: {ACCESS_DENIED}", "0 ran")
    with pytest.raises(pytest.fail.Exception, match=r"uv exited 2 before doctor\.py ran: again"):
        call()
    assert (tmp_path / "plan.txt").read_text("utf-8") == "0 ran\n"


def test_a_script_that_started_and_failed_is_not_repeated(tmp_path: Path) -> None:
    """`doctor.py` exits 1 for a missing tool, and a script's own refusal is no failure of uv."""
    proc = stand_in(tmp_path, f"1 ran {ACCESS_DENIED}", "0 ran")()
    assert proc.returncode == 1


def test_a_script_without_the_audit_hook_is_still_reported(tmp_path: Path) -> None:
    with pytest.raises(AssertionError, match="the audit hook did not run"):
        stand_in(tmp_path, "0 quiet")()


VARIANTS = ["copy", "symlink"]


def folder_of(installed: dict[str, Path], variant: str) -> Path:
    if variant not in installed:
        pytest.skip("links are not available")
    return installed[variant]


@pytest.mark.slow
@requires_tool("uv")
@pytest.mark.parametrize("variant", VARIANTS)
@pytest.mark.parametrize("script", SCRIPT_NAMES)
def test_every_script_helps_from_an_installed_folder(
    installed: dict[str, Path], variant: str, script: str
) -> None:
    proc, seen = run_script(installed, folder_of(installed, variant), script, "--help")
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert "usage:" in proc.stdout
    assert seen == [], "a script reached into the repository"


@pytest.mark.slow
@requires_tool("uv")
@pytest.mark.parametrize("variant", VARIANTS)
def test_doctor_runs_from_an_installed_folder(installed: dict[str, Path], variant: str) -> None:
    """Exit 0 or 1 (1: a required tool is missing on this machine), with its envelope."""
    proc, seen = run_script(
        installed, folder_of(installed, variant), "doctor", "--offline", "--json"
    )
    assert proc.returncode in (0, 1), proc.stderr[-2000:]
    assert json.loads(proc.stdout)["schema"] == "irr.doctor/1"
    assert seen == []


@pytest.mark.slow
@requires_tool("uv")
def test_a_script_that_reaches_into_the_repository_is_caught(installed: dict[str, Path]) -> None:
    """The audit sees both an import of a repository module and a file read there."""
    probe = installed["copy"] / "scripts" / "probe_outside.py"
    probe.write_text(
        '# /// script\n# requires-python = "==3.14.*"\n# dependencies = []\n# ///\n'
        "import sys\n"
        f"sys.path.insert(0, {str(REPO_ROOT / 'scripts' / 'dev')!r})\n"
        "import check_inline_deps  # noqa: F401\n"
        f"open({str(REPO_ROOT / 'pyproject.toml')!r}, encoding='utf-8').close()\n",
        encoding="utf-8",
    )
    try:
        proc, seen = run_script(installed, installed["copy"], "probe_outside")
    finally:
        probe.unlink()
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert any("check_inline_deps" in line for line in seen)  # the .py or its cached .pyc
    assert any(line.endswith("pyproject.toml") for line in seen)


# --- 6. docs/INSTALL.md -----------------------------------------------------------------------

INSTALL_MD = REPO_ROOT / "docs" / "INSTALL.md"
NPX_ADD_RE = re.compile(r"npx skills add [^`\n|]+")
# Each deliverable of the spec, as text the guide must hold (flattened whitespace).
INSTALL_ITEMS = {
    "prerequisites": ["uv", "exiftool", "ffmpeg", "Chromium-based browser", "Node.js 22.20",
                      "apt-get install", "brew install", "winget install"],
    "install forms": [" -g", "-a claude-code", "@v0.5.0", "--copy", "links each agent's folder",
                      "'mldll/is-it-really-real#stable'", "the latest commit of `main`"],
    "agent folders": ["| Claude Code | `claude-code` | `.claude/skills/` | `~/.claude/skills/` |",
                      "| Codex | `codex` | `.agents/skills/` | `~/.agents/skills/` |",
                      "| Gemini CLI | `gemini-cli` | `.agents/skills/` | `~/.gemini/skills/` |",
                      "read 2026-11-30"],
    "manual install": ["## 4. Manual install", "cp -R is-it-really-real/skills/is-it-really-real"],
    "skill dir": ["${CLAUDE_SKILL_DIR}", "export CLAUDE_SKILL_DIR="],
    "doctor": ["scripts/doctor.py"],
    "updates": ["npx skills check", "npx skills update", "ADR-0031 section 1",
                "Do not update in the middle of a run", "| `#stable` | the latest release |"],
    "removal": ["npx skills remove is-it-really-real"],
    "telemetry": ["DISABLE_TELEMETRY=1", "anonymous"],
}  # fmt: skip


def _flat(text: str) -> str:
    return " ".join(text.split())


@pytest.mark.parametrize("item", sorted(INSTALL_ITEMS))
def test_install_md_states_each_deliverable(item: str) -> None:
    text = _flat(INSTALL_MD.read_text(encoding="utf-8"))
    assert [p for p in INSTALL_ITEMS[item] if _flat(p) not in text] == []


def test_every_install_command_names_the_skill() -> None:
    """A bare `npx skills add mldll/is-it-really-real` would offer every skill the CLI finds; only
    `--list` (which installs nothing) may leave the name out."""
    commands = NPX_ADD_RE.findall(INSTALL_MD.read_text(encoding="utf-8"))
    assert len(commands) >= 7
    bad = [c for c in commands if "--skill is-it-really-real" not in c and "--list" not in c]
    assert bad == []


def test_the_install_guide_links_resolve() -> None:
    text = INSTALL_MD.read_text(encoding="utf-8")
    slugs = {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-")
             for h in re.findall(r"^#+ (.+)$", text, re.M)}  # fmt: skip
    for target in re.findall(r"\]\(([^)\s]+)\)", text):
        if target.startswith("#"):
            assert target[1:] in slugs, target
        elif not target.startswith("https://"):
            assert (INSTALL_MD.parent / target).exists(), target
