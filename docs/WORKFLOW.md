# Development workflow

## Roles

| Role | Responsibilities |
|---|---|
| **User** | Approves architecture, rules and scope (`[ARCH]` tasks); runs real-data validation (`[USER]` tasks); merges PRs that the policy leaves open |
| **Claude** (coding sessions) | Implements tasks test-first, keeps docs current, self-reviews with subagents, opens and (per policy) merges PRs |

The User reviews architecture and logic, not every line of every diff. Quality is enforced by:
tests derived from acceptance criteria, `scripts/dev/verify.sh`, CI, the `reviewer` subagent, and
the `evidence-auditor` subagent for board changes.

## Task lifecycle

1. **Start a session** on `main` in the `irr-dev` cloud environment. Mode: Auto or Accept edits
   for regular tasks; Plan for `[ARCH]` tasks if the User wants to see the plan first.
2. **`/next-task`** selects the task, loads the spec, and implements it test-first.
3. **Self-check:** `/verify`, `reviewer` subagent, and `evidence-auditor` when the board or gates
   changed.
4. **`/finish-task`** updates the spec and `PLAN.md`, commits, pushes, opens a PR, merges per
   policy, and reports in at most 10 lines.
5. **Next session** for the next task. `docs/PLAN.md` and the task specs carry all state between
   sessions; nothing important lives only in a chat.

## Task tags

| Tag | Meaning | What Claude does |
|---|---|---|
| (none) | regular implementation task | implement, verify, merge per policy |
| `[ARCH]` | architecture/rules/scope decision | write specs, ADRs or walkthroughs; merge the PR when green (ADR stays `proposed`); stop for User approval before dependent work |
| `[USER]` | needs the User (real data, accounts, local machine) | write a runbook in `docs/validation/`; stop |

Each milestone starts with an `-00 [ARCH]` task that expands the outline specs into detailed specs
with acceptance criteria. This is the main User review point for the milestone.

## Branches and history

Goal: `main` reads as one commit per task or fix, so the User can review the history in one go.

- **One task = one branch = one PR = one squash commit.** The repository allows squash merging
  only. Commit title: `<type>(<scope>): <summary> (<task ID>) (#<PR>)`; message: 2-4 lines.
- Branch names: `task/<ID>-<slug>` for a plan task, `fix/<slug>` for a fix found after a task
  merged (the PR names the task it fixes), `docs/<slug>` or `chore/<slug>` for work outside the
  plan. Claude creates them in any session (authorised in `CLAUDE.md`), always from the latest
  `main`.
- Several tasks in one session: finish and merge task A's PR, then branch task B from the updated
  `main`. Never stack branches or put two tasks in one PR.
- Commits on a branch may be small and are authored by the session (cloud sessions sign them as
  Claude); the squash merge replaces them with one commit by the User's account.
- A follow-up found during review of the same PR goes into that PR; one found after the merge
  gets its own `fix/` PR.
- Merged branches are deleted (GitHub setting "Automatically delete head branches").

## Merge policy

- Every task type, `[ARCH]` and `[USER]` included: Claude squash-merges when CI is green and the
  `reviewer` reports nothing blocking.
- `[ARCH]`: the merge does not mean approval. A new ADR is merged with `Status: proposed` and the
  task spec with `Status: awaiting-user`; tasks that depend on it do not start until the User
  approves (ADR `accepted`, spec `done`, recorded in a small follow-up commit or the next task's
  PR). Changes requested by the User go in a new PR.
- `[USER]`: the runbook PR is merged; the task stays `awaiting-user` until the User's results
  are recorded.
- Exception: a PR that changes `docs/EVIDENCE-RULES.md` stays open until the User approves it.
- If a session cannot merge, it leaves the PR open and says so.

## When to ask the User

Only when a choice changes architecture, evidence rules or scope; when a spec is ambiguous in a
way tests cannot settle; or when real-data validation is needed. Otherwise make the conventional
choice, record it under "Decisions" in the task spec, and continue.

## When blocked

Write `Status: blocked` and a `Blocked by:` line in the task spec, commit, push, and tell the User
what is needed in one short paragraph.

## Windows check

The skill's scripts must run on native Windows
([ADR 0006](decisions/0006-windows-runtime-support.md)). Every `verify.sh` run checks this
statically (`mypy --platform win32`, ruff `PLW1514`); the `windows` workflow
(`.github/workflows/windows.yml`) runs the offline tests on a Windows runner. It is not run on
every PR. Claude triggers it on `main`:

- before opening the PR of each milestone's last task, and
- before preparing a `[USER]` runbook,

and links the run in that PR or runbook. A red run is fixed before the milestone closes. How to
trigger: the GitHub MCP tool `actions_run_trigger` (`run_workflow`, `workflow_id: windows.yml`,
`ref: main`) or REST `POST repos/OWNER/REPO/actions/workflows/windows.yml/dispatches` with
`{"ref": "main"}`. A PR that changes `windows.yml` runs it automatically.

## Real-data validation (`[USER]` tasks)

Claude prepares `docs/validation/<ID>-<slug>.md` with: purpose, exact commands for the local
machine, what to look at in the outputs, and a results table. The User runs it, fills in the
table (or pastes outputs into a session), and the next task reads the results.
