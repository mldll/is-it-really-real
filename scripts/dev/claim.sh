#!/usr/bin/env bash
# Claims and selection of published tasks for parallel development sessions (docs/dev/WORKFLOW.md,
# "Working in parallel").
#
# The task list is the published specs on origin/main: `docs/dev/tasks/<ID>-<slug>.md`. A task can be
# taken when its spec says `Status: ready`. A claim is the remote branch `task/<ID>`. Taking a claim
# pushes a new, unique commit to that branch name; git refuses the push if the branch already exists
# with another commit, so two sessions cannot both take the same task. The claim ends when the branch
# is deleted: by the squash merge ("Automatically delete head branches") or by `release`.
#
# A "Depends on" task is done when its spec says `Status: done`, or when its milestone is closed:
# `docs/VALIDATION.md` has a `### Mx <name> (closed <date>)` heading (the milestone's specs are
# archived then). A task with neither, for example one never published, is not done.
#
# Usage:
#   claim.sh list          print the IDs of claimed tasks, one per line, sorted
#   claim.sh role          print "maintainer" if the GitHub login owns the repository, else "contributor"
#   claim.sh next          print "<ID>: <title>" of the first ready, unclaimed task whose dependencies
#                          are done (by milestone, then number), or nothing
#   claim.sh take <ID>     claim a published, ready task and switch to its branch task/<ID>
#   claim.sh release <ID>  give up a claim (deletes the remote branch task/<ID>)
#
# Exit codes: 0 done; 1 git or network error; 2 usage error, or not a published, ready task;
# 3 the task is already claimed.
set -uo pipefail
cd "$(dirname "$0")/../.."

REMOTE=origin
TASKS=docs/dev/tasks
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

spec_path() { # prints the path of $1's spec on $REMOTE/main, or nothing
  git ls-tree --name-only "$REMOTE/main" "$TASKS/" | awk -v prefix="$TASKS/$1-" '
    index($0, prefix) == 1 && /\.md$/ && !found { print; found = 1 }'
}

# The whole file is read before matching (no `grep -q`, no early `exit` in awk): under pipefail a
# reader that stops early kills `git show` with SIGPIPE on a long file.
spec_field() { # prints the first word of field $2 ("Status") in $1's spec, or nothing
  local path
  path=$(spec_path "$1")
  [[ -n "$path" ]] || return 0
  git show "$REMOTE/main:$path" | awk -v field="- $2: " '
    index($0, field) == 1 && !found { split(substr($0, length(field) + 1), w, " "); print w[1]; found = 1 }'
}

spec_status() { spec_field "$1" Status; }

spec_title() { # prints the spec's first heading without "# "
  git show "$REMOTE/main:$(spec_path "$1")" | awk '/^# / && !found { print substr($0, 3); found = 1 }'
}

spec_depends() { # prints the task IDs named in $1's "Depends on" field, its wrapped lines included
  git show "$REMOTE/main:$(spec_path "$1")" | awk '
    /^- Depends on:/ { on = 1; print; next }
    on && /^  / { print; next }
    { on = 0 }' | grep -oE 'M[0-9]+-[0-9]{2}' || true
}

closed_milestones() { # prints the milestones docs/VALIDATION.md lists as closed, e.g. "M6"
  git show "$REMOTE/main:docs/VALIDATION.md" 2>/dev/null |
    sed -n -E 's/^### (M[0-9]+) .*\(closed [0-9]{4}-[0-9]{2}-[0-9]{2}\).*$/\1/p'
}

is_done() { # $1 task ID, $2 closed milestones (one per line)
  [[ "$(spec_status "$1")" == done ]] && return 0
  printf '%s\n' "$2" | grep -Fx "${1%%-*}" >/dev/null
}

next_task() {
  local closed claimed id dep ok
  git fetch --quiet "$REMOTE" main || die 1 "cannot fetch $REMOTE/main"
  closed=$(closed_milestones)
  claimed=$(list_claims) || exit 1
  for id in $(git ls-tree --name-only "$REMOTE/main" "$TASKS/" |
    sed -n -E "s#^$TASKS/(M[0-9]+-[0-9]{2})-.*\.md\$#\1#p" | sort -t- -k1.2,1n -k2,2n); do
    [[ "$(spec_status "$id")" == ready ]] || continue
    printf '%s\n' "$claimed" | grep -Fx "$id" >/dev/null && continue
    ok=1
    for dep in $(spec_depends "$id"); do
      [[ "$dep" == "$id" ]] && continue
      is_done "$dep" "$closed" || { ok=0; break; }
    done
    if [[ $ok == 1 ]]; then
      echo "$id: $(spec_title "$id" | sed -E "s/^$id: //")"
      return 0
    fi
  done
}

take() {
  local id=$1 tip sha
  [[ "$id" =~ $ID_RE ]] || die 2 "'$id' is not a task ID (expected e.g. M3-02)"
  git fetch --quiet "$REMOTE" main || die 1 "cannot fetch $REMOTE/main"
  [[ "$(spec_status "$id")" == ready ]] || die 2 "$id is not a published, ready task on $REMOTE/main"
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
  next) [[ $# -eq 1 ]] || die 2 "usage: claim.sh next"; next_task ;;
  take) [[ $# -eq 2 ]] || die 2 "usage: claim.sh take <ID>"; take "$2" ;;
  release) [[ $# -eq 2 ]] || die 2 "usage: claim.sh release <ID>"; release "$2" ;;
  *) die 2 "usage: claim.sh list | role | next | take <ID> | release <ID>" ;;
esac
