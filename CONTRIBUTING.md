# Contributing

Thanks for your interest. The project is pre-release: the first release, v0.1.0, is in
preparation (the status line of [`README.md`](README.md)). The plan and its progress are in
[`docs/dev/PLAN.md`](docs/dev/PLAN.md).

## Start here

1. Read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and
   [`docs/EVIDENCE-RULES.md`](docs/EVIDENCE-RULES.md): the layers, and the rules that decide which
   verdicts are allowed.
2. Set up the environment: [`docs/dev/DEV-SETUP.md`](docs/dev/DEV-SETUP.md).
3. Run the offline checks: `uv sync && bash scripts/dev/verify.sh`.

## Rules that matter most

- Every script follows [`docs/SCRIPT-CONTRACT.md`](docs/SCRIPT-CONTRACT.md).
- Changes to the evidence rules need an architecture decision record
  ([`docs/decisions/`](docs/decisions/README.md)) and maintainer approval.
- Tests are offline; anything that needs a live service is marked `live`
  ([`docs/TESTING.md`](docs/TESTING.md)).
- No model or LLM API calls in project code, no face recognition, no people search.

## How the project is built

The project is developed with AI coding agents (Claude Code) under a spec-and-test workflow: each
task has a written spec with acceptance criteria, is implemented test-first, checked by an
independent review agent, and merged only with green CI. The maintainer approves architecture and
evidence-rule decisions and runs the real-data validations. The workflow, including how task
specs are archived when a milestone closes, is in [`docs/dev/WORKFLOW.md`](docs/dev/WORKFLOW.md);
the agent instructions are in [`CLAUDE.md`](CLAUDE.md) and [`.claude/`](.claude/settings.json).

Contributions by people, with or without AI tools, follow the same rules: a clear change, tests
that would fail without it, and green checks.

Collaborators who work on the plan with their own Claude Code sessions: set up `irr-dev` as in
[`docs/dev/DEV-SETUP.md`](docs/dev/DEV-SETUP.md), start each session with `/next-task`, and read
"Working in parallel" in [`docs/dev/WORKFLOW.md`](docs/dev/WORKFLOW.md): tasks are claimed
before work starts, so two sessions never take the same one.
