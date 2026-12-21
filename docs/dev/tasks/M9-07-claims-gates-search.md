# M9-07: Claims-mode gates (`SOURCE_QUOTED`, `FACTCHECK_RATED`) and `search.py`

- Status: awaiting-maintainer
- Tags: none
- Depends on: M9-04, M9-06
- Read first: `docs/decisions/0036-claims-mode.md` (sections 5-6), ADR-0026 (fact-check gates), ADR-0015 section 2
  (what a `read` item cites), `docs/EVIDENCE-RULES.md` sections 4, 7 and 11 ("Claims mode"), the "Follow-ups" of
  the M9-04 and M9-06 specs, `irr_common/board_gates.py` (`untraced_reason`, `evaluate_gate_bytes`),
  `irr_common/board_textmatch.py` (`_item_pages`, `_fetch_item_page`), `scripts/factcheck.py`
  (`import`, the pattern of `search.py import`), `scripts/fetch.py` (`--candidates`, `claim_reviews`),
  `irr_common/factcheck_rules.py`, `data/factcheckers.json`, `data/factcheck-ratings.json`,
  `data/factcheck-sites.json`, `data/search-engines.json`

## Goal

Claims can now reach `SUPPORTED` and `CONTRADICTED` from real files: a quote from a fetched page gives
`SOURCE_QUOTED`, and a listed fact-checker's ClaimReview rating gives `FACTCHECK_RATED`. Sources are found keylessly:
the agent's own web search results are recorded with `search.py import` and fetched by `fetch.py --candidates`.

## Deliverables

- The board: `SOURCE_QUOTED` derived for claims-mode `read` items; the `FACTCHECK_RATED` predicate of
  `irr.fetch/1`; a claims-mode `read` item may quote a ClaimReview's `claimReviewed`.
- `scripts/search.py` (`links`, `import`), `irr_common/search_model.py` (`irr.search/1`); `fetch.py --candidates`
  accepts an `irr.search/1` record.
- `data/search-engines.json`: text-search templates (Google, Bing, DuckDuckGo) and EUvsDisinfo's database search;
  `data/factcheck-sites.json`: StopFake and VoxCheck if `factcheckers.json` lists them.
- `docs/EVIDENCE-RULES.md` (section 7 rows and "Claims mode"), `docs/DATA-SOURCES.md`, `docs/ARCHITECTURE.md`.
- Tests with recorded pages (a fact-check page with ClaimReview markup rated false, one rated true, a mixed rating,
  a page of an unlisted site with the same markup, a news page), and the evidence-auditor's attacks.

## Interface

**`SOURCE_QUOTED`** (derived by the board, claims mode only; no predicate): an item of kind `read` whose cited file
is a fetched page's `.txt` (the existing `read` rules: a recorded `irr.fetch/1` output lists it, the quote is in it,
the quote is not the requester's own words) carries `SOURCE_QUOTED`. Its origin is the page's (section 5 step 3,
then M9-05). In media mode no item carries it.

**`FACTCHECK_RATED`** (a predicate registered for `irr.fetch/1`, claims mode only): at a pointer
`/result/items/<i>/claim_reviews/<j>` of a page item whose final URL's domain (or exact host) is a publisher of
`data/factcheckers.json`, when the review's rating classes (`factcheck-ratings.json`) as `false_context`, `altered`
or `ai_generated` (read as **false** for a text claim) or as `true`. The class is recorded in the tag's note. It
counts for `CONTRADICTED` only on a contradicting item of a false class, and for `SUPPORTED` only on a supporting
item of class `true`; any other combination is listed as `not counted: the rating <class> does not <direction> the
claim`. `satire`, `mixed` and `ambiguous` give no tag.

- A claims-mode `read` item may cite that pointer of a recorded `irr.fetch/1` output and must quote a part of that
  object's `claimReviewed` (at least 8 letters or digits); in media mode, and at any other pointer of `irr.fetch/1`,
  `read` stays refused (`READ_NOT_FETCHED`). Its origin is the page's.
- In media mode the predicate gives nothing: `FACTCHECK_MATCH` and its kin are unchanged.

**Tracing** (M9-04 follow-up): gate tags come only from outputs that trace to the input, and an `irr.fetch/1` record
lists no inputs, so without a rule of its own no claims-mode gate could be reached. For these two tags, in claims
mode only, it is enough that the `irr.fetch/1` output is a recorded output of this run with the ledger's bytes and
this run's ID, the condition a `read` item quoting a fetched `.txt` already meets. It gives no other tag, and a
`computed` item citing an `irr.fetch/1` output stays refused (`OUTPUT_UNTRACED`).

**The page of a ClaimReview and the text comparison** (M9-06 follow-ups, EVIDENCE-RULES 11.5 "Withholding"): an item
citing a ClaimReview pointer counts its page, so its claim's status waits until `textmatch.py` has compared that
page's `.txt`; `board_textmatch._fetch_item_page` is reachable from this task on.

