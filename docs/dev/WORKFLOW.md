# Development workflow

## Roles

| Role | Responsibilities |
|---|---|
| **Maintainer** | Approves architecture, rules and scope (`[ARCH]` tasks); runs real-data validation (`[MAINTAINER]` tasks); merges PRs that the policy leaves open |
| **Claude** (coding sessions) | Implements tasks test-first, keeps docs current, self-reviews with subagents, opens and (per policy) merges PRs |

The maintainer reviews architecture and logic, not every line of every diff. Quality is enforced by:
tests derived from acceptance criteria, `scripts/dev/verify.sh`, CI, the `reviewer` subagent, and
the `evidence-auditor` subagent for board changes.

## Task lifecycle

1. **Start a session** on `main` in the `irr-dev` cloud environment. Mode: Auto or Accept edits
   for regular tasks; Plan for `[ARCH]` tasks if the maintainer wants to see the plan first.
2. **`/next-task`** selects the task, loads the spec, and implements it test-first.
3. **Self-check:** `/verify`, `reviewer` subagent, and `evidence-auditor` when the board or gates
   changed.
4. **`/finish-task`** updates the spec and `PLAN.md`, commits, pushes, opens a PR, merges per
   policy, and reports in at most 10 lines.
5. **Next session** for the next task. `docs/dev/PLAN.md` and the task specs carry all state between
   sessions; nothing important lives only in a chat.

## Task tags

| Tag | Meaning | What Claude does |
|---|---|---|
| (none) | regular implementation task | implement, verify, merge per policy |
| `[ARCH]` | architecture/rules/scope decision | write specs, ADRs or walkthroughs; merge the PR when green (ADR stays `proposed`); stop for maintainer approval before dependent work |
| `[MAINTAINER]` | needs the maintainer (real data, accounts, local machine) | write a runbook in `docs/dev/validation/`; stop |

Each milestone starts with an `-00 [ARCH]` task that expands the outline specs into detailed specs
with acceptance criteria. This is the main maintainer review point for the milestone. Each
milestone ends with an `-99` task that closes it (see "Milestone close").

## Document lifecycle

| Kind | Files | Rule |
|---|---|---|
| **Durable** | `README.md`, `CONTRIBUTING.md`, `docs/*.md`, `docs/decisions/`, `docs/research/`, `cases/`, the skill's `SKILL.md`, `references/`, `data/` | Kept and kept current: every task that changes behaviour updates them |
| **Process** | `CLAUDE.md`, `.claude/`, `docs/dev/PLAN.md`, `docs/dev/WORKFLOW.md`, `docs/dev/DEV-SETUP.md`, `docs/dev/IDEAS.md` | Kept, small and current |
| **Working** | `docs/dev/tasks/*.md`, `docs/dev/validation/*.md` (runbooks) | Temporary: harvested and deleted by the milestone's `-99` task; git history keeps them |

Consequences for every task:

- A task spec is a plan and a work log, not documentation. When a task produces knowledge a
  future contributor needs (a constraint, a format, a non-obvious behaviour), put it in the code
  (docstring, comment at the decision point) or a durable doc in the same PR; the spec's
  "Decisions" section may point there.
- Open follow-ups are recorded in the spec during the milestone and moved to the backlog in
  `docs/dev/PLAN.md` at milestone close, each with the milestone or task it must be done by.
- An option that was considered and deliberately not planned (no deadline, possibly never
  built) goes to `docs/dev/IDEAS.md` with its use case and the trigger that should bring it
  back, not to the backlog.
- Done specs of the current milestone stay in place until the close, because later tasks of the
  same milestone may build on them.

## Milestone close (`Mx-99`)

Runs after every other task of the milestone is done (`[MAINTAINER]` and `[ARCH]` tasks included,
with their results recorded and approvals given). `/next-task` selects it like any other task and
follows `/close-milestone`. In short:

1. Run the `windows` workflow on `main` (see "Windows check"); a red run is fixed first.
2. Harvest every done spec and runbook of the milestone: each "Decisions" item goes to code, a
   durable doc, an ADR, or is dropped as obvious from the code; each open follow-up goes to the
   backlog; validation results go to `docs/VALIDATION.md`.
