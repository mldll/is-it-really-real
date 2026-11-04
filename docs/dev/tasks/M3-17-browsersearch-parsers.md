# M3-17: Bing and Google Lens parsers on recorded result pages

- Status: ready
- Tags: none
- Depends on: M3-15, M3-19 (ADR-0020: a hit that names only a page is matched through its
  page's own pictures), M3-20 (`web_common.keep` drops engine-hosted image URLs)
- Environment: a local machine with network and Google Chrome, Microsoft Edge or Playwright's
  Chromium. Recording the pages and the `live` tests need the engines, which cloud sessions
  cannot reach. The maintainer runs this task in a local session (`/next-task M3-17`). A cloud
  session that selects it sets `Status: blocked` and `Blocked by: needs a local machine` and
  stops; the maintainer frees the claim (`docs/dev/WORKFLOW.md`, "Stale claims").
- Read first: ADR-0019 sections 2, 4 and 5, ADR-0020 section 4, M3-15's outcome,
  `irr_common/engines/web_common.py`, `docs/TESTING.md`

## Goal

`browsersearch.py --engine bing` and `--engine google-lens` find the pages that show the
subject's picture. The parsers are written and tested against recorded result pages and
checked once against the live engines.

## Interface

In `irr_common/engines/bing_web.py` and `lens_web.py`:

- `page_state(html)` and `parse(html, limit)`, as ADR-0019 section 5 and M3-15 define them.
  - Bing: read "pages including this image".
  - Lens: read the "exact matches" view.
  - Read the rendered HTML only. Where a page embeds its results as a JSON block, read that block
    as data, never as code.
- `CONSENT_LABELS` and `MATCHES_VIEW` set from the recorded pages. The labels are English plus
  the language of the pages recorded.
- `PARSER` stays `bing-web/1` and `lens-web/1` for this first version.

## Work order

1. Save one result page per engine by hand from the browser ("Webpage, Complete") and write
   `page_state` and the consent and results-view labels from it. M3-15's stub `page_state`
   always says `unknown`, so `browsersearch.py` cannot reach the consent click or the exact
   matches view before this.
2. Record the pages of deliverable 1 with `browsersearch.py`, then trim them.
3. Write the `parse` tests on the trimmed pages, then `parse`.
4. Run the `live` tests last, and record the result in "Outcome".

## Deliverables

1. **Recorded pages** in `tests/fixtures/browser/<engine>/`, recorded with `browsersearch.py` on
   the local machine:
   - per engine, a result page with matches and a page without results, plus a verification
     page and a consent page if one appears;
   - two searches per engine, with public-domain pictures (for example from
     `images.nasa.gov`, one of them a widely republished picture);
   - each page trimmed with a small script kept in `scripts/dev/trim_result_page.py`: remove
     `<script>` elements (except a results JSON block the parser needs), `<style>`, inline event
     attributes, tracking parameters and anything tied to the session; at most 200 KiB;
   - `tests/fixtures/browser/README.md` lists, per file: the picture's page and licence, the date,
     the browser and its version, the parser version, and the trimming command.
2. **The two parsers**, using `web_common`.
3. **Tests:**
   - `tests/test_revsearch_web_parsers.py`: offline, on the recorded pages and small synthetic
     pages for edge cases;
   - `live` tests (marked `live`, local only): one real search per engine.
4. **Docs:** `docs/DATA-SOURCES.md` rows (parser versions, date checked), and `docs/TESTING.md`
   (how to record and trim pages again when a parser breaks).

## Acceptance criteria

1. **Parsing.** On each recorded result page, `page_state` is `results`, and `parse` returns the
   page's results in page order:
   - with page URLs, and image URLs only where the result names the picture's own address
     off the engine's domains. An engine thumbnail (Bing `tse*.mm.bing.net`, Lens
     `encrypted-tbn*.gstatic.com`) is never an image URL, and such a hit is page-only
     (ADR-0020 section 4). `fetch.py` then fetches the page's own pictures (M3-20);
   - unwrapped from the engine's redirect links;
   - without the engine's own domains;
   - deduplicated and normalised.

   The expected lists are written in the test from a reading of the page by hand.
2. **Other states.** The no-results, verification and consent pages (recorded, or synthetic when
   the engine showed none) give `no_results`, `blocked` and `consent`. An unrelated HTML page
   gives `unknown`.
3. **Replay.** `browsersearch.py --from-page` on each recorded result page gives exit 0, outcome
   `ok`, the parser's version, and the same candidates twice. No candidate's `image_url` lies on
   one of the engine's `OWN_DOMAINS`, and no hit of the page is dropped for having no picture
   address.
4. **Fixtures.** No fixture exceeds 200 KiB, and none contains a script other than a
   `<script type="application/json">` results block named in the README, nor a cookie or session
   parameter. A test checks the size, that every `<script` is such a named block, and that
   there are no `on*=` attributes.
5. **Live.** One real search per engine with a public-domain picture gives `ok` with at least one
   candidate that has a page URL, or `blocked` with a screenshot. The result goes in "Outcome".
6. **Contract.** `verify.sh` passes.

## Out of scope

Other engines; `SKILL.md` (M6-01).

## Decisions

## Outcome

## Follow-ups
