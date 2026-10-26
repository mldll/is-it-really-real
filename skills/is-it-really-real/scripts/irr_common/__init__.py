"""Shared helpers for the is-it-really-real skill scripts.

This package lives inside the skill folder so the skill stays self-contained when
installed on its own. Scripts import it because `uv run scripts/<name>.py` puts the
scripts directory on `sys.path`.

Modules are added by tasks in docs/dev/PLAN.md (M0-03 onwards); see docs/ARCHITECTURE.md.
"""

__version__ = "0.0.1"
