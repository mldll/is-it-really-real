#!/usr/bin/env bash
# Task claims for parallel development sessions (docs/dev/WORKFLOW.md, "Working in parallel").
#
# A claim is the remote branch `task/<ID>`. Taking a claim pushes a new, unique commit to that
# branch name; git refuses the push if the branch already exists with another commit, so two
# sessions cannot both take the same task. The claim ends when the branch is deleted: by the
# squash merge ("Automatically delete head branches") or by `release`.
#
# Usage:
#   claim.sh list          print the IDs of claimed tasks, one per line, sorted
#   claim.sh role          print "maintainer" if the GitHub login owns the repository, else "contributor"
#   claim.sh take <ID>     claim an unchecked PLAN.md task and switch to its branch task/<ID>
#   claim.sh release <ID>  give up a claim (deletes the remote branch task/<ID>)
#
# Exit codes: 0 done; 1 git or network error; 2 usage error, unknown or already ticked task;
# 3 the task is already claimed.
set -uo pipefail
cd "$(dirname "$0")/../.."

REMOTE=origin
ID_RE='^M[0-9]+-[0-9]{2}$'

die() {
  printf 'claim: %s\n' "$2" >&2
  exit "$1"
}

remote_tip() { # prints the sha of task/<ID> on the remote, or nothing
  git ls-remote --heads "$REMOTE" "refs/heads/task/$1" | cut -f1
}

list_claims() {
  local refs
  refs=$(git ls-remote --heads "$REMOTE" 'refs/heads/task/*') || die 1 "cannot reach '$REMOTE'"
  [[ -n "$refs" ]] || return 0
  printf '%s\n' "$refs" | sed -E 's#^.*refs/heads/task/##' | { grep -E "$ID_RE" || true; } | sort
}

repo_owner() { # owner part of the remote URL (https, ssh or proxy forms)
  git remote get-url "$REMOTE" | sed -E 's#\.git$##; s#/+$##' | awk -F'[/:]' '{print $(NF-1)}'
}

role() {
  local login owner
  owner=$(repo_owner)
  login=$(gh api user --jq .login 2>/dev/null) || login=""
  # tr, not ${x,,}: macOS ships bash 3.2.
  if [[ -n "$login" && "$(tr '[:upper:]' '[:lower:]' <<<"$login")" == "$(tr '[:upper:]' '[:lower:]' <<<"$owner")" ]]; then
    echo maintainer
  else
    echo contributor
  fi
}

take() {
  local id=$1 tip sha
  [[ "$id" =~ $ID_RE ]] || die 2 "'$id' is not a task ID (expected e.g. M3-02)"
  git fetch --quiet "$REMOTE" main || die 1 "cannot fetch $REMOTE/main"
  # No `grep -q`: it stops reading at the first match, and under pipefail the SIGPIPE of
  # `git show` on a long PLAN.md would read as "not an unchecked task".
  git show "$REMOTE/main:docs/dev/PLAN.md" | grep -E "^- \[ \] $id( |$)" >/dev/null ||
    die 2 "$id is not an unchecked task in docs/dev/PLAN.md on $REMOTE/main"
  tip=$(remote_tip "$id") || die 1 "cannot reach '$REMOTE'"
  [[ -z "$tip" ]] || die 3 "$id is already claimed (branch task/$id exists)"

  git switch --quiet -C "task/$id" "$REMOTE/main" || die 1 "cannot create branch task/$id"
  # The nonce makes the commit unique even for two claims by one author in the same second.
  git commit --quiet --allow-empty -m "chore: claim $id" \
    -m "claim-nonce: $(date +%s)-$$-$RANDOM" || die 1 "cannot create the claim commit"
  sha=$(git rev-parse HEAD)

  if ! git push --quiet "$REMOTE" "HEAD:refs/heads/task/$id" 2>/dev/null; then
    tip=$(remote_tip "$id")
    [[ -n "$tip" && "$tip" != "$sha" ]] && die 3 "$id was claimed by another session first"
    die 1 "push of task/$id failed"
  fi
  [[ "$(remote_tip "$id")" == "$sha" ]] || die 3 "$id was claimed by another session first"
  git branch --quiet --set-upstream-to="$REMOTE/task/$id" 2>/dev/null || true
  echo "claimed $id on branch task/$id"
}

release() {
  local id=$1
  [[ "$id" =~ $ID_RE ]] || die 2 "'$id' is not a task ID (expected e.g. M3-02)"
  [[ -n "$(remote_tip "$id")" ]] || die 2 "$id is not claimed"
  git push --quiet "$REMOTE" --delete "task/$id" || die 1 "cannot delete task/$id"
  echo "released $id"
}

case "${1:-}" in
  list) list_claims ;;
  role) role ;;
  take) [[ $# -eq 2 ]] || die 2 "usage: claim.sh take <ID>"; take "$2" ;;
  release) [[ $# -eq 2 ]] || die 2 "usage: claim.sh release <ID>"; release "$2" ;;
  *) die 2 "usage: claim.sh list | role | take <ID> | release <ID>" ;;
esac
