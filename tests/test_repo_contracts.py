"""Repository-level contracts that must hold from the first commit onwards.

These tests protect structure that agents and installers rely on:
- the product skill's SKILL.md frontmatter (Agent Skills spec limits),
- the development skills and subagents under .claude/,
- the shared package version,
- the plan, the document lifecycle (docs/dev/WORKFLOW.md) and internal references in docs.
"""

import re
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


def test_every_plan_task_with_detailed_status_has_a_spec() -> None:
    plan = (REPO_ROOT / "docs" / "dev" / "PLAN.md").read_text(encoding="utf-8")
    task_ids = re.findall(r"^- \[[ x]\] (M\d+-\d{2})\b", plan, flags=re.MULTILINE)
    assert task_ids, "PLAN.md must list tasks as '- [ ] Mx-yy ...'"
    assert len(task_ids) == len(set(task_ids)), "task IDs in PLAN.md must be unique"
    spec_ids: set[str] = set()
    for spec in (REPO_ROOT / "docs" / "dev" / "tasks").glob("M*-*.md"):
        match = re.match(r"(M\d+-\d{2})-", spec.name)
        assert match, f"spec file name must start with a task ID: {spec.name}"
        spec_ids.add(match.group(1))
    unknown = spec_ids - set(task_ids)
    assert not unknown, f"task specs without a PLAN.md entry: {sorted(unknown)}"


PLAN_PATH = REPO_ROOT / "docs" / "dev" / "PLAN.md"
WORKING_DIRS = (REPO_ROOT / "docs" / "dev" / "tasks", REPO_ROOT / "docs" / "dev" / "validation")


def test_closed_milestones_have_no_working_documents() -> None:
    """After `Mx-99` is ticked, the milestone's specs and runbooks must be gone (harvested)."""
    plan = PLAN_PATH.read_text(encoding="utf-8")
    closed = re.findall(r"^- \[x\] (M\d+)-99\b", plan, flags=re.MULTILINE)
    leftovers = [
        str(path.relative_to(REPO_ROOT))
        for milestone in closed
        for directory in WORKING_DIRS
        for path in directory.glob(f"{milestone}-*.md")
    ]
    assert not leftovers, f"closed milestones still have working documents: {leftovers}"


def test_backlog_ids_are_unique_and_well_formed() -> None:
    plan = PLAN_PATH.read_text(encoding="utf-8")
    assert "\n## Backlog\n" in plan, "PLAN.md must have a '## Backlog' section"
    backlog = plan.split("\n## Backlog\n", 1)[1]
    items = re.findall(r"^- \[[ x]\] (\S+)", backlog, flags=re.MULTILINE)
    ids = [item for item in items if item.startswith("B-")]
    assert ids == items, f"backlog items must start with a B-<NNN> ID: {items}"
    assert all(re.fullmatch(r"B-\d{3}", i) for i in ids), f"malformed backlog IDs: {ids}"
    assert len(ids) == len(set(ids)), f"duplicate backlog IDs: {ids}"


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
    # Working documents may refer to each other and to files they plan to create.
    return sorted(f for f in files if not any(d in f.parents for d in WORKING_DIRS))


@pytest.mark.parametrize("doc", _documentation_files(), ids=lambda p: str(p.relative_to(REPO_ROOT)))
def test_documentation_references_existing_files(doc: Path) -> None:
    """Durable and process docs must not point at deleted specs, runbooks or renamed files."""
    text = doc.read_text(encoding="utf-8")
    missing: list[str] = []
    for match in _BACKTICK_PATH_RE.finditer(text):
        ref = match.group(1)
        if not (REPO_ROOT / ref).exists():
            missing.append(ref)
    for match in _LINK_RE.finditer(text):
        target = match.group(1)
        if "://" in target or target.startswith("mailto:"):
            continue
        if not (doc.parent / target).exists():
            missing.append(target)
    assert not missing, f"{doc.relative_to(REPO_ROOT)} references missing files: {missing}"
