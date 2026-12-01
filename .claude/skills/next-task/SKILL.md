---
name: next-task
description: Start the next development task from docs/dev/PLAN.md (or the task ID given as an argument), load its spec, and work it through to a verified, committed result following docs/dev/WORKFLOW.md.
argument-hint: "[task-id]"
disable-model-invocation: true
metadata:
  internal: "true"
---

# Start a task

Follow these steps in order. Do not skip the stopping points.

## 1. Select and claim the task

Several sessions (the maintainer's and contributors') may work at the same time. A task belongs
to the session that holds its claim, the remote branch `task/<ID>` (`docs/dev/WORKFLOW.md`,
"Working in parallel"). Never work on a task another session has claimed.

1. `git fetch origin main`, then read `docs/dev/PLAN.md` from `origin/main`
   (`git show origin/main:docs/dev/PLAN.md`), not from a possibly stale checkout.
2. `bash scripts/dev/claim.sh role` gives this session's role (`maintainer` or `contributor`);
   `bash scripts/dev/claim.sh list` gives the claimed task IDs.
3. If an argument was given (`$ARGUMENTS`), select that task ID. A contributor session may not
   select a `[MAINTAINER]` task. If it is claimed, stop and say so; do not pick another task.
4. Otherwise select the **first unchecked task** (`- [ ]`) that is not claimed and whose listed
   dependencies are all checked (tasks of a milestone collapsed as `done` count as checked; a
   claimed but unmerged dependency is not checked). Skip tasks tagged `[MAINTAINER]`. A
   contributor session also skips `[ARCH]` tasks and milestone close tasks (`Mx-99`); those are
   taken only in the maintainer's sessions or when the maintainer names them as the argument.
5. If a skipped `[MAINTAINER]` task blocks the selected task (it appears in its "Depends on"),
   stop and tell the maintainer which `[MAINTAINER]` task is needed and where its runbook is.
6. A milestone close task (`Mx-99`) depends on every other task of its milestone (except tasks
   `PLAN.md` places after it). If it is the first unchecked task but some of those are unchecked,
   claimed or awaiting the maintainer, report what is missing and select nothing else from later
   milestones.
7. If no task is selectable (everything open is claimed, blocked by dependencies, or reserved
   for the maintainer), stop and report the claimed tasks and what blocks the rest. Do not
   start work outside the plan to stay busy.
8. **Claim it:** `bash scripts/dev/claim.sh take <ID>`. It creates the branch `task/<ID>` from
   `origin/main` with a claim commit and pushes it. Exit 3 means another session claimed it
   first: go back to step 4 (without an argument) or stop (with one). Exit 1 or 2: stop and report.
9. State the selected task ID, title and role in one line.

## 2. Load context

1. Read the task spec `docs/dev/tasks/<ID>-*.md`.
   - Milestone kickoff tasks (`Mx-00 [ARCH]`) may have no spec file: follow "Milestone kickoff
     tasks" in `docs/dev/tasks/README.md`, including the backlog items targeted at the milestone.
   - Milestone close tasks (`Mx-99`) have no spec file: run `/close-milestone Mx` and follow it
     instead of steps 3a-6 below.
   - Any other task whose spec is missing or has `Status: outline`: stop. Report that the
     milestone's `-00` [ARCH] task must expand the specs first.
2. Read every document listed under "Read first" in the spec, plus `docs/SCRIPT-CONTRACT.md`
   when the task adds or changes a script, and `docs/EVIDENCE-RULES.md` when it touches the
   board, gates, or verdicts.
3. Check the code that the spec names, so the plan matches what exists.

## 3. Work on the task branch

`claim.sh take` already switched to `task/<ID>`, created from the latest `origin/main`
(`docs/dev/WORKFLOW.md`, "Branches and history"). This holds even if the session was assigned
another branch. Commit and push only to this branch. For a further task in the same session,
start again at step 1 after the previous task's PR is merged.

If the task cannot be finished in this session, push what is complete with a clear status in the
spec (`Status: blocked` and `Blocked by:` when blocked); the claim stays. To give a task up
entirely, say so in the report: cloud sessions cannot delete branches, so the maintainer deletes
`task/<ID>` on GitHub (or runs `claim.sh release <ID>` locally) to free it.

## 3a. Branch on the task type

- **`[ARCH]` task:** produce the deliverable named in the spec (expanded task specs, an ADR, a
  walkthrough). Run `/verify` (docs-only changes still must keep tests green). Then run
  `/finish-task`: the PR is merged when verify passes (`docs/dev/WORKFLOW.md`, "Checks"), with the ADR `proposed` and the spec
  `awaiting-maintainer`. **Stop** and ask the maintainer to approve or comment. Do not implement code, and do
  not start tasks that depend on the decision until it is approved.
- **`[MAINTAINER]` task:** write or update the runbook `docs/dev/validation/<ID>-*.md` with
  exact commands, expected observations, and a results table for the maintainer to fill in, plus
  the milestone's "Release checks" section from the template in `docs/dev/validation/README.md`
  (the full suite on Linux and the Windows suite, run by the maintainer once per milestone;
  `docs/dev/WORKFLOW.md`, "Checks"). Do not start any workflow. Run `/finish-task` (the PR is
  merged when verify passes) and stop.
- **Regular task:** continue with step 4.

## 4. Plan briefly, then implement test-first

1. Write a short plan in your reply: files to add/change, tests mapped to each acceptance
   criterion, risks. Do not wait for approval unless the session is in Plan mode or the plan
   deviates from the spec.
2. Write the tests for every acceptance criterion first; confirm they fail for the right reason.
3. Implement until the tests pass. Keep the script contract and evidence rules intact.
4. Update docs the task affects (`ARCHITECTURE.md` script inventory, `DATA-SOURCES.md`,
   references), and record any judgement calls under "Decisions" in the task spec.

## 5. Check your own work

1. Run `/verify`. Fix failures; never weaken a rule or delete a test to get green.
2. Ask the `reviewer` subagent to review the change against the task spec.
3. If the change touches `board.py`, gate predicates, verdict derivation, or
   `docs/EVIDENCE-RULES.md`, also ask the `evidence-auditor` subagent.
4. Fix blocking findings; list non-blocking ones under "Follow-ups" in the task spec.

## 6. Finish

Run `/finish-task`.
