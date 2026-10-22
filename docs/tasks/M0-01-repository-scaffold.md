# M0-01: Repository scaffold, documentation and Claude Code configuration

- Status: done
- Tags: none
- Depends on: none
- Read first: `CLAUDE.md`

## Goal

Create the repository structure, development tooling, design documents, task plan and Claude Code
configuration so that implementation can proceed task by task in cloud sessions.

## Deliverables

`CLAUDE.md`, `README.md`, `LICENSE`, `pyproject.toml`, `uv.lock`, `.gitignore`, CI workflow,
`scripts/dev/verify.sh`, `.claude/` (settings, hooks, skills `next-task`, `verify`, `finish-task`,
`new-script`, agents `reviewer`, `evidence-auditor`), `docs/` (plan, architecture, evidence rules,
script contract, data sources, testing, dev setup, workflow, ADRs 0001-0004, research), skill
skeleton (`SKILL.md`, `scripts/irr_common/__init__.py`, `references/`, `data/`), `cases/README.md`,
`tests/test_repo_contracts.py`.

## Acceptance criteria

1. `bash scripts/dev/verify.sh` passes on a fresh clone after `uv sync`.
2. `tests/test_repo_contracts.py` checks skill frontmatter, dev skills, subagents, and
   PLAN/spec consistency.

## Outcome

Scaffold created. `verify.sh` passes (ruff, mypy strict, pytest). No runtime dependencies yet;
tasks add them with `uv add` as needed.
