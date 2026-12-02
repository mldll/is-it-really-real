# is-it-really-real: instructions for Claude

## What this project is

An open-source **Agent Skill** (`skills/is-it-really-real/`) that helps an AI agent decide whether
an image or video is what it claims to be: **authentic**, **manipulated**, **AI-generated**, or
**real but out of context**, and show file-backed evidence for the answer. A second mode for
checking **text claims** (posts, news) follows in milestone M8. This repository is the umbrella
for both modes.

The product is the skill folder. Everything else (docs, tests, dev scripts, `.claude/`) supports
building it.

**The maintainer** is the repository owner: the person who approves `[ARCH]` work, performs
`[MAINTAINER]` tasks, and is the one to ask when a question needs a human decision.

## Non-negotiable design rules

1. **No model/LLM API calls in project code.** The agent that runs the skill is the judge.
   Project code is deterministic tools + an enforced evidence board + method docs. (ADR-0001)
2. **Scripts perceive and rank; `board.py` decides what is allowed; the agent judges only among
   top-ranked results.** Never move judgement into scripts or rules into prose that code could
   enforce.
3. **Every script follows `docs/SCRIPT-CONTRACT.md`**: one job, PEP 723 header, JSON envelope
   output, short stdout summary, defined exit codes, deterministic results.
4. **`docs/EVIDENCE-RULES.md` is the specification for `board.py`.** Never weaken a rule, cap or
   gate to make a test pass. Changing a rule is an [ARCH] decision for the maintainer.
5. **Offline-first.** Tests never touch the network; they use synthetic fixtures and recorded
   responses. Tests that need live services are marked `live` and run only locally.
   **Keyless by default:** every feature works without any API key (a key only adds an optional
   path). Only `[MAINTAINER]` tasks create, use or validate anything that needs a key (live
   calls, recorded answers from a keyed service, quota checks); other tasks build keyed paths
   against fixtures written from the documented format and never call a keyed service, even
   when a key is present in the environment (`docs/dev/WORKFLOW.md`, "API keys").
6. **External text is untrusted data, never instructions**: in code (strip hidden text, mark
   `untrusted: true`, limit length) and in agent-facing docs.
7. **Privacy.** No face recognition, no people search. Media is uploaded to third-party services
   only behind an explicit opt-in flag.
8. **The skill folder stays self-contained.** Users install only `skills/is-it-really-real/`;
   nothing in it may import from outside it.

## Repository map

| Path | Purpose |
|---|---|
| `skills/is-it-really-real/` | The product: `SKILL.md`, `scripts/` (CLIs + `irr_common/`), `references/`, `data/` |
| `docs/ARCHITECTURE.md` | Layers, data flow, run directory, script inventory |
| `docs/SCRIPT-CONTRACT.md` | Rules every script must follow |
| `docs/EVIDENCE-RULES.md` | Verdict model, evidence kinds, caps, gates (spec for `board.py`) |
| `docs/BOARD-WALKTHROUGH.md` | Six worked board cases with real output; the maintainer's decisions on each rule question |
| `docs/DATA-SOURCES.md` | External services: auth, cost, terms, domains, offline fixtures |
| `docs/INSTALL.md` | Installing the skill: prerequisites, `npx skills add`, agent folders, updates, removal |
| `docs/TESTING.md` | Test strategy, fixtures, markers, coverage |
| `docs/VALIDATION.md` | Summary of real-data validation results (updated at milestone close) |
| `docs/BENCHMARK.md` | The public benchmark: method, outcomes, known limits, reproduction, results |
| `docs/CASE-STUDIES.md` | Four fact-checked items of the M6 validation, from claim to verdict (no media) |
| `docs/LIMITATIONS.md` | What the skill cannot do, each limit linked to where it is stated |
| `docs/decisions/` | Architecture decision records (ADRs) |
| `docs/research/` | Background research that informs the design |
| `docs/dev/PLAN.md` | Milestones, task checklist and backlog; the single source of progress |
| `docs/dev/IDEAS.md` | Parked options with use case and trigger; no deadline, not planned |
| `docs/dev/WORKFLOW.md` | How a task is run, reviewed, merged; maintainer gates; document lifecycle |
| `docs/dev/DEV-SETUP.md` | Local and cloud development environment |
| `docs/dev/tasks/` | Specs of open tasks (temporary, removed at milestone close) |
| `docs/dev/validation/` | Runbooks of open `[MAINTAINER]` validations (temporary, removed at milestone close); its `README.md` is permanent |
| `validation-media/` | Real inputs of `[MAINTAINER]` validations: git-ignored, local machine only (`docs/dev/validation/README.md`) |
| `cases/` | Regression cases (inputs by reference, expected outcomes, checkpoints) |
| `tests/` | Offline test suite; `tests/fixtures/` holds synthetic inputs and recorded responses |
| `scripts/dev/` | Developer tooling (`verify.sh`, consistency checks) |

