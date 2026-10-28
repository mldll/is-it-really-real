"""Shared pytest configuration.

Makes the skill's scripts directory importable, so tests can import `irr_common`
and individual script modules exactly as `uv run scripts/<name>.py` would, and makes
`scripts/dev` importable for tests of the developer tools.
"""

import os
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "is-it-really-real"
SCRIPTS_DIR = SKILL_DIR / "scripts"
DEV_SCRIPTS_DIR = REPO_ROOT / "scripts" / "dev"

# Skill scripts go first on sys.path, so they win over a dev module of the same name.
for path in (DEV_SCRIPTS_DIR, SCRIPTS_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402
from hypothesis import settings  # noqa: E402
from irr_common.board_gates import strict_gates_for_tests  # noqa: E402

from tests.fixtures.make_fixtures import MediaFixtures, make_all  # noqa: E402

# Property tests are deterministic in CI (GitHub Actions sets CI): a fixed seed per test and no
# example database, so a run is reproducible from the commit alone. Locally Hypothesis explores
# new examples on every run and replays saved failures from `.hypothesis/`. Loaded here, before
# test modules are imported, so their `@settings(...)` inherit it. HYPOTHESIS_PROFILE overrides.
settings.register_profile("ci", derandomize=True, database=None, print_blob=True)
settings.load_profile(
    os.environ.get("HYPOTHESIS_PROFILE") or ("ci" if os.environ.get("CI") else "default")
)


@pytest.fixture(autouse=True, scope="session")
def strict_gate_predicates() -> Iterator[None]:
    """A gate predicate returning a wrong type fails the test (M1-03) instead of warning."""
    strict_gates_for_tests(True)
    yield
    strict_gates_for_tests(False)


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> MediaFixtures:
    """Synthetic media generated once per test session (see tests/fixtures/make_fixtures.py)."""
    return make_all(tmp_path_factory.mktemp("media"))


# System tools (exiftool, ffmpeg, ffprobe) are optional for local runs and cloud sessions, where a
# test that needs a missing tool skips. Both CI workflows install the tools and set this variable,
# so there a missing tool fails the test instead of hiding it as a skip (ADR-0010).
REQUIRE_TOOLS_ENV = "IRR_REQUIRE_TOOLS"
_REQUIRES_TOOL_MARK = "requires_tool"


def _tools_required() -> bool:
    return os.environ.get(REQUIRE_TOOLS_ENV) == "1"


def _missing_tool_message(name: str) -> str:
    return f"{name} is required in CI ({REQUIRE_TOOLS_ENV}=1) but not on PATH"


def requires_tool(*names: str) -> pytest.MarkDecorator:
    """Skip the test when a tool is missing; fail it instead when IRR_REQUIRE_TOOLS=1.

    Evaluated once, when the test module is collected (the PATH at that moment counts). A test
    that passes with this mark ran with every named tool on PATH; a skip means only that the tool
    was missing on this machine, not that the code path works without it.
    """
    missing = [name for name in names if shutil.which(name) is None]
    if not missing:
        return pytest.mark.requires_tool(*names)
    if _tools_required():
        message = "; ".join(_missing_tool_message(name) for name in missing)
        return pytest.mark.requires_tool(*names, missing=message)
    return pytest.mark.skip(reason=f"not installed: {', '.join(missing)}")


def need_tool(name: str) -> str:
    """Return the tool's path; pytest.skip / pytest.fail by the same rule as `requires_tool`.

    For tests that find out at runtime which tool they need. The path comes from
    `shutil.which`, so it is the executable the skill's scripts would run, not a verified one.
    """
    path = shutil.which(name)
    if path is not None:
        return path
    if _tools_required():
        pytest.fail(_missing_tool_message(name), pytrace=False)
    pytest.skip(f"not installed: {name}")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        f"{_REQUIRES_TOOL_MARK}(*names): needs system tools; set by tests.conftest.requires_tool",
    )


def pytest_runtest_setup(item: pytest.Item) -> None:
    """Fail a test whose `requires_tool` mark found a tool missing while IRR_REQUIRE_TOOLS=1."""
    for mark in item.iter_markers(_REQUIRES_TOOL_MARK):
        if "missing" in mark.kwargs:
            pytest.fail(str(mark.kwargs["missing"]), pytrace=False)