**Rule question, asked before the merge.** An item citing a ClaimReview of a fetch item without a `text` counts a
page that no comparison can hold. As the code stands nothing would wait for it, so a copy could count as a second
independent source. Should the status wait (withheld, with a `missing:` note naming the page), or count the page?
Recommended: wait, in both directions, as for a page not yet compared. The maintainer decides; the answer goes under
"Decisions" and in EVIDENCE-RULES 11.5. (A page's `.html` body, named in the M9-06 follow-up, needs no rule: a `read`
item cannot quote one, section 4.)

**`search.py`**

```text
search.py links  --run DIR --query TEXT [--language CODE]
search.py import --run DIR --results FILE --query TEXT [--engine NAME]
```

- `links` opens no connection: it records one search URL per text engine of `search-engines.json` for the query, the
  EUvsDisinfo database search, and one `site:` search per listed fact-check site (by `--language`), as
  `factcheck.py links` does.
- `import` reads one URL per line (`#` comments and blank lines skipped; at most 50 URLs, `http(s)` only, each at most
  2,048 characters, duplicates removed, order kept) and records them as candidates.
- `irr.search/1`: `{"query", "language", "engine", "links": [{"engine", "url"}], "candidates": [{"id": "S1", "url"}]}`.
  Discovery only, as `irr.factcheck/1`: no gate, cannot be quoted, origin `agent` for the whole record.
- The query is the agent's neutral claim text, not the input's wording (SKILL procedure, M9-09); it is stored as
  given.

## Acceptance criteria

1. A claims-mode `read` item quoting a fetched news page carries `SOURCE_QUOTED`; the same item in media mode does
   not; a `read` item quoting a `.txt` the agent wrote is refused as today.
2. The recorded false-rated review of a listed fact-checker gives `FACTCHECK_RATED` on a `read` item quoting its
   `claimReviewed`, and one such contradicting item with score at or below -T makes the claim `CONTRADICTED`.
3. The true-rated review supports; a false-rated one cited as supporting, a true-rated one cited as contradicting,
   and the mixed rating are not counted; the unlisted site's identical markup gives no tag.
4. A quote of `claimReviewed` that is not in it, and a claims-mode `read` item at another pointer of `irr.fetch/1`,
   are refused (exit 2) and reported by `check`.
5. Two `SOURCE_QUOTED` items from two domains, their pages compared in one `textmatch.py` output, give `SUPPORTED`;
   before the comparison the claim is `UNVERIFIED` with the `missing:` note of 11.5.
6. `search.py import` and `links` follow the script contract; `fetch.py --candidates <irr.search/1 record>` fetches
   the imported URLs; `import` refuses more than 50 URLs, non-http(s) URLs and an empty file (exit 2).
7. Media mode is unchanged (the case suite passes).
8. The evidence-auditor finds no way to a claims-mode gate from an unlisted fact-checker, an agent-written file or a
   discovery record.
9. Tracing: an `irr.fetch/1` output that is not in the ledger, was changed after it was recorded, or belongs to
   another run gives neither tag; a `computed` item citing an `irr.fetch/1` output is refused as today.
10. A supporting item citing a ClaimReview pointer leaves its claim `UNVERIFIED` until its page's `.txt` is compared;
    a contradicting one likewise.
11. An item citing a ClaimReview of a fetch item without a `text` behaves as the maintainer decides under "Rule
    question", tested in both directions; a `read` item quoting a page's `.html` body is refused as today.

## Out of scope

A keyed web search API (I-032); the report (M9-08); deciding whether a review rates *this* claim (the agent's
reading, stated in `references/claims-method.md`, M9-09).

## Decisions

- **D1 (rule question, to be answered by the maintainer before the merge).** An item citing a ClaimReview of a page
  fetched without a visible text: implemented as recommended, the claim's status waits in both directions
  (EVIDENCE-RULES 11.5 "Withholding"). A page whose recorded text is empty (0 bytes: `fetch.py` writes that for a
  page drawn by a script) is such a page (evidence-auditor).
- **D2 (rule question, to be answered by the maintainer before the merge).** One page quoted through its `.txt` and
  through its ClaimReview: by section 5 as it stood these were two groups of one origin (labels `read` and
  `schema:irr.match/1`), so the page's weight counted twice. Implemented as recommended: a `read` item citing
  `irr.fetch/1` has the label `read`, so the page counts once.
- **D3 (rule question, to be answered by the maintainer before the merge).** A rating cited in the wrong direction (a
  "False" review as support) makes the item no gate item. The reviewer showed that its weight alone could lift two weak
  sources (1.5 each) to `SUPPORTED`. Implemented as recommended: a false rating cited as support adds no weight, as an
  item of a listed network (ADR-0036, amendment of 2026-12-19). A true rating cited as contradicting keeps its weight
  (evidence-auditor: dropping it could turn a disputed claim `SUPPORTED`). Stated limit: an archived copy of the review
  page and a quote of the page's own text keep theirs.
- **D4.** No `FACTCHECK_RATED` from an archived or proxied copy of a review page (as `FACTCHECK_MATCH`), a rating cut at
  300 characters, or a review without `claimReviewed`.
