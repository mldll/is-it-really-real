---
name: close-milestone
description: Close a finished milestone (task Mx-99) - harvest decisions and follow-ups from its task specs and validation runbooks into durable docs, code docstrings, ADRs and the PLAN.md backlog, summarise validation results, then delete the working documents. Use only for an Mx-99 task or when the maintainer runs /close-milestone.
argument-hint: "<milestone, e.g. M1>"
metadata:
  internal: "true"
---

# Close a milestone

Milestone: `$ARGUMENTS` (if empty, the milestone of the selected `Mx-99` task).
Background: `docs/dev/WORKFLOW.md`, "Document lifecycle" and "Milestone close".

The goal is that the working documents can be deleted **without losing anything a future
contributor needs**. Take the time to do this carefully; this task is where knowledge is kept or
lost.

## 1. Preconditions (stop and report if any fails)

1. Every other task of the milestone in `docs/dev/PLAN.md` is ticked `- [x]`, except tasks that
   `PLAN.md` explicitly places after the close (e.g. M7-04).
2. No spec of the milestone has `Status: awaiting-maintainer`, `blocked` or `in-progress`, and no
   ADR created in the milestone is still `proposed`. If one is, tell the maintainer exactly which
   approval or result is missing and stop.
3. Create the branch `task/<Mx>-99-close-milestone` from the latest `main`.
4. Read the release checks (`docs/dev/WORKFLOW.md`, "Checks"); re-run nothing, and never start
   a workflow. Find the "Release checks" section in the milestone's `[MAINTAINER]` runbook
   (`docs/dev/validation/<Mx>-*.md`): the checked commit and the Linux and Windows results.
   - Results recorded and green, and `git diff --name-only <commit> origin/main` lists nothing
     outside `docs/`: continue, and name the commit and results in the PR body.
   - Results missing or red, or files outside `docs/` changed since that commit: stop. Report
     the commit, the results, and the commits since it (`git log --oneline <commit>..origin/main`),
     and ask the maintainer to run the release checks again or to confirm the recorded ones.
   - The milestone has no `[MAINTAINER]` task: stop and ask the maintainer for the release
     checks (template in `docs/dev/validation/README.md`) on the current `main`.

## 2. Inventory

List every working document of the milestone: `docs/dev/tasks/<Mx>-*.md` and
`docs/dev/validation/<Mx>-*.md`. For each, extract every item under "Decisions", "Follow-ups",
"Carried over" and any results table into a working list (keep it in your reply, not in a file).

## 3. Harvest decisions

For each "Decisions" item choose exactly one destination and apply it:

| The decision is... | Destination |
|---|---|
| obvious from the code and its tests | drop it |
| a constraint or non-obvious behaviour of one module or script | the module/function docstring or a short comment at the decision point |
| a rule every script must follow | `docs/SCRIPT-CONTRACT.md` |
| about architecture, data flow or the run directory | `docs/ARCHITECTURE.md` |
| about tests, fixtures or CI | `docs/TESTING.md` or `docs/dev/DEV-SETUP.md` |
| about an external service | `docs/DATA-SOURCES.md` |
| an evidence-rule matter | **do not change** `docs/EVIDENCE-RULES.md` here; add a backlog item tagged `[ARCH]` |
| a significant trade-off with alternatives (architecture, privacy, scope) | a new ADR, `Status: accepted` only if the maintainer already approved it in the milestone, otherwise `proposed` and stop for approval |

Check that each durable doc you touch still matches the code (fix stale statements you notice,
e.g. the script inventory status column).

## 4. Harvest follow-ups

Every open follow-up or "Carried over" item that is not already done goes to the `## Backlog`
section of `docs/dev/PLAN.md`, one line each:

```
- [ ] B-<NNN> (<origin task>) <one-line description> - by: <milestone or task ID, or "any">
```

Use the next free `B-` number. If an item is required before a planned task, also add one line
under that task's spec if the spec exists, or note it for the milestone's `-00` kickoff. Close
backlog items that this milestone finished (`- [x]`, and remove ticked items older than one
milestone).

A follow-up that is an optional idea rather than required work (no milestone it must be done
by) goes to `docs/dev/IDEAS.md` instead, with its use case and trigger (format in that file).

## 5. Validation results

If the milestone has validation runbooks with results, add or update a section in
`docs/VALIDATION.md` (create it if missing, with a one-paragraph intro): milestone, date, what was
validated, platforms, the results table condensed to the essentials, and the issues found with
their backlog IDs. No downloaded media, no account screenshots, no links to posts by private
individuals; link published fact-checks instead. Environment-only validations (e.g. setting up a
cloud environment) get one line, not a table.

## 6. Delete and collapse

1. `git rm` the milestone's specs and runbooks. Keep `docs/dev/tasks/README.md` and
   `docs/dev/validation/README.md`.
2. The archive reference is the `main` commit this branch started from, where the deleted files
   still exist in their final form: `git merge-base HEAD origin/main` (short hash). The files are
   then retrievable with `git show <merge-base>:docs/dev/tasks/<file>`.
3. In `docs/dev/PLAN.md`, replace the milestone's task list with:

   ```
   ## <Mx> <name> - done <YYYY-MM-DD>

   <2-4 sentences: what the milestone delivered, with links to the main durable docs.>
   Task specs and runbooks: `git show <merge-base>:docs/dev/tasks/` (archived at milestone close).
   ```

   Keep the `<Mx>-99` line ticked under it so the plan contract test still sees the task ID.

## 7. Verify and finish

1. Run `/verify`.
2. Ask the `reviewer` subagent to check the PR with this focus: "every Decisions and Follow-ups
   item of the deleted files has a destination; no durable doc contradicts the code".
3. Run `/finish-task`. The PR body must contain a table **Item | Source file | Destination** for
   every decision and follow-up (destination "dropped: obvious from code" is allowed), so the
   maintainer can check in one look that nothing was lost.
4. Report to the maintainer: the PR, the number of items moved per destination, new backlog
   items, and any ADR waiting for approval.
