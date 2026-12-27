# M11-04: Large runs

- Status: done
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

- **The memory hashes the bytes itself** (`irr_common/parse_memory.py`): a caller passes bytes, never a hash, so a parsed form cannot
  be filed under other bytes. It costs a second hash of each file read, about a third of the time left at 500 pages.
- **Two forms of a fetch output are remembered.** The rules that ask where a page came from get `outputs.FetchOutput`: frozen, with
  tuples, only the fields they read. The rules that read the cited object itself go through `envelope.parse_any_envelope`, whose
  callers expect a plain JSON object; it hands each caller its own copy. So the parse is saved for items that cite a fetch output
  too (a ClaimReview), without changing every caller.
- **Only a successful parse is remembered.** Malformed bytes are parsed and refused each time, with the same error.
- **Derived origins are not remembered:** with the parses saved they take little time, and their inputs would have to include every
  fetch output of the run.
- **Bounds:** 64 MiB of file bytes for each form of the fetch outputs, 16 MiB (the largest allowed ledger) for ledgers; the least
  recently used go first. A run over the bound is as slow as before, never wrong.
- **Criterion 2 is kept in the suite for a synthetic run and every offline case** (with the memory against without it). The rest was
  checked once: every `check`, `rank` and `verdict` the suite runs in-process, with and without the memory, and the offline cases'
  boards, intact and damaged, against the code of `main` (see "Outcome").

## Outcome

- `irr_common/parse_memory.py` (new) remembers parsed forms by the sha256 of the bytes; `outputs.py` uses it for the ledger and the fetch
  outputs, `envelope.parse_any_envelope` for the JSON of a cited fetch output. Every file is still read and hashed at each use.
- `check` on synthetic runs with 30 items: 60 pages 3.0 s before, 0.8 s after; 200 pages 21.5 s, 1.6 s; 500 pages 134.7 s, 5.1 s.
- Same output: the 2,438 `check`, `rank` and `verdict` calls the suite makes in-process gave the same bytes with and without the memory
  (creation times aside); the reviewer and the evidence-auditor also compared intact and damaged runs with the code of `main`.
- The evidence-auditor found no way to have a changed file accepted (`tests/adversarial/test_board_m11_04_attacks.py`).
- Deviation: `envelope.py` changed too, which the deliverables do not name ("Decisions", second item).

## Follow-ups

None.
