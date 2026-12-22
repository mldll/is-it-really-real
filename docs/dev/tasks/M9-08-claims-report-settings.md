# M9-08: The report, the answer and the `[claims]` settings in claims mode

- Status: done
- Tags: none
- Depends on: M9-05, M9-07
- Read first: `docs/decisions/0036-claims-mode.md` (sections 3, 4, 7, 8), ADR-0035 sections 1, 2 and 5, ADR-0027
  sections 3 and 7, `docs/EVIDENCE-RULES.md` section 11 (11.5 and 11.6 above all), `scripts/report.py`,
  `irr_common/report_*.py`, `irr_common/settings.py`, `scripts/doctor.py`, `data/report-verdict-terms.json`

## Goal

A claims run ends with a report and an answer, in both judgement modes, that show each claim with its span and
status, what was not checked and why, and every listed-network source attributed to its list. The `[claims]`
settings table works like `[media]`.

## Deliverables

- `irr_common/settings.py`: `[claims]` keys `judgement` (`IRR_CLAIMS_JUDGEMENT`, default `open`) and `report`
  (`IRR_CLAIMS_REPORT`, default `agent`); `claims` leaves `IGNORED_TABLES`; `board.py init --mode claims` resolves
  them with the conflict rule of ADR-0035 section 1; `doctor.py` shows both tables.
- `report.py` in claims mode (`report.md`, `report.json`, `answer.md`); `evidence.py` refuses a claims run (exit 2:
  no picture).
- `data/report-verdict-terms.json`: the claims verdicts and their phrases.
- `board.py rank` and `board.py show` in claims mode apply the weights of EVIDENCE-RULES 11.5, as the verdict does
  (decided by the maintainer on 2026-12-19, M9-05 follow-up): today they still weigh the items that 11.5 gives no
  weight, and the open mode ranks from them. No rule changes, and the verdict stays the same.
- `docs/ARCHITECTURE.md` ("Settings"), `SKILL.md` settings table (the `[claims]` rows only; the procedure is M9-09).
- Tests (report snapshots for each verdict in both modes, settings resolution and conflicts).

## Interface

**`report.md` in claims mode** (sections in this order):

1. Header: mode `claims`, judgement, report setting, the input (URL or "pasted text", `transcribed` when so).
2. The verdict line(s): strict: "The rules give: <VERDICT> (<confidence>)."; open: the agent's verdict, label and
   nearest verdict as ADR-0035, then the rules' line, and "The agent's verdict differs from the rules'." when so.
3. Claims: one row per claim: ID, kind, text, span (in quotation marks, at most 200 characters with an ellipsis),
   status, counted origins, the items citing it.