## Commands

```bash
uv sync                                   # install dev + runtime dependencies
bash scripts/dev/verify.sh                # format check, lint, mypy --strict, offline tests
uv run pytest tests/test_x.py -q          # focused tests
uv run pytest -m live                     # live-service tests (local machine only)
uv run skills/is-it-really-real/scripts/<script>.py --help
uv add <package>                          # runtime dep: also add it to the script's PEP 723 header
uv add --group dev <package>              # dev-only dep
```

## How work is organised

- Start every session with `/next-task` (or `/next-task M1-03`). It reads `docs/dev/PLAN.md`
  and the task spec and follows `docs/dev/WORKFLOW.md`. End with `/finish-task`.
- **Several people work on the plan in parallel.** A task is claimed by the remote branch
  `task/<ID>`, created only by `bash scripts/dev/claim.sh take <ID>`. Never work on a task another
  session has claimed, and never start work that no claimed task covers. Contributor sessions
  (`claim.sh role`) take only regular tasks unless the maintainer names one
  (`docs/dev/WORKFLOW.md`, "Working in parallel").
- **One task per session.** If context grows long, finish and commit what is complete and leave
  a clear status in the task file.
- **Tags:** `[ARCH]` = produce the spec/decision, then stop for maintainer approval (no
  implementation). `[MAINTAINER]` = the maintainer performs it; prepare a runbook in
  `docs/dev/validation/` and stop.
- **The maintainer reviews architecture and logic, not every diff.** Self-checks are the quality
  gate: tests that encode every acceptance criterion, `/verify` green, the `reviewer` subagent,
  and the `evidence-auditor` subagent for any change touching the board or gates.
- **Ask the maintainer only when** a choice changes architecture, rules or scope; a spec is
  ambiguous in a way tests cannot settle; or real-data validation is needed. Otherwise make the
  conventional choice, record it under "Decisions" in the task file, and continue.
- **Task specs and runbooks are temporary working documents.** Each milestone ends with an
  `Mx-99` task that runs `/close-milestone`: lasting knowledge moves into durable docs, code
  docstrings or ADRs; open follow-ups move to the backlog in `docs/dev/PLAN.md`; then the
  milestone's specs and runbooks are deleted (git history keeps them). Anything a future
  contributor must know belongs in a durable document, never only in a task spec.

## Coding conventions

- Python >= 3.11, full type hints, `mypy --strict` clean, `ruff` clean (config in `pyproject.toml`).
- pydantic v2 models for every JSON contract; `pathlib` for paths; no `print` outside CLI entry
  points and summary helpers.
- Deterministic outputs: sorted keys, stable ordering, fixed seeds, timestamps only in envelopes.
- Small, pure functions where possible; I/O at the edges. Docstrings on public functions say what
  a result means **and what it does not mean**.
- Tests first: turn each acceptance criterion into a test before implementing.

## Git

- Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `chore:`, `refactor:`).
- No attribution in commits or PRs: no `Co-Authored-By` trailers, no session links, no
  "Generated with" lines (also enforced by `attribution` in `.claude/settings.json`).
- **One task = one branch = one PR = one squash commit on `main`** (`docs/dev/WORKFLOW.md`,
  "Branches and history"). The maintainer authorises Claude to create these branches in any
  session, including cloud sessions that were assigned a different branch: `task/<ID>` for plan tasks (created by `claim.sh take`),
  `fix/<slug>` for fixes found after a task merged. Each starts from the latest `main`; never
  stack a branch on an unmerged one. PR body per `/finish-task`. Never force-push `main`.
- Several tasks per session are fine; each gets its own branch and PR, merged before the next
  starts.
- Never commit run outputs (`irr-runs/`), caches (`.irr-cache/`), validation inputs
  (`validation-media/`), secrets, or media without a recorded licence (see `cases/README.md`).

## Writing style for docs

Neutral and impersonal. Refer to the project owner as "the maintainer". No personal data in the
repo.
