# 0011. Script outputs are tied to script runs and to the subject; families are declared per schema

- Status: proposed
- Date: 2026-10-27

## Context

A gate tag is computed from a cited output envelope (EVIDENCE-RULES section 7). Today the board
accepts any `.json` file in the run that has the form of an envelope with this run's `run_id`:
an envelope written by hand, or copied from an earlier run and edited, yields the same tags as
one written by `intake.py`. Four backlog items describe the gaps:

- **B-014** (direction approved by the maintainer on 2026-10-26): tie outputs to script runs
  before the first production predicate (M2-07). `write_envelope` records each output in a
  ledger; `computed` intake and gate evaluation require a ledger entry, and the output must trace
  to a subject file.
- **B-036:** the board's own outputs (`irr.board/1`, `irr.verdict/1`, `irr.check/1`,
  `irr.rank/1`) are envelopes of the run; a `computed` item may cite an earlier
  `report/verdict.json`.
- **B-024:** the family of a `computed` item is free text; three items citing one
  `intake.json` with three invented families form three groups (3 ln 20 instead of ln 20).
  Strict xfail `test_invented_families_do_not_multiply_one_computed_output`.
- B-014 also asks each milestone kickoff to decide, per output, whether `verdict` re-runs
  deterministic offline outputs and compares results.

## Decision

1. **Ledger.** Scripts write outputs through `RunDir.write_output(path, envelope)`, which writes
   the envelope atomically and then appends one line to `<run>/.irr/outputs.jsonl`:
   `{"path", "sha256", "schema", "tool", "tool_version"}` (canonical JSON, one object per line,
   path relative to the run). `--out` may not name anything under `.irr/` (refused like
   `input/`, exit 4). A later write to the same path appends a new line; the latest line for a
   path is the one that counts.
2. **Recorded output.** A file is a *recorded output* when its current sha256 equals the
   `sha256` of the latest ledger line for its path and its schema matches that line. The
   board's own schemas (`irr.board/*`, `irr.verdict/*`, `irr.check/*`, `irr.rank/*`) are never
   recorded outputs for evidence purposes (B-036).
3. **Traced output.** A recorded output *traces to the subject* when one of its envelope
   `inputs` is a subject file of the board (same path and sha256 as `board.subject.files`), or
   is itself a recorded output that traces to the subject (depth-first, cycle-safe, at most 16
   levels).
4. **Where it applies.**
   - `computed` evidence must cite a traced output (refused at add time, exit 2; violation
     `OUTPUT_UNTRACED` in `check`). This replaces the weaker `COMPUTED_NOT_OUTPUT` condition,
     which stays as the code for a file that is not an envelope at all.
   - Gate evaluation yields tags only from a traced output, whatever the item's kind (a `read`
     item quoting an envelope is a gate item too). An untraced envelope yields no tags and a
     note, as an envelope of another run does today.
   - Test schemas (`irr.test/*`) follow the same rules; tests write their envelopes through
     `RunDir.write_output`, or record them with a test helper.
5. **Declared families (B-024).** Each output schema declares the method families it measures,
   next to its gate predicates (`register_families(schema, families)` in `irr_common.gates`). A
   `computed` item's family must be one declared by the cited schema (refused at add time, exit
   2; violation `FAMILY_UNDECLARED` in `check`). A schema without declared families cannot be
   cited as `computed`. `irr.intake/1` declares `c2pa`, `metadata` and `jpeg`; later milestones
   declare theirs in their `-00` specs. `irr.test/*` accepts any family (tests of the board
   need arbitrary families).
6. **No re-run at verdict time for M2 outputs.** `board.py verdict` does not re-run `intake.py`
   or `keyframes.py`. Re-running would make `board.py` depend on exiftool, c2pa-python and
   ffmpeg, and a newer exiftool changes the output without the subject changing, so a
   comparison would report false differences. M6-00 decides whether `report.py` re-runs intake
   and compares the gate-relevant fields (backlog B-046). M3-00 and M4-00 decide for `match`
   and `forensics`.

## Consequences

- An envelope written by hand, copied from another run, or edited after the script wrote it
  yields no tags and cannot be cited as `computed`: this catches accidental edits and text
  injected into the run (a fetched page that drops a forged `intake.json`).
- It does not stop a determined agent: the ledger is a plain file in the run that the agent can
  append to. The board does not claim otherwise; the report (M6) lists the ledger entries the
  verdict used, so a reader can compare them with the commands that were run.
- Every script must write through `RunDir.write_output`; a script that calls `write_envelope`
  directly produces outputs the board ignores (a test in `tests/test_repo_contracts.py` checks
  that skill scripts do not call `write_envelope`).
- One output still counts once per declared family: `intake.json` can support `H:ai_generated`
  through `c2pa` and `metadata` in two groups. These are two different measurements of the
  file (a signed manifest and unsigned fields), which section 5 allows (Q4 of
  `docs/BOARD-WALKTHROUGH.md`). The `META_AI` corroboration rule (ADR-0013) keeps them from
  corroborating each other.
- Existing tests that cite hand-written `irr.test/1` envelopes must record them; the strict
  xfail of B-024 becomes a passing test (an undeclared family is refused).
- `docs/EVIDENCE-RULES.md` changes: section 4 (`computed` cites a traced output of a declared
  family), section 7 (only traced outputs yield tags), section 9 (`OUTPUT_UNTRACED`,
  `FAMILY_UNDECLARED`). Task M2-10 builds the recording side (no rule change); task M2-11
  enforces the rules on the board, and its PR stays open until the maintainer approves.

## Alternatives considered

- **Sign outputs with a per-run key.** The key would live in the run or the environment, where
  the agent can read it; no stronger than the ledger, and more machinery.
- **Families derived from the pointer** (each schema maps result paths to families). Exact, but
  every schema would need a path table; declared sets bound the count with one line per schema.
- **One group per cited file for `computed` items** (ignore the family). Simple, but two
  different measurements in one output (signed manifest and unsigned metadata) would count once,
  against the maintainer's Q4 decision to count one origin once per method.
- **Re-run intake in `verdict`.** See decision 6.
