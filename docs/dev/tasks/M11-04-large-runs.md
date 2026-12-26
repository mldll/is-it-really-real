# M11-04: Large runs

- Status: ready
- Tags: none
- Depends on: none
- Read first: `irr_common/outputs.py` (`latest_records`, `recorded_fetch_results`, `fetched_file`, `untraced_reason`),
  `irr_common/board_textmatch.py`, `irr_common/board_check.py`, `docs/EVIDENCE-RULES.md` section 9

## Goal

`board.py check` and `verdict` stay quick on a claims run with hundreds of fetched pages. Nothing they accept, refuse or print
changes.

## Deliverables

- `irr_common/outputs.py` and its callers; tests.

## Interface

Every cited page makes the board read and validate all recorded fetch outputs and the ledger again. Measured on 2026-12-26 on
synthetic runs with 30 items:

| Pages | `check` now | with the parsed fetch records remembered (a trial) |
|---|---|---|
| 60 | 1.8 s | not measured |
| 200 | 25 s | 1.2 s |
| 500 | not measured | 6.9 s |

- **What is remembered:** the parsed, validated form of a fetch output and of the ledger, keyed by the sha256 of the bytes just read.
  Derived origins of a page may be remembered too, keyed by all their inputs.
- **What is not:** the bytes. Every place that reads and hashes a file today still does, so a file that changes between two reads is
  seen as it is now.
- The memory lives in the process, is bounded, and hands out values that no caller can change (frozen models or tuples).
- A malformed output raises the same error as now, each time.

## Acceptance criteria

1. On a synthetic run with 100 pages in 5 fetch outputs and 20 items, one `check` parses each distinct fetch output at most once and
   the ledger at most once per distinct content (counted, not timed).
2. For every recorded and synthetic board of the test suite, `check`, `rank` and `verdict` print and write the same bytes as before.
3. A fetch output or ledger replaced between two calls in one process is read anew: the second call reports what a new process would.
4. A test changes a value it got from the memory, and it either fails or does not affect the next caller.
5. The times for 60, 200 and 500 pages, before and after, are recorded in the PR.
6. The evidence-auditor finds no way to have a changed file accepted; `bash scripts/dev/verify.sh` passes.

## Out of scope

The size of an `irr.textmatch/1` record (500 identical pages gave 14.03 MiB, under the 16 MiB limit); the speed of
`textmatch.py` and `fetch.py`; memory across processes.

## Decisions

## Outcome

## Follow-ups
