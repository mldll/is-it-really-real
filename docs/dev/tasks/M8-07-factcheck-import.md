# M8-07: Review pages found by text become a fact-check record (`factcheck.py import`)

- Status: done
- Tags: none
- Depends on: M8-04
- Read first: ADR-0026 sections 6 and 7 (and the amendment of 2026-11-20), ADR-0035 section 4,
  `skills/is-it-really-real/SKILL.md` step 4, `references/open-mode.md` ("Choosing steps", "Your own tools"),
  `references/search-strategy.md` ("Fact-check search"), `references/media-method.md` (fact-check commands),
  `scripts/factcheck.py`, `scripts/irr_common/factcheck_model.py`, `scripts/revsearch.py` (`parse_results`,
  `import_results`), `scripts/fetch.py` (`review_requests`, `page_origin_bases`),
  `scripts/irr_common/report_build.py` (`_searches`), `scripts/irr_common/report_model.py` (`FactcheckRow`),
  `scripts/irr_common/gates/factcheck.py` (`review_origin`), `docs/ARCHITECTURE.md` (run layout, reserved folders),
  `docs/DATA-SOURCES.md` (`factcheck.py` modes), `tests/test_factcheck.py`, `tests/test_factcheck_match_pipeline.py`,
  `tests/test_m6_18_factcheck.py`

## Goal