- **D5.** The claims-mode predicate is registered in a registry of its own (`register_claims_gate`), so media mode never
  runs it and an `irr.fetch/1` item gets no `UNTRACED_ENVELOPE` change there.
- **D6.** A quote at a ClaimReview pointer is searched in `claimReviewed` only, never in the rating, the author or the URL;
  the rule against quoting the requester's own words from a URL applies to it.
- **D7.** `search.py` refuses a media run (exit 2) and a query over 300 characters (refused, not cut: a cut query searches
  for something else). `import` refuses the whole file on one bad line, more than 50 distinct URLs, or none, and
  copies the file to `search/imported/<sha256>.txt`.
- **D8.** `fetch.py --candidates` fetches the pages of an `irr.search/1` record without their page pictures (a claims run
  compares no pictures); a record of `links` has no candidates and is refused.
- **D9.** The `site:` searches go through Bing, as `factcheck.py links`; the shared input helpers moved from
  `factcheck.py` to `irr_common/search_inputs.py`.
- **D10.** A withdrawn item whose fetch record no longer has the ledger's bytes lost its `SOURCE_QUOTED`, so `check` keeps
  reporting `GATES_CHANGED` for it (ADR-0031 section 1: a withdrawn item is still checked).
- **D11.** `data/factcheck-sites.json` already held StopFake and Vox Ukraine (M5-03); it is unchanged.
- **D12 (evidence-auditor and reviewer, blocking).** The table's `true` class holds words found anywhere in a rating
  ("Not true", "Half-true", "The correct figure is 85"), harmless while it only withheld tags. For a text claim a true
  rating supports, so the whole rating must be one of a closed list (`factcheck_rules.TRUE_RATINGS`). "Correct attribution"
  is not in it: it says who said something, not that it is true. `data/factcheck-ratings.json` is unchanged.
- **D13 (evidence-auditor, blocking).** `urlforms.ascii_url` recorded a host with `ß` as `ss` (IDNA 2003) while the HTTP
  client connected to its `xn--` form (IDNA 2008), so a look-alike of `lessurligneurs.eu` was recorded as the listed
  site. It now records the host connected to.
- **D14.** No tag when a review's `alternateName` and `name` do not agree, or when the page holds a rating `fetch.py`
  could not read (as `FACTCHECK_MATCH`).
- **D15 (rule question, to be answered by the maintainer before the merge).** "Claims that this is false are baseless"
  classes as `false_context`, and one such item is enough for `CONTRADICTED`. For pictures the table's `denials` are not
  read for that class (decided 2026-11-26). Implemented as recommended for text claims: a rating with a denial word
  gives no tag; the cost is that "False and baseless" gives none either.

## Outcome

- The board derives `SOURCE_QUOTED` and runs the `FACTCHECK_RATED` predicate (`irr_common/board_gates.py`,
  `gates/fetch.py`), accepts a quote of a ClaimReview's `claimReviewed` (`board_evidence.py`), counts a rating only in
  the direction its class supports (`board_rules_claims.py`) and waits for pages without a text (`board_textmatch.py`).
- `search.py` (`links`, `import`; `irr.search/1` in `search_model.py`) and `fetch.py --candidates` for its records.
- `data/search-engines.json` holds the text-search templates; EUvsDisinfo's was not reachable from the session.
- `docs/EVIDENCE-RULES.md` (sections 4, 5, 7, 11.4, 11.5, I9, I13, I30), `docs/ARCHITECTURE.md`,
  `docs/DATA-SOURCES.md`, `data/README.md`, `references/evidence-for-agents.md`.
- Tests: `tests/test_board_claims_gates.py`, `tests/test_search.py`, `tests/adversarial/test_board_m9_07_attacks.py`; the
  tag stand-ins of the M9-04 to M9-06 tests are replaced by real records.

## Follow-ups

- By M9 close: open the EUvsDisinfo search link and the three engine links once from a local machine and record the date
  in `data/search-engines.json` (`text_checked`).
- M9-09: `references/claims-method.md` states that the agent decides whether a review rates *this* claim, and what
  the classes hold ("missing context" is false, "mostly true" is true, "correct attribution" gives no tag).
- By M9 close (rule question): one publisher with two listed domains (`reuters.com` and `reutersagency.com`; `ap.org` and
  `apnews.com`) counts as two origins; decide whether one entry of `factcheckers.json` is one origin in claims mode.
- By M9 close: `origin.py` still reads an `xn--` host with `ß` as the `ss` name (`domain:strasse.de`), so a look-alike site
  shares the origin of the site it imitates in the report; it never adds an independent origin.
- By M9 close: `fetch.py` stops with an uncaught `IDNAError` on an invalid `xn--` host (`http._check_url`, older than this
  task), so one such line of a `search.py import` list loses the batch; refuse the address as an item instead.
- By M9 close: `docs/LIMITATIONS.md` on claims-mode ratings: they are read by their words, and the board does not check
  which claim was rated.
