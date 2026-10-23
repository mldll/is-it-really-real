#!/usr/bin/env bash
# Full offline quality gate. Used by the /verify skill, by CI, and before every commit.
# Exits non-zero on the first failing step.
set -euo pipefail
cd "$(dirname "$0")/../.."

step() { printf '\n== %s\n' "$*"; }

step "ruff format --check"
uv run --frozen ruff format --check .

step "ruff check"
uv run --frozen ruff check .

step "mypy (strict)"
uv run --frozen mypy

# Skill scripts must also run on native Windows (ADR-0006): catch POSIX-only APIs here.
step "mypy (strict, platform win32)"
uv run --frozen mypy --platform win32 --cache-dir .mypy_cache/win32

step "pytest (offline; live tests excluded)"
uv run --frozen pytest -q

if [[ -f scripts/dev/check_inline_deps.py ]]; then
  step "inline dependency consistency"
  uv run --frozen python scripts/dev/check_inline_deps.py
fi

printf '\nverify: all checks passed\n'
