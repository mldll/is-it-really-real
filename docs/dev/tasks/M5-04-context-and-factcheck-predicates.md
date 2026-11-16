# M5-04: Gate predicates `CONTEXT_CONTRA` and `FACTCHECK_MATCH`

- Status: done
- Tags: none (changes `docs/EVIDENCE-RULES.md` sections 7, 8.2 and 9: the PR waits for the maintainer)
- Depends on: M5-02 and M5-03, both merged
- Read first: `docs/decisions/0026-context-and-factcheck-gates.md` (all);
  `docs/EVIDENCE-RULES.md` sections 4, 5, 7 (the tag table, "Rows near a limit"), 8.2, 9, I7, I9;
  `docs/decisions/0007-gate-items-and-tag-inputs.md`;
  `skills/is-it-really-real/scripts/irr_common/board_gates.py` (`GateContext`,
  `register_item_rule` from M5-01), `irr_common/gates/match.py` (`match_tags`, `near_threshold`),
  `irr_common/gates/intake.py` (a predicate that checks a table hash, `source_types_sha256`),
  `match.py` (copying page fields into rows: `page_origin_basis`), `irr_common/sun.py`,
  `irr_common/context_model.py`, `irr_common/fetch_model.py` (`claim_reviews`,
  `lead_image_urls`), `irr_common/factcheck_rules.py`, `irr_common/firstseen_model.py`
  (`tie_url`)

## Goal

The two M5 gates of ADR-0026: `CONTEXT_CONTRA` from a sun check whose decisive rule rules out
what the crop shows, and `FACTCHECK_MATCH` from a match row whose picture is a listed
fact-checker's own reviewed picture, on a review that rates its context false. Both let a claim
be `CONTRADICTED` and so the verdict `OUT_OF_CONTEXT` (8.2, I7). Both are recomputed from the
cited file and the target claim's value, never taken from a stored flag. Neither needs an API key.

## Deliverables

- `irr_common/gates/context.py`: the `irr.context/1` predicate, and the no-mismatch refusal added
  to the item rule M5-02 registered.
- `match.py` and `irr_common/match_model.py`, additive row fields, written only for a row whose
  picture came from a fetched page with basis `listed` or `engine` (never `same_domain`):
  `page_claim_reviews` (per ClaimReview of the page: `url`, `rating_alternate_name`,
  `rating_name`, `claim_reviewed` (untrusted, at most 200 characters), `date_published`,
  `image_urls`), `page_lead_image_urls`, and `page_final_url` (the page item's final URL).
  `tools.factcheckers_sha256` and `tools.factcheck_ratings_sha256` in every match record.
- `irr_common/gates/match.py`: `FACTCHECK_MATCH` in the `irr.match/1` predicate.
- `docs/EVIDENCE-RULES.md`: the tag table rows (`CONTEXT_CONTRA` from `irr.context/1` at
  `/result/rules/<k>`; `FACTCHECK_MATCH` from `irr.match/1` at `/result/candidates/<i>`, replacing
  `irr.factcheck/1`), 8.2 (`FACTCHECK_MATCH` counts only for `time`, `place` and `event` claims,
  as `C2PA_CAPTURE` counts only for time and place claims for `SUPPORTED`), section 9
  (`CONTEXT_RULE` for the no-mismatch refusal), I7 unchanged; `docs/BOARD-WALKTHROUGH.md` if its
  output changes.
- Tests: predicate units, pipeline tests from a run to a verdict, invariant generators updated
  (I1, I2, I7, I9), the evidence audit.

## Interface

`CONTEXT_CONTRA` (source `irr.context/1`, pointer `/result/rules/<k>`): given when all hold:

1. the record validates (`check: sun`);
2. the target claim's current value equals the record's `claim_values` entry for the role the
   target plays (`claims.time` or `claims.place`); a target that is neither gives no tag. The
   predicate sees only the target claim's value, so the other claim's value is the record's;
3. recomputed with `irr_common/sun.py` from `claim_values` and the rule's observation (the stored
   `elevation`, `extreme_deg` and `mismatch` are not read), the rule at `<k>` is a mismatch under
   ADR-0026 section 2 (`direct-sunlight` at or below -2.0, `night-sky` at or above +10.0).

