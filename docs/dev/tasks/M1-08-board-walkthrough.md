# M1-08: Board walkthrough for maintainer sign-off

- Status: ready
- Tags: [ARCH]
- Depends on: M1-07
- Read first: `docs/EVIDENCE-RULES.md`, `docs/decisions/0004-gated-two-axis-verdicts.md`

## Goal

The maintainer can judge whether the verdict rules behave sensibly by reading concrete scenarios with
real command output, without reading the code.

## Deliverables

- `scripts/dev/board_demo.py`: registers demo predicates for `irr.test/1`, builds each scenario
  in a temporary run directory through the real `board.py` CLI, and prints the commands and
  outputs
- `docs/dev/validation/M1-08-board-walkthrough.md`: for each scenario, the story in two sentences,
  the board commands, the `verdict` output, and a one-line "why"

Scenarios:

1. **Looks AI, nothing else:** two detector items and an observation support `H:ai_generated` ->
   `UNVERIFIED`, with the missing-gate note.
2. **Old photo, new claim:** a near-duplicate first seen two years before the claimed date
   contradicts the time claim -> `OUT_OF_CONTEXT`.
3. **Signed AI provenance:** a C2PA AI declaration -> `AI_GENERATED`.
4. **Ten copies, one source:** ten pages from one origin (and a merged mirror) support a claim ->
   counted once; claim stays `UNVERIFIED`.
5. **Conflict:** capture provenance and AI provenance both present -> `UNVERIFIED` with conflict.
6. **Tampering:** a cited file is edited after the evidence was added -> verdict refused.

## Acceptance criteria

1. `uv run python scripts/dev/board_demo.py` runs offline in under 10 seconds and reproduces the
   outputs in the walkthrough document exactly (a test compares them, ignoring timestamps and
   run IDs).
2. The document ends with the questions the maintainer should answer (thresholds `T`, caps, gate
   choices), each with the current value and the trade-off.
3. PR merged when green; the spec stays `awaiting-maintainer` until the maintainer signs off.

## Out of scope

Changing rules. Proposed changes go into the PR description as options.

## Decisions

## Outcome

## Follow-ups
