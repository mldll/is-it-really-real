---
name: next-task
description: Start the next published development task (docs/dev/tasks/, or the task ID given as an argument), load its spec, and work it through to a verified, committed result following docs/dev/WORKFLOW.md.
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

The task list is the published specs (`docs/dev/tasks/<ID>-*.md` on `origin/main`): a task can
be taken when its spec says `Status: ready`. Planning work (the plan, milestone kickoffs,
`[ARCH]` and `[MAINTAINER]` tasks, milestone closes) is not done in this repository
(`docs/dev/WORKFLOW.md`, "Task lifecycle").

1. `bash scripts/dev/claim.sh role` gives this session's role (`maintainer` or `contributor`);
   `bash scripts/dev/claim.sh list` gives the claimed task IDs. Both roles take published tasks.
2. If an argument was given (`$ARGUMENTS`), select that task ID. If its spec is not published
   and `ready`, or it is claimed, stop and say so; do not pick another task.
3. Otherwise `bash scripts/dev/claim.sh next` prints the first ready, unclaimed task whose
   dependencies are done (a `done` spec, or a milestone `docs/VALIDATION.md` lists as closed).
   Select it.
4. If it prints nothing, stop and report the claimed tasks and the ready specs that wait for a
   dependency. Do not start work outside the published tasks to stay busy.
5. **Claim it:** `bash scripts/dev/claim.sh take <ID>`. It creates the branch `task/<ID>` from
   `origin/main` with a claim commit and pushes it. Exit 3 means another session claimed it
   first: go back to step 3 (without an argument) or stop (with one). Exit 1 or 2: stop and report.
6. State the selected task ID, title and role in one line.

## 2. Load context

1. Read the task spec `docs/dev/tasks/<ID>-*.md`.
   A spec that names an open question for the maintainer, or contradicts the code in a way the
   spec cannot settle: stop and ask (`docs/dev/WORKFLOW.md`, "When to ask the maintainer").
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
