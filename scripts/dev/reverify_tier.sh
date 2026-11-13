#!/usr/bin/env bash
# Which verify tier a branch needs again before it is merged (docs/dev/WORKFLOW.md, "Checks";
# ADR-0024, decision 4). Run on the task branch after `git fetch origin main` and before
# `git merge origin/main`.
#
# Prints one word:
#   none    main has no commit the branch lacks: the last full verify still holds
#   static  main moved, but the branch or the new commits on main change only files under docs/
#   full    both the branch and the new commits on main change files outside docs/: two code
#           changes meet for the first time, so the whole suite runs again
# Usage: reverify_tier.sh [<main-ref>]   (default origin/main)
# Exit codes: 0 done; 1 git error; 2 usage error.
set -uo pipefail

(($# <= 1)) || { echo "usage: reverify_tier.sh [<main-ref>]" >&2; exit 2; }
main=${1:-origin/main}

git rev-parse --verify --quiet "$main^{commit}" >/dev/null || { echo "reverify: unknown ref $main" >&2; exit 1; }
behind=$(git rev-list --count "HEAD..$main") || exit 1
if [[ "$behind" == "0" ]]; then
  echo none
  exit 0
fi

base=$(git merge-base HEAD "$main") || { echo "reverify: no merge base with $main" >&2; exit 1; }
outside_docs() { # names of changed files outside docs/ between two commits
  local names
  names=$(git diff --name-only "$1" "$2") || return 1
  grep -v -E '^docs/' <<<"$names" || true
}
ours=$(outside_docs "$base" HEAD) || exit 1
theirs=$(outside_docs "$base" "$main") || exit 1

if [[ -n "$ours" && -n "$theirs" ]]; then
  echo full
else
  echo static
fi
