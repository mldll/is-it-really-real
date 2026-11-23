# M6-02: `report.py` (report.md and report.json from the board)

- Status: done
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

- **Wording check scope.** The check reads the agent's own words only: the draft with every
  `{{quote:E<n>}}` removed (a quote is page text, marked untrusted, and may state anything), after
  the draft's HTML, images and links are removed and Markdown emphasis marks (`*`, `` ` ``,
  `~`, `\`, and `_` for phrases) are dropped, so "is *genuine*" is caught. Canonical names are
  matched case-sensitively as whole tokens (`AUTHENTIC_CAPTURE` and `H:authentic` are not
  `AUTHENTIC`); phrases case-insensitively on `normalize_text`. Claim-status words follow the
  per-claim rule of the maintainer's decision C2 below. A phrase listed under two verdicts ("is fake": `AI_GENERATED` and
  `MANIPULATED`) passes under either. The noted-mode note is checked too (not required by the
  spec; it is the agent's words in the same file people forward).
- **Phrase list** (`data/report-verdict-terms.json`): kept short and affirmative, with the
  negations named in the ADR ("not ai-generated", "not fake", ...). "is real" is not an
  `AUTHENTIC` phrase: under `OUT_OF_CONTEXT` the picture can be real and the context false.
- **Draft cleaning.** Links become their text, images their alt text (the words stay, the link
  or image goes); link reference definitions are removed; any `<` that does not open a clean
  `http(s)` autolink is escaped, so no HTML block can start; character references are escaped
  (`&#x202E;` would otherwise decode to a format character); an odd number of code fences gets a
  closing fence so the appendix is never swallowed. The 8,000-character limit applies to the
  draft as read (before cleaning). `report.json` stores the draft as rendered (`agent_text`).
- **Escaping.** Every dynamic string in `report.md` is escaped, not only untrusted ones (board
  notes name agent-chosen paths). `&` is escaped besides the ADR's list (character references).
  The leading-marker rule (`-`, `+`, `!`, `=`, `~`, digit-dot, digit-paren) applies where a
  string starts a line (quote blocks, list items), not mid-line ("0.0.1" stays).
- **Claim width (B-048).** `width` is the interval's length in days for a time claim and the
  circle's radius in km for a place claim (`width_unit`), rounded to 4 decimals.
- **Copies.** The URL shown for a copy is the one whose domain names the row's origin
  (`gates.match.row_origin`: the page with a page-origin basis, else the picture's final URL).
- **Searches.** A revsearch record of mode `null` (written before M3-15) reads as `links` when
  its engine is null, else `import`. `copies` counts match rows (latest `irr.match/1` record of
  each path) above `different` whose candidate is one of the record's (B-116's definition).
  `--search-skipped` when a search ran is exit 2 (it would state a false reason). A search or
  match record whose bytes are not the ledger's is exit 2: it could fake a search that ran.
  API errors write no record, so `failed` is accepted on a failed browser search only.
- **Evidence image** is current when `report/evidence.json` is the latest `irr.evidence/1`
  record, lists the current `verdict.json` among its inputs, and every input and the picture
  are unchanged.
- **Credits.** Besides Open-Meteo and IPTC (spec), the C2PA Trust List credit is shown when a
  cited intake record holds a C2PA manifest (ADR-0027 section 9: "the C2PA and IPTC data
  credits when cited").
- **Section 4** also lists, under a verdict other than `UNVERIFIED`, each claim left
  `UNVERIFIED` with a fixed hint (ADR-0027: "and for any claim not `SUPPORTED`"; the board writes
  `missing:` notes for `UNVERIFIED` only).
- **Gate tags per item.** A tag is "not counted" with the reason of the verdict's
  `not counted:` note naming the item and tag; `NEAR_DUP` and `NEAR_LIMIT_HOLD` never satisfy a
  gate and get a fixed reason.
- **B-142** wording: "the earliest copy carries a credit, an AI tag says the media is
  AI-generated"; ADR-0016 has an amendment line and the reworded sentence.
- **B-225** (by: M6-02) done here: `RunDir.check_replace` refuses an output under `report/`
  whose schema is not one of the board's own (`outputs.BOARD_SCHEMA_PREFIXES`). Two tests that
  used `report/x.json` as an arbitrary path now use `out/x.json`.
- **Draft cleaning, after the review and the evidence audit.** Every `[`, `]`, `<` and `&`
  left after the removals is backslash-escaped unless already escaped (an odd number of
  backslashes before it), so no link, image, reference, HTML or character-reference form
  survives, whatever its nesting, escapes, line breaks or titles; HTML removal repeats until
  nothing is removed (`<<b>img ...>`). **No fenced code in the draft**: every run of three or
  more backticks or tildes is escaped, because a fence the draft leaves open in any container
  (a list item, a block quote) would turn the board's appendix into code, and tracking fences
  across containers needs a full parser (stated cost: the agent's code blocks show as text;
  brackets in inline code show their backslash). A draft heading (ATX or setext text) with one
  of the report's own titles, with or without its number, is marked "(the agent's heading)", so
  the draft cannot pass for the board's appendix. Characters nobody sees are removed
  (`report_text.seen_text`: Cc, Cf, `untrusted.INVISIBLE_CHARS`, private-use, unassigned,
  U+034F; blank fillers such as U+3164 read as a space).
