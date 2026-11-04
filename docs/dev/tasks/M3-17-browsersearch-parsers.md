# M3-17: Bing and Google Lens parsers on recorded result pages

- Status: blocked
- Blocked by: M3-21 [ARCH] (neither engine's exact-match view can be read as ADR-0019 section 2
  specifies; see "Findings of the first recording attempt")
- Tags: none
- Depends on: M3-15, M3-19 (ADR-0020: a hit that names only a page is matched through its
  page's own pictures), M3-20 (`web_common.keep` drops engine-hosted image URLs), M3-21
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

## Findings of the first recording attempt (2026-11-04)

A local session (Windows 11, Chrome 156.0.8078.80, Playwright 1.64.0, visible window) ran the
ADR-0019 flow by hand with Playwright on two `images.nasa.gov` pictures (AS17-148-22727 "The
Blue Marble", iss035e014466), with the maintainer solving the verification challenges. No parser
was written: the result views this spec names cannot be read, and the maintainer decided on
2026-11-04 to settle that in M3-21 [ARCH] first. The saved pages and the exploration script are
kept on the maintainer's machine in `validation-media/M3-17/` (git-ignored; they hold session
values and, on Google's verification page, the machine's IP address).

### What blocks the parsers

1. **Bing "Pages with this image" sits behind a verification page.** In 4 of 4 automated runs,
   clicking the tab (`...&vsa=3`) led to `...&vsa=3&ajf=60`, a Cloudflare Turnstile page
   ("One last step", `<div class="captcha">`). After the maintainer solved it, Bing showed a plain
   web search for its own caption of the picture (`q=Earth From Space`: sen.com, earthsky.org,
   ...) without the visual-search tabs, not the pages with this image. Opening the Overview URL
   again after that also redirected (`rdr=1`) to the text search. A parser must never read that
   page as results.
2. **Bing's default view is "Overview",** whose grid is visual matches (`FORM=VSMAGC`), not the
   same picture. It loads without a challenge. Each tile is an `<a m="{...}">` whose JSON holds
   the page (`purl`), the site (`dm`), the title (`t`) and, inside `url`, the picture's own
   address (`mediaurl=`): 40 tiles on the Blue Marble page.
3. **Lens "Exact matches" names no page.** Every result is `<a href="/goto?url=<token>">` with a
   title, a date, the picture's size and the site's name; the page holds no destination address
   in any form. A token resolves without cookies (`GET https://www.google.com/goto?url=...` gave
   302 to `ria.ru/...`), but Google's robots.txt has `Disallow: /goto?`. M3-08, run by hand in a
   person's browser, reported page addresses in this view; whether a person's own profile gets
   direct links was not checked.
4. **Lens's default view ("All") mixes visually similar pictures.** It loads after the same
   challenge. Each tile carries `data-im`, a JSON array with Google's thumbnail, the picture's
   own address and size, and under key `2003` the page address and title: 20 tiles in rendered
   attributes on the Blue Marble page, more in script data.

### Facts for the parsers, whatever M3-21 decides

1. **Lens file input.** The page's first `input[type=file]` belongs to the search box's
   attachment ("AI mode"): setting the file there uploads it to
   `lensfrontend-pa.clients6.google.com/v1/crupload` and no search opens. The Lens dialog's input
   is `input[type=file][name=encoded_image]` (the third). `BrowserSession.set_file` needs a
   selector per adapter (for example a `FILE_INPUT` constant); "the page's first
   `input[type=file]`" (ADR-0019 section 4, step 2) is wrong for Lens.
2. **Lens address and language.** `https://lens.google.com/` redirects to
   `https://www.google.com/?olud` (the Lens dialog over the Google home page). The interface
   follows the network's location (Ukrainian on the maintainer's network, `hl=uk`): "Exact
   matches" is "Точна відповідність", "All" is "Усі", "Visual matches" is "Візуальні збіги".
3. **Google verification.** In 3 of 3 runs the search went to
   `https://www.google.com/sorry/index?continue=...` (reCAPTCHA, "unusual traffic") right after
   the upload. That page shows the machine's IP address and the time, so a committed fixture of it
   must be synthetic or have them removed.
4. **Bing address and views.** `https://www.bing.com/visualsearch` redirects to
   `https://explore.microsoft.com/en-us/bing/visual-search/`; its file input posts to
   `https://www.bing.com/images/search?view=detailv2&iss=sbiupload&FORM=SBIVSP...` (a top-level
   `POST`), which redirects to `https://www.bing.com/search?q=<caption>&bcid=...&FORM=SBIVSP`.
   The views are links `a > div.vs_tab` ("Overview" `vsa=1`, "Visual Matches" `vsa=2`, "Pages
   with this image" `vsa=3`); the active one has `aria-current="page"`.
5. **Bing and the persistent profile.** In 3 of 3 runs, a second upload from a profile that had
   already searched once ended on `https://www.bing.com/images?FORM=SBIVSP` (the Images home page,
   no results); a fresh profile worked in 6 of 6 runs. One upload from
   `https://www.bing.com/images` (`#sb_fileinput`, posting to `/images/kblob`), also from a used
   profile, opened no result page either. This bears on ADR-0019 section 3 (a persistent profile
   by default).
6. **Page sizes.** Bing Overview about 1.1 MB, Lens "All" about 4.1 MB (thumbnails as `data:`
   URIs), Lens "Exact matches" about 1.7 MB: the Lens default view is close to the 5 MiB
   `MAX_PAGE_BYTES` above which nothing is saved.
7. **Flow.** M3-15's follow-up for Lens `page_state` (`unknown` unless the matches view is
   active) cannot work with `run_search` as written: it clicks `MATCHES_VIEW` only when the state
   is `results`. A state for "a results page in another view" (or an equivalent) is needed for
   any view click.

## Decisions

## Outcome

## Follow-ups
