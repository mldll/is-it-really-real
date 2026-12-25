# M10-06: Instructions, install text and test gaps after claims mode

- Status: done
- Tags: none
- Depends on: M10-01, M10-04, M10-05
- Read first: `skills/is-it-really-real/SKILL.md` ("Hard rules" 9, "Answer", "References"),
  `references/claims-method.md` (whole), `references/evidence-for-agents.md` (head), `irr_common/tools.py`
  (`INSTALL_HINTS`), `docs/INSTALL.md`, `docs/decisions/0037-one-python-version.md`, `tests/test_board_detectors.py`
  (`schemas_without_origin`), `irr_common/board_textmatch.py` (`text_facts`)

## Goal

What the agent and a person read agrees with what the scripts do after M10-04 and M10-05, the gaps found while the method
was used are closed, and two untested branches are tested.

## Deliverables

`SKILL.md`, `references/claims-method.md`, `references/evidence-for-agents.md`, `irr_common/tools.py`, `docs/INSTALL.md`,
`docs/decisions/0037-one-python-version.md` (a note), `.github/workflows/windows.yml` (a comment), and tests.

## Interface

1. **The strict answer** (B-372). For a text: `report/answer.md` is relayed; the only addition is the link of each source
   it cites, from the report. The limit of eight lines becomes eight, or two per claim when there are more than four
   claims. Media mode is unchanged.
2. **No review found** (B-373). Step 3: nothing is recorded on the board; the search record shows it, and the report lists
   it. No review found says nothing about the claim.
3. **Withdrawing** (B-374). Step 6 shows `board.py evidence withdraw --run <run> --id E<n> --why "<reason>"`, and says that
   `skip add` takes `--reason`. The command is checked against `--help`.
4. **Own tools, and what is read when** (B-375). Rule 9 points an open claims run to a sentence in the method's "Open mode":
   the agent's own read-only tools find leads, and a page counts only after `fetch.py` fetched it. The line about
   `evidence-for-agents.md` reads "before you write claims (step 1 for a picture, step 2 for a text) and before evidence".
5. **Outdated sentences** of the method: step 3 (candidates left out in silence; the media next step), step 6 (`fetch.py`
   prints only addresses), step 8 (`verdict` cuts long notes). Remove or correct each.
6. **uv's install hint** (B-387). The Linux hint in `irr_common/tools.py` becomes
   `install uv: see https://docs.astral.sh/uv/getting-started/installation/`. No file of the skill folder holds a command
   that pipes a download into a shell. `docs/INSTALL.md` keeps uv's command in its table.
7. **`docs/INSTALL.md`, section 2**, a short passage: `npx skills add` shows ratings of third-party scanners; they read the
   skill's text automatically and are not a review by this project; two things they can point to here are that the skill
   runs local scripts through `uv` and that it reads web pages other people wrote (treated as data, `SKILL.md`); what a
   reader can check. It gives no rating as a value, since ratings change.
8. **ADR-0037** (B-386): a dated note under the header: the one-process figure of 3479 s was measured in the release checks
   before, a few commits earlier; the one-process run of M9-02 was stopped at 53 %, so "with the same results" and "on one
   commit" are not shown for the whole suite. The decision stands. The text of the ADR is not rewritten. The comment above
   the test step of `windows.yml` no longer claims the same results.
9. **Tests** (B-378): the unreadable-ledger branch of `text_facts`; `schemas_without_origin` also finds schema constants
   imported from `irr_common`; `irr.textmatch/1` and `irr.crop/1` are declared there as records without an origin, each
   with its reason, if they need no resolver.

## Acceptance criteria

1. Each statement of items 1-5 is in its place, and the outdated sentences are gone (tests in `test_claims_procedure.py`,
   `test_skill_docs.py`).
2. Every command shown in the method parses with its script (`--help` or a dry argument parse).
3. A test finds no `| sh`, `| bash` or `| iex` in the skill folder; `doctor.py` prints the new hint on Linux.
4. A run whose ledger cannot be read gives the documented result of `text_facts`, no traceback.
5. A schema constant that is only imported and has no declaration makes `test_board_detectors.py` fail (shown with a stub).
6. A dry run by a fresh agent session on a recorded synthetic web, once `open` and once `strict`, with a text of five claims
   and no review to be found: no command is refused for its form, the strict answer keeps the line limit and links the
   sources. Notes go to Decisions.