- **Wording check, after the audit.** It reads the draft as rendered (`clean_draft` with every
  quote left out), so a placeholder whose braces sit inside removed tags hides nothing; the
  text is first passed through `seen_text`, NFKC (fullwidth letters), and `_` runs that are not
  between two letters or digits are removed before the name check (`__AUTHENTIC__`,
  `_MANIPULATED_`). Each negation is listed under the verdict it states ("not ai-generated",
  "not manipulated", "not out of context" under `AUTHENTIC`), never under the verdict it denies,
  so a draft cannot deny the board's own verdict; stated cost: under `AUTHENTIC`, "not out of
  context" is still refused because it holds the `OUT_OF_CONTEXT` phrase "out of context".
- **Bare URLs in escaped text.** `://` is written `\://` and `www.` as `www\.`, so GitHub's
  extended autolinks do not turn untrusted text into links; a URL cut with an ellipsis is never
  an autolink (it would lead to another address).
- **Limits and names beyond the spec.** `--out` must also be a `.json` name whose stem is not
  `verdict` or `evidence` (as `evidence.py` reserves `verdict` and `report`); draft and note
  files are read up to 64 KiB (exit 2 above, before the character limits); stored strings are
  bounded besides the spec's three: notes and secondary findings 2,000, claim texts 300, `why`
  500, place names 200, page statements 500 characters.
- **Noted mode without `--note`** keeps the "Agent's note" heading with "(no agent's note was
  given)", so a reader sees that none was given rather than a missing section.
- **The `OUT_OF_CONTEXT` sentence** is "The media is shown out of context by the rules: the
  cited evidence meets the rules for a contradicted claim of its context ...", not the ADR's
  example ("real but older than claimed"): the verdict also follows from a place, event or
  fact-check contradiction, and the integrity status may be `UNKNOWN`.
- **`agent_text`** is the draft as rendered: quotes inserted by `{{quote:E<n>}}` are inside it,
  marked inline as "(E<n>, untrusted page text)" and escaped; the item's own `quote` in
  `evidence` is the marked source.
- **`report.md` and its record.** `params.markdown_sha256` ties the side file to
  `report.json`; when recording fails after `report.md` was written, an earlier `report.md` is
  put back (none: the new one is removed).
- **Table cells.** A URL holding `|` is never an autolink (shown escaped): a table splits cells
  before it reads autolinks.
- **Dev dependency** `markdown-it-py` (tests only): the parser tests of criteria 5 and 16.
- **Doc link check** (`tests/test_repo_contracts.py`) skips fenced code blocks, so the rendered
  report shown in `docs/BOARD-WALKTHROUGH.md` (with its relative links) passes.

## Outcome

`report.py` writes `report/report.json` (`irr.report/1`) and `report/report.md` from a current
verdict only, in the run's recorded mode (`agent`, `noted`, `strict`); the parts live in
`irr_common/report_model.py`, `report_text.py` (every fixed sentence, the missing-note hints,
the wording check), `report_build.py` and `report_render.py`, with `data/report-verdict-terms.json`.
B-142 (note and ADR-0016 amendment), B-225 (no other schema under `report/`) and the
`irr.report/` board schema are in. Deviations and hardening after the review and the audit are
under Decisions; open rule gaps for the maintainer under Follow-ups.

- **Maintainer decisions on the review questions (2026-11-23, in the maintainer's session; all
  as recommended).** Approved: the EVIDENCE-RULES section 4 change (`irr.report/*`), the B-142
  wording, B-225, and the judgement calls above (note checked, quotes left out of the check, no
  fenced code, credits, section 4 rows, agent headings marked, `--search-skipped` rules, the
  noted-mode placeholder). Accepted as stated costs: a forged ledger line naming the right tool,
  and a copy of `report.md` cited as `inferred` (an inferred item may cite any file the agent
  writes). Done in this PR:
  - B10: a fixed sentence per deciding gate tag (`verdict.details`, `report_text.TAG_SENTENCES`)
    after the verdict sentence; "real" only through `CAPTURE_TOO` (an `OUT_OF_CONTEXT` verdict
    whose integrity status is `AUTHENTIC_CAPTURE`).
  - C1: verdict names after the word "verdict" in any case ("Verdict: Authentic"); contractions
    ("it's genuine", "it's fake") and the negations of `AUTHENTIC` ("not authentic", "not
    genuine", under `AI_GENERATED` and `MANIPULATED`) added to the phrase list.
  - C2: a claim-status word tied to a claim ID in its sentence (at most 40 characters before
    it) must be that claim's status; untied, `UNVERIFIED` (name or phrase) must be the verdict
    and `SUPPORTED`/`CONTRADICTED` some claim's status. This replaces "`UNVERIFIED` is the
    board's when any claim is unverified".
  - C4: a search, match or fact-check record whose ledger line names another tool than the
    script that writes the schema is exit 2.
  - C6: `--out` must end exactly in `.json`.
  - C7: a phrase of another verdict inside a longer phrase of the board's own verdict passes
    ("not out of context" under `AUTHENTIC`).
  - C3 (b): backlog B-226 (record the settings in the ledger at init), for M6-05.

## Follow-ups

Remaining after the evidence audit (`tests/adversarial/test_report_m6_02_attacks.py`, strict
xfails), as the maintainer decided:

- B-226 (backlog, M6-05): a hand-edited `settings.report` in `board.json` changes the mode
  (strict xfail).
- Stated costs, kept as strict xfails: a forged ledger line naming `revsearch` makes a
  hand-written search count as one that ran; a copy of `report.md` outside `report/` can be
  cited as `inferred`.
- Paraphrases beyond the closed list still pass (a word list, not a judgement of the text);
  grow `data/report-verdict-terms.json` from what M6-04 and M6-05 drafts show.
