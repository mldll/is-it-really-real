# 0002. One skill with media and claims modes

- Status: accepted
- Date: 2026-10-22

## Context

Two verification problems share most of their machinery: checking media (images, video) and
checking text claims (posts, articles). Both need ingestion and archiving, search, earliest-copy
timelines, origin clustering, source lists, an evidence board, and a report. Agent Skills are
installed as self-contained folders, so code cannot be shared across two separately installed
skills without publishing a package.

## Decision

- One repository and one skill, `is-it-really-real`, with two modes: `media` (first) and
  `claims` (milestone M8).
- Shared code lives in `skills/is-it-really-real/scripts/irr_common/`.
- `SKILL.md` routes to mode-specific references (`references/media-*.md`,
  `references/claims-*.md`) so the agent loads only what the task needs.

## Consequences

- One install for users; one place for shared fixes.
- `SKILL.md` must stay short and route quickly; detail lives in references.
- The board's targets and gates are mode-aware (media: integrity + context claims; claims mode
  defined in M8).

## Alternatives considered

- **Two skills plus a shared PyPI package:** cleaner separation, but adds a release process and
  version skew between skills. Revisit if the skill folder grows too large.
- **Two separate repositories:** splits users, issues and documentation. Rejected.

### Amendment (2026-12-14, M8-01): claims mode is milestone M9

The maintainer moved claims mode from milestone M8 to M9 on 2026-12-11. M8 is now the open
judgement mode (ADR-0035) and M10 the optional MCP server. Every "M8" of claims mode above
reads M9; the decision is otherwise unchanged. (Since 2026-12-24 the optional MCP server is
M12: M10 holds fixes after claims mode and M11 extends it.)
