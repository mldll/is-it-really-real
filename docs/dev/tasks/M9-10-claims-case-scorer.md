# M9-10: A claims-mode regression case and the scorer for claims runs

- Status: done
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

- **D1. The fact-checker's page is synthetic, under a real listed address.** `FACTCHECK_RATED` needs a site of the
  bundled list, which holds no reserved domain, so `claims-0001` serves its review under `factcheck.org` (as the tests
  of M9-07 do). The page's title and text say that it is a test page which no fact-checker published, and a test
  checks it. Every other address is an RFC 2606 domain (`cases/README.md`, "Claims cases").
- **D2. A variant shows that the merge matters.** `claims-0002` has three supporting pages with two origins; its variant
  `copies-only` cites the two copies alone and is `UNVERIFIED`.
- **D3. Both cases are strict runs.** `run_case.py` does not replay an open run's agent flags, for media either
  (B-355). The scorer's tests make an open claims run from `claims-0002`.
- **D4. `record_case.py` refuses a text taken from a fetched page** (`board.py input set`): the case's `input` is a
  text file, and replaying the fetch as the input's source would need a second form of `input`.
- **D5. `irr.benchmark/3` for a set with a claims item, whatever the split.** Totals and misses are by label, mode and
  split; `disagreements` and `spread` are per item and need no mode. `/1` and `/2` are unchanged: `/2` is compared with
  a golden written by the scorer before this change. One reason text differs: a claims run filed under a media item
  is `invalid` with "the item is a picture or a video", since a set may now hold texts.
- **D6. Claims item kinds** `fact_checked` and `primary_source` (ADR-0036 section 9: half rated by fact-checks, half
  true claims from primary sources). `also_correct` stays empty: with two decided verdicts, listing the other would
  leave no `wrong` outcome.
- **D7. One new known limit, `single-primary-source`,** for claims items only: `SUPPORTED` needs two origins, so a true
  claim that only its primary source states is a miss by design (`docs/LIMITATIONS.md`). Three limits apply to
  claims items; the media list is unchanged.

- **D8. The recordings are in `cases/<id>/recorded/`,** as every case's are, not under `tests/fixtures/http/` as the
  Deliverables say.
- **D9. `record_case.py` does not state a claims case's licence:** a fixture shows where a picture comes from, nothing
  shows who wrote a text. A test refuses a committed claims case whose licence line is not the project's.

## Outcome

- `cases/claims-0001` (`CONTRADICTED`) and `cases/claims-0002` (`SUPPORTED`, variant `UNVERIFIED`), with generators
  `tests/fixtures/case_claims_0001.py` and `case_claims_0002.py`.
- `run_case.py` and `record_case.py` replay and record claims runs; each mode's fields are refused in the other.
- `bench_case.py` takes claims items; `score_benchmark.py` scores them beside media items, per mode, judgement and
  label.
- Docs: `docs/BENCHMARK.md` ("Claims items"), `cases/README.md`, `docs/TESTING.md`. No skill code changed.

## Follow-ups

- The pilot (M9-11) needs a set file of its own that lists its items: `cases/bench-set.json` (`v1`) is frozen.
- The scorer does not check that a run's text (or picture) is its item's, so a run filed under the wrong item of its
  mode is scored as that item's - by: M9-11, whose runs are filed by hand (reviewer).
- `record_case.py` cannot record a claims run that started from a link (D4) - by: when such a run is worth a case.
