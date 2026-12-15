# M8-05: The benchmark per judgement mode

- Status: done
- Tags: none
- Depends on: M8-03
- Read first: ADR-0035 section 6, ADR-0033 sections 2-4, `docs/BENCHMARK.md` ("Outcomes", "Reproducing a score"),
  `scripts/dev/score_benchmark.py`, `scripts/dev/bench_case.py`, `tests/test_score_benchmark.py`,
  `irr_common/report_inputs.py` (`current_verdict`), the M8-03 record (`ReportResult.agent_verdict`)

## Goal

The scorer scores every open run twice, by the rules' verdict and by the agent's (its nearest value), compares
the two, and, given the runs of several agents, shows the spread of their verdicts per item (ADR-0035 section 6).
The scorer stays development tooling outside the skill folder; it starts no agent and makes no network call.
The maintainer's pilot (M8-06) labels its run directories by model and mode, and a run made attended apart.

## Deliverables

- `scripts/dev/score_benchmark.py`: labelled run directories, the agent's outcome, disagreements, spread.
- `docs/BENCHMARK.md`: "Outcomes" and "Reproducing a score" describe the two outcomes per open run, the labels and
  the spread; the `v1` results are unchanged.
- Tests: `tests/test_score_benchmark.py` (extended).

## Interface

**`score_benchmark.py`:**
- `--runs` may be given more than once, each `DIR` or `LABEL=DIR` (label `^[a-z0-9][a-z0-9._-]{0,39}$`, unique;
  an unlabelled directory gets the label `run`; at most one unlabelled). The label names the agent (and model) that
  made the runs; whoever runs the benchmark chooses it.
- Per item and label: the `rules` outcome, as today, from the current `report/verdict.json`; and, when the run's
  recorded judgement is `open`, the `agent` outcome from `report/report.json`: `outcome_of(item,
  agent_verdict.nearest)`. The record counts only when it is a recorded output (its latest ledger line, the same
  bytes) and its `run.verdict_sha256` is the current verdict's; otherwise the agent outcome is `invalid` with the
  reason. A strict run has no agent outcome.
- Each item row gains: `label`, `judgement`, `agent_verdict` (value), `agent_nearest`, `agent_new_label`,
  `agent_confidence`, `agent_outcome` and `differs`.
- Totals: per label and split, for `rules` and for `agent` (over that label's open runs), with the same rates and
  Wilson intervals.
- `disagreements`: every open run whose `differs` is true: item, label, rules verdict and outcome, agent value,
  nearest and outcome.
- `spread` (only with two or more labels): per item, each label's agent nearest (or rules verdict for a strict
  run, marked so), and the number of distinct values.
- Schema: one unlabelled `--runs` holding no open run writes `irr.benchmark/1` and the Markdown exactly as today
  (`v1` stays reproducible). Any other input writes `irr.benchmark/2` with the fields above; the Markdown adds the
  per-label tables, "Disagreements" and "Spread".

## Acceptance criteria

1. One unlabelled `--runs` of strict runs: `irr.benchmark/1` JSON and Markdown byte-identical to today's for the
   existing test fixtures.
2. An open run is scored by `rules` and `agent`; a new label is scored by its nearest; a stale, missing or
   unrecorded `report.json` gives agent outcome `invalid` with its reason while the rules' outcome stands.
3. Two labels over the same items: per-label totals, the disagreements, and the spread with the count of distinct
   values; a duplicate label, a second unlabelled directory or a bad label is exit 2.
4. `docs/BENCHMARK.md` describes the per-mode scoring and its `v1` tables are unchanged.

## Out of scope

- Running agents or making new runs (M8-06, M8-07, the maintainer).
- A new benchmark set (M8-07).
- Any change to the skill's scripts.
- A script that starts agent sessions (whatever starts the sessions stays outside this repository, ADR-0035 section 6).

## Decisions