A fact-check review that the agent finds by text (its own web search, or a person's link) reaches the run the way an
indexed review does: as an `irr.factcheck/1` record whose review pages `fetch.py --candidates` fetches as page-only
candidates. Their pictures then carry the page's ClaimReviews (basis `listed`), so `FACTCHECK_MATCH`,
`FACTCHECK_AI` and `FACTCHECK_EDIT` can hold in both judgement modes. Today the two documents disagree:
- `SKILL.md` step 4 imports such pages with `revsearch.py import --engine manual`. That record counts as a reverse
  search that ran (`report_build._searches`), so after a declined upload or a failed search, `report.py` refuses
  `--search-skipped` and the report loses its notice that no reverse search ran.
- `references/open-mode.md` brings them in with `fetch.py --url`. A page fetched that way has no candidate, its
  pictures get no `page_origin_basis`, and no review gate can hold.

Found by the maintainer's pilot of the open mode on 2026-12-16 (eight benchmark items, two models):
- the open runs followed `open-mode.md`, and the rules gave UNVERIFIED on two items where the strict run decided
  through the imported review (an `AI Made It` and a `Doctored` rating);
- replayed offline with the review imported as a candidate list, the same runs gave AI_GENERATED (`FACTCHECK_AI`)
  and MANIPULATED (`FACTCHECK_EDIT`).

No rule changes: the gates already hold for a review page fetched from a fact-check record (M5-03, M5-04).

## Deliverables

**`scripts/factcheck.py`**: a third subcommand, `import`.

**`scripts/irr_common/factcheck_model.py`**: `FactcheckResult.mode` gains `"import"`; the docstrings say what an
import record holds.

**`scripts/irr_common/report_model.py`, `report_build.py`, `report_render.py`**: `FactcheckRow.mode` accepts
`import`. The fact-check table shows the mode as it is.

**Documents**:
- **`SKILL.md` step 4** (its body is at 299 of its 300 lines, so the rewrite adds no line): review pages found by
  text go in a results file through
  `factcheck.py import`, then `fetch.py --candidates <that record>` and `match.py`. The command block shows
  `factcheck.py import` in place of `revsearch.py import --engine manual`. The checklist line stays.
- **`references/open-mode.md`**:
  - "Fact-check search (step 4)": a review page found by text comes in through `factcheck.py import`, as in step
    4. The reason: only a review page fetched from a record can give a fact-check gate, and a fact-check record
    is not a reverse search.
  - "Your own tools": `fetch.py --url` stays for other pages and pictures found by text (an earlier copy, a news
    page). A review page found by text goes through `factcheck.py import`.
  - The sentence about `revsearch.py import` keeps its rule: only results of an image search.
- **`references/search-strategy.md`** ("Fact-check search" and its commands) and **`references/media-method.md`**
  (the fact-check commands and the text after them): the same change. `revsearch.py import --engine manual`
  stays only for a result list of an image search whose engine is unknown or mixed.
- **ADR-0026**: an amendment under its own heading after "Implementation choices", as the earlier ones,
  "### Amendment (<date>, M8-07): review pages found by text".
  - `factcheck.py import` records review URLs found by text as an `irr.factcheck/1` record of mode `import`.
  - It is discovery, as the other modes: no gate tag, not quotable.
  - It is not an index's answer: `reported_by_an_index` stays `api` only.
  - It is not a reverse search.
  - The origin resolver (`gates/factcheck.py`, `review_origin`) stays unchanged: no item can carry a fact-check
    record's origin (`read` refuses the schema, it has no families, `observed` and `inferred` items get `agent`).
    So "the site the index says published it" reads "the site of the review URL" for an import record. The
    resolver's docstring and the "origin per review URL" line of "Implementation choices" say so.
    `docs/EVIDENCE-RULES.md` is not edited.
- **ADR-0035 section 4**: the list of scripts a lead reaches the run through names `factcheck.py import`, with a
  dated note.
- **`docs/ARCHITECTURE.md`**:
  - the `factcheck.py` row and the `irr.factcheck/1` line name the `import` mode;
  - `factcheck/imported/` goes in the run layout and in the list of reserved folders.
- **`docs/DATA-SOURCES.md`**, the list of what each `factcheck.py` mode sends: `import` sends nothing.

**Tests**: in `tests/test_factcheck.py`, the pipeline test module, the report tests and `tests/test_skill_docs.py`
as the criteria say.

## Interface

```text
factcheck.py import --run DIR --results PATH [--query TEXT] [--language CODE] [--out PATH]
```

- **`--results`**: a UTF-8 text file outside or inside the run.
  - One review page URL per line, in the order found. Blank lines and lines starting with `#` are ignored.
  - A line that is not one `http(s)` URL (as `revsearch_common.normalise_url` reads it) is skipped with a warning naming
    its line number.
  - At most `MAX_REVIEWS` (50) are kept, with a warning for the rest.
  - The limits and refusals of `revsearch.py import` apply: size, a non-regular file, not UTF-8.
- **Copy into the run**: the file is copied to `factcheck/imported/<sha256>.txt` and listed in the envelope's
  `inputs`, as `revsearch.py import` does under `search/imported/`. `factcheck/imported/` is reserved for these
  copies: `_out_path` refuses an `--out` inside it for every mode (exit 4), as `browsersearch.py` refuses its
  `RESERVED_DIRS`.
- **`--query`**: the text the reviews were found with, kept as `query` (`clean_query`, untrusted, at most
  `QUERY_CHARS`). Default: none.
- **`--language`**: as the other modes (`check_language`). Default: none.
- **Output**: `factcheck/factcheck-<sha8>.json`, `<sha8>` from the request, as the other modes:
  `{"command": "import", "results_sha256": ..., "query": ..., "language": ...}`. `--out` is checked as for the
  other modes (`_out_path`).
- **Record** (`irr.factcheck/1`):

  ```json
  {"mode": "import", "query": "<text>|null", "image_url": null, "language": "<code>|null", "links": [],
   "reviews": [{"id": "K1", "url": "<url>", "claim_text": null, "claimant": null, "claim_date": null,
                "publisher_name": null, "publisher_site": null, "title": null, "textual_rating": null,
                "review_date": null, "language": null, "listed_publisher": "<table name>|null"}],
   "tools": {"factcheckers_sha256": "<sha256>"}}
  ```

  - `listed_publisher` is the listed fact-checker whose domain the URL is on (`publisher_for`), else null.
  - `network.used` is false: the subcommand makes no request.
  - Params: `command: import`, `results` (the copy's run path), `query`, `language`.
- **Exit codes**:
  - 0: written, also with no review kept (a warning says so);
  - 2: a missing, unreadable, oversized or non-UTF-8 results file, or a bad `--language`;
  - 4: an `--out` that is refused.
- **Summary lines**: the record path, `reviews: <n>` (with `<listed> listed`), and the next step:
  `fetch.py --candidates <record> --top <n> --page-pictures 8`, then `match.py`. `<n>` is the number of reviews
  kept, so none is left out by `fetch.py`'s default `--top` of 20; an import keeps at most 50, `fetch.py`'s
  largest `--top`. With no review kept, the summary gives no next step (`fetch.py` refuses `--top 0`).
- **Report**: `FactcheckRow.mode: Literal["links", "api", "import"]`. The fact-check table row of an import record
  reads `| <file> | import | <n> |`.
  - The existing sentence about reverse searches stays as it is.
  - A separate sentence follows it: "A fact-check record of mode api or import lists reviews to fetch; a links
    record lists only search links. No fact-check record is a reverse search."

## Acceptance criteria

1. `factcheck.py import` writes the record above from a results file with valid URLs, comments, blank lines, a bad
   line (warning with its number) and more than 50 URLs (50 kept, warning). The copy under
   `factcheck/imported/` is an input with its SHA-256. The record validates as `irr.factcheck/1`.
2. Exit 2 for each refused results file and a bad `--language`. Exit 4 for an `--out` over `board.json`, over
   another schema's recorded output, or inside `factcheck/imported/`, in each of the three modes. For `api`, the
   test sets a dummy `IRR_FACTCHECK_API_KEY` (the key check comes first); the refusal comes before any request.
3. `listed_publisher` is set for a URL on a listed fact-checker's domain and null for another URL.
4. `fetch.py --candidates <import record> --top <n> --page-pictures 8` requests each kept review URL as a
   page-only candidate `K<n>` (no engine), so the page's pictures get basis `listed`. Tested offline with a
   recorded review page (the fixtures of `tests/test_factcheck_match_pipeline.py`).
5. End to end, offline:
   - `factcheck.py import`, `fetch.py --candidates`, `match.py`, then a `computed` item at the review picture's
     row, give `FACTCHECK_AI` and `FACTCHECK_EDIT`;
   - `board.py verdict` decides AI_GENERATED and MANIPULATED;
   - the pipeline fixtures carry false-context ratings, so the AI and altered rating pages are synthetic: a
     recorded review page built as `tests/test_m6_18_factcheck.py` builds its ClaimReview bodies (a listed
     fact-checker's domain, a rating of the `ai_generated` or `altered` class), with a synthetic picture.
6. The same review page fetched with `fetch.py --url` gives no fact-check gate (the row has no
   `page_origin_basis`). This pins why the documents send review pages through the record.
7. **The counting bug.** A run whose only reverse search is a failed browser search (`parse_failed`), with an
   import record:
   - `report.py` accepts `--search-skipped failed`, and the report keeps the notice that no reverse search ran;
   - its fact-check table lists the import record as `import` with its review count.
8. `reported_by_an_index` gives False for a candidate of an import record, so `factcheck.py api --image-url`
   refuses a picture known only through one (exit 4, as for a hand-typed URL).
9. **Documents** (`tests/test_skill_docs.py`):
   - `SKILL.md` step 4, `open-mode.md`, `search-strategy.md` and `media-method.md` name `factcheck.py import` for
     review pages found by text;
   - none of them sends review pages through `revsearch.py import --engine manual` or `fetch.py --url`;
   - `SKILL.md` stays under 300 lines.
10. The full verify passes (`verify.sh`, tools required), with `mypy --platform win32`.

## Out of scope

- Any change to a gate, a rule, the rating tables or `fetch.py`'s basis rules.
- Reading a review's rating from the record: the rating comes only from the fetched page's ClaimReview markup.
- Bing's text-search answer (M8-08).
- Re-running the pilot (a re-check after M8-07 and M8-08 is the maintainer's).

## Decisions

Decided by the maintainer on 2026-12-16 (from the pilot's findings):
- The fix is a fact-check record of the review URLs (`factcheck.py import`), not a change to `fetch.py --url`
  (which would change a predicate's input), and not the `revsearch` import (which counts as a reverse search).
- The task is done in M8, before the milestone's close, because `open` is the default mode.

Proposed defaults, for the implementer to confirm or change with a reason:
- The schema stays `irr.factcheck/1`: a new value of `mode`, as M6-18 kept `irr.match/1` for optional fields.
  Records of the earlier modes still validate.
- The results file holds page URLs only (no `PAGE<TAB>IMAGE` pairs): the page's pictures are fetched with
  `--page-pictures`, and a review counts only through a picture its page shows or its markup names.
- Any `http(s)` URL is kept, listed or not: an unlisted page gives no fact-check gate, but its pictures can still
  be matched, as with an API review.

Confirmed in the implementation (2026-12-16): the three defaults above, unchanged. Also chosen:
- A URL repeated in the results file (after `normalise_url`, which drops the fragment) is kept once; the repeat is
  skipped with a warning naming its line and the first one's. Two candidates for one page would fetch it twice.
- A line holding more than one word (a `PAGE<TAB>IMAGE` pair) is skipped as "not one http(s) URL".
- The new report sentence shows only when the run holds a fact-check record, beside the table it explains; so no
  golden report changes (none has a fact-check table).
- The summary's next step names the record by its run path, which `fetch.py --candidates` takes.

## Outcome

`factcheck.py import` (`scripts/factcheck.py`, `import_reviews`, `reviews_from_text`) writes an `irr.factcheck/1`
record of mode `import` from a results file, copied to the reserved `factcheck/imported/`; `fetch.py --candidates`
needed no change. The report lists the record as a fact-check record with one sentence (`report_render.py`). The
step 4 documents, ADR-0026 (amendment), ADR-0035 (note), ARCHITECTURE and DATA-SOURCES say so. Deviations: a
repeated URL is kept once (Decisions); `tests/test_search_procedure_m6_17.py` (G11/G14) pinned the old
`revsearch.py import --engine manual` path and now pins `factcheck.py import`.

## Follow-ups

None.
