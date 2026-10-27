"""Shared pytest configuration.

Makes the skill's scripts directory importable, so tests can import `irr_common`
and individual script modules exactly as `uv run scripts/<name>.py` would, and makes
`scripts/dev` importable for tests of the developer tools.
"""

import os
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