Item rule (M5-02's, extended): the rule reads the item's evaluated gate tags (the board's
`evaluate_gates` for the item, whose `GateContext` holds the target and its value); a
`computed` item citing `irr.context/1` at a pointer that gives no `CONTEXT_CONTRA` for its
target is refused at add time (exit 2, `CONTEXT_RULE`: "the sun check
shows no mismatch at <pointer> for <claim>") and reported by `check`.

`FACTCHECK_MATCH` (source `irr.match/1`, pointer `/result/candidates/<i>`): given when the row
qualifies and one review R of the page meets every review condition:

- Row: its class is a `NEAR_DUP` class, `near_threshold` is false, and it carries
  `page_claim_reviews` (so its basis is `listed` or `engine`); the record's
  `tools.factcheckers_sha256` and `tools.factcheck_ratings_sha256` equal the installed files'
  hashes (else no tag, as for the source-type table); no review of the page falls in an excluding
  class (a page carrying "False" and "Mixture" gives no tag).
- R's picture: the row's image URL (requested or final), compared with `firstseen_model.tie_url`,
  is in R's `image_urls`, or, when R names no image, in `page_lead_image_urls`.
- R's rating (`rating_alternate_name`, else `rating_name`): `classify_rating` gives
  `false_context`.
- R's publisher: `factcheck_rules.publisher_for(page_final_url)` names a listed publisher, and R's
  `url` is on that publisher's domain (a review without `url` does not qualify; an archived copy
  of a review page never qualifies, since its final URL is the archive's).

When several reviews qualify, the first in page order supplies the note's `claim_reviewed` and
rating.

The claim-kind limit (time, place, event) is applied by 8.2, not the predicate (the predicate does
not see a claim's kind). I9's wording becomes "the target and its value": `CONTEXT_CONTRA`
depends on which of the record's claims the target is.

Verdict notes (all external or agent-chosen text cleaned and bounded):
`FACTCHECK_MATCH: <publisher> rates "<claim_reviewed, at most 200 characters>" as "<rating, at
most 120 characters>" on a page whose own picture is this one (<page URL>)`;
`CONTEXT_CONTRA: the sun was between <min> and <max> degrees over the claimed time and place; the
crop <path, at most 120 characters> shows <observation>`.

## Acceptance criteria

1. Kyiv 23:30 local with `direct-sunlight` (M5-02 AC3) and a `computed` item contradicting the
   time claim: `CONTEXT_CONTRA`; at strength 10 or more, `CONTRADICTED` and `OUT_OF_CONTEXT`. The
   same item on the place claim: the same. On another claim: refused (`CONTEXT_RULE`, M5-02).
2. A record whose stored `mismatch` and `elevation` say true but whose recomputed rule does not
   (a hand-edited record written through the test ledger): no tag.
3. A claim whose value differs from the record's `claim_values` (a board edited by hand, which
   `check` also reports as `GATES_CHANGED`): no tag.
4. A `computed` item at a rule without a mismatch, or supporting: refused at add time and by
   `check`; `read` and `observed` items citing the record stay refused (M5-02).
5. M3-08 C1 shape (synthetic pictures under the recorded Full Fact page's URLs): the row is
   `crop` of the page's `og:image`, the review rates "This is an old photo...", Full Fact is
   listed: `FACTCHECK_MATCH`; with a time claim contradicted at strength 10 or more,
   `OUT_OF_CONTEXT`; the note shows the review's `claim_reviewed`.
6. The same page with the subject only as a second picture (not the lead, not named by the
   ClaimReview): no tag. A row with basis `same_domain`: no `page_claim_reviews`, no tag.
   Two reviews on one page, A rated "False" naming no image and B unclassified naming the
   row's picture: no tag (B names the picture but is not false-context; A names no image and
   the row's picture is not the lead).
7. M3-08 C3 shape (the recorded Snopes page, "Mixture"): no tag. "False: AI-generated image": no
   tag. "This is not an old photo": no tag. A listed publisher's page whose review URL is on
   another domain, a review without `url`, an archived copy of a review page, an unlisted domain
   with a false-context rating: no tag (a `read` item quoting the unlisted page's text is still
   accepted as ordinary evidence).
8. A row near a limit, a `different` row, a row without a page: no tag. Tables replaced after the
   match record: no tag.
9. 8.2: `FACTCHECK_MATCH` on an item contradicting a `source` or `other` claim, or a hypothesis,
   counts for nothing (`CONTRADICTED` needs another gate). I9 property: neither tag changes with
   `why`, `family`, `origin`, `strength`, `direction` or `kind`.
10. Invariants I1, I2 and I7 hold over generated boards that include both tags.
11. The `evidence-auditor` runs on the change; its successful attacks become tests.

## Out of scope

Weather rules (never a gate, ADR-0026 section 2); fact-check ratings about edits or AI as gates;
any keyed service (none is needed).

## Decisions

- The row condition refuses the tag when any review of the page falls in an excluding class,
  which is stricter than ADR-0026 section 6 states (one review): a page that rates the picture both ways is
  not a clear verdict (M5-00 review).
- `image_requested_url` (implementation): the Interface compares "the row's image URL
  (requested or final)", but a row stored only the final URL (`image_url`, `image_final_url`).
  `match.py` writes the requested URL as a fourth additive field, beside `page_claim_reviews`,
  `page_lead_image_urls` and `page_final_url`, and only for the same rows (basis `listed` or
  `engine`); the URLs a ClaimReview and `og:image` name are requested URLs, so a picture behind
  a CDN redirect still matches.
- "R's `url` is on that publisher's domain" is read as: `publisher_for(R.url)` gives the same
  table entry (`domain`) as the page's final URL. A review URL on another entry of the same
  publisher gives no tag (stricter; none of the recorded or written pages needs it).
- The predicate also requires `page_origin_basis` `listed` or `engine` and `page_final_url`
  equal to the row's `page_url` (both always hold in a record `match.py` writes); a
  hand-written row that differs gives no tag.
- A sun record that does not validate, cited at `/result/rules/<k>`, is a predicate error
  (ADR-0012, as for the intake and match records); at any other pointer it gives no tag and
  no warning. A record whose interval is longer than 7 days (`context.py` never writes one)
  gives no tag, so a hand-written record cannot make the board sample years of minutes.
- The recomputed extremes are rounded outwards to 0.001 degrees (`round_extremes`), as
  `context.py sun` stores them, and cached per claim value (`functools.lru_cache`), so `check`
  computes each interval once per process.
- Verdict notes: `check` builds them from the cited file through a per-schema, per-tag note
  registry (`board_gates.register_gate_note`, `gate_notes`), carried in `CheckResult.tag_notes`
  and `RunFacts.tag_notes` (as `timeline_copies` are), because `derive_verdict` does no I/O.
  The verdict shows the note of each `CONTEXT_CONTRA` or `FACTCHECK_MATCH` that decides a claim
  status (deciding or secondary), as `<tag> (E<n>): <text>`; `board.py verdict` prints notes
  cut to 400 characters, `report/verdict.json` holds them whole.
- Reviewer finding (blocking, fixed): the excluding-class check must see every review of the
  page, but `fetch.py` keeps 5 and drops malformed blocks and reviews that break the model.
  `fetch.py` now notes a dropped review ("ClaimReview object not read: a value breaks its
  limits"), `match.py` writes `page_claim_reviews_complete` (false when any of the three notes
  is on the page item), and the predicate gives no tag unless it is true; a rating of 300
  characters (cut by `fetch.py`) gives none either. Double quotes in page text become single
  quotes in the note, so a claim cannot close the note's quotes.
- Evidence audit (`tests/adversarial/test_board_m5_04_attacks.py`): three attacks succeeded
  and were fixed. (1) A `reviewRating` given as a list, or a rating name that is a list or an
  object, was dropped silently: `fetch.py` now notes "ClaimReview rating not read: not a single
  object of text". (2) The JSON-LD walk stopped at 1000 nodes (and skipped objects nested
  deeper than 8) without a note: it now notes "JSON-LD read in part: too many or too deeply
  nested objects". Both notes make `page_claim_reviews_complete` false. (3) Denials the
  negation list missed ("wasn't", "isnt", "neither ... nor") classified as `false_context`:
  `data/factcheck-ratings.json` adds them and their kin (en "wasn't", "wasnt", "isnt",
  "weren't", "aren't", "doesn't", "didn't", "neither", "nor"; fr "ni"; de "weder") to
  `ambiguous`, which only withholds tags, as the table's "matching" text already says. Curly
  and other double quotes in page text also become single quotes in the note.
- The M5-02 tests that pinned "no tag before M5-04" (`tests/test_board_context_sun.py`,
  `tests/adversarial/test_board_m5_02_attacks.py`) now pin the tag: a hand edit that changes an
  item's pointer or its claim's value is reported as `GATES_CHANGED` as well as `CONTEXT_RULE`.

## Outcome

- `CONTEXT_CONTRA` (`irr_common/gates/context.py`, `sun_tags`): recomputed from the record's
  `claim_values` with `irr_common/sun.py`; the sun item rule now refuses an item without the tag.
- `FACTCHECK_MATCH` (`irr_common/gates/match.py`, `factcheck_review`) from new additive row fields
  that `match.py` copies from the review page (`page_claim_reviews`, `page_lead_image_urls`,
  `page_final_url`, `image_requested_url`, `page_claim_reviews_complete`) and the table hashes in
  `tools`; 8.2 counts it only for time, place and event claims (`board_rules`).
- Verdict notes through `board_gates.register_gate_note` and `CheckResult.tag_notes`.
- Deviations: two fields beyond the spec (`image_requested_url`, `page_claim_reviews_complete`),
  two new `fetch.py` notes, and negations added to the rating table (see Decisions).

## Follow-ups

- Verdict notes are plain strings in `report/verdict.json` (`TagNote.text`, `VerdictReport.notes`),
  not marked `untrusted: true` although `FACTCHECK_MATCH` notes quote page text (cleaned, on one
  line, quotes made single, cut); decide a marker for notes that carry external text (M6
  report work).
- `irr_common/sun.py` states its accuracy for 1950 to 2050; the predicate accepts any year. The
  2-degree and 10-degree margins should absorb the error inside the photographic era; a check
  against `astral` for 1840-1950 would settle it (M5-07 or backlog).
- A false-context rating that also negates something ("This is not from 2025, it is from
  2021") is now `ambiguous` and gives no tag: M5-07 measures how many real ratings the
  negation words withhold.