- **D1. The v1 reference** for AC1 was captured with the scorer as it was before this task, on the `bench` fixture of
  `tests/test_score_benchmark.py`: `tests/fixtures/bench/score-v1-golden.json` (the values that change between
  replays masked: `created_at`, `tool_version` and each scored row's `verdict_sha256`) and
  `tests/fixtures/bench/score-v1-golden.md` (verbatim; it holds none of them). `score()` keeps its signature and
  returns `irr.benchmark/1` only; it refuses a directory holding an open run (use `score_runs`).
- **D2. The tests are in a new file**, `tests/test_score_benchmark_modes.py`, importing the fixtures and helpers of
  `tests/test_score_benchmark.py` (which stays as it was), so the M7-01 tests keep their criteria apart. The open
  run is the `cases/ooc-0001` replay made with `settings` `{"report": "agent", "judgement": "open"}`, an agent
  draft and the agent's flags; variants are made with the board's own scripts under the run ID, then renamed (the
  scripts refuse a directory not named by a run ID). The repeated `board.py verdict` runs a minute later on a
  patched clock, so its bytes differ even within the second the run was made.
- **D3. `agent_reason`** joins the row fields: the reason an agent outcome is `invalid` (the spec's "invalid with the
  reason"), apart from `reason`, which stays the rules' outcome's.
- **D4. Label parsing.** An argument is labelled when it holds `=` and the part before the first `=` holds no `/` or
  `\` (so `./a=b` and `C:\x=y` are directories). A bad label or an empty directory after it is exit 2, as are a
  duplicate label (`run=` counts as the unlabelled directory's label) and a second unlabelled directory.
- **D5. The judgement is read from `board.json`** (`settings.judgement`, `strict` for a board written before the
  setting): from the current verdict's board, or, when the verdict is not current, from the run's board snapshot;
  `null` when no single board can be read. An open run whose rules' outcome is `invalid` (a stale verdict) gets an
  `invalid` agent outcome too ("the rules' verdict is not current, so the report cannot be checked"): the report's
  `verdict_sha256` cannot be checked against a verdict that does not count.
- **D6. The record check** compares the file's sha256 and schema with its latest ledger line
  (`outputs.latest_records`) and its `run.verdict_sha256` with the current verdict's; a missing file, an unreadable
  file, a file that is not the last recorded one, a report made from another verdict and a record with no agent
  verdict each give their own reason. The reasons hold no machine path.
- **D7. Output of `irr.benchmark/2`.** Rows are sorted by item, then by the order the labels were given; totals and
  misses are `{label: {split: {rules, agent}}}`; `params` gains `labels`; warnings carry their label as prefix
  (`model-a: ...`; v1 warnings are unchanged). A labelled directory of strict runs writes v2 too (the spec: any
  other input). In `spread` a missing run or one whose verdict does not count is `null` (no source) and is left out
  of the distinct count. The Markdown's item table keeps v1's columns (Verdict and Outcome read "Rules'
  verdict" and "Rules") and adds Judgement, Agent's verdict, Nearest, Agent confidence, Agent and Differs; the totals table has a "Scored by" column, and its agent rows show only when the label made open
  runs.
- **D8.** The public `README.md` is not changed. `docs/BENCHMARK.md` gains "Open runs, labels and spread" under
  "Outcomes" and a labelled command in "Reproducing a score"; its "Results" section is byte-identical (a test pins
  its sha256). "How a run is made" gains a bullet on the judgement mode: set `v1`'s runs answered one question, a
  build with the setting also asks the judgement (the M8-04 follow-up on the page's "one question").

- **D9. Reviewer findings fixed:** a directory after `LABEL=` is `expanduser`'d (the shell leaves `~` after `=`
  as it is; the `--help` example uses `$HOME`); an unlabelled directory written as v2 prefixes its warnings with
  `run: `; a branch that could not run is gone; the reasons "records no agent verdict" (a strict report in an open
  run) and "cannot be read" (a record whose agent verdict has no nearest value) have tests with the ledger forged to
  match. `docs/BENCHMARK.md` says that the ledger catches a changed report, not a determined forger.

## Outcome

`scripts/dev/score_benchmark.py` takes `--runs` more than once, as `DIR` or `LABEL=DIR`, scores every open run by
the rules' verdict and by the agent's (its nearest value), counts the agent's record only as the file `report.py`
last recorded from the current verdict, and writes `irr.benchmark/2` with per-label totals by mode, the
disagreements and, with two labels or more, the spread; one unlabelled directory of strict runs still writes the
`irr.benchmark/1` bytes and Markdown of before. `docs/BENCHMARK.md` ("Outcomes", "Reproducing a score") and
`docs/TESTING.md` describe it. Tests: `tests/test_score_benchmark_modes.py`, with the v1 reference in
`tests/fixtures/bench/`.

## Follow-ups

- **The v2 Markdown's width**: a per-label item table has sixteen columns; with the pilot's real runs (M8-06) the
  maintainer may want a narrower layout (for example the agent's columns in their own table). Decide with the
  pilot's first results.
- **v2 tests to add** (reviewer, non-blocking): the v2 output compared across `PYTHONHASHSEED` values in
  subprocesses, as v1's is; a small golden of the v2 Markdown; a size limit on the `report.json` read (development
  tooling on local runs; the ledger hash still applies).
