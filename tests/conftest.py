"""Shared pytest configuration.

Makes the skill's scripts directory importable, so tests can import `irr_common`
and individual script modules exactly as `uv run scripts/<name>.py` would.
"""

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "skills" / "is-it-really-real"
SCRIPTS_DIR = SKILL_DIR / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pytest  # noqa: E402

from tests.fixtures.make_fixtures import MediaFixtures, make_all  # noqa: E402


@pytest.fixture(scope="session")
def media(tmp_path_factory: pytest.TempPathFactory) -> MediaFixtures:
    """Synthetic media generated once per test session (see tests/fixtures/make_fixtures.py)."""
    return make_all(tmp_path_factory.mktemp("media"))
