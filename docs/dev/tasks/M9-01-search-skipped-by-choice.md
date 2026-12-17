# M9-01: A reverse search the agent leaves out by choice is stated (`--search-skipped chosen`)

- Status: done
- Tags: none (planning tags stay in the private plan; a published task is untagged)
- Depends on: M8-99
- Read first: `docs/decisions/0035-open-judgement-mode.md` (section 4),
  `docs/decisions/0019-reverse-search-browser-mode.md` (section 9, step 6: the skip notice),
  `skills/is-it-really-real/references/open-mode.md` ("Choosing steps"),
  `skills/is-it-really-real/scripts/report.py` (`--search-skipped`, the open flags),
  `skills/is-it-really-real/scripts/irr_common/report_text.py` (`SKIP_REASONS`, `skip_notice`),
  `skills/is-it-really-real/scripts/irr_common/report_build.py` (`_searches`), `report_model.py`
  (`SearchesSection`, `ReportResult._strict_as_before`)

## Goal

ADR-0035 section 4 lets the agent of an open run leave out any of steps 3-7, and says a skipped search is stated in
the report. `report.py --search-skipped` takes only `declined`, `no-provider` and `failed`, so a reverse search the
agent chose to leave out cannot be stated truthfully, and `open-mode.md` asks the agent always to run at least its
first stage when the upload is allowed. Decided by the maintainer on 2026-12-17 (backlog B-349): keep ADR-0035
section 4 as it is and give `report.py` a fourth reason, `chosen`, for open runs only, with the agent's reason
shown beside the skip notice. After this task an open run can leave the reverse search out, and its report and
answer say so and why. A strict run is unchanged.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/report_text.py`: `SkipReason` and `SKIP_REASONS` gain `chosen`
  ("the agent chose not to run it"); `skip_notice` unchanged otherwise.
- `skills/is-it-really-real/scripts/report.py`: `--search-skipped chosen` and a new flag `--search-skipped-why TEXT`;
  their checks (Interface); the help texts.
- `skills/is-it-really-real/scripts/irr_common/report_model.py`: `SearchesSection.skip_why` (the agent's reason,
  cleaned), left out of the JSON when `None`, so every record without it stays byte-identical.
- `skills/is-it-really-real/scripts/irr_common/report_build.py`, `report_render.py`: the reason in `report.md`
  ("Searches run", after the skip notice) and in `answer.md` (after the skip notice line).
- `skills/is-it-really-real/references/open-mode.md` ("Choosing steps", "Reverse search (step 3)"): the agent may
  leave the reverse search out when the person allowed the upload; the strict procedure stays the default plan;
  when to consider it (the run's own evidence already settles what an earlier copy would show, for example a C2PA
  capture record; never to save time alone); the command line with `chosen` and `--search-skipped-why`.
- `skills/is-it-really-real/SKILL.md` (step 10's flag list), `references/media-method.md` (the `report.py`
  section), `references/search-strategy.md` (the sentence on `--search-skipped`): the fourth reason, open runs
  only.
- `docs/decisions/0035-open-judgement-mode.md`: a note under section 4 (the form of the M8-07 note): "Note of
  2026-12-17 (M9-01): a reverse search the agent leaves out is stated with `report.py --search-skipped chosen` and
  the agent's reason (`--search-skipped-why`); open runs only (B-349, decided by the maintainer on 2026-12-17)."
- `docs/ARCHITECTURE.md` (the `report.py` paragraph): the fourth reason.
- `scripts/dev/run_case.py` and `cases/README.md` (`search_skipped`): `chosen` accepted, with `search_skipped_why`
  (optional string, required with `chosen`).
- Tests: `tests/test_report.py` (or a new `tests/test_report_search_skipped_chosen.py`) for every criterion below.

## Interface

```text
report.py --run <run> --text <draft.md> --verdict ... --search-skipped chosen --search-skipped-why "<text>"
```

- `--search-skipped chosen`: only in a run whose board records judgement `open`; in a strict run exit 2 ("this
  run's judgement is strict: --search-skipped chosen is not taken"), with a hint naming `declined`,
  `no-provider` and `failed`.
- `--search-skipped-why TEXT`: required with `chosen`, refused (exit 2) with any other reason or without
  `--search-skipped`. Cleaned and measured as the other open texts (`_open_text`: Cc and Cf removed, whitespace
  collapsed; empty or over `OPEN_TEXT_CHARS` is exit 2). Checked by the open wording check like
  `--verdict-sentence` and `--why-new` (exit 1), after them.
- Every existing rule of `--search-skipped` holds for `chosen`: refused when a reverse search ran (exit 2, as
  today), required when none ran.
- `report.json` (`irr.report/1`, schema unchanged): `searches.skip_reason` `"chosen"`; `searches.skip_why`
  `{"text": "..."}` (an `AgentText`) only when the reason is `chosen`, else the key is absent.
- `report.md`, "Searches run": the skip notice (bold, as today), then a line `The agent's reason: <text>`.
  `answer.md`: the skip notice line, then the same reason line. The notice reads "Reverse image search was not run
  (the agent chose not to run it). Earlier copies of this picture were not looked for, so the result cannot show
  that the picture is older than claimed."

