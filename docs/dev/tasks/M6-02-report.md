# M6-02: `report.py` (report.md and report.json from the board)

- Status: ready
- Tags: none (adds `irr.report/1` to the board-output schemas of EVIDENCE-RULES section 4 and
  rewords a verdict note, B-142: the PR waits for the maintainer)
- Depends on: M6-00, M6-03, M6-08
- Read first: `docs/decisions/0027-agent-procedure-report-and-evidence-image.md` section 3;
  ADR-0019 section 9 (the skip notice); ADR-0026 section 5 (the Open-Meteo credit);
  `docs/EVIDENCE-RULES.md` section 8 (what the verdict output lists); `docs/SCRIPT-CONTRACT.md`;
  `skills/is-it-really-real/scripts/board.py` (`cmd_verdict`, `show_lines`, `one_line`),
  `irr_common/board_rules.py` (`VerdictReport`, `GateUse`, notes), `irr_common/board_check.py`,
  `irr_common/untrusted.py`, `irr_common/report_inputs.py` (M6-03), the result models of every
  schema the report reads

## Goal

A person, or another agent, reads one file that says what the verdict is, what it rests on, what
is missing, which searches ran and what the evidence image shows. In the default `agent` mode the
agent writes the text under the board's own header and cannot name another verdict than the
board's; in `noted` and `strict` every sentence is taken from the board, the verdict, a cited file
or a fixed template (with the agent's labelled note in `noted`). `report.json` is the same in every
mode. Untrusted text is marked and cannot steer the reader. A stale verdict is never rendered.

## Deliverables

- `skills/is-it-really-real/scripts/report.py` (PEP 723; pydantic, tldextract), model
  `irr_common/report_model.py` (`irr.report/1`), rendering `irr_common/report_render.py`
  (Markdown from the model only), templates `irr_common/report_text.py` (every fixed sentence in
  one place, with a test that each verdict and confidence has one).
- `irr.report/1` registered as a board-output schema (never citable), with its test.
- B-142: the `ORIGIN_TRACED` conflict reason reworded in `board_rules.py` ("the earliest copy
  carries a credit") and the matching sentence of ADR-0016 section 4 (an amendment line);
  existing tests of the note text updated.
- `data/report-verdict-terms.json` (per verdict: canonical name, English phrases; source and
  date in `data/README.md`) and its loader in `report_text.py`.
- Tests `tests/test_report.py`, `tests/test_report_modes.py`, `tests/test_report_untrusted.py`, golden files
  `tests/golden/report/<case>.md` for the offline case and the boards of `docs/BOARD-WALKTHROUGH.md`
  that can be built offline.
- Docs: `docs/ARCHITECTURE.md` (inventory `done`; `report/report.json`, `report.md`),
  `docs/BOARD-WALKTHROUGH.md` (one case shown with its rendered report).

## Interface

```
report.py --run RUN [--text DRAFT.md | --note NOTE.txt] [--search-skipped declined|no-provider|failed]
          [--out PATH]
```

- `--out` names the JSON record (default `report/report.json`); `report.md` is written next to it
  with the same stem. An `--out` outside `report/` is exit 4.

- **Mode** (ADR-0027 section 3): read from the run's recorded settings (`report`, M6-08), never
  from the files again. `agent` (default) requires `--text` (exit 2 without it; `--note` is exit
  2); `noted` accepts `--note` (at most 800 characters; without it the note section is left out
  with "no agent's note was given"); `strict` refuses `--text` and `--note` (exit 2). The mode is
  stated in `report.json` (`result.mode`) and on the report's first line.
- **`agent` mode**: `report.md` is the fixed board header (verdict, confidence, integrity, each
  claim's status from `verdict.json`, then "The text below was written by the agent; the verdict
  above is the board's."), then the agent's draft, then sections 5-10 of ADR-0027 section 3 as an
  appendix headed "From the board and the cited files". The draft: Unicode Cc and Cf removed, raw
  HTML, images and links other than clean `http(s)` autolinks removed, at most 8,000 characters
  (exit 2 above), `{{quote:E<n>}}` replaced by item E<n>'s stored quote escaped as untrusted text
  (an unknown or quote-less item is exit 2). **Wording check**: exit 1, nothing written, the
  offending words named, when the draft contains a canonical verdict or claim-status name other
  than the board's, or a phrase of `data/report-verdict-terms.json` belonging to another verdict
  (whole-phrase match on normalised text, `textnorm.normalize_text`; the data file lists per
  verdict its English phrases, with a sha256 recorded in `tools`). A negated phrase of another
  verdict is refused too (stated cost; the hint says to rephrase or cite the item).
- Requires a current `report/verdict.json` (`report_inputs.require_current_verdict`, M6-03):
  missing, stale (a recorded input hash differs) or different from the result `check` and
  `derive_verdict` give now: exit 1 "run board.py verdict first", nothing written (B-034).
- Writes `report/report.json` (`irr.report/1`; `inputs`: `verdict.json`, `board.json`, every file
  a section reads, and `report/evidence.json` when used) and the side file `report/report.md`
  rendered from it.
- `result` fields (all lists in a fixed order; strings marked as below):
  - `verdict`: `verdict`, `confidence`, `sentence` (template), `integrity`, `not_meaning`
    (template).
  - `context`: `claimed` (untrusted), `claims`: `id`, `kind`, `text` (agent), `value`, `status`,
    `width` (days or km, B-048).
  - `why`: `deciding` (the `GateUse`s), `notes` (each `{"kind": "conflict" | "predicate_error" |
    "context_contra" | "factcheck_match" | "not_counted" | "missing", "text", "untrusted"}`; a
    `factcheck_match` note is untrusted, B-208), `secondary`.
  - `missing`: per `missing:` note the fixed hint of what would settle it (a table in
    `report_text.py` keyed by the note's form).
  - `copies`: per cited `irr.firstseen/1` record, its `NEAR_DUP`-class candidates by date
    (`candidate`, `archived_at`, `url` (untrusted), `domain`, `match_class`, `earliest`,
    `credits` and `ai_statements` (untrusted)) and the B-100 copies of the verdict.
  - `evidence`: per item: `id`, `target`, `direction`, `kind`, `strength`, `strength_requested`,
    `origin`, `family`, `tags` (each `{"tag", "counted", "reason"}`), `file`, `pointer`, `why`
    (agent), `quote` (untrusted, B-025), and for a cited match row `match_class`,
    `unmatched_reason`, `near_threshold` with the fixed sentence (B-180).
  - `searches`: per `irr.revsearch/1` record of the ledger: `engine`, `mode`, `status`,
    `candidates`, `copies` (rows above `different` for those candidates in the latest match
    record), `ran` (ADR-0027 section 3 item 7: mode `api`, `browser` or `import` with a usable
    answer; `links` records and failed searches are listed with `ran: false`); per
    `irr.factcheck/1` record: `mode`, `reviews`; `skip_notice` (ADR-0019 section 9's words with
    the reason: `declined` "the person did not agree to the upload", `no-provider` "no search
    provider was available", `failed` "every provider ended with an error"; only when no search
    ran; `--search-skipped` is then required, exit 2 without it, and `failed` is exit 2 when the
    run holds no failed search) and `browser_only_notice` (B-148, when every search that ran was
    browser mode and no copy was found).
  - `evidence_image`: path and sha256 of `report/evidence.jpg` when `report/evidence.json` is
    recorded with current inputs, else null.
  - `credits`: Open-Meteo ("Weather data by Open-Meteo.com", <https://open-meteo.com/>) when the
    run holds an `irr.weather/1` record (B-204); IPTC's CC BY 4.0 credit when a cited intake record
    shows a source-type note.
  - `run`: `run_id`, `skill_version`, `board_revision`, `verdict_sha256`.
- String marking: untrusted text is `{"text", "untrusted": true}`, the agent's words
  `{"text", "agent": true}`; before storing, Unicode Cc and Cf are removed (B-023), whitespace
  collapsed, length bounded (quotes 500, URLs 300, claimed context 1,000 characters, with an
  ellipsis).
- `report.md`: the sections of ADR-0027 section 3 in order; marked strings escaped as specified
  there and rendered in quote blocks or table cells; autolinks only for clean `http(s)` URLs; the
  evidence image embedded by relative path; no raw HTML.
- Stdout: the verdict sentence, confidence, counts of evidence, copies and searches, then
  `-> report/report.md`.

## Acceptance criteria

1. A stale `verdict.json` (the board changed after it; a cited file changed; an uncited timeline
   added after it, which changes the derived result), a missing one and one whose result was
   edited by hand each give exit 1 and write nothing.
2. The offline case `ooc-0001` renders a report whose sections match the golden file; its
   `report.json` validates; two runs give an identical `result`.
3. Each verdict and confidence (`AI_GENERATED`, `MANIPULATED`, `OUT_OF_CONTEXT`, `AUTHENTIC`
   high and medium, `UNVERIFIED` with a conflict, a predicate error, and missing gates) renders its
   template sentence and "does not mean" line (boards from the existing verdict tests).
4. Every `missing:` note form the board can write has a hint (a test enumerates the note forms in
   `board_rules.py` and fails on a form without one).
5. Untrusted strings with Markdown (`**x**`, `[a](javascript:x)`, `<img>`, `| col`, a leading
   `# `), control and format characters (U+0000-U+001F, U+200B-U+200F, U+202A-U+202E, U+2066-
   U+2069) and over-long text are escaped, stripped and cut in `report.md` (a parser test: the
   rendered Markdown has no link, image, HTML or heading from them) and marked in `report.json`.
6. A claim text and a place name with control and format characters (accepted by `claim add`)
   appear without them (B-023).
7. A `FACTCHECK_MATCH` note is marked untrusted in `report.json` (B-208).
8. Searches (B-104, B-148), each a separate test: no reverse-search record → the skip notice in
   ADR-0019's exact words with each `--search-skipped` reason, and exit 2 without the flag; only a
   `links` record → the skip notice (links are not a search); Bing and Lens both `blocked` → the
   skip notice with `failed`, never the browser-only sentence; `--search-skipped failed` on a run
   without a failed search → exit 2; a browser search with candidates and no copy → the
   browser-only sentence; an `api` record that ran → neither.
9. A cited match row with `near_threshold` true or an `unmatched_reason` shows them with the
   fixed sentence (B-180).
10. A run holding an `irr.weather/1` record shows the Open-Meteo credit and link; one without does
    not (B-204).
11. A current `report/evidence.json` gives the embedded image; a stale one gives the "not made"
    line.
12. The `ORIGIN_TRACED` conflict note says "the earliest copy carries a credit" (B-142).
13. `irr.report/1` cannot be cited; script-contract tests pass.
14. Modes: with the run's setting `agent`, `report.md` starts with the board header and the
    agent line, then the draft, then the appendix; `noted` shows the template report with the note
    in its place, headed as specified; `strict` the template report only; `report.json` is the same
    template report in all three, with the draft or note as an `agent` string. Each wrong
    combination of mode and `--text`/`--note` is exit 2.
15. Wording check: under `UNVERIFIED`, drafts containing `AUTHENTIC`, "verified authentic", "is
    AI-generated" or "this is not AI-generated" are exit 1 naming the words; a draft using only the
    board's verdict and neutral words passes; under `OUT_OF_CONTEXT`, "is an old photo" passes and
    "is genuine" (an `AUTHENTIC` phrase) is refused.
16. Draft cleaning: a draft with `<img>`, `[x](javascript:...)`, U+202E and 9,000 characters gives
    the documented removals or exit 2; `{{quote:E2}}` renders E2's quote escaped and marked;
    `{{quote:E99}}` is exit 2.
17. A setting changed after `init` does not change the mode (the run's recorded value wins).

## Out of scope

The agent's reply in the conversation (M6-01); HTML output; translations of the templates;
durable links (I-008 stays parked).

## Decisions

## Outcome

## Follow-ups
