# 0035. The open judgement mode: the agent's own verdict beside the board's

- Status: accepted
- Date: 2026-12-14
- Task: M8-00; implemented by M8-02 (the setting), M8-03 (the report and answer), M8-04 (the procedure and the
  documents), M8-05 (the benchmark per mode), M8-06 (the maintainer's pilot runs)
- Decided by the maintainer on 2026-12-14 (in the M8-00 session): every section below. Sections 1 and 2 as
  changed by the maintainer: the default `open`, every question asked at the start, a confirmed override of a
  conflicting report setting, new verdict labels with their nearest verdict, and a free answer; section 6 as
  changed by the maintainer: unattended runs, a second model as the second agent, a pilot of under 10 items.
- Amends: ADR-0001 (consequences), ADR-0004 (the alternative "let the agent decide freely"), ADR-0027 sections 2,
  3, 6 and 7, ADR-0033 sections 2, 3 and 4
- Amended by: [ADR-0038](0038-rule-decisions-after-claims-mode.md) section 6, 2026-12-24 (implemented in M10-05):
  section 2, a new label may hold the name of a verdict or claim status only when that name is its nearest

## Context

The first benchmark (set `v1`, `docs/BENCHMARK.md`) gave no `wrong` verdict and 9 misses among 12 held-out items.
In six of the nine the run had fetched a review of the item, but the review showed the picture marked up (a stamp,
a label, a collage, a screenshot of the post). The pixel comparison classed it as a different picture, so no rule
could count the review's rating. Other misses came from rating labels outside the table and reviews in other
languages. Each such case can be met with one more rule, threshold or table row. A person reading the same files
decides most of them at a glance.

ADR-0004 rejected "let the agent decide freely from evidence", because it reproduces the failure modes of asking a
chatbot: answers that change between runs, accept false premises, and cite sources that do not say what is
claimed. Those failures come from answers without evidence. The board's discipline (every item cites a file the
run wrote, quotes are checked against the fetched text, outputs trace to the subject) holds whoever states the
verdict.

## Decision

### 1. Two judgement modes, chosen at the start

- A setting `judgement` (`[media]` table, variable `IRR_JUDGEMENT`): `strict`, the behaviour of `v0.1.0`, where
  the board's verdict is the answer; `open`, where the agent states its own verdict beside the board's. **The
  default is `open`.**
- The agent asks every question at the start, before `board.py init`: the judgement, when `doctor.py` shows its
  source as `default` (naming `open` as the default), and the upload question of ADR-0027 section 2, which moves
  from after intake to the start. A person who set the judgement (variable or file) is not asked about it.
- The open mode needs the agent's report text, so it needs `report = agent`. When the two settings conflict
  (`open` with `noted` or `strict`), the agent warns the person in its opening question and asks which to use. On
  a confirmed `open` it passes `board.py init --judgement open`, and the run's report becomes `agent` (init prints
  the value it overrode). `init` refuses the conflict when the run chose neither value (exit 2, naming both
  settings and their sources), and refuses `--judgement open` together with `--report noted` or `strict`.
- `board.py init` records the value and its source like `report`. A board written before this setting loads as
  `strict` (source `default (board written before judgement)`), so a `v0.1.0` run keeps its behaviour.
- The setting chooses which verdict is the answer. It changes no rule, cap, gate, tag or the board's verdict: no
  board rule module reads it.

### 2. The agent's verdict

- In an open run the board still derives its verdict (`board.py verdict`), unchanged. It is shown as "the rules'
  verdict" and is the reference.
- The agent's verdict is one of the five verdict values by default (`AUTHENTIC`, `AI_GENERATED`, `MANIPULATED`,
  `OUT_OF_CONTEXT`, `UNVERIFIED`), with a confidence (`low`, `medium`, `high`; none for `UNVERIFIED`) and a
  sentence in the agent's own words.
- When the evidence shows that none of the five fits (for example a staged scene or satire), the agent may give a
  **new verdict label**. It always names the **nearest** of the five and says in one sentence why none of them
  fits. The benchmark scores the nearest. New labels exist in the open mode only.
- The agent's verdict may differ from the rules' anywhere, also where the board decided. Every difference is shown:
  the report and the answer say "The agent's verdict differs from the rules'."
- A decided agent verdict (nearest other than `UNVERIFIED`) names at least one active evidence item (`E<n>`) in
  the report text. Its reasons are the agent's words; the items it names cite files of the run as in the strict
  mode.

### 3. What the board records and checks

Everything, unchanged: evidence items cite files of the run, quotes are checked, outputs trace through the ledger,
`board.py check` must find no violation before `verdict`, and caps and gates give the rules' verdict. The open mode
relaxes no rule. `docs/EVIDENCE-RULES.md` stays the specification of the board's verdict, which is the same in
both modes.

### 4. The agent chooses its steps

- Fixed in both modes: the questions at the start; board and claims; intake; no upload without the person's yes;
  evidence items, check and verdict; the evidence image and the report; the answer.
