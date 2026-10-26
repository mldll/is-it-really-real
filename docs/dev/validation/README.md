# Real-data validation

Runbooks and results for `[MAINTAINER]` tasks. One file per task: `<task-id>-<slug>.md`.

Platforms ([ADR 0006](../../decisions/0006-windows-runtime-support.md)): from M2-08 on, every
runbook includes a run in Claude Code on native Windows and one in a Linux product (Cowork or a
cloud session), and its results table has a `Platform` column. Before preparing a runbook,
Claude runs the `windows` workflow on `main` and links the run (`docs/dev/WORKFLOW.md`).

## Runbook template

```markdown
# <task-id>: <title>

- Status: ready | done
- Prepared by: Claude, <date>
- Run by: Maintainer, <date>

## Purpose
What this validation must show.

## Prerequisites
Local tools, keys, inputs (with how to obtain them).

## Steps
1. Exact command.
2. Exact command.

## What to check
- Observable outcome 1 (where to look, what counts as pass).

## Results (filled in by the maintainer)
| Input | Platform | Expected | Observed | Pass? | Notes |
|---|---|---|---|---|---|

## Follow-ups
Issues found and the tasks created for them.
```
