# M6-09: Every board's subject files measured by intake

- Status: done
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

- **Shared fixtures measure the subject.** Besides the module fixtures the spec names, the shared
  run builders `tests/context_fixtures.make_run` and `tests/gate_records.make_run` write a plain
  intake record (`write_plain_intake`), so every test module built on them keeps testing what it
  tested before (the M5-02 attacks and the sun tests among the spec's list come from there).
- **An audit beyond the failing tests.** Dropping the condition made 163 tests fail, as
  measured at M6-06. A temporary hook logged every test that met the new predicate error while
  passing: about 90 more test functions built boards without intake and asserted a lowered
  verdict or a refusal, which the new error could satisfy for the wrong reason. Their run
  fixtures got a plain intake record too (`test_board_citations`, `test_board_detectors`,
  `test_board_check_attacks`, `test_board_evidence_attacks`, `test_board_invariant_attacks`,
  `test_board_m3_09_attacks`, `test_board_m4_07_attacks`, `test_board_m4_11_attacks`,
  `test_board_m5_03_attacks`, `test_board_m5_06_attacks`, `test_board_m5_08_attacks`,
  `test_gates_aigen_m4_04_attacks`). Left as they are, after reading each: the M6-06 attacks on
  unmeasured files and `test_malformed_record_makes_the_verdict_unverified` (the error is what
  they test), the intake copy attack (add-time refusals only), I5, I13 and I14 of
  `test_board_invariants` (add-time or `check` violations, on unsaved boards), the linked-ledger
  attack (a refused verdict), `test_verdict_and_rank_do_not_depend_on_the_report_mode` (a board
  without evidence, compared across modes).
- **Path of the plain record.** Where a module writes its own test output at
  `intake/intake.json`, the plain record goes to `intake/plain.json`: `RunDir.write_output`
  refuses to replace a recorded output of another schema.
- **The demo's record.** `board_demo.py` builds the record from `IntakeResult` (validated before
  writing: no C2PA store, exiftool metadata without declarations, a JPEG fingerprint of a file
  with no JPEG markers, as the stand-in subject's bytes are) and prints one line for it instead
  of the full result. Every scenario's outcome is unchanged; each walkthrough block gains that
  one line, and the "How to read the output" list says why.
- **What "measures" means (evidence-auditor finding, fixed).** At first a file counted as measured
  when any latest intake output that validates listed its path and sha256. The audit showed six
  ways to reach `AUTHENTIC` through `ORIGIN_TRACED` with a record the intake predicate ignores
  (its `inputs` do not list the file, or it was made with another trust list, AI-rules table or
  source-type table, or before M4-08): the record lifted the error, yet its AI declaration showed
  no `META_AI`. Now `gates.intake.read_files` applies the predicate's own conditions (one helper,
  `_reads`, shared with `intake_tags`), and `_measured` counts only the files it returns; the
  error's reason names the conditions. This only lowers verdicts; EVIDENCE-RULES 8.1 and I22 say
  it. A skill update under a run (a new table) therefore asks for a new `intake.py` run.

## Outcome

`board_timeline.run_timeline_tags` drops the M6-06 condition: a subject file that no latest
intake output measures is a predicate error in every run (`UNVERIFIED` until `intake.py` has run).
Deviation (evidence-auditor): "measures" now means a record the intake predicate reads
(`gates.intake.read_files`, sharing `_reads` with `intake_tags`). Test fixtures (including the
shared `context_fixtures.make_run` and `gate_records.make_run`) write a plain intake record;
`board_demo.py` writes one per scenario and the walkthrough blocks are regenerated. EVIDENCE-RULES
8.1 and I22, TESTING, ARCHITECTURE and ADR-0028's header say it; new tests in
`test_board_uncited_timelines.py` and `tests/adversarial/test_board_m6_09_attacks.py`.

## Follow-ups

- **For the maintainer (stated gap, strict xfail
  `test_an_intake_record_that_read_nothing_measures_the_subject` in
  `tests/adversarial/test_board_m6_09_attacks.py`):** a record the predicate reads counts as
  measuring whatever intake could read of the file, so a record with no metadata extractor
  (`extractor: none`) and a C2PA store the SDK could not parse (`read_error`, `Invalid`) lifts
  the error and `ORIGIN_TRACED` alone gives `AUTHENTIC`. Options: (a) keep (intake ran and
  recorded what it could; a broken store is not evidence of AI); (b) such a file is not measured
  (blocks `AUTHENTIC` for files with a damaged manifest or without exiftool and an image Pillow
  opens). Recommendation: (b) for `extractor: none` (no reading of the metadata at all), (a) for
  a C2PA `read_error` alone, decided with M6-05's real runs.
- **For the maintainer (re-audit, borderline, no test):** after a skill update under a run, an
  exiftool reading made with the old AI-rules table measures nothing and shows no tags; a new
  `intake.py` run without exiftool (Pillow fallback, no declaration) then measures the file
  clean, and `ORIGIN_TRACED` gives `AUTHENTIC`. Consistent with 8.1 ("a record the predicate
  ignores stands in for nothing"), but M6-06's "citing only a fallback reading never hides what
  an exiftool reading shows" then holds only for readings made with the installed tables.
  Option: a sentence in 8.1, or a fallback reading measures a file only when no exiftool
  reading of it exists in the run.
- A broken install (unreadable trust list or AI-rules file) raises `RuntimeError` from
  `read_files` out of `check_board`: no verdict at all (fails closed), unlike predicate failures,
  which are notes (re-audit, minor).
- `SKILL.md` (M6-01) says that `intake.py` runs first and that the verdict stays `UNVERIFIED`
  until it has, also after a skill update under a run (reviewer, non-blocking).
