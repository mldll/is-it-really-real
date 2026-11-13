#!/usr/bin/env bash
# PreToolUse hook: only the maintainer starts, re-runs, enables or disables GitHub Actions
# workflows and changes Actions variables such as CI_MODE (docs/dev/WORKFLOW.md, "Checks";
# ADR-0024). Every run on a private repository spends the owner's included minutes, and the
# Windows workflow costs about 100 of them.
#
# Reads the tool call (JSON) on stdin and blocks it (exit 2, reason on stderr) when it is a Bash
# command or an MCP tool call that would do one of these; otherwise exits 0 without output.
# The match is on the raw JSON text, so it needs no JSON parser on any machine.
set -uo pipefail

input=$(cat)

patterns=(
  'gh[[:space:]]+workflow[[:space:]]+(run|enable|disable)'
  'gh[[:space:]]+run[[:space:]]+rerun'
  'gh[[:space:]]+variable[[:space:]]+(set|delete)'
  'actions/workflows/[^"[:space:]]*/(dispatches|enable|disable)'
  'actions/runs/[^"[:space:]]*/rerun'
  'actions/variables'
  '"tool_name"[[:space:]]*:[[:space:]]*"[^"]*(actions_run_trigger|run_workflow|rerun_workflow|rerun_failed_jobs)'
)

for pattern in "${patterns[@]}"; do
  if grep -Eq -- "$pattern" <<<"$input"; then
    echo "Blocked: only the maintainer starts, re-runs, enables or disables GitHub Actions" \
      "workflows or changes Actions variables (docs/dev/WORKFLOW.md, \"Checks\"). Ask the" \
      "maintainer instead, naming the workflow and the tier." >&2
    exit 2
  fi
done
exit 0