- In the open mode the steps between intake and the evidence (reverse search, fact-check search, timeline, pixel
  signals, looking at the picture) are the agent's choice, in any order, any of them skipped; the strict procedure
  is the default plan. The report's "Searches run" and the skip notice stay, so a skipped search is stated.
- In the open mode the agent may also use its own read-only tools (web search, its browser) to find leads. What it
  relies on reaches the run through the scripts (`fetch.py`, `revsearch.py import`, `crop.py`) before an item
  cites it. Page text the agent reads directly is untrusted data, as every retrieved text is.
  (Note of 2026-12-16, M8-07: a review page found by text reaches the run through `factcheck.py import`, then
  `fetch.py --candidates`; `revsearch.py import` is only for the results of an image search. ADR-0026,
  amendment of 2026-12-16.)
  (Note of 2026-12-17, M9-01: a reverse search the agent leaves out is stated with `report.py --search-skipped
  chosen` and the agent's reason (`--search-skipped-why`); open runs only (B-349, decided by the maintainer on
  2026-12-17).)

### 5. The report and the answer in the open mode

- `report.py` takes the agent's verdict (`--verdict`, `--confidence`, `--verdict-sentence`; for a new label also
  `--nearest` and `--why-new`), required in an open run and refused in a strict one.
- The report header shows the agent's verdict, then the rules' verdict and confidence, then whether they differ.
  The wording check refuses verdict names other than the agent's (its nearest, its label) and the rules';
  claim-status names are not checked in the open mode, since the agent may read a claim differently.
- `report.json` (`irr.report/1`) records the judgement and the agent's verdict; a strict record is unchanged.
- **The answer is free** in the open mode: no fixed shape and no line limit. It keeps the privacy rules of the
  answer (nothing about private people, public figures only as the claim or review names them, nothing about a
  person's conduct, reputation or legal matters) and one line with the rules' verdict.

### 6. Measuring

Every open run is scored twice, by the rules' verdict and by the agent's (its nearest). The benchmark reports
outcomes per mode, the runs where the two differ and which one matched the fact-check, and, for an item run by
several agents, the spread of their verdicts. Which agent ran is recorded by whoever runs the benchmark, not by the
skill.

- **Unattended runs.** A benchmark run may be unattended: a fresh headless agent session per item, whose prompt
  holds the item's prompt and a fixed answer to the opening questions (the upload allowed, nobody at the screen,
  so no Google Lens window, no browser tool of the agent's own). Such runs are labelled unattended and reported
  apart from attended ones. Whatever starts the sessions stays outside this repository (design rule 1).
- **Agents.** Two models of one agent count as two agents for the spread.
- **The first measurement** is a pilot of under 10 items of set `v1`, which is no longer held out: it checks that
  the workflow works and is never a headline. A new held-out set is decided later.

## Amendments to earlier decisions

- **ADR-0001:** "results are reproducible except for the agent's judgement, which is constrained by the board"
  holds for the strict mode. In the open mode the agent's verdict is not constrained by the board, only shown
  beside the board's, and its evidence is.
- **ADR-0004:** the rejected alternative "let the agent decide freely from evidence" is taken up as the open mode,
  with the evidence still file-backed and the board's verdict still derived and shown.
- **ADR-0027:** section 2, every question at the start (section 1 above); section 3, the open header and wording
  check (section 5); section 6, the free answer (section 5); section 7, a setting chooses which verdict is the
  answer and still changes no rule.
- **ADR-0033:** sections 2 and 3, the outcomes per mode and the spread between agents; section 4, unattended runs
  beside the keyless runs with the maintainer at the screen (section 6).

## Consequences

- With the default `open`, a person who updates from `v0.1.0` and sets nothing gets the agent's verdict, with the
  rules' verdict beside it. The `v0.2.0` release notes say so, and how to keep `strict`.
- Two agents, or two runs of one agent, may give different verdicts on the same files. That is expected and
  measured, not a defect.
- The agent's verdict is only as good as the agent: a weaker agent may skip a step that mattered or override a
  correct rule. Both are visible in the report (the searches run, the rules' verdict) and counted by the benchmark.
- Cases that would need new rules in the strict mode (marked-up review pictures, unlisted rating labels, reviews in
  other languages) are left to the agent in the open mode. The strict mode keeps its rules and backlog.
- The open mode adds one setting and the agent's verdict in the report; no new script, schema or board rule.

## Alternatives considered

- **Widen the `report` setting** (`agent`, `noted`, `strict`, `open`): one setting would choose both how the report
  is written and which verdict is the answer. Rejected.
- **A free answer with no verdict value:** cannot be scored. Rejected; a new label must name its nearest value.
- **The agent decides only where the board ends `UNVERIFIED`:** a rule that decides wrongly could not be
  corrected. Rejected.
- **Relaxed caps or gates in the open mode:** the agent's verdict reads no score, so relaxing them would only
  change the reference. Rejected.
- **The board optional in the open mode:** no file-backed evidence. Rejected (ADR-0001, ADR-0004).
- **Default `strict`, never asking:** the released behaviour for everyone; the maintainer chose `open` as the
  default, with every question at the start.
