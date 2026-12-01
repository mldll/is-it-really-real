#!/usr/bin/env bash
# Offline quality gate. Used by the /verify skill, by CI, and before every commit.
# Exits non-zero on the first failing step.
#
# Usage: verify.sh [--full | --fast | --static]   (default: --full)
#   --full    format, lint, mypy (Linux and win32), the whole offline test suite, inline deps:
#             the gate every session runs before a PR is merged (docs/dev/WORKFLOW.md, "Checks")
#   --fast    the same without tests marked `slow` (CI on pull requests in public mode)
#   --static  format, lint, mypy and the repository contract tests, no other tests (CI after a
#             merge to main in private mode; a re-check after merging docs-only changes)
# Tiers: docs/decisions/0024-ci-modes-and-local-gate.md.
#
# IRR_VERIFY_DRY_RUN=1 prints the commands instead of running them (tests/test_ci_modes.py).
set -euo pipefail
cd "$(dirname "$0")/../.."

tier=full
case "${1:-}" in
  "" | --full) tier=full ;;
  --fast) tier=fast ;;
  --static) tier=static ;;
  *)
    printf 'usage: verify.sh [--full | --fast | --static]\n' >&2
    exit 2
    ;;
esac
(($# <= 1)) || { printf 'usage: verify.sh [--full | --fast | --static]\n' >&2; exit 2; }

# In a cloud session a missing system tool must fail its tests, not skip them, also when the
# person's `irr-dev` environment lacks the variable (docs/dev/DEV-SETUP.md, section 1; ADR-0024).
if [[ "${CLAUDE_CODE_REMOTE:-}" == "true" && -z "${IRR_REQUIRE_TOOLS:-}" ]]; then
  export IRR_REQUIRE_TOOLS=1
  printf 'NOTE: IRR_REQUIRE_TOOLS is not set in this cloud environment; verify sets it to 1. '
  printf 'Add it to the irr-dev environment variables (docs/dev/DEV-SETUP.md, section 1).\n'
fi

dry_run=${IRR_VERIFY_DRY_RUN:-}
run() {
  if [[ "$dry_run" == "1" ]]; then
    printf '%s\n' "$*"
  else
    "$@"
  fi
}
step() { printf '\n== %s\n' "$*"; }

# Tests that read the repository's files rather than run skill code: fast, and they need no
# system tool, so the static tier runs them without installing any.
STATIC_TESTS=(
  tests/test_repo_contracts.py
  tests/test_portability.py
  tests/test_irr_common_imports.py
  tests/test_check_inline_deps.py
)

[[ "$dry_run" == "1" ]] && printf 'tier=%s IRR_REQUIRE_TOOLS=%s\n' "$tier" "${IRR_REQUIRE_TOOLS:-}"

step "ruff format --check"
run uv run --frozen ruff format --check .

step "ruff check"
run uv run --frozen ruff check .

step "mypy (strict)"
run uv run --frozen mypy

# Skill scripts must also run on native Windows (ADR-0006): catch POSIX-only APIs here.
step "mypy (strict, platform win32)"
run uv run --frozen mypy --platform win32 --cache-dir .mypy_cache/win32

case "$tier" in
  static)
    step "pytest (repository contracts only)"
    run uv run --frozen pytest -q "${STATIC_TESTS[@]}"
    ;;
  fast)
    # -m replaces the `not live` of addopts in pyproject.toml, so it names both markers.
    step "pytest (offline; live and slow tests excluded)"
    run uv run --frozen pytest -q -n auto -m "not live and not slow"
    ;;
  full)
    # tests/test_skill_package.py runs every script from an installed copy with `uv run
    # --offline`, which needs each script's dependencies in the uv cache. Warming may use the
    # package index (as `uv sync` does); offline with a cold cache those tests skip, or fail
    # where IRR_REQUIRE_TOOLS=1, naming this command.
    step "uv cache for the skill's scripts"
    for script in skills/is-it-really-real/scripts/*.py; do
      # One failure (offline, a cold cache) is enough to know: the rest would wait the same way.
      run uv sync --quiet --script "$script" || {
        printf 'NOTE: could not prepare %s; tests/test_skill_package.py says what follows\n' "$script"
        break
      }
    done
    step "pytest (offline; live tests excluded)"
    run uv run --frozen pytest -q -n auto
    ;;
esac

if [[ -f scripts/dev/check_inline_deps.py ]]; then
  step "inline dependency consistency"
  run uv run --frozen python scripts/dev/check_inline_deps.py
fi

printf '\nverify: all checks passed (%s)\n' "$tier"