3. Delete the milestone's specs and runbooks, collapse the milestone in `PLAN.md` to a summary
   that names the commit holding the deleted files.
4. One PR, merged when green. Its body lists where every decision and follow-up went, so the
   maintainer can check that nothing was lost.

Retrieving a deleted spec: `git show <archive-commit>:docs/dev/tasks/<file>` (the commit is named
in `PLAN.md`). Cloud sessions cannot push git tags, so the commit hash is the reference.

## Branches and history

Goal: `main` reads as one commit per task or fix, so the maintainer can review the history in one go.

- **One task = one branch = one PR = one squash commit.** The repository allows squash merging
  only. Commit title: `<type>(<scope>): <summary> (<task ID>) (#<PR>)`; message: 2-4 lines.
- Branch names: `task/<ID>-<slug>` for a plan task, `fix/<slug>` for a fix found after a task
  merged (the PR names the task it fixes), `docs/<slug>` or `chore/<slug>` for work outside the
  plan. Claude creates them in any session (authorised in `CLAUDE.md`), always from the latest
  `main`.
- Several tasks in one session: finish and merge task A's PR, then branch task B from the updated
  `main`. Never stack branches or put two tasks in one PR.
- Commits on a branch may be small and are authored by the session (cloud sessions sign them as
  Claude); the squash merge replaces them with one commit by the maintainer's account.
- A follow-up found during review of the same PR goes into that PR; one found after the merge
  gets its own `fix/` PR.
- Merged branches are deleted (GitHub setting "Automatically delete head branches").

## Merge policy

- Every task type, `[ARCH]` and `[MAINTAINER]` included: Claude squash-merges when CI is green and the
  `reviewer` reports nothing blocking.
- `[ARCH]`: the merge does not mean approval. A new ADR is merged with `Status: proposed` and the
  task spec with `Status: awaiting-maintainer`; tasks that depend on it do not start until the maintainer
  approves (ADR `accepted`, spec `done`, recorded in a small follow-up commit or the next task's
  PR). Changes requested by the maintainer go in a new PR.
- `[MAINTAINER]`: the runbook PR is merged; the task stays `awaiting-maintainer` until the maintainer's results
  are recorded.
- Exception: a PR that changes `docs/EVIDENCE-RULES.md` stays open until the maintainer approves it.
- If a session cannot merge, it leaves the PR open and says so.

## When to ask the maintainer

Only when a choice changes architecture, evidence rules or scope; when a spec is ambiguous in a
way tests cannot settle; or when real-data validation is needed. Otherwise make the conventional
choice, record it under "Decisions" in the task spec, and continue.

## When blocked

Write `Status: blocked` and a `Blocked by:` line in the task spec, commit, push, and tell the maintainer
what is needed in one short paragraph.

## Windows check

The skill's scripts must run on native Windows
([ADR 0006](../decisions/0006-windows-runtime-support.md)). Every `verify.sh` run checks this
statically (`mypy --platform win32`, ruff `PLW1514`); the `windows` workflow
(`.github/workflows/windows.yml`) runs the offline tests on a Windows runner. It is not run on
every PR. Claude triggers it on `main`:

- in each milestone's close task (`Mx-99`), and
- before preparing a `[MAINTAINER]` runbook,

and links the run in that PR or runbook. A red run is fixed before the milestone closes. How to
trigger: the GitHub MCP tool `actions_run_trigger` (`run_workflow`, `workflow_id: windows.yml`,
`ref: main`) or REST `POST repos/OWNER/REPO/actions/workflows/windows.yml/dispatches` with
`{"ref": "main"}`. A PR that changes `windows.yml` runs it automatically.

## Real-data validation (`[MAINTAINER]` tasks)

Claude prepares `docs/dev/validation/<ID>-<slug>.md` with: purpose, exact commands for the local
machine, what to look at in the outputs, and a results table. The maintainer runs it, fills in the
table (or pastes outputs into a session), and the next task reads the results. At milestone close
the results are summarised in `docs/VALIDATION.md` (public) and the runbook is deleted. Results
never include downloaded media, screenshots of accounts, or links to posts by private individuals;
link published fact-checks instead.
