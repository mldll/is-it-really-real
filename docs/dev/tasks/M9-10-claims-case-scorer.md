# M9-10: A claims-mode regression case and the scorer for claims runs

- Status: ready
- Tags: none
- Depends on: M9-09
- Read first: `docs/decisions/0036-claims-mode.md` (section 9), ADR-0033, `docs/BENCHMARK.md`, `cases/README.md`,
  `scripts/dev/run_case.py`, `scripts/dev/record_case.py`, `scripts/dev/bench_case.py`, the scorer (`docs/BENCHMARK.md`,
  "Reproduction")

## Goal

Claims mode is covered end to end offline by at least two regression cases with recorded pages, and the benchmark
scorer reads claims runs, so the maintainer's pilot (M9-11) can be scored like the M8 pilot.

## Deliverables

- `cases/claims-0001/` (a claim contradicted by a listed fact-checker's review, `CONTRADICTED`) and
  `cases/claims-0002/` (a claim supported by two independent pages, one syndicated copy merged by `textmatch.py`,
  `SUPPORTED`): synthetic texts and pages written for the project (no third-party text), recorded under
  `tests/fixtures/http/`; `case.json` with `mode: claims`.
- `run_case.py` and `record_case.py` replay and record claims runs (init `--text`, spans, skips).
- The scorer: claims items (`mode: claims` in the item file), the outcomes of ADR-0033 on the three claims verdicts
  (the nearest for an open-mode label), per judgement mode and per model, as for media.
- `docs/BENCHMARK.md` (claims items), `cases/README.md`.

## Interface

- **A claims case** (`cases/claims-<NNNN>/case.json`): `"mode": "claims"` (absent: `media`, so existing cases are
  unchanged) and `"input": {"text": "<file of the case>", "url": "<address>", "transcribed": false}` (the last two
  optional) in place of `media` and `claimed_context`; each claim also has its `span`; `"skips": [{"span", "reason"}]`
  for `board.py skip add`. The pipeline may name `search.py` and `textmatch.py`. A field of the other mode is refused
  (exit 2).
- **`record_case.py`**: a claims run needs no `--fixture` (refused with one); the input text is copied into the case.
- **A claims benchmark item** (`cases/bench-<split>-<NNNN>/case.json`): `"mode": "claims"` (absent: `media`; the
  frozen items stay valid, byte for byte), no `media`, a claims `kind`, and `expected` over `SUPPORTED` and
  `CONTRADICTED` (never `UNVERIFIED`). A true claim taken from a primary source names that source where it has no
  fact-check.
- **The scorer**: one set may list items of both modes. A run whose board is of the other mode than its item is
  `invalid`. Totals are given per mode and never added across modes. A set with no claims item gives the same
  `irr.benchmark/1` or `/2` output as before; one with a claims item gives `irr.benchmark/3`.

## Acceptance criteria

1. Both cases run offline in the test suite and reach their expected verdicts and checkpoints.
2. A changed expected verdict fails the case test (the existing case mechanism).
3. The scorer scores a claims run folder and a media run folder in one call, with outcomes per mode; a fixture of
   a scored claims pilot result matches.
4. No third-party text is committed (a test checks the case sources are marked as project-written).

## Out of scope

Real claims and their runs (M9-11, the maintainer's machine).

## Decisions

## Outcome

## Follow-ups
