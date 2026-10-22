# Real-data validation

Runbooks and results for `[USER]` tasks. One file per task: `<task-id>-<slug>.md`.

## Runbook template

```markdown
# <task-id>: <title>

- Status: ready | done
- Prepared by: Claude, <date>
- Run by: User, <date>

## Purpose
What this validation must show.

## Prerequisites
Local tools, keys, inputs (with how to obtain them).

## Steps
1. Exact command.
2. Exact command.

## What to check
- Observable outcome 1 (where to look, what counts as pass).

## Results (filled in by the User)
| Input | Expected | Observed | Pass? | Notes |
|---|---|---|---|---|

## Follow-ups
Issues found and the tasks created for them.
```
