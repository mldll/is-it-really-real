# 0001. Package as an Agent Skill; no model calls in project code

- Status: accepted
- Date: 2026-10-22

## Context

The tool must work inside the coding agents people already use (Claude Code and others that read
`SKILL.md` and run shell commands). Asking a model "is this real?" directly is unreliable: answers
change between runs, accept false premises, and cite sources that do not say what is claimed.

## Decision

- Ship a standard Agent Skill folder: `SKILL.md`, `references/`, `data/`, and Python scripts run
  with `uv run` (dependencies declared inline with PEP 723).
- Project code never calls a model or LLM API. The agent running the skill is the only model; it
  judges among results the scripts have ranked, under rules the board enforces.
- An MCP server may be added later as a second interface over the same functions.

## Consequences

- Installation is copying one folder; it works across agents.
- Results are reproducible except for the agent's judgement, which is constrained by the board.
- Scripts must be self-explanatory to an agent: clear `--help`, short summaries, JSON outputs.

## Alternatives considered

- **MCP server first:** typed tools, but heavier to install and tied to MCP-capable hosts. Kept as
  a later option.
- **Calling an LLM from scripts (e.g. to classify pages):** hides judgement inside code, adds API
  keys and cost, and makes results less reproducible. Rejected.

### Amendment (2026-12-14, ADR-0035): the open judgement mode

Decided by the maintainer on 2026-12-14 ([ADR-0035](0035-open-judgement-mode.md), "Amendments to
earlier decisions"; implemented by M8-02 to M8-04).

"Results are reproducible except for the agent's judgement, which is constrained by the board"
holds for the strict mode. In the open mode the agent's verdict is not constrained by the board,
only shown beside the board's, and its evidence is.
