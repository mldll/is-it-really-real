---
name: finish-task
description: Close the current development task - update PLAN.md and the task spec, commit, push, open a PR with a structured summary, merge according to the merge policy, and report to the User.
disable-model-invocation: true
---

# Finish a task

1. **Gate:** `/verify` must have passed on the final state. If not, run it now and stop on failure.
2. **Task spec** (`docs/tasks/<ID>-*.md`):
   - set `Status: done` (or `Status: awaiting-user` for [ARCH]/[USER] tasks),
   - fill "Outcome" with 3-6 lines: what was built, where, and any deviation from the spec,
   - make sure "Decisions" and "Follow-ups" are current.
3. **`docs/PLAN.md`:** tick the task (`- [x]`) only when its status is `done`. Add new follow-up
   tasks to the right milestone if they are needed before the milestone can finish.
4. **Commit** with a Conventional Commit subject that names the task, for example
   `feat(board): evidence intake with caps and quote checks (M1-02)`.
5. **Push** the branch and **open a PR** whose body contains:
   - Summary (3-6 bullets)
   - Acceptance criteria checklist copied from the spec, each ticked with the test that covers it
   - Verification: the final lines of `scripts/dev/verify.sh` output
   - Reviewer findings: blocking (should be none) and non-blocking
   - Needs User attention: decisions, risks, or validation to run (or "none")
6. **Merge policy** (from `docs/WORKFLOW.md`):
   - Regular tasks: when CI is green and the reviewer found nothing blocking, squash-merge the PR.
   - `[ARCH]` and `[USER]` tasks, and any PR that changes `docs/EVIDENCE-RULES.md`: leave open for
     the User.
   - If merging is not possible from this session, leave the PR open and say so.
7. **Report to the User** in at most 10 lines: task, PR link, merged or waiting, anything needing
   their attention, and the next task ID.
