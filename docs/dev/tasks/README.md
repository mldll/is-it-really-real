# Task specs

Published task specs, one file per task: `<ID>-<slug>.md` (for example
`M1-02-evidence-intake.md`). A spec is published here when it is `ready` (a session may take it)
and deleted by its milestone's close (git history keeps it). Specs are drafted, and the plan is
kept, in the maintainer's private planning repository; `scripts/dev/claim.sh next` selects from
the specs here (`docs/dev/WORKFLOW.md`, "Task lifecycle").

## Template

```markdown
# <ID>: <title>

- Status: ready | in-progress | blocked | awaiting-maintainer | done
- Tags: none (planning tags stay in the private plan; a published task is untagged)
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

"Depends on" may name a task whose spec is archived: it counts as done when its milestone is
closed (a `### Mx <name> (closed <date>)` heading in `docs/VALIDATION.md`).
