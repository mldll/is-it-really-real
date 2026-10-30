# Development workflow

## Roles

| Role | Responsibilities |
|---|---|
| **Maintainer** | Approves architecture, rules and scope (`[ARCH]` tasks); runs real-data validation (`[MAINTAINER]` tasks); merges PRs that the policy leaves open |
| **Contributor** | A collaborator with write access who runs their own Claude Code sessions on the same plan; takes regular tasks only (see "Working in parallel") |
| **Claude** (coding sessions) | Implements tasks test-first, keeps docs current, self-reviews with subagents, opens and (per policy) merges PRs |

The maintainer reviews architecture and logic, not every line of every diff. Quality is enforced by:
tests derived from acceptance criteria, `scripts/dev/verify.sh`, CI, the `reviewer` subagent, and
the `evidence-auditor` subagent for board changes.

## Task lifecycle

1. **Start a session** on `main` in the `irr-dev` cloud environment. Mode: Auto or Accept edits
   for regular tasks; Plan for `[ARCH]` tasks if the maintainer wants to see the plan first.
2. **`/next-task`** selects an unclaimed task, claims it, loads the spec, and implements it
   test-first.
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
- Branch names: `task/<ID>` for a plan task (the branch is also the task's claim, see "Working
  in parallel"), `fix/<slug>` for a fix found after a task
  merged (the PR names the task it fixes), `docs/<slug>` or `chore/<slug>` for work outside the
  plan. Claude creates them in any session (authorised in `CLAUDE.md`), always from the latest
  `main`.
- Several tasks in one session: finish and merge task A's PR, then branch task B from the updated
  `main`. Never stack branches or put two tasks in one PR.
- Commits on a branch may be small and are authored by the session (cloud sessions sign them as
  Claude); the squash merge replaces them with one commit by the account that merges (the
  maintainer's or a contributor's).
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

## Working in parallel

The maintainer and contributors may run sessions at the same time on the same plan. Each person
uses their own Claude account and their own `irr-dev` environment (`docs/dev/DEV-SETUP.md`).

**Claims.** A task is claimed by the remote branch `task/<ID>`. `scripts/dev/claim.sh take <ID>`
creates it from `origin/main` with a unique claim commit and pushes it; git refuses a second
claim commit on an existing branch, so only one session can win. `claim.sh list` prints the
claimed IDs; `/next-task` skips them. The claim ends when the branch is deleted, normally by the
squash merge.

| Command | Purpose |
|---|---|
| `bash scripts/dev/claim.sh list` | claimed task IDs |
| `bash scripts/dev/claim.sh role` | `maintainer` if the session's GitHub login owns the repository, else `contributor` |
| `bash scripts/dev/claim.sh take <ID>` | claim an unchecked task; exit 3 if already claimed |
| `bash scripts/dev/claim.sh release <ID>` | give up a claim; works from a local machine only (cloud sessions cannot delete branches) |

**Who takes what.** Automatic selection in a contributor session takes only regular (untagged)
tasks. `[ARCH]` tasks and milestone close tasks (`Mx-99`) are taken in the maintainer's sessions,
or by a contributor session only when the maintainer names the task. `[MAINTAINER]` tasks are the
maintainer's alone.

**Merging.** Contributor sessions follow the merge policy below for their tasks. A contributor PR
that changes `CLAUDE.md`, `.claude/`, `.github/`, `docs/dev/WORKFLOW.md`, `docs/EVIDENCE-RULES.md`
or an ADR's status stays open for the maintainer. Before merging, every session merges the
latest `origin/main` into its branch; conflicts in `docs/dev/PLAN.md` keep both sides.

**Stale claims.** A blocked task keeps its claim (the spec says what blocks it). A task given up
without a PR is freed by the maintainer: delete `task/<ID>` on GitHub (Branches page), or run
`claim.sh release <ID>` on a local machine.

**Parallelism comes from the plan.** Only tasks whose dependencies are merged can run in
parallel. While the next task is `[ARCH]` or `[MAINTAINER]`, contributor sessions find nothing
to take and stop.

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
machine, what to look at in the outputs, and a results table. The maintainer runs it, alone or with
a local Claude session, fills in the table (or pastes outputs into a session), and the next task
reads the results.

Real inputs are kept in the git-ignored `validation-media/<ID>/` on the maintainer's machine.
Private inputs reach Linux through a local container, never through a cloud session, and a Claude
session opens them only on the maintainer's explicit instruction
(`docs/dev/validation/README.md`).

The task closes when the results are recorded, in a new PR on `task/<ID>` (the first one merged the
runbook, which ended the claim):

1. Runbook: `Status: done`, `Run by`, the results and the follow-ups.
2. Spec: `Status: done`, "Outcome", "Decisions", and each open follow-up with the milestone or task
   it must be done by. Questions that earlier specs left for this validation are answered here.
3. `docs/dev/PLAN.md`: tick the task. A defect that must be fixed before the milestone can close
   becomes a new task with a spec; other follow-ups wait for the milestone close.

At milestone close the results are summarised in `docs/VALIDATION.md` (public) and the runbook is
deleted. Results never include downloaded media, screenshots of accounts, or links to posts by
private individuals; link published fact-checks instead.
