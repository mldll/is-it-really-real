# Task specs

One file per task: `<ID>-<slug>.md` (for example `M1-02-evidence-intake.md`). The ID must match
`docs/PLAN.md`.

## Template

```markdown
# <ID>: <title>

- Status: outline | ready | in-progress | blocked | awaiting-user | done
- Tags: [ARCH] | [USER] | none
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

## Milestone kickoff tasks (`Mx-00 [ARCH]`)

A kickoff task may have no spec file of its own. Its deliverable is always the same:

1. Read the milestone's lines in `docs/PLAN.md`, the relevant sections of `ARCHITECTURE.md`,
   `EVIDENCE-RULES.md` (gate tags for the milestone), `DATA-SOURCES.md` (re-verify terms, limits
   and API details of every service the milestone uses, with links), and the results of earlier
   `[USER]` validations in `docs/validation/`.
2. Write a `ready` spec for every task of the milestone using the template above: exact
   interfaces, JSON result models, thresholds with their rationale, acceptance criteria, fixtures
   and recorded responses needed.
3. Write an ADR for any decision that changes architecture, evidence rules, privacy or scope.
4. Add, split or reorder milestone tasks in `PLAN.md` if needed.
5. Open a PR summarising the key decisions in at most 15 bullets; merge it when green (specs
   stay unapproved until the User approves, `docs/WORKFLOW.md`, "Merge policy") and stop for
   User approval before implementing the milestone.
