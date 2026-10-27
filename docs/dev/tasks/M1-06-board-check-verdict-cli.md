# M1-06: `board.py` check, rank and verdict commands

- Status: done
- Tags: none
- Depends on: M1-05
- Read first: `docs/EVIDENCE-RULES.md` (section 9), `docs/SCRIPT-CONTRACT.md`

## Goal

The agent can check the board's integrity, see ranked target scores, and obtain a verdict that is
refused while any violation exists. The verdict is written as a script output that later feeds
the report.

## Deliverables

- `board.py check`, `board.py rank`, `board.py verdict`
- `skills/is-it-really-real/scripts/irr_common/board_check.py`
- `tests/test_board_cli_check_verdict.py`

## Interface

```
board.py check   --run DIR [--json]
board.py rank    --run DIR [--json]
board.py verdict --run DIR [--json]
```

- `check`: recomputes file hashes, pointers, quotes, gate tags; prints violations and warnings
  (EVIDENCE-RULES section 9). Exit 1 on any violation, else 0.
- `rank`: per target, score and contributing groups, sorted by |score| descending, then target ID.
- `verdict`: runs `check` first; on violations prints them and exits 1 without writing. Otherwise
  writes `report/verdict.json` (envelope `irr.verdict/1`, `result` = `VerdictReport`, `inputs` =
  board.json and every cited file with hashes) and prints a summary: verdict, confidence,
  integrity, each claim status, deciding gates with evidence IDs, missing-evidence notes.

```python
class CheckIssue(BaseModel): level: Literal["violation", "warning"]; code: str; evidence_id: str | None; message: str
class CheckResult(BaseModel): issues: list[CheckIssue]   # sorted by level, code, evidence_id
def check_board(board: Board, run: RunDir) -> tuple[CheckResult, dict[str, frozenset[GateTag]]]
```

Violation codes: `FILE_MISSING`, `FILE_CHANGED`, `FILE_OUTSIDE_RUN`, `POINTER_UNRESOLVED`,
`QUOTE_MISSING`, `TARGET_UNKNOWN`, `MERGE_FILE_MISSING`, `GATES_CHANGED`.
Warning codes: `CLAIM_UNTESTED`, `NO_CONTEXT_CLAIM` (no time, place or event claim on the
board, ADR-0008), `WEAK_ONLY` (only observed/inferred/detector support), `INTEGRITY_CONFLICT`,
`STRENGTH_CLAMPED`, `PREDICATE_ERROR`.

## Acceptance criteria

1. Deleting or editing a cited file makes `check` exit 1 with `FILE_MISSING`/`FILE_CHANGED` and
   `verdict` exit 1 without writing `report/verdict.json` (invariant I5).
2. Editing `board.json` by hand to add a quote absent from its file yields `QUOTE_MISSING`.
3. A clean board: `check` exit 0; `verdict` writes a valid `irr.verdict/1` envelope whose
   `inputs` list board.json and all cited files with correct hashes.
4. `rank --json` and `verdict --json` outputs are deterministic and validate against their models.
5. Warnings never change the exit code. `NO_CONTEXT_CLAIM` is reported for a board without a
   time, place or event claim; `WEAK_ONLY` counts items of strength 1 as weak support, like
   observed, inferred and detector items (EVIDENCE-RULES 8.0, ADR-0008).
6. End-to-end CLI test on a temporary run reproduces three scenarios from `irr.test/1` files:
   out-of-context (verdict `OUT_OF_CONTEXT`), weak-only evidence (`UNVERIFIED` with notes), and
   tampered file (refused).

## Carried over

From the M0 backlog (`board.py` is the first script that takes `--run` and writes outputs):

- B-001: refuse `--out` paths under the run's `input/`. Since M0-09 `atomic_write_bytes` refuses
  to replace a read-only input copy, but a new file can still be written into `input/`.
- B-002: reconcile `docs/SCRIPT-CONTRACT.md` section 3 (`--run DIR` "created if missing") with
  `RunDir.open`, which requires an existing run.

- From M1-01: `tests/adversarial/test_board_load_trust.py::test_agent_set_gate_tags_are_not_trusted_on_load`
  is a strict `xfail`. Hand-written gate tags must not survive `check`/`verdict` (`GATES_CHANGED`);
  rewrite the test against `check` and drop the marker.
- From M1-02: `tests/adversarial/test_board_evidence_attacks.py::test_check_reapplies_intake_file_rules`
  is a strict `xfail`. `check` re-applies the intake rules that need files
  (`board_evidence.resolve_cited_file`, `read_cited_file`, pointer only on `.json`, quote
  rules, `computed` cites an envelope of the run). Also decide how `check` reports an origin
  whose canonical form changed with a newer tldextract (today `load_board` refuses it).

- From M1-03: recomputed gate tags (`board_gates.evaluate_gates`) use the current bytes without
  comparing `file_sha256`, so `verdict` must refuse on any violation before it uses them, and
  compare stored with recomputed tags (`GATES_CHANGED`). Gate warnings become `PREDICATE_ERROR`.

## Out of scope

Report rendering (M6-02).

## Decisions

1. **Two violation codes added**, both required by rules the spec already names:
   `MERGE_FILE_CHANGED` (I5: changing *any* cited file fails `check`; a merge cites a file and
   can move a score) and `COMPUTED_NOT_OUTPUT` (the carried-over intake rule "computed cites an
   envelope of the run"; without it a `read` item relabelled `computed` by hand escapes the read
   cap). Codes are a closed `Literal` per level (`board_check.VIOLATION_CODES`/`WARNING_CODES`).