## Acceptance criteria

1. In an open run with no reverse search, `--search-skipped chosen --search-skipped-why "<text>"` exits 0;
   `report.json` holds `skip_reason` `chosen` and `skip_why`; `report.md` and `answer.md` show the notice with
   "(the agent chose not to run it)" and the reason line.
2. In a strict run, `--search-skipped chosen` exits 2 with the message above; the strict report is not written.
3. `chosen` without `--search-skipped-why`, `--search-skipped-why` with another reason or alone, and an empty or
   over-long reason each exit 2.
4. A reason naming a verdict other than the agent's nearest or the rules' exits 1 (the open wording check).
5. `chosen` in a run that holds a reverse search that ran exits 2, as the other reasons do.
6. Every existing golden report and `report.json` is byte-identical (no `skip_why` key unless `chosen`).
7. `open-mode.md`, `SKILL.md`, `media-method.md` and `search-strategy.md` name the fourth reason, and
   `open-mode.md` no longer says that a reverse search the person allowed is not skipped by choice (a docs test
   pins both).
8. `run_case.py` accepts `search_skipped` `chosen` with `search_skipped_why` and refuses `chosen` without it.
9. `bash scripts/dev/verify.sh` (full) passes.

## Out of scope

- Any other step left out by choice (forensics, timeline): they already show only where the draft says so.
- A change to a rule, cap, gate or the board's verdict: none reads the reason.
- Strict runs: their procedure runs the reverse search when the upload is allowed.
- `README.md` (it changes only with the maintainer's approval).

## Decisions

- D1. `searches.skip_why` is an `AgentText`, so `report.json` holds `{"agent": true, "text": "..."}` (the form of
  every other agent text in the record), not `{"text": "..."}` as the Interface sketched.
- D2. The order of the checks: a strict run refuses `chosen` before any other open flag is looked at; in an open
  run the pair (`chosen` and `--search-skipped-why`) is checked right after the open flags, and the reason is the
  last text of the open wording check (after `--verdict-sentence` and `--why-new`).
- D3. The reason is escaped in `report.md` and `answer.md` (`escape(..., line_start=True)`), so text that looks
  like a heading or a list item stays plain text. In `answer.md` it follows the skip notice line with no blank line
  between, so the pair reads as one block.
- D4. `SearchesSection` refuses a record whose `skip_why` and `skip_reason == "chosen"` disagree (a model
  validator), and leaves `skip_why` out of the JSON when it is `None` (AC6: every existing record byte-identical).
- D5. `run_case.Case` refuses `search_skipped_why` without `chosen` and `chosen` without it; `record_case.py`
  copies `--search-skipped-why` from the last `report.py` call. No regression case uses `chosen` yet: `run_case`
  does not replay open runs' agent flags (unchanged by this task).
- D6. SKILL.md has a 300-line limit; step 10 was rewritten within its four lines (it points to `references/open-mode.md` without naming its section).
- D7. In a strict run, `--search-skipped-why` with another reason is refused by the general "this run's judgement
  is strict: ... is not taken" message; the `chosen` message is shown only when `chosen` itself is given.
- D8. The reason is stored in the record's result (`searches.skip_why`); no hash of it is added to the envelope
  params.
- D9. The ADR-0035 note takes the form of the M8-07 note above it ("Note of 2026-12-17, M9-01: ...").

## Outcome

`report.py --search-skipped chosen --search-skipped-why "<reason>"` states a reverse search the agent of an open
run left out, with the notice "(the agent chose not to run it)" and the line "The agent's reason: <reason>" in
`report.md` and `answer.md`; a strict run refuses it. The documents name the fourth reason and `open-mode.md` says
when to consider it. Tests: `tests/test_report_search_skipped_chosen.py` (AC1-AC8); full verify green.

## Follow-ups

- A regression case with `search_skipped` `chosen` once `run_case.py` can replay an open run.
