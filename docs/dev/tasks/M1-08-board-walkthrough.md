# M1-08: Board walkthrough for maintainer sign-off

- Status: done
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

1. **In-process CLI.** Predicates are registered per process, so the demo calls `board.main`
   through `run_main` in its own process (the script entry point's path) instead of spawning
   `uv run board.py`; outputs, exit codes and error messages are identical.
2. **Deterministic transcript.** Fixed run IDs (`20260301T120000Z-0000000<n>`), fixed file
   contents and the temporary directory printed as `<run>`; the test still normalises run IDs
   and timestamps (AC1).
3. **Demo predicates** follow the section 7 conditions in simplified form on made-up result
   shapes (`irr.test/1`); they are not the M2/M3 output schemas, and the document says so.
4. **Scenario 2** adds a quote from the same page as the earlier copy, and **scenario 4** shows
   the verdict before and after the merge (`--out report/verdict-before-merge.json`): both make
   a rule visible that the maintainer is asked about (Q4, Q5).
5. **Scenario 5** pairs a signed capture with unsigned XMP AI metadata (`META_AI`) rather than
   `C2PA_AI`: the realistic case, and the one ADR-0008 decided.
6. The questions also list the two open verdict-rule gaps the test suite records as strict
   xfails (Q10, Q11). Other open `[ARCH]` items (B-013 origin aliases, invented families,
   B-020 predicate errors) stay with M2-00 and M3-00, where they are scheduled.
7. After the `reviewer` pass: the primer, scenario 2, Q1-Q4 state the confidence rule as the
   code applies it (two origins among the items carrying the deciding tag), and the test
   normalises only envelope `created_at` values, not the dates the scenarios are about.

## Outcome

Approved by the maintainer on 2026-10-27: all current rules kept (Q1-Q11), including the
refusal of markup files for quotes (Q9).

`scripts/dev/board_demo.py` builds the six scenarios through `board.py` (about 2 s, offline);
`docs/dev/validation/M1-08-board-walkthrough.md` holds each story, the real commands and
output, a one-line why, a summary table and eleven questions (current value and trade-off).
`tests/test_board_demo.py` keeps the document in sync and checks offline, the 10 s limit and
each scenario's outcome. `docs/TESTING.md` notes the demo's `irr.test/1` predicates. Every
scenario reaches the outcome the spec names; no rule or board code changed.

## Follow-ups

- M1-99: the walkthrough is a working document that `/close-milestone` deletes, but
  `tests/test_board_demo.py` reads it. Either move it to a durable doc (for example
  `docs/BOARD-WALKTHROUGH.md`, updated with the maintainer's answers) and point the test
  there, or delete the demo and its test with it.
- `board.py rank` lists each detector group at its own strength but does not show that the
  detector cap reduced their total (scenario 1: two groups of 3 count as `ln 5`, not `ln 9`);
  the score is right, the summary hides why. `GroupContribution.detector_contribution` is in
  `rank --json` already.
- EVIDENCE-RULES section 4 says `.html` quotes are matched against extracted visible text, but
  the code refuses `.html` (since M1-02) and `.md` (since M1-07) for quotes (walkthrough Q9).
  The maintainer kept the refusal (2026-10-27): align the section 4 wording with the code at
  M1-99 (an EVIDENCE-RULES PR, open until approved).
