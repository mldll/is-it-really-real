# M10-06: Instructions, install text and test gaps after claims mode

- Status: ready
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

## Outcome

## Follow-ups
