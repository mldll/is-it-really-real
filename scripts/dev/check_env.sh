#!/usr/bin/env bash
# Development environment check for the session-start hook (.claude/hooks/session-start.sh).
# Prints one NOTE line per gap and nothing when the environment is complete; always exits 0.
#
# - exiftool or ffmpeg missing: the tests that need them skip (or fail with IRR_REQUIRE_TOOLS=1).
# - In a cloud session (CLAUDE_CODE_REMOTE=true), IRR_REQUIRE_TOOLS not set to 1: the person's
#   `irr-dev` environment lacks the variable (docs/dev/DEV-SETUP.md, section 1). verify.sh sets
#   it for its own run, but focused `uv run pytest` runs would skip tool tests silently.
set -uo pipefail

missing=()
for tool in exiftool ffmpeg; do
  command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if ((${#missing[@]})); then
  echo "NOTE: system tools not installed: ${missing[*]}. Needed from milestone M2 (docs/dev/DEV-SETUP.md)."
fi

if [[ "${CLAUDE_CODE_REMOTE:-}" == "true" && "${IRR_REQUIRE_TOOLS:-}" != "1" ]]; then
  echo "NOTE: IRR_REQUIRE_TOOLS=1 is not set in this cloud environment. Tell the person to add it" \
    "to their irr-dev environment variables (docs/dev/DEV-SETUP.md, section 1); until then" \
    "verify.sh sets it for its own run and focused pytest runs need IRR_REQUIRE_TOOLS=1 in front."
fi
exit 0
