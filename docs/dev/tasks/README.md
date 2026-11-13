# Task specs

One file per task: `<ID>-<slug>.md` (for example `M1-02-evidence-intake.md`). The ID must match
`docs/dev/PLAN.md`.

## Template

```markdown
# <ID>: <title>

- Status: outline | ready | in-progress | blocked | awaiting-maintainer | done
- Tags: [ARCH] | [MAINTAINER] | none
- Depends on: <IDs>
- Read first: <docs and code paths>

## Goal
One paragraph: what exists after this task and why it matters.

## Deliverables
Files to add or change.

## Interface
CLI flags, functions, data models, JSON shapes. Exact names.

## Acceptance criteria
Numbered, each testable. Each maps to at least one test.

## Out of scope
What not to do in this task.

## Decisions
Filled in during implementation: judgement calls and why.

## Outcome
Filled in by /finish-task: what was built, deviations from the spec.

## Follow-ups
Non-blocking issues found during the task.
```

`Status: outline` specs contain only Goal and a sketch; the milestone's `-00` [ARCH] task turns
them into `ready` specs.

"Depends on" may name a task of a closed milestone (collapsed as `done` in `docs/dev/PLAN.md`);
such a dependency counts as done.

## Milestone kickoff tasks (`Mx-00 [ARCH]`)

A kickoff task may have no spec file of its own. Its deliverable is always the same:

1. Read the milestone's lines in `docs/dev/PLAN.md` **and every backlog item targeted at this
   milestone or its tasks**, the relevant sections of `ARCHITECTURE.md`, `EVIDENCE-RULES.md`
   (gate tags for the milestone), `DATA-SOURCES.md` (re-verify terms, limits and API details of
   every service the milestone uses, with links), and earlier validation results in
   `docs/VALIDATION.md`. Each targeted backlog item becomes part of a task spec (or a new task)
   and is ticked in the backlog with a pointer to that task. Also read the ideas in
   `docs/dev/IDEAS.md` whose trigger names this milestone or its subject, and record for each
   whether it is taken up (task or backlog item) or stays parked.
2. Write a `ready` spec for every task of the milestone using the template above: exact
   interfaces, JSON result models, thresholds with their rationale, acceptance criteria, fixtures
   and recorded responses needed.
3. Write an ADR for any decision that changes architecture, evidence rules, privacy or scope.
4. Add, split or reorder milestone tasks in `PLAN.md` if needed.
5. Open a PR summarising the key decisions in at most 15 bullets; merge it when verify passes
   (`docs/dev/WORKFLOW.md`, "Checks"; specs stay unapproved until the maintainer approves,
   "Merge policy") and stop for maintainer approval before implementing the milestone.

## Milestone close tasks (`Mx-99`)

No spec file. `/next-task` runs `/close-milestone Mx` (`.claude/skills/close-milestone/`), which
harvests the milestone's specs and runbooks and then deletes them. This directory therefore only
ever holds the specs of the current and future milestones.
