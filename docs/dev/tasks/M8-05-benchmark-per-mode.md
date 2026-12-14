# M8-05: The benchmark per judgement mode

- Status: ready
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

## Outcome

## Follow-ups
