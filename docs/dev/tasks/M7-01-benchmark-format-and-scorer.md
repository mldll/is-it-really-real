# M7-01: Benchmark format and scorer

- Status: done
- Tags: none
- Depends on: M7-00 (ADR-0033)
- Read first: `docs/decisions/0033-benchmark-and-release.md` (sections 1-4), `cases/README.md`, `docs/TESTING.md`
  ("Regression cases"), `docs/dev/validation/README.md` ("End-to-end runs with a live agent", "Re-checking fixes on
  recorded runs"), `skills/is-it-really-real/scripts/irr_common/report_inputs.py`, `scripts/dev/run_case.py`

## Goal

Everything the benchmark needs except the items and the runs: the item format, the frozen set file, a scorer that
turns a directory of runs into outcomes and totals, the page that publishes them (`docs/BENCHMARK.md`, method only
until M7-06 fills in the results), and the B-260 check that the benchmark runs will exercise. M7-06 then only
selects items, runs them and scores them.

## Deliverables

- `cases/README.md`: a "Benchmark items" section describing `case.json` of an item and `cases/bench-set.json`
  (both below).
- `scripts/dev/bench_case.py`: pydantic models `BenchItem` (one `case.json`) and `BenchSet` (`cases/bench-set.json`),
  plus `bench_case.py check [--set cases/bench-set.json]`, which validates every item and checks the set's hashes.
- `scripts/dev/score_benchmark.py`: the scorer (interface below).
- No item yet. The items of both splits are drafted in M7-06 on the maintainer's machine: the M6-05 posts and
  files are recorded only in the git-ignored `validation-media/M6-05/<ID>/case.md`.
- A synthetic example item, `tests/fixtures/bench/example-case.json` (RFC 2606 domains), used by the tests and
  shown in `cases/README.md`.
- `docs/BENCHMARK.md`: method (ADR-0033 sections 1-4 in user-facing words), outcome definitions, the limit list, how
  to reproduce a score with your own copies of the media, and an empty results section that M7-06 fills.
- B-260: `browsersearch.py` compares the candidates parsed from the raw page with those parsed from the cleaned page
  and, when they differ, adds a warning `RESULT_PAGE_CLEAN_LOST` to the envelope and the summary (count of lost
  candidates). The verdict is unaffected.
- Tests: `tests/test_bench_case.py`, `tests/test_score_benchmark.py`, and the B-260 test in the browsersearch tests.

## Interface

### `case.json` of a benchmark item (`cases/bench-<split>-<NNNN>/case.json`, split `held` or `dev`)

```json
{
  "id": "bench-held-0001",
  "split": "held",
  "kind": "out_of_context",
  "media": [{"url": "https://...", "sha256": "<64 hex>", "license": "unknown", "type": "image"}],
  "post": {"platform": "...", "date": "YYYY-MM-DD", "language": "es", "region": "ES", "text": "<verbatim>"},
  "prompt": "<the prompt in the post's language, as the runbook template builds it>",
  "factchecks": [{"url": "https://...", "publisher": "...", "published": "YYYY-MM-DD", "rating": "<as shown>"}],
  "expected": {"verdict": "OUT_OF_CONTEXT", "also_correct": [], "rationale": "<one sentence from the review>"},
  "known_limits": [],
  "notes": ""
}
```

- `kind`: `out_of_context`, `ai_generated`, `edited`, `video`, `genuine` (selection quota, ADR-0033 section 1).
- `expected.verdict` is one of the five verdicts; `UNVERIFIED` is never expected. `also_correct` holds other
  decided verdicts and never the expected one.
- `known_limits`: values from the scorer's closed list `KNOWN_LIMITS`: `video-no-clean-frame`,
  `review-refuses-fetch`, `rendition-mismatch`, `colour-shifted-original`, `no-earlier-copy-online`,
  `review-in-other-language`. An unknown value is invalid.
- No media, page or recording is ever stored in a benchmark case directory. `bench_case.py check` refuses any file
  other than `case.json` and an optional `README.md`.
- Privacy (`cases/README.md`, "Rules"): no private individuals, minors or graphic content as subjects. `post.text` is
  the public post's text with account handles and names of private people replaced by `[account]`. The `media.url`
  and the post's address are stored as the fact-check links them, since a reader needs them to fetch the same file.
  An item whose only public address is a private individual's account is not eligible.

### `cases/bench-set.json`

```json
{"set": "v1", "frozen_at": "YYYY-MM-DD", "items": [{"id": "bench-held-0001", "sha256": "<sha256 of case.json bytes>"}]}
```

`bench_case.py check` exits 1 when a listed item's `case.json` hash differs ("an item is never edited after its
run; add a new item").

### `score_benchmark.py`

```
uv run scripts/dev/score_benchmark.py --set cases/bench-set.json --runs <dir> [--split held|dev|all]
    [--out <file.json>] [--markdown <file.md>]
```

- `<dir>` holds one run directory per item. The directory is named after the item ID or holds an `item.txt` with
  it. A missing run is outcome `not_run`, which is never counted as a miss.
- Per run: read `report/verdict.json`. It must be current, using the same check as `report.py`
  (`irr_common.report_inputs`); a stale or missing verdict gives outcome `invalid` with the reason.
- Outcomes: `pass`, `pass_also`, `miss` and `wrong` as defined in ADR-0033 section 2, plus two that are never
  scored: `invalid` (the run's verdict cannot be read or is stale) and `not_run`.
- B-258: an item with `known_limits: ["video-no-clean-frame"]` expects the fact-check's verdict like any other;
  its `UNVERIFIED` is a `miss`, grouped under that limit.
- Output `irr.benchmark/1` (envelope per `docs/SCRIPT-CONTRACT.md`): per item, the outcome, the verdict,
  confidence, deciding gate tags, `known_limits` and the run's skill commit if recorded. Totals per split and per
  kind give counts, the decided rate, the pass rate and the wrong rate, each with a 95 % Wilson interval. Misses
  are also grouped by known limit (an item with none falls under `none`). The set's hash and the skill commit go
  in `inputs`. Output is deterministic (sorted, no timing).
- Exit codes: 0 scored; 1 the set fails its check; 2 usage. A run that cannot be read is outcome `invalid`, not an
  exit. The summary line is `benchmark: held 12 items: 7 pass, 0 pass_also, 5 miss, 0 wrong, 0 invalid, 0 not_run`
  (one line per split).
- `--markdown` writes the per-item and totals tables in the form `docs/BENCHMARK.md` uses.
- Development tooling: it imports from the skill folder (allowed outside it), makes no network call and never
  starts an agent.

## Acceptance criteria

1. `BenchItem` accepts the example above and rejects each of the following: a missing field, `UNVERIFIED`
   expected, the expected verdict in `also_correct`, an unknown known limit, a bad sha256, and an unknown split or
   kind.
2. `bench_case.py check` exits 1 when an item's hash differs from the set, and when a case directory holds a file
   other than `case.json` or `README.md`. It exits 0 on a valid set built in the test, and on the repository when no
   set file exists yet (M7-06 adds it).
3. The scorer gives each of the six outcomes on synthetic run directories built by the test helpers (the board API,
   no network). A stale `verdict.json` (inputs changed after `verdict`) is `invalid`.
4. The totals and Wilson intervals equal hand-computed values for a fixed small set, including the 0/n and n/n
   edge cases.
5. Misses are grouped by known limit, and an item without limits is grouped under `none`. An item with
   `video-no-clean-frame` that ends `UNVERIFIED` is a `miss` under that limit (B-258).
6. The output is byte-identical across two runs and under another `PYTHONHASHSEED`. The JSON validates against its
   model.
7. Exit codes 0, 1 and 2 as specified, plus the one-line summary per split.
8. B-260: a fixture page whose cleaned copy loses a candidate gives `RESULT_PAGE_CLEAN_LOST` with the count. Every
   existing fixture page gives no warning.
9. `docs/BENCHMARK.md` describes every outcome, every known limit and the reproduction steps, and states that the
    set is small (wide intervals), that the keyed path is not measured, and that runs are not committed.

## Out of scope

- Choosing the items of either split and running them (M7-06).
- Committing any recording or media of a benchmark item.
- Changing a rule because of the benchmark (fix tasks after M7-06).

## Decisions

- **Finding runs.** A run directory is either named after the item ID (a renamed copy: the
  scorer builds the `RunDir` from the run ID that `board.json` records, since `RunDir.open`
  requires a run-ID name) or keeps its run ID as name and holds `item.txt` (item ID on the first
  line). Directories that name no item, and runs of items not in the set, are ignored with an
  envelope warning. Two runs of one item make the item `invalid` (never a silent choice).
- **Skill commit.** Recorded by the person as `skill-commit.txt` in the run directory (7-40 hex),
  shown per item. `InputRef` holds a file path and its SHA-256, so the commits go in
  `params.skill_commits` (with `params.set_sha256`) rather than `inputs`, which holds the set file.
- **Deterministic envelope.** No run ID; `created_at` is the newest scored verdict's `created_at`
  (or the set's `frozen_at` at midnight UTC when nothing is scored), so equal runs give equal
  bytes. Rates are rounded to 4 digits; Wilson bounds are exactly 0 for 0/n and 1 for n/n.
- **Rates.** "pass rate" counts `pass` + `pass_also` (shown as "Correct" in the Markdown);
  "decided" counts every decided verdict. Totals are per split and per kind within a split; the
  splits are never added together, also with `--split all`. A miss is listed under every limit
  its item declares.
- **Item checks beyond the spec.** `post.text` and `prompt` may hold no `@handle` (the privacy
  rule, made checkable); kind `video` needs a media entry of type `video`; the `id` names the
  split and equals the directory name. An item missing from the set is a note, not a failure.
- **B-260.** Candidates are compared by every field but ID and rank, as a multiset; the warning
  goes first in `warnings` so the summary shows it. Only browser mode cleans a page, so
  `--from-page` (which parses the page as given) never warns. The loss is computed on the
  browser's own outcome, so a cleaning that loses every result (saved page `parse_failed`) is
  still warned (review finding). The committed fixture pages are trimmed and hold no removed
  container, so "every fixture page gives no warning" holds trivially; the real check is the
  live runs of M7-06.
- **Test runs.** The scorer tests copy the `cases/ooc-0001` replay (`OUT_OF_CONTEXT` and its
  `UNVERIFIED` variant) built once per module with the session's media fixtures; a stale verdict
  is made by changing a cited file after `verdict`.

## Outcome

- `scripts/dev/bench_case.py`: models `BenchItem`, `BenchSet`, the closed list `KNOWN_LIMITS`, and
  `check` (items, stray files, set hashes); synthetic example `tests/fixtures/bench/example-case.json`.
- `scripts/dev/score_benchmark.py`: six outcomes from current verdicts (`irr_common.report_inputs`),
  totals per split and kind with 95 % Wilson intervals, misses by limit, `irr.benchmark/1` JSON and
  the Markdown tables; deterministic across hash seeds.
- `docs/BENCHMARK.md` (method, outcomes, limits, reproduction, empty results) and the
  "Benchmark items" section of `cases/README.md`.
- B-260: `browsersearch.py` warns `RESULT_PAGE_CLEAN_LOST` with the count. Deviation: the skill
  commits go in `params`, not `inputs` (Decisions).

## Follow-ups

- The privacy check refuses any `@` followed by an ASCII letter, digit or `_` in `post.text` and
  `prompt`: a post address of the form `/@user/` (TikTok, Mastodon) in the prompt is refused too,
  and a handle that starts with a non-ASCII letter is not caught. The M7-06 prompt template
  should leave addresses out of the prompt (the address is in `media.url`).
- The skill commit sits in `params.skill_commits`, not `inputs` (Decisions); the M7-06 review
  should accept or change that.
