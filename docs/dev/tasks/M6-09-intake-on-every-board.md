# M6-09: Every board's subject files measured by intake

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md` section 8.1: the PR waits for the maintainer)
- Depends on: M6-06
- Read first: `docs/decisions/0028-rule-decisions-carried-into-m6.md` (Q3 (b) 1);
  `docs/EVIDENCE-RULES.md` sections 1 and 8.1 ("Every subject file is measured");
  `skills/is-it-really-real/scripts/irr_common/board_timeline.py` (`run_timeline_tags`);
  `tests/test_gates_intake.py` (`write_plain_intake`); `scripts/dev/board_demo.py`;
  `docs/BOARD-WALKTHROUGH.md`

## Goal

ADR-0028 Q3 (b) 1 says every subject file is measured by intake. M6-06 enforces it only when the
run holds at least one intake output, which leaves a stated gap: a run with no intake output at
all reads no metadata or C2PA store of the subject, yet can reach `AUTHENTIC` through
`ORIGIN_TRACED` (an attributed earliest copy). The maintainer chose on 2026-11-20 (after the
M6-06 review, option (b)) to require intake on every board: a subject file that no latest
`irr.intake/1` output of the run measures is a predicate error, so the verdict is `UNVERIFIED`
until `intake.py` has run. The skill's procedure always runs intake first, so real runs are
unaffected; the cost is in tests and the board demo, whose boards hold no intake record.

## Deliverables

- `irr_common/board_timeline.py`: drop the condition `intake_run` in `run_timeline_tags`, so
  every subject file of the board must be in a latest intake output that validates.
- Tests: every test board that reaches a verdict through the board gets a valid intake record
  (`tests/test_gates_intake.write_plain_intake`, or the run fixtures of each module call it);
  about 40 tests in `tests/test_board_cli_check_verdict.py`, `tests/test_board_demo.py`,
  `tests/test_board_fetched_files.py`, `tests/test_board_traced_outputs.py`,
  `tests/test_board_timeline.py`, `tests/test_gates_context_sun.py`,
  `tests/adversarial/test_board_m5_02_attacks.py`, `test_board_m2_12_attacks.py`,
  `test_board_traced_outputs_attacks.py`, and the fixtures of `test_board_m5_05_attacks.py`
  and `tests/test_board_uncited_timelines.py` (measured on 2026-11-20 at `task/M6-06`).
- `scripts/dev/board_demo.py`: each scenario writes a plain intake record of its subject (an
  `irr.intake/1` envelope the production predicate reads as showing no tags), and the
  documented blocks of `docs/BOARD-WALKTHROUGH.md` are regenerated.
- `docs/EVIDENCE-RULES.md` 8.1: the rule without the condition, the stated gap removed; I22.

## Interface

No new code names. The predicate-error note for a subject file is the one M6-06 writes:
`predicate error: input/<name> (a subject file no latest irr.intake/1 output measures): ...`.

## Acceptance criteria

1. A board whose run holds no intake output gives `UNVERIFIED` with that note for each subject
   file, also where `ORIGIN_TRACED` alone would give `AUTHENTIC` (a new test).
2. A board whose subject files are all measured is unchanged (the existing suite passes).
3. `tests/test_board_demo.py` passes against the regenerated walkthrough blocks; every
   scenario reaches its documented outcome.
4. `evidence-auditor` run on the change.

## Out of scope

Requiring `aigen.py` or `forensics.py` records (they stay optional).

## Decisions

## Outcome

## Follow-ups