7. `SKILL.md` stays under 500 lines; `bash scripts/dev/verify.sh` passes.

## Out of scope

The root `README.md`; what the scanners decide; new method steps.

## Decisions

- **The links of a strict answer (item 1).** The report names each item's file and site, not the page's address, so
  "from the report" is read as: the page of each item the report lists for a claim (withdrawn ones left out),
  with the address from the fetch record (`final_url`). Changing the report is not in this task.
- **"The only addition"** also rules out the line "Outside this check" in a strict answer about a text.
- **No review found (item 2).** An own web search that gave no review page leaves no record by itself, so step 3 says to
  run `factcheck.py import` once with an empty results file and the query: the report then lists it with 0 results.
- **`evidence-for-agents.md` in a claims run (item 4).** The decided line sends a text run to it before step 2, while the
  method called itself the only reference of a claims run. The method and its line in `SKILL.md` now name it as the one
  more reference, for the caps, quotes and refusals; where the two differ, the method holds.
- **`text_facts` (item 9)** needed no change: the branch does what its docstring says. `check` and `verdict` refuse such a
  run without a traceback.
- **`irr.crop/1` and `irr.textmatch/1`** need no resolver: the board refuses both records as `computed`, `read`, `observed`
  and `detector` evidence (`WITHOUT_ORIGIN` and its test in `tests/test_board_detectors.py`).
- **Dry runs (criterion 6), 2026-12-25.** Two fresh agent sessions, given only the skill folder, a recorded synthetic web
  of six pages, a stub search tool and "Is this true?" with a text of five claims and one opinion:

  | Run | Rules | Own verdict | Commands refused | Answer |
  |---|---|---|---|---|
  | strict | `CONTRADICTED`, `medium` | none | none | 7 lines (limit 10), every source linked |
  | open | `CONTRADICTED`, `medium` | `CONTRADICTED`, `high` | none for its form; one draft, for naming a withdrawn item | free; every source linked |

  Both recorded the missing review with an empty results file, and the open run withdrew an item with `--why` at the
  first try. The refused draft gave one more sentence in step 8 (no withdrawn item in an open draft), added after the
  runs. The synthetic web was not kept.

## Outcome

- `SKILL.md`, `claims-method.md` and `evidence-for-agents.md` agree with what the scripts do since M10-04 and M10-05
  (items 1-5); the tests are `test_m10_06_*` in `tests/test_claims_procedure.py`.
- uv's Linux hint names uv's documentation page, a test keeps piped downloads out of the skill folder, and
  `docs/INSTALL.md` explains the scanners' ratings. ADR-0037 has its note, `windows.yml` its comment.
- `text_facts` with an unreadable ledger, imported schemas and records without an origin are tested
  (`test_board_claims_textmatch.py`, `test_board_detectors.py`). No rule, verdict or score changed.
- Deviation: the links of a strict answer come from the fetch record, since the report holds no page addresses (Decisions).

## Follow-ups

By the milestone close (M10-99), to place or drop. All but the first were noted by the dry runs:

- The claims report could give each item's page address, so that the strict answer takes its links from the report alone.
- A strict answer about a text cannot say why a claim fails (here the operator's timetable), nor that only one office can
  have a figure: `answer.md` holds neither, and only links may be added.
- `SKILL.md`, "Before you start", names `settings:judgement` for question (0); a text run reads `settings:claims.judgement`,
  which only "Procedure for a text" and the method say.
- Step 2 of the method does not say whether "opened on 12 September 2026" is an `event` or a `time` claim (both runs took
  `event`), nor step 6 what to do when the record states the figure with a limit the text leaves out.
- "Running the commands" says to stop a quote before a double quote; single quotes around the argument also work, as
  `SKILL.md` says, and keep the words "X said" of a `quote` claim.
