#!/usr/bin/env bash
# PreToolUse hook: only the maintainer starts, re-runs, enables or disables GitHub Actions
# workflows and changes Actions variables such as CI_MODE (docs/dev/WORKFLOW.md, "Checks";
# ADR-0024). Every run on a private repository spends the owner's included minutes, and the
# Windows workflow costs about 100 of them.
#
# Reads the tool call (JSON) on stdin and blocks it (exit 2, reason on stderr) when it is a Bash
# command or an MCP tool call that would do one of these; otherwise exits 0 without output.
# The match is on the raw JSON text, so it needs no JSON parser on any machine. Two consequences:
# text that merely mentions such a command (a commit message, a PR body, a grep) is blocked too,
# so pass such text in a file (`git commit -F`, `gh api ... -F body=@file`); and `actions/variables`
# blocks reading repository variables as well, which no session needs.
set -uo pipefail

input=$(cat)

patterns=(
  # `gh -R OWNER/REPO workflow run ...`: a repository flag may come before the subcommand.
  'gh([[:space:]]+(-R|--repo)([[:space:]]+|=)[^[:space:]]+)*[[:space:]]+workflow[[:space:]]+(run|enable|disable)'
  'gh([[:space:]]+(-R|--repo)([[:space:]]+|=)[^[:space:]]+)*[[:space:]]+run[[:space:]]+rerun'
  'gh([[:space:]]+(-R|--repo)([[:space:]]+|=)[^[:space:]]+)*[[:space:]]+variable[[:space:]]+(set|delete)'
  'actions/workflows/[^"[:space:]]*/(dispatches|enable|disable)'
  'actions/runs/[^"[:space:]]*/rerun'
  'actions/jobs/[^"[:space:]]*/rerun'
  'actions/variables'
  '"tool_name"[[:space:]]*:[[:space:]]*"[^"]*(actions_run_trigger|run_workflow|rerun_workflow|rerun_failed_jobs)'
)

for pattern in "${patterns[@]}"; do
  if grep -Eq -- "$pattern" <<<"$input"; then
    echo "Blocked: only the maintainer starts, re-runs, enables or disables GitHub Actions" \
      "workflows or changes Actions variables (docs/dev/WORKFLOW.md, \"Checks\"). Ask the" \
      "maintainer instead, naming the workflow and the tier. If the call only mentions such a" \
      "command (a commit message, a PR body), pass that text in a file instead." >&2
    exit 2
  fi
done
exit 0
