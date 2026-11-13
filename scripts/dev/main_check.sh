#!/usr/bin/env bash
# Reports a failed check on the newest commit of main, for the session-start hook.
#
# Prints one NOTE naming the failed check runs (the `ci` job after a merge, or a workflow the
# maintainer ran by hand) and nothing when they passed, are still running, or cannot be read
# (no `gh`, no network). Always exits 0. A failure on main is fixed first, in a `fix/` PR
# (docs/dev/WORKFLOW.md, "Checks").
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 0

command -v gh >/dev/null 2>&1 || exit 0
# OWNER/REPO from the remote URL (https, ssh or proxy forms), as in claim.sh.
repo=$(git remote get-url origin 2>/dev/null | sed -E 's#\.git$##; s#/+$##' |
  awk -F'[/:]' '{print $(NF-1) "/" $NF}') || exit 0
[[ "$repo" == */* ]] || exit 0

runs=$(gh api "repos/$repo/commits/main/check-runs" \
  --jq '.check_runs[] | [.name, .status, (.conclusion // ""), .head_sha] | @tsv' 2>/dev/null) || exit 0

failed=()
sha=""
while IFS=$'\t' read -r name status conclusion head; do
  [[ -n "${name:-}" ]] || continue
  sha=${head:0:7}
  if [[ "$status" == "completed" ]]; then
    case "$conclusion" in
      failure | timed_out | startup_failure) failed+=("$name") ;;
    esac
  fi
done <<<"$runs"

if ((${#failed[@]})); then
  joined=$(printf '%s, ' "${failed[@]}")
  echo "NOTE: checks failed on main ($sha): ${joined%, }. Fix main first, in a fix/ PR" \
    "(docs/dev/WORKFLOW.md, \"Checks\")."
fi
exit 0
