#!/usr/bin/env bash
# SessionStart hook (local and cloud). Keep it fast and quiet.
# Plain stdout is added to Claude's context, so print only what is useful.
set -uo pipefail
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0

if [[ "${CLAUDE_CODE_REMOTE:-}" == "true" ]]; then
  if ! uv sync --frozen --quiet >/dev/null 2>&1; then
    echo "WARNING: 'uv sync --frozen' failed. Check network access for PyPI (docs/dev/DEV-SETUP.md)."
  fi
  # Hosts the environment must allow (scripts/dev/allowed-hosts.txt); prints a NOTE naming any
  # host the proxy refuses, so a contributor's environment that lacks one says so at once.
  if [[ -f scripts/dev/check_network.sh ]]; then
    timeout 20 bash scripts/dev/check_network.sh 2>/dev/null
  fi
fi

# Missing system tools, and a cloud environment without IRR_REQUIRE_TOOLS=1 (ADR-0024).
bash scripts/dev/check_env.sh

# A failed check on the newest commit of main is fixed first (docs/dev/WORKFLOW.md, "Checks").
# Bounded so a slow network never delays the session (without `timeout`, as on a stock macOS,
# the check is skipped).
if [[ -f scripts/dev/main_check.sh ]]; then
  timeout 15 bash scripts/dev/main_check.sh 2>/dev/null
fi

next=$(grep -m1 -E '^- \[ \] M[0-9]+-[0-9]{2}' docs/dev/PLAN.md 2>/dev/null | sed 's/^- \[ \] //')
if [[ -n "$next" ]]; then
  echo "First unchecked task in docs/dev/PLAN.md: $next"
fi

# Parallel sessions (docs/dev/WORKFLOW.md, "Working in parallel"). Bounded so a slow network
# never delays the session; /next-task re-checks claims anyway.
if [[ -f scripts/dev/claim.sh ]]; then
  role=$(timeout 15 bash scripts/dev/claim.sh role 2>/dev/null) || role=""
  claimed=$(timeout 15 bash scripts/dev/claim.sh list 2>/dev/null | paste -sd' ' -) || claimed=""
  [[ -n "$role" ]] && echo "Session role: $role"
  echo "Claimed tasks (do not take): ${claimed:-none}"
fi
exit 0
