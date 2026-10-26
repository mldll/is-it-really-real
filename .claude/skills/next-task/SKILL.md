---
name: next-task
description: Start the next development task from docs/dev/PLAN.md (or the task ID given as an argument), load its spec, and work it through to a verified, committed result following docs/dev/WORKFLOW.md.
argument-hint: "[task-id]"
disable-model-invocation: true
---

# Start a task

Follow these steps in order. Do not skip the stopping points.

## 1. Select the task

1. Read `docs/dev/PLAN.md`.
2. If an argument was given (`$ARGUMENTS`), select that task ID.
3. Otherwise select the **first unchecked task** (`- [ ]`) whose listed dependencies are all
   checked (tasks of a milestone collapsed as `done` count as checked), skipping tasks tagged
   `[MAINTAINER]`.
4. If a skipped `[MAINTAINER]` task blocks the selected task (it appears in its "Depends on"),
   stop and tell the maintainer which `[MAINTAINER]` task is needed and where its runbook is.
5. A milestone close task (`Mx-99`) depends on every other task of its milestone (except tasks
   `PLAN.md` places after it). If it is the first unchecked task but some of those are unchecked
   or awaiting the maintainer, report what is missing and select nothing else from later
   milestones.
6. State the selected task ID and title in one line.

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

## 3. Create the task branch

`git fetch origin main && git checkout -B task/<ID>-<slug> origin/main` (`docs/dev/WORKFLOW.md`,
"Branches and history"). Do this even if the session was assigned another branch, and for each
further task in the same session after the previous task's PR is merged.

## 3a. Branch on the task type

- **`[ARCH]` task:** produce the deliverable named in the spec (expanded task specs, an ADR, a
  walkthrough). Run `/verify` (docs-only changes still must keep tests green). Then run
  `/finish-task`: the PR is merged when green, with the ADR `proposed` and the spec
  `awaiting-maintainer`. **Stop** and ask the maintainer to approve or comment. Do not implement code, and do
  not start tasks that depend on the decision until it is approved.
- **`[MAINTAINER]` task:** first run the `windows` workflow on `main` and link the run in the runbook
  (`docs/dev/WORKFLOW.md`, "Windows check"). Then write or update the runbook
  `docs/dev/validation/<ID>-*.md` with exact commands, expected observations, and a results table
  for the maintainer to fill in. Run `/finish-task` (the PR is merged when green) and stop.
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