2. **File refusals carry their reason** (`board_evidence.CitedFileError`, a `BadInputError`
   with `outside`): a path that leaves the run or goes through a symlink, junction or second
   hard link is `FILE_OUTSIDE_RUN`; no regular file at the path is `FILE_MISSING`. A cited file
   now over the 16 MiB checked-file limit is `FILE_CHANGED` (intake refused larger files).
3. **One read per file.** `check` hashes, checks pointer/quote/envelope and recomputes gate tags
   from the same bytes (`evaluate_gate_bytes`), as intake does; a file whose hash differs gets no
   content checks and no tags. `verdict` derives from those tags only.
4. **`check`, `rank` and `verdict --json` print envelopes** (`irr.check/1`, `irr.rank/1`,
   `irr.verdict/1`, tool `board`, input board.json with the sha256 of the bytes parsed,
   `board_store.load_board_snapshot`). Only `verdict` writes a file. `rank` reads no cited file;
   its help says so. `RankResult` + `rank_targets` live in `board_rules` (pure scoring);
   ties keep `score_targets` order (claims by number, then hypotheses).
5. **Verdict envelope:** `params = {"board_revision": n}`, `warnings` = check warnings as
   `CODE[ E<n>]: message`, `inputs` = board.json plus every cited file of evidence and merges,
   one entry per path, sorted. `--out` (default `report/verdict.json`) goes through
   `RunDir.output_path` (B-001: refuses `input/` in any case and paths outside the run, exit 4)
   and may not name `board.json` (exit 4).
6. **`WEAK_ONLY`** is reported per target that has supporting items, all weak (kind
   observed/inferred/detector or strength <= 1); contradicting-only targets are not reported
   (section 9 speaks of support). `INTEGRITY_CONFLICT` uses `derive_verdict` on the recomputed
   tags and carries its conflict note.
7. **An origin whose canonical form changed** (newer tldextract suffix list, or a hand edit)
   stays refused at load (exit 2 from every command, message "not normalised (expected ...)"):
   grouping depends on the canonical key, so `check` cannot pass such a board. A run uses one
   installed skill version; pinning tldextract exactly would hold back suffix-list fixes.
8. **B-002:** `docs/SCRIPT-CONTRACT.md` section 3 now says only `board.py init` creates a run;
   every other script opens an existing one.
9. A refused `verdict` leaves any earlier `report/verdict.json` in place (it never deletes);
   its `inputs` hashes show which board and files it was derived from (follow-up for M6-02).
10. (reviewer) `verdict --out` refuses any path it is derived from (board.json or a cited file,
    compared case-insensitively, exit 4), and creates the output directory only right before
    writing, so a refused verdict leaves nothing behind. A merge file reached through a link is
    `FILE_OUTSIDE_RUN` (no evidence ID), like an evidence file.
11. (evidence-auditor) `RunDir.output_path` applies `check_run_relative_path` to the output
    path (exit 2): a control character in `--out` could otherwise forge summary lines after the
    real verdict. A write that fails (a parent that is a file, a name too long) is exit 2, not
    an internal error. Attacks tried and held: `tests/adversarial/test_board_check_attacks.py`.

## Outcome

`board.py check`, `rank` and `verdict` (`report/verdict.json`, `irr.verdict/1`) on
`irr_common/board_check.py` (`check_board`: file rules re-applied to the hashed bytes, gate
tags recomputed, merge files checked, section 9 warnings). Deviations: two extra violation codes
(`MERGE_FILE_CHANGED`, `COMPUTED_NOT_OUTPUT`, Decision 1); rank ties keep target order (claims,
then hypotheses in rules order) rather than a string sort of IDs. B-001 (`RunDir.output_path`)
and B-002 (SCRIPT-CONTRACT section 3) done; both former strict xfails pass against `check`.

## Follow-ups

- `report.py` must not render a `report/verdict.json` whose `inputs` hashes no longer match the
  run (a refused `verdict` leaves an older one in place), or must run `verdict` itself - by: M6-02.
- `docs/EVIDENCE-RULES.md` section 9 lists the violations in prose; add the stricter checks the
  code enforces (changed merge file, `computed` not citing an output envelope of the run, stored
  gate tags differing from recomputed ones) - [ARCH], maintainer approval - by: M1-08.
  Done: approved 2026-10-27 (option 1A), ADR-0009.
- `GATES_CHANGED` fires on every existing board when predicates change between skill versions;
  the only remedy is a new run (or a hand edit of `gate_tags`). Document it, or add a re-tag
  command, when the first production predicates land - by: M2-00.
- (evidence-auditor) B-014 must exclude the board's own outputs (`irr.board/1`,
  `irr.verdict/1`) as `computed` sources: today a `computed` item may cite an earlier
  `report/verdict.json` - by: M2-00.
- (evidence-auditor) [ARCH] A `PREDICATE_ERROR` drops every tag of that document, so a failing
  predicate can hide a `META_AI`/`C2PA_AI` tag from the conflict check while `check` only warns;
  decide whether a predicate error on a cited document should be a violation - by: M2-00.
  Decided 2026-10-27 (option 2C): the verdict becomes `UNVERIFIED` while any predicate error
  exists; backlog B-020.
