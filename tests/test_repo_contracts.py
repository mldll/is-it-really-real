"""Repository-level contracts that must hold from the first commit onwards.

These tests protect structure that agents and installers rely on:
- the product skill's SKILL.md frontmatter (Agent Skills spec limits),
- the development skills and subagents under .claude/,
- the shared package version.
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
    plan = (REPO_ROOT / "docs" / "PLAN.md").read_text(encoding="utf-8")
    task_ids = re.findall(r"^- \[[ x]\] (M\d+-\d{2})\b", plan, flags=re.MULTILINE)
    assert task_ids, "PLAN.md must list tasks as '- [ ] Mx-yy ...'"
    assert len(task_ids) == len(set(task_ids)), "task IDs in PLAN.md must be unique"
    spec_ids: set[str] = set()
    for spec in (REPO_ROOT / "docs" / "tasks").glob("M*-*.md"):
        match = re.match(r"(M\d+-\d{2})-", spec.name)
        assert match, f"spec file name must start with a task ID: {spec.name}"
        spec_ids.add(match.group(1))
    unknown = spec_ids - set(task_ids)
    assert not unknown, f"task specs without a PLAN.md entry: {sorted(unknown)}"
