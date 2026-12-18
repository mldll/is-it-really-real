# M9-04: The board in claims mode: input, claims with spans, statuses and the verdict

- Status: ready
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

## Outcome

## Follow-ups
