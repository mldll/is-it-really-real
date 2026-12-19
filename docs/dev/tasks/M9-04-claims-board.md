# M9-04: The board in claims mode: input, claims with spans, statuses and the verdict

- Status: done
- Tags: none
- Depends on: M8-99
- Read first: `docs/decisions/0036-claims-mode.md` (sections 1-3 and 5), ADR-0002, ADR-0035 sections 1-2,
  `docs/EVIDENCE-RULES.md` sections 1-3, 8.2-8.4 and 9, `skills/is-it-really-real/scripts/board.py`,
  `irr_common/board_model.py`, `irr_common/board_rules.py`, `irr_common/textnorm.py` (`quote_in_file`,
  `quote_letters`), `irr_common/untrusted.py`, `irr_common/settings.py`

## Goal

A board can be created in claims mode for a text instead of a picture: the input text is copied into the run as
untrusted data, the agent adds neutral claims that each cite their words of the input (the span), records what it
does not check, and the board derives claim statuses and a verdict (`SUPPORTED`, `CONTRADICTED`, `UNVERIFIED`) with
the claims-mode gates of ADR-0036 section 5 over gate tags. The tags themselves come from M9-07 (fetched pages) and
are tested here through `irr.test/*` predicates. Media mode is unchanged.

## Deliverables

- `irr_common/board_model.py`: `ClaimsInput`, `NotChecked`, the claims-mode claim kinds, `Claim.span`, the board's
  `input` and `not_checked` fields; the new gate tags `SOURCE_QUOTED` and `FACTCHECK_RATED` in `GateTag` (only
  defined here; no predicate produces them yet).
- `board.py`: `init --mode claims`, `input set`, `claim add --span`, `skip add`; `show`, `check`, `rank` and
  `verdict` in claims mode.
- `irr_common/board_rules.py` (or a new `board_rules_claims.py`): claim statuses and the verdict of ADR-0036 section
  3 and the gate conditions of section 5 (origin rules of section 4 come in M9-05 and M9-06; here canonical origins
  are those of EVIDENCE-RULES section 5 with merges).
- `docs/EVIDENCE-RULES.md`: a new section "11. Claims mode" (input, kinds and spans, not checked, targets, the
  statuses and verdict, confidence; the tag rows of `SOURCE_QUOTED` and `FACTCHECK_RATED` as "M9-07"); section 1
  says which concepts are media-only.
- `docs/ARCHITECTURE.md` ("Modes", "Run directory": `input/text.txt`); ADR-0036 is published with this task's
  spec (it is already `accepted`).
- Tests: `tests/test_board_claims.py`, adversarial attacks in `tests/adversarial/test_board_m9_04_attacks.py` from
  the evidence-auditor.

## Interface

```text
board.py init --run DIR --mode claims --text FILE [--url URL] [--transcribed]
              [--report ...] [--judgement ...]
board.py init --run DIR --mode claims --url URL [--report ...] [--judgement ...]
board.py input set --run DIR --fetch FETCH_RECORD --pointer /result/items/<i>
board.py claim add --run DIR --kind event|quote|number|time|place|other --text TEXT --span SPAN [value options]
board.py skip add --run DIR --span SPAN --reason opinion|prediction|private|other
```

- `--mode claims` refuses `--subject` and `--context` (exit 2); `--mode media` refuses `--text`, `--url`,
  `--transcribed` (exit 2). The run directory is named after the text's sha256 (`<time>-<sha8>`, as for a subject),
  or after the URL's sha256 when only a URL is given.
- `--text FILE`: UTF-8 (a BOM removed), at most 64 KiB, not blank; invisible characters removed
  (`untrusted.strip_invisible`, multi-line); written to `input/text.txt` read-only, as subject copies are. Bytes that
  are not UTF-8: exit 2.
- `--url URL`: an `http(s)` URL of at most 2,048 characters, stored as given; its origin is `domain:` of its
  registrable domain (`origin.normalize_origin`), stored as `input.origin` (read by M9-05). A URL whose host has no
  registrable domain: exit 2.
