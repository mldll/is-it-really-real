# M9-08: The report, the answer and the `[claims]` settings in claims mode

- Status: ready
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

## Outcome

## Follow-ups