4. Not checked: one line per `not_checked` entry: span and reason ("opinion", "prediction", "about a private
   person", "other").
5. Sources on network lists (only when `network_sources` is not empty): "E3: <domain> is listed by <list> as part
   of <network>." An entry of the project-written list names the publisher of the report it cites instead: "E3:
   <domain> is named by <publisher> as part of <network>." (`cited` in `network_sources`). Never a judgement of the
   site in the skill's own words.
6. Evidence, withdrawn items, missing and open notes, as in media mode. The claims-mode `not counted:` notes (a
   listed network, the input's own origin, a rating that does not fit the direction, a media-mode tag) are put in
   plain words for a reader, each with its evidence ID and reason.

- `report.py` flags in claims mode: `--verdict` takes `SUPPORTED`, `CONTRADICTED`, `UNVERIFIED` or a label with
  `--nearest` one of them (open mode, as ADR-0035); `--search-skipped` does not apply (refused, exit 2).
- The wording check (`report_text`) knows the claims verdicts: a strict report may not state another verdict than
  the board's; the closed phrase list gets claims entries.
- `report.json` (`irr.report/1`) gains `mode`, `input`, `not_checked`, `network_sources`; media-mode reports are
  unchanged.
- `answer.md` in claims mode: the verdict line, one line per claim with status, the not-checked count, the network
  note when any; the privacy rules of `SKILL.md` "Answer" apply.

## Acceptance criteria

1. `[claims]` values and `IRR_CLAIMS_*` variables are read for claims runs only, and `[media]` ones for media runs;
   `doctor.py` shows both with their sources; a `[claims]` conflict (`open` with `noted`) is refused or overridden
   exactly as ADR-0035 section 1 states for `[media]`.
2. Report snapshots for `SUPPORTED`, `CONTRADICTED` and `UNVERIFIED` in strict mode, and for an agent label with its
   nearest verdict in open mode, match their fixtures; every section of the Interface appears when it has content.
3. A network source is attributed to its list, or to the publisher of the cited report for a project-written entry,
   and the report holds no other words about it (a test searches the
   report for the domain's lines).
4. A strict claims report stating another verdict, or an open one with a label without `--nearest`, is refused
   (exit 2).
5. Media-mode reports are byte-identical to before (the existing report snapshots pass).
6. On a claims board with an item of a listed network, a supporting item of the input's own origin and a false rating
   cited as support, `board.py rank` and `show` give the scores the verdict gives (these items add no weight; a
   contradicting item of the input's origin still counts); on a media board their output is unchanged.
7. Each kind of claims-mode `not counted:` note named in the Interface appears in the report in plain words with its
   evidence ID.

## Out of scope

The procedure and `references/claims-method.md` (M9-09); an evidence picture for claims runs.

## Decisions

- **D1. `report.json` names the run's mode `board_mode`.** The Interface asks for `mode`, but `irr.report/1` already
  has a `mode`: the report mode (`agent`, `noted`, `strict`), in media reports too. Both kinds keep it, and a claims
  report adds `board_mode: "claims"`; a media report is unchanged, so a reader takes a report without `board_mode` as
  a media one. A claims report has its own result model (`irr_common/report_claims_model.py`).
- **D2. A wording refusal is exit 2 in claims mode** (acceptance criterion 4 says so); in media mode it stays exit 1.
- **D3. Counts are not read back from notes.** `board_rules_claims.claims_counts` gives the scores, the counted origins
  and why an item was left out, from the same read of the board as the verdict; `rank`, `show` and the report use it.
  The plain words of a `not counted:` note are `report_text`'s; the note's own text in `verdict.json` is unchanged.
- **D4. `rank` and `show` read the cited files in claims mode** (which site a page is on, its text, its rating, as the
  verdict does) and say so when `check` finds violations. Their scores include the text merges of M9-06, since
  criterion 6 asks for the verdict's scores and M9-06's D7 left the claims-mode weights of both to this task;
  EVIDENCE-RULES 11.5 said they did not apply them, so its sentence and the test that held it are updated.
  Decided by the maintainer on 2026-12-22 (PR review): the scores of `rank` and `show` include text merges.
- **D5. In a claims report a claim's status may be named** when it is that claim's, although the verdict is another: the
  verdicts are also the claims' statuses. The check lists the forms that are allowed, not those that are not (two audits
  found gaps in the other way round): a name is a claim's status only right after its ID (`C1 is SUPPORTED`, `C1
  (number) and C2 are ...`, `C1-C3: ...`), in the claim's own table row, before a list (`SUPPORTED: C1, C3`), or alone
  or after a label such as `Result:` below the claim's heading, label or list item; every claim named after it in the
  sentence must have that status too. Anything else must be the verdict, and also the status of the claims it may mean:
  of every claim after "the claims", "both" or "they", and of a claim named before it in the paragraph or table row
  since the last status, or in the heading, label or list item it stands under. Some subjects right before the name are
  the text's: `the text is ...`, `Overall: ...`, and, in a sentence that names no claim, `the verdict is ...`, `the
  rules give ...` and the like. A status in small letters counts where it stands alone (`- C1: supported`, `| C1 | true
  |`, `Supported.`) or with its reason after a claim's ID or a label (`Overall: supported by ...`), and at the start of
  a line before `by`, `since`, `because`, `as`, a colon or a dash; a fact-check's own rating (`rating: false`) does not,
  but see the costs. Tests run 35 sentence shapes and 15 whole layouts with every name. A strict run also refuses a
  denial of the board's own verdict or status. Stated costs, each refused although it may be right: a negation of
  another verdict; a status without its claim's ID (`one claim is ...`) or with words between (`C1, the number of
  people, is ...`); another claim after it (`..., but not C2`); the right verdict without such a subject after a claim
  of another status; a `Verdict: ...` line below a claim, unless it is both that claim's status and the verdict; a
  status after another verb (`the board marks C1 as ...`); somebody's judgement in the agent's words (`Full Fact says
  the claim is false`: cite it with `{{quote:E<n>}}`); ordinary words after a label or at the start of a line (`Post:
  unverified account`). Beside the capital names, English is read, and a few verbs and conjunctions of other languages.
  Stated limits: the lists of names, phrases and forms are closed. A paraphrase, a hedge (`partly true`), a second
  status given to a claim by a pronoun (`C1 is ... It is ...`), a claim named after the status in another form (`...,
  see C1`) or in a column's heading, and a small-letter status with its reason in a table cell pass. New shapes found
  later are accepted as limits unless a draft in the form of the hint states a wrong status or verdict (four audits had
  each found new shapes). The report's own table of claims always shows the board's statuses beside the agent's words.
- **D6. A new label may not be a verdict or integrity name of a media run** (`AUTHENTIC`, `MANIPULATED`, ...).
- **D7. The answer gives the number of unchecked statements, not their words**: they may be about a private person.
- **D8. Both settings tables are validated in every run**, so a typo in `[claims]` is exit 2 in a media run too (before,
  the table was ignored).
- **D9. `SKILL.md`, "Settings":** the paragraph above the table is reworded and three lines shorter, to keep the file
  under its limit of 300 lines with the two new rows.
- **D10. The credits** name the published network list with its licence and the reports a project-written entry cites.
- **D11 (reviewer and evidence-auditor, blocking). A site joined to a listed one only by a merge** (a text a listed site
  also carries, a recorded merge) has no weight by 11.5, but the report does not call it listed: `shared` in
  `network_sources`, and wording of its own in the note, the tag column and the attribution line. The same for a page
  that holds the checked text: it is not called the text's source.
- **D12 (evidence-auditor).** An item that shows a network's origin without a listed domain in the verdict (a withdrawn
  one) gets a line that names who lists the network (`network_origins`). The words of the text are quoted with their own
  curly quotation marks shown straight, so they cannot close the quotation.
- **D13.** `board.json` accepts either mode's variable as a setting's source: a claims run started before this task
  recorded the media one. The other way round (a media board edited by hand to a claims variable) is not refused: the
  source changes no setting's value.
- **D14 (evidence-auditor).** A `network:` origin that no bundled list holds is called the board's origin, not a listed
  site; a page joined to the checked text's site is not said to hold the text.

## Outcome

- `report.py` writes `report.md`, `report.json` and `answer.md` for a claims run in both judgement modes
  (`irr_common/report_claims.py`, `report_claims_model.py`; fixed sentences and hints in `report_text.py`, the wording
  check in `report_claims_wording.py`; phrases in `data/report-verdict-terms.json`). `evidence.py` still refuses one: no
  picture.
- `irr_common/settings.py` reads `[claims]` and `IRR_CLAIMS_REPORT`/`IRR_CLAIMS_JUDGEMENT` for claims runs; `doctor.py`
  shows both tables.
- `board.py rank` and `show` give a claims board's scores as the verdict weighs them.
- Docs: `ARCHITECTURE.md`, `EVIDENCE-RULES.md` (11.5, 11.6: two descriptive sentences, no rule of the verdict),
  `TESTING.md`, `DEV-SETUP.md`, `SKILL.md`, `data/README.md`.
- Tests: `tests/test_report_claims.py` with eight golden files, `tests/adversarial/test_board_m9_08_attacks.py`;
  `test_settings.py`, `test_doctor.py`, `test_board_claims.py`.

## Follow-ups

- With several merges into one network, the report's line for an item can name a listed site its page does not resemble
  itself (joined "directly or through other pages"), and the verdict's `open:` note gives such an item the listed
  domain as its origin. Both come from the verdict's own fields (`network_sources`, notes). To decide before M9's close
  (evidence-auditor).
- The wording check of media mode has gaps the claims one no longer has: a denial of the board's own verdict (`not
  OUT_OF_CONTEXT`), a verdict after a dash, only the nearest claim ID read, and a `*` list
  item that is no block. In both modes a stated confidence other
  than the board's and a new label that only resembles a verdict (`SUPPORTED_`) are not checked. To decide before M9's
  close (evidence-auditor).
- The claims report does not list the text searches run (`search/` records): the Interface has no such section. To
  decide with the procedure (M9-09).