- With `--url` alone the input is **pending**: `input set` takes it from a recorded `irr.fetch/1` output of this run
  whose item at `--pointer` is a page fetched from that URL (`requested_url` equal to the board's URL) with a `text`
  file; the `.txt` is copied (as for `--text`) to `input/text.txt`, `input.fetch` records the record's path and
  pointer, and `input.origin` becomes `domain:` of the item's final URL. Refused (exit 2): a set input, another URL,
  an item that is not a page or has no text, an untraced record (as a `computed` item would be refused).
- `claim add` and `skip add` while the input is pending: exit 2 ("set the input first: board.py input set").
- `--span`: required in claims mode, refused in media mode (exit 2); at most 500 characters; must occur in
  `input/text.txt` by `textnorm.quote_in_file` with at least 8 letters or digits (`quote_letters`); else exit 2
  ("the span is not in the input"). Stored on the claim as `span`.
- Kinds: claims mode accepts `event`, `quote`, `number`, `time`, `place`, `other` (values as today for `time` and
  `place`); media mode refuses `quote` and `number`, claims mode refuses `source` (exit 2).
- Evidence targets in claims mode: claim IDs only; a hypothesis target is refused (exit 2). A `detector` or
  `observed` item is refused in claims mode (exit 2: there is no picture to observe or measure).

```python
class ClaimsInput(BaseModel):  # board.input in claims mode
    text: InputRef | None  # input/text.txt with its sha256; None while pending
    url: str | None
    origin: str | None  # domain:<registrable domain>
    transcribed: bool = False
    fetch: FetchRef | None = None  # {"file": "fetch/<name>.json", "pointer": "/result/items/<i>"}


class NotChecked(BaseModel):
    id: str  # N1, N2, ...
    span: str
    reason: Literal["opinion", "prediction", "private", "other"]


class Board(BaseModel):  # added fields; mode decides which are set
    subject: Subject | None  # media mode only (required there)
    input: ClaimsInput | None  # claims mode only (required there)
    not_checked: list[NotChecked] = []
```

A board written before M9-04 loads unchanged (media mode, `input` absent, `not_checked` empty).

**Statuses and verdict (claims mode).** For each claim, after kind caps and grouping (sections 4-6):

- `CONTRADICTED`: `score <= -T` and either a contradicting gate item carrying `FACTCHECK_RATED`, or contradicting
  gate items carrying `SOURCE_QUOTED` or `FACTCHECK_RATED` from at least two canonical origins.
- `SUPPORTED`: `score >= T` and supporting gate items carrying `SOURCE_QUOTED` or `FACTCHECK_RATED` from at least
  two canonical origins.
- Otherwise `UNVERIFIED`. Media-mode tags on a claims-mode item are listed as `not counted: media-mode tag`.
- Verdict: step 0 of 8.3 (predicate error) first; then `CONTRADICTED` if any claim is; `SUPPORTED` if there is at
  least one claim and every claim is; else `UNVERIFIED` (a board without claims: `missing: no claim`).
- Confidence as 8.4 ("the verdict's gate": for `CONTRADICTED` the contradicted claim with the largest magnitude, for
  `SUPPORTED` the weakest supported claim). Open notes as ADR-0029 for every `UNVERIFIED` claim, of any kind.
- `irr.verdict/1` gains `mode` and, in claims mode, no integrity fields (`integrity` null); its verdict values in
  claims mode are `SUPPORTED`, `CONTRADICTED`, `UNVERIFIED`.

`check` reports, in claims mode: `INPUT_CHANGED` (the sha256 of `input/text.txt` differs), `SPAN_NOT_IN_INPUT` (a
claim's or skip's span), `TARGET_MODE` (a hypothesis target, a detector or observed item, a media-only kind), and
everything it reports today for items.

## Acceptance criteria

1. `init --mode claims --text` writes `input/text.txt` (read-only, invisible characters removed) and a board with
   `mode: claims`, `input.text` and no `subject`; `--url` with it records the URL and origin; `--transcribed` is
   recorded. A media-mode board written before M9-04 loads and gives the same verdict as before (the existing case
   suite passes unchanged).
2. Each refusal of the Interface section exits 2 and writes nothing: mixed mode flags, a non-UTF-8 or blank or
   oversized text, a URL without a registrable domain, a pending input for `claim add` and `skip add`, `input set`
   twice or with another URL or an untraced record, a span not in the input or with fewer than 8 letters or digits,
   a media-only kind in claims mode and a claims-only kind in media mode, a hypothesis target, a `detector` or
   `observed` item in claims mode.
3. `init --url` then `input set` takes the fetched page's visible text as the input, with the final URL's domain as
   its origin (a recorded fetch fixture, offline).
4. The statuses: with `irr.test/*` predicates producing `SOURCE_QUOTED` and `FACTCHECK_RATED`, each condition of the
   Interface section is reached and each is missed by one condition (one origin only; score below T; a
   `FACTCHECK_RATED` contradiction with score above -T; a supporting `FACTCHECK_RATED` item alone).
5. The verdict reaches `SUPPORTED`, `CONTRADICTED` and `UNVERIFIED`, and `UNVERIFIED` with confidence `none` on a
   predicate error, on boards built by the CLI.
6. `check` reports `INPUT_CHANGED`, `SPAN_NOT_IN_INPUT` and `TARGET_MODE` on hand-edited boards, and nothing on a
   board the CLI built.
7. `show` and `rank` print the input (source, URL, transcribed), each claim's span and the not-checked list;
   `verdict --json` validates against the updated `irr.verdict/1` model.
8. The evidence-auditor finds no way to a claims-mode verdict the rules forbid (findings become tests or strict
   xfails with a backlog follow-up, as in earlier audits).

## Out of scope

The origin rules of ADR-0036 section 4 (M9-05, M9-06); producing `SOURCE_QUOTED` and `FACTCHECK_RATED` and the search
script (M9-07); `report.py`, `evidence.py` and the `[claims]` settings in claims mode (M9-08: until then `report.py`
refuses a claims-mode run with exit 2 and a clear message, and `init --mode claims` resolves settings as for media);
`SKILL.md` (M9-09).

## Decisions

- **Origins count as in media mode** (`board_rules.counted_origin`, EVIDENCE-RULES section 5 as the spec names
  it): merges apply to supporting items only, so a merge never weakens a contradiction. In claims mode this lets
  two contradicting `SOURCE_QUOTED` items from domains a recorded redirect links count as two origins for
  `CONTRADICTED`; whether merges should also join contradicting origins in claims mode is a question for the
  maintainer (Follow-ups).
- **The `--url` origin uses `origin.domain_origin`** (the function a fetched page's origin comes from), not plain
  `normalize_origin`: a capture of a listed web archive names the archived site, as for a fetched page, so the
  input's origin and its fetched copies agree for M9-05's "the input's own source" rule.
- **`--transcribed` without `--text` is refused** (exit 2): it marks a typed-out text, and a URL-only input is
  taken from a fetched page.
- **"An untraced record" for `input set`** is a fetch file that is not the latest ledger line with its bytes
  (`outputs.recorded_output`, schema `irr.fetch/1`): a fetch has no inputs, so tracing to the subject does not
  apply; a hand-copied or edited record is refused. The record's `run_id` must be the run's, its item must have
  the board's URL as `requested_url`, be a page with a text file whose sha256 is unchanged.
- **`ClaimsInput.untrusted: true`** is stored on the board (CLAUDE.md rule 6: external text is marked untrusted);
  `show` and `rank` print the URL and spans with "(untrusted)", one line each, shortened.
- **Confidence ties:** for `CONTRADICTED`, the contradicted claims with the smallest likelihood ratio are the
  verdict's gate and the confidence is `high` if any of them gives `high`; for `SUPPORTED`, the supported claims
  with the smallest ratio (the weakest) are its gate and give `medium` if any of them does. Deciding gates list every contradicted
  claim's uses.
- **Scripts that measure a picture refuse a claims run** through one helper, `board_model.media_subject` (exit 2:
  "this is a claims-mode run: <script> checks a picture or video", where shared helpers say "this script"):
  `intake.py`, `match.py`, `forensics.py`, the reverse searches, `factcheck.py` (its context query), `context.py
  sun`, the picture helpers. `report.py` and `evidence.py` refuse it through `report_inputs.refuse_claims_mode`
  until M9-08.
- **The run is named after the sha256 of the cleaned text** (what `input/text.txt` holds), so the same post pasted
  with and without invisible characters names the same run hash.
- **A claims run skips the timeline facts** (`run_timeline_facts`): they read `irr.firstseen/1` outputs about a
  subject, which a claims run has none of.
- **`irr.verdict/1` carries `mode` in media runs too** (`"media"`, the default), so one model reads both; a board
  file has `subject` or `input`, never both, and the serializer leaves out the other mode's fields, so a media
  board's bytes are unchanged.
- **`VerdictReport.media_verdict()` and `media_integrity()`** give media code a narrowed type (they raise for a
  claims report), so `report.py` and the report builder keep their media-only types.
- **The tag rows of `SOURCE_QUOTED` and `FACTCHECK_RATED` are in EVIDENCE-RULES section 7**, but they have no
  sentence in `report_text` and no `_GATE_PLACES` entry (`test_b10` requires the two to be equal): the claims-mode
  report is M9-08's.
- **`--url` is refused when it carries user info or a secret query parameter** (`urlforms.carries_secret`, the
  names `http.py` redacts): the board stores the URL as given and `show` prints it, and `fetch.py` would record a
  redacted form that `input set` could never match. `input set` compares the item's `requested_url` with the
  board's URL in the visible-ASCII form `fetch.py` records (`urlforms.ascii_url`, moved with `SECRET_PARAMS` from
  `fetch.py` and `http.py` into a stdlib-only module, since `board.py` does not load the HTTP client), so an IDN
  host or a non-ASCII path matches.
- **Settings:** `init --mode claims` resolves the settings from the `[media]` table, as the spec says ("as for
  media"), until M9-08 adds `[claims]`.
- **`NEAR_DUP` is not listed as a `not counted: media-mode tag`**: it decides no status in media mode either
  (8.0), and every page fetched twice would carry a note that says nothing.
- **`board/init.json` records the claims input** (`InitRecord.input`, left out in media mode so a media record's
  bytes are unchanged), and `check` reports `INPUT_CHANGED` when the input is not what `init` or `input set` writes
  (`board_input.input_problem`: not clean, not the recorded input, or not re-derived from its fetch record). Found
  by the evidence-auditor: a text swapped by hand with the board's sha256 edited to match gave `SUPPORTED`; the
  same check covers hand edits of `input.origin`, `input.url`, `input.transcribed` and `input.fetch`, which M9-05's
  "the input's own source" rule will read.
- **`TARGET_MODE` is checked in media mode too** for a claims-only kind written into a media board by hand.

- **Approved by the maintainer on 2026-12-19 (PR review):** the EVIDENCE-RULES choices beyond the spec: the
  wider `INPUT_CHANGED` (11.7), the `--url` refusals and `domain_origin` origin (11.1), the confidence tie rules
  (11.6) and leaving `NEAR_DUP` out of the `not counted: media-mode tag` notes (11.5). The merge question stays
  open (Follow-ups).

## Outcome

- Claims mode on the board: `board_model` (`ClaimsInput`, `NotChecked`, spans, claims kinds, the two new gate tags),
  `board_input.py` (input cleaning, URL checks, `input set`, `input_problem`), `board_rules_claims.py` (statuses,
  verdict, confidence), `board_check` (`INPUT_CHANGED`, `SPAN_NOT_IN_INPUT`, `TARGET_MODE`), `board.py` (`init
  --mode claims`, `input set`, `claim add --span`, `skip add`, claims-mode `show`/`rank`/`verdict`).
- Picture scripts, `report.py` and `evidence.py` refuse a claims run; media boards and their bytes are unchanged.
- Deviations from the spec: `--url` origin by `domain_origin` and refusal of URLs with secrets; `INPUT_CHANGED`
  also covers an input that `init` or `input set` would not write (the audit's finding); `board/init.json`
  records the claims input; URL forms moved to the stdlib-only `irr_common/urlforms.py`.
- Tests: `tests/test_board_claims.py` (AC1-AC7), `tests/adversarial/test_board_m9_04_attacks.py` (AC8; one strict
  xfail for the maintainer's merge question).

## Follow-ups

- **For the maintainer, by M9-06 (the claims-mode origin rules):** should origin merges join contradicting origins
  in claims mode? Section 5 applies merges to supporting items only ("a merge never weakens a contradiction",
  ADR-0015 section 5), which suits media mode, where no contradiction needs two origins. In claims mode
  `CONTRADICTED` without `FACTCHECK_RATED` needs two canonical origins, so two copies of one page on domains a
  recorded redirect links count as two. Tested as it stands: `test_a_merge_does_not_weaken_a_contradiction`.
  The audit's strict xfail `test_a_merge_joins_contradicting_origins_in_claims_mode` asserts the other answer.
- **M9-07:** gate tags come only from outputs that trace to the input; `irr.fetch/1` records list no inputs, so the
  predicates of `SOURCE_QUOTED` and `FACTCHECK_RATED` on fetched pages need a tracing rule for claims mode, and
  `FACTCHECK_RATED` must carry the rating's direction (against for false, for it for true): the board in M9-04
  counts the tag in the direction the item gives (evidence-auditor note).
