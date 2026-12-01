---
name: finish-task
description: Close the current development task - update PLAN.md and the task spec, commit, push, open a PR with a structured summary, merge according to the merge policy, and report to the maintainer.
metadata:
  internal: "true"
---

# Finish a task

1. **Gate:** `/verify` (full tier) must have passed on the final state. If not, run it now and
   stop on failure. The Windows suite runs once per milestone in the release checks of the
   `[MAINTAINER]` task (`docs/dev/WORKFLOW.md`, "Checks"). Never start, re-run, enable or
   disable a GitHub workflow, or change an Actions variable: only the maintainer does (a hook
   blocks it). If the change needs a workflow run (it changes a workflow file, for example),
   ask for it under "Needs maintainer attention", naming the workflow, branch and tier.
2. **Task spec** (`docs/dev/tasks/<ID>-*.md`):
   - set `Status: done` (or `Status: awaiting-maintainer` for [ARCH] tasks, and for [MAINTAINER]
     tasks until the results are recorded),
   - fill "Outcome" with 3-6 lines: what was built, where, and any deviation from the spec,
   - make sure "Decisions" and "Follow-ups" are current.
   - The spec is deleted at milestone close: any decision a future contributor needs must also be
     in the code (docstring or comment) or a durable doc in this PR (`docs/dev/WORKFLOW.md`,
     "Document lifecycle"). A "Decisions" item may simply point there.
3. **`docs/dev/PLAN.md`:** tick the task (`- [x]`) only when its status is `done`. Add new follow-up
   tasks to the right milestone if they are needed before the milestone can finish.
4. **Commit** on the task branch (`task/<ID>`, never another task's branch) with a
   Conventional Commit subject that names the task, for example
   `feat(board): evidence intake with caps and quote checks (M1-02)`. The PR title uses the same
   form; it becomes the squash commit on `main`.
5. **Push** the branch and **open a PR** whose body contains:
   - Summary (3-6 bullets)
   - Acceptance criteria checklist copied from the spec, each ticked with the test that covers it
   - Verification: the final lines of `scripts/dev/verify.sh` output (and of the re-verify,
     with the tier `reverify_tier.sh` printed)
   - Reviewer findings: blocking (should be none) and non-blocking
   - EVIDENCE-RULES edits (only when the PR changes `docs/EVIDENCE-RULES.md`): a table with
     each edit (section, old text, new text) and the decided item it implements (ADR section or
     task-spec decision, with the date the maintainer decided it)
   - Needs maintainer attention: decisions, risks, or validation to run (or "none")
   No attribution trailers or "Generated with" lines in the commit or the PR body.

   In cloud sessions `gh pr ...` subcommands are blocked (they use GraphQL); use the REST API
   through `gh api`, with `OWNER/REPO` taken from `git remote get-url origin`:
   - create: `gh api repos/OWNER/REPO/pulls -f title="..." -f head=BRANCH -f base=main -F body=@pr-body.md`
     (write the body to a temporary file outside the repository first)
   - checks: `gh api repos/OWNER/REPO/commits/SHA/check-runs --jq '.check_runs[] | [.name, .status, .conclusion]'`
   - merge: `gh api -X PUT repos/OWNER/REPO/pulls/NUMBER/merge -f merge_method=squash -f sha=HEAD_SHA -f commit_title="<PR title> (#NUMBER)" -f commit_message="<2-4 line summary>"`

   **PR checks:** a PR has checks only when the repository's CI mode is public; while it is
   private, a PR run's job shows as skipped or no check run exists, and the session's full
   verify is the gate (`docs/dev/WORKFLOW.md`, "Checks"). When the PR has a check run that has
   not been skipped, wait for it: poll at most every 60 seconds, for at most 15 minutes; it must
   be green before the merge.

   **Before merging, bring the branch up to date and re-verify only what is needed:**
   1. `git fetch origin main`, then `bash scripts/dev/reverify_tier.sh` (before merging; it
      compares the branch with the new commits on `main`) and note the tier it prints.
   2. `git merge origin/main` (a merge, not a rebase: the claim branch is already pushed and
      force-push is denied; the squash merge flattens the history anyway). Other sessions merge
      in parallel and every task ticks `docs/dev/PLAN.md`, so a conflict there is expected: keep
      both sides (their ticks and new lines, and yours). Any other conflict means two tasks
      touched the same code: resolve it only if the intent of both sides is clear, otherwise
      leave the PR open and report.
   3. Tier `none`: nothing to run. `static`: `/verify --static`. `full`: `/verify` (full). A
      conflict resolved in code counts as `full`. Push.
   4. Right before the merge call: `git fetch origin main` and
      `git merge-base --is-ancestor origin/main HEAD`. If that fails, `main` moved again: go
      back to 1.

6. **Merge policy** (from `docs/dev/WORKFLOW.md`):
   - Every task type (`[ARCH]` and `[MAINTAINER]` included): when the full verify and the
     re-verify above passed, the PR's checks are green if it has any, and the reviewer found
     nothing blocking, squash-merge the PR. Pass `-f sha=<head sha>` to the merge call, so
     GitHub refuses it if the branch changed after the check. Title `<PR title> (#NUMBER)`, where the PR title
     already ends with the task ID. An `[ARCH]` merge is not approval: the ADR stays `proposed`
     and the spec `awaiting-maintainer` until the maintainer approves.
   - Always pass an explicit `commit_title` and `commit_message` to the squash merge (any tool).
     Without them GitHub writes its default message, which appends a `Co-authored-by:` trailer
     for every commit author other than the merger, and cloud-session commits are authored by
     Claude. The message carries no attribution lines.
   - A PR that changes `docs/EVIDENCE-RULES.md`: merge in a maintainer-role session only as
     `docs/dev/WORKFLOW.md`, "Merge policy" allows it. That needs every edit mapped to a rule the
     maintainer decided (the PR body's "EVIDENCE-RULES edits" table), the `evidence-auditor` with
     nothing blocking, and no edit beyond the decisions. Otherwise ask the maintainer (use case,
     options, behaviour before and after, a recommendation), record the answer, or leave the PR
     open. Contributor sessions leave it open.
   - Contributor sessions (`claim.sh role` prints `contributor`) follow the same policy for the
     tasks they may take. A PR that changes `CLAUDE.md`, `.claude/`, `.github/`,
     `docs/dev/WORKFLOW.md` or an ADR's status: leave open for the maintainer.
   - The merge deletes `task/<ID>` (GitHub setting "Automatically delete head branches"), which
     ends the claim. A PR left open keeps the claim until it is merged or closed.
   - After the merge: `git fetch origin main`. A next task in the same session starts on a new
     branch from `origin/main` (`/next-task` step 3), never on this one.
   - If merging is not possible from this session, leave the PR open and say so.
7. **Report to the maintainer** in at most 10 lines: task, PR link, merged or waiting, anything needing
   their attention, and the next unclaimed task ID (`claim.sh list`).
