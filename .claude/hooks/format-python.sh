#!/usr/bin/env bash
# PostToolUse hook for Write|Edit: format the edited Python file with ruff.
# Never blocks: formatting problems surface later in scripts/dev/verify.sh.
set -uo pipefail
file=$(python3 -c 'import json,sys; print(json.load(sys.stdin).get("tool_input",{}).get("file_path",""))' 2>/dev/null)
[[ "$file" == *.py && -f "$file" ]] || exit 0
cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
uv run --frozen --quiet ruff format --quiet "$file" >/dev/null 2>&1 || true
exit 0
