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
