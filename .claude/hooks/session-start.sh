#!/usr/bin/env bash
# SessionStart hook (local and cloud). Keep it fast and quiet.
# Plain stdout is added to Claude's context, so print only what is useful.
set -uo pipefail
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 0

if [[ "${CLAUDE_CODE_REMOTE:-}" == "true" ]]; then
  if ! uv sync --frozen --quiet >/dev/null 2>&1; then
    echo "WARNING: 'uv sync --frozen' failed. Check network access for PyPI (docs/dev/DEV-SETUP.md)."
  fi
fi

missing=()
for tool in exiftool ffmpeg; do
  command -v "$tool" >/dev/null 2>&1 || missing+=("$tool")
done
if (( ${#missing[@]} )); then
  echo "NOTE: system tools not installed: ${missing[*]}. Needed from milestone M2 (docs/dev/DEV-SETUP.md)."
fi

next=$(grep -m1 -E '^- \[ \] M[0-9]+-[0-9]{2}' docs/dev/PLAN.md 2>/dev/null | sed 's/^- \[ \] //')
if [[ -n "$next" ]]; then
  echo "First unchecked task in docs/dev/PLAN.md: $next"
fi
exit 0
