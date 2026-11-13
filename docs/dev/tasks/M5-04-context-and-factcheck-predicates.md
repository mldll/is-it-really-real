# M5-04: Gate predicates `CONTEXT_CONTRA` and `FACTCHECK_MATCH`

- Status: ready
- Tags: none (changes `docs/EVIDENCE-RULES.md`: the PR waits for the maintainer)
- Depends on: M5-02, M5-03
- Read first: `docs/decisions/0026-context-and-factcheck-gates.md` (all);
  `docs/EVIDENCE-RULES.md` sections 4, 5, 7 (the tag table, "Rows near a limit"), 8.2, I7, I9;
  `docs/decisions/0007-gate-items-and-tag-inputs.md`;
  `skills/is-it-really-real/scripts/irr_common/gates/match.py` (`match_tags`, `near_threshold`),
  `irr_common/gates/intake.py` (a predicate that checks a table hash, `source_types_sha256`),
  `match.py` (copying page fields into rows: `page_origin_basis`), `irr_common/sun.py`,
  `irr_common/context_model.py`, `irr_common/fetch_model.py` (`claim_reviews`)

## Goal

The two M5 gates of ADR-0026: `CONTEXT_CONTRA` from a sun check whose decisive rule rules out
what the crop shows, and `FACTCHECK_MATCH` from a match row whose page is a listed fact-checker's
review that shows the subject and rates its context false. Both let a claim be `CONTRADICTED` and
so the verdict `OUT_OF_CONTEXT` (8.2, I7). Both are recomputed from the cited file and the
target claim's value, never taken from a stored flag.

## Deliverables

- `irr_common/gates/context.py`: the `irr.context/1` predicate and board rules.
- `match.py` and `irr_common/match_model.py`: rows of pictures fetched from a page carry the page's
  ClaimReview fields (`page_claim_reviews`: url, rating texts, date; additive) and the record's
  tools carry `factcheckers_sha256` and `factcheck_ratings_sha256`.
- `irr_common/gates/match.py`: `FACTCHECK_MATCH` in the `irr.match/1` predicate.
- `irr_common/factcheck_rules.py` (or in `factcheck_model.py`): `classify_rating` and
  `listed_publisher(domain)` shared by `factcheck.py` and the predicate (one implementation).
- `docs/EVIDENCE-RULES.md`: the tag table rows (sources and conditions below), section 4 (family
  `sun`: `computed`, contradicts only), section 5 (origins), 8.2 unchanged, I7 unchanged;
  `docs/BOARD-WALKTHROUGH.md` if its output changes; ADR-0026 references.
- Tests: predicate units, board pipeline tests from a run to a verdict, invariant generators
  updated (I1, I2, I7, I9), the evidence audit.

## Interface

`CONTEXT_CONTRA` (source `irr.context/1`, pointer `/result/rules/<k>`): given when all hold:

1. the record validates and its schema is `irr.context/1` with `check: sun`;
2. the item's target is the record's time claim or its place claim (`claims.time`,
   `claims.place`), and that claim's current value on the board equals the value the record was
   made from (the record stores both claim values; a claim changed after the check gives no tag);
3. recomputed with `irr_common/sun.py` from the recorded interval, place and observation (the
   stored `elevation` and `mismatch` are not trusted), the rule at `<k>` is a mismatch under the
   thresholds of ADR-0026 section 2 (`direct-sunlight` at or below -2.0, `night-sky` at or above
   +10.0);
4. the record's crop is among its inputs with the recorded sha256 (traced output rules already
   require the cited record to be a traced output of this run).

Board rules for `irr.context/1`: items must be `computed`, family `sun`, direction `contradicts`,
target the record's time or place claim; a `computed` item at a pointer that gives no
`CONTEXT_CONTRA` is refused at add time (exit 2, "the sun check shows no mismatch at <pointer>")
and reported by `check`, so a strong contradiction always rests on a decisive rule.

`FACTCHECK_MATCH` (source `irr.match/1`, pointer `/result/candidates/<i>`): given when all hold:

1. the row's class is a `NEAR_DUP` class and the row is not near a limit (`near_threshold`
   false), as for `NEAR_DUP`;
2. the row carries a page claim review whose rating (`alternate_name`, else `name`) classifies as
   `false_context` with the installed `data/factcheck-ratings.json`, and no review of the page
   classifies as an excluding class (a page with "Mixture" and "False" gives no tag);
3. the row's page URL's registrable domain is a publisher domain of the installed
   `data/factcheckers.json`, and the review's own `url` has the same registrable domain;
4. the record's `tools.factcheckers_sha256` and `tools.factcheck_ratings_sha256` equal the
   installed files' hashes (else no tag, as for the source-type table);
5. the target is a claim of kind `time`, `place` or `event`.

Verdict note: `FACTCHECK_MATCH: <publisher> rates the context "<rating, at most 120 characters,
untrusted>" on a page that shows this picture (<page URL>)`; `CONTEXT_CONTRA: the sun was between
<min> and <max> degrees over the claimed time and place; the crop <path> shows <observation>`.

## Acceptance criteria

1. Kyiv 23:30 local with `direct-sunlight` (M5-02 AC3) and a `computed` item contradicting the
   time claim: `CONTEXT_CONTRA`; score at most `-T` gives `CONTRADICTED` and `OUT_OF_CONTEXT`.
   The same item on the place claim: the same. On another claim: refused.
2. A record whose stored `mismatch` says true but whose recomputed rule does not (edited
   `elevation`): no tag (test with a forged record written through the test ledger).
3. A board claim changed after the check (another interval): no tag, `check` reports why.
4. A `computed` item at a rule without a mismatch, or supporting, or of kind `read`/`observed`
   citing the record as a source of the tag: refused at add time and by `check`.
5. M3-08 C1 shape (synthetic pictures, the recorded Full Fact page): the row is `crop`, the page's
   review rates "This is an old photo...", Full Fact is listed: `FACTCHECK_MATCH`; with a time
   claim contradicted at strength 10 or more, `OUT_OF_CONTEXT`.
6. M3-08 C3 shape (the recorded Snopes page, "Mixture"): no tag. A page with "False: AI-generated
   image": no tag. A listed publisher's page whose review URL is on another domain: no tag. An
   unlisted domain with a false-context rating: no tag (a `read` item quoting it is still
   accepted as ordinary evidence).
7. A row near a limit, a `different` row, or a row without a page: no tag. Tables replaced after
   the match record: no tag.
8. A hypothesis target never gets either tag; I9 property: the tags do not change with `why`,
   `family`, `origin`, `strength`, `direction` or `kind`.
9. Invariants I1, I2 and I7 hold over generated boards that include both tags.
10. The `evidence-auditor` runs on the change; its successful attacks become tests.

## Out of scope

Weather rules (never a gate, ADR-0026 section 2); fact-check ratings about edits or AI as gates.

## Decisions

## Outcome

## Follow-ups
