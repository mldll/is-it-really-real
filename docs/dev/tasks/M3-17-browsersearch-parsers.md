# M3-17: Bing and Google Lens parsers on recorded result pages

- Status: done
- Tags: none
- Depends on: M3-15, M3-19 (ADR-0020: a hit that names only a page is matched through its
  page's own pictures), M3-20 (`web_common.keep` drops engine-hosted image URLs)
- Revised: 2026-11-05. The first recordings showed that neither engine's exact-match view can
  be read ("Findings of the first recording attempt"). The maintainer decided in this session,
  instead of a separate [ARCH] task (an M3-21 was planned and dropped), to read each engine's
  default view, run every search in a temporary profile, allow saved pages up to 10 MiB and ask
  the engine's page for English (ADR-0019, "M3-17 amendment"). Interface, deliverables and
  acceptance criteria below are revised to match; the original wording is in git history.
- Environment: a local machine with network and Google Chrome, Microsoft Edge or Playwright's
  Chromium. Recording the pages and the `live` tests need the engines, which cloud sessions
  cannot reach. The maintainer runs this task in a local session (`/next-task M3-17`). A cloud
  session that selects it sets `Status: blocked` and `Blocked by: needs a local machine` and
  stops; the maintainer frees the claim (`docs/dev/WORKFLOW.md`, "Stale claims").
- Read first: ADR-0019 sections 2, 4 and 5, ADR-0020 section 4, M3-15's outcome,
  `irr_common/engines/web_common.py`, `docs/TESTING.md`

## Goal

`browsersearch.py --engine bing` and `--engine google-lens` find pages that show the
subject's picture or pictures like it, each with the picture's own address where the engine
names one; `match.py` decides which are copies. The parsers are written and tested against recorded result pages and
checked once against the live engines.

## Interface

In `irr_common/engines/bing_web.py` and `lens_web.py`:

- `page_state(html)` and `parse(html, limit)`, as ADR-0019 section 5 and M3-15 define them.
  - Bing: read the tiles of the default "Overview" view.
  - Lens: read the tiles of the default "All" view.
  - Read the rendered HTML only. Where a page embeds its results as a JSON block, read that block
    as data, never as code.
  - Decide states from the page's structure, never its wording.
- `UPLOAD_URL` asks the engine's page for English; `FILE_INPUT` names the engine's upload input;
  `CONSENT_LABELS` are English. `MATCHES_VIEW` is removed.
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
   - per engine, a result page with matches, plus a verification page and a consent page if
     one appears (a page without results, if an engine shows one);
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
2. **Other states.** The verification and consent pages (recorded, or synthetic when the
   engine showed none) give `blocked` and `consent`, and a no-results page `no_results` where an
   engine showed one. An unrelated HTML page, and the text search Bing shows after a
   verification page, give `unknown`.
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
was written then: the result views this spec named could not be read, and the maintainer
first planned an [ARCH] task (M3-21), then decided the question in this session (2026-11-05,
"Revised" above). The saved pages and the exploration script are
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

### Facts for the parsers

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

- **Maintainer decisions (2026-11-05)**, recorded as the ADR-0019 "M3-17 amendment": read the
  default views; a temporary profile for every search (`--fresh-profile` removed, `params`
  without `fresh_profile`); saved pages up to 10 MiB (`MAX_PAGE_BYTES`); the engine's page asked
  for English through `UPLOAD_URL`, states recognised by structure only.
- **Found while recording, decided in the same session** (also in the amendment): `FILE_INPUT`
  per adapter and `BrowserSession.set_file(path, selector)`; the flow waits for the upload page
  to load and then `SETTLE_S` (5 s) before setting the file; once the state is `results` it
  re-reads until the result count holds for `STABLE_S` (3 s), reaches 25 or the deadline passes
  (`_settle_results`); a verification page with a window extends the wait to `VERIFY_WAIT_S`
  (120 s) from when it first shows. `MATCHES_VIEW`, the view click and `_wait_change` are
  removed.
- **No `no_results` from either parser.** Random noise got visual matches on both engines, so
  no markup for "nothing found" was seen; guessing one could turn a page still loading into a
  false "nothing found". A page without readable tiles stays `unknown` (`parse_failed`).
  Acceptance criterion 2 was revised to match.
- **Bing order is the grid's reading order** (top, then left, from each `div.iacfmit` style; HTML
  order for ties). The HTML lists the grid column by column; with the 25-result limit, HTML order
  would keep the first four columns and drop the upper rows of the others.
- **Lens tiles come from embedded data.** In the English layout the grid's tiles link only
  through `/goto`; each tile's data entry (page, picture, title) is in the tile's `data-im` or in
  the results data the page embeds in a script, keyed by the tile's id (`e-<id>`). The parser
  finds entries in the page text with a pattern and decodes them with `json.JSONDecoder` (data,
  never run), and takes tiles in the order of their elements. Yesterday's Ukrainian layout
  carried `data-im` on 20 grid tiles; the same parser reads both.
- **`web_common.resolve` writes spaces as `%20`.** A Lens data entry held a picture address on
  `blogger.googleusercontent.com` with literal spaces, which `domain_origin` cannot read, so
  `keep` would have kept an engine-hosted picture.
- **Fixtures are rebuilt, not cut** (`scripts/dev/trim_result_page.py`): only the elements,
  attributes and visible text the parsers read, Bing tiles reduced to title, site, page and
  picture address, and for Lens one `<script type="application/json" id="irr-lens-results">`
  block with the reduced entries of the tiles shown. The script fails unless the trimmed page
  parses to the same hits and is within 200 KiB.
- **Verification and consent fixtures:** Bing's verification page and the text search after it
  were recorded by the exploration script (`browsersearch.py` never opens that tab); Google's
  verification page is synthetic because the recorded one shows the machine's IP address; no
  consent page appeared on this network, so both consent pages are synthetic. The structural
  consent markers (Bing `#bnp_container`, Google's form posting to `consent.google.com`) are
  therefore unverified.
- **Expected lists** in the tests cover the first 6 (Bing) or 4 (Lens) results of each recorded
  page, checked against its screenshot, plus properties of all 25.
- **Network log (M3-15 follow-up, checked on the recorded flows):** both uploads are top-level
  `POST`s that the log lists (Bing `/images/search?view=detailv2&iss=sbiupload`, Lens
  `lens.google.com/v3/upload`). A verification page the person solved adds a second `POST`
  (`/sorry/index`), which `network_log` had also counted as the upload's bytes; only the first
  `POST` counts them now (test `test_only_the_upload_post_counts_the_upload_bytes`).
- **Live test** downloads the Blue Marble from `images-assets.nasa.gov` at test time; it accepts
  `ok` with a page URL or `blocked` with a screenshot, as criterion 5 says.

## Outcome

`bing_web.py` and `lens_web.py` read the tiles of each engine's default view (Bing "Overview",
Lens "All"), recognise states by structure, and give the page and the picture's own address per
result. Bing results come in the grid's reading order, and Lens entries are decoded as JSON
from the tile or the page's embedded data. `browsersearch.py` uploads to the engine's own input
after the page settles, waits for the results to finish drawing, gives a person 120 s for a
verification page, uses a temporary profile for every search and saves pages up to 10 MiB.
Six trimmed recorded pages are in `tests/fixtures/browser/`, with
`scripts/dev/trim_result_page.py` and `tests/test_revsearch_web_parsers.py`. Deviation from the
original spec: the default views replace the exact-match views, and no `no_results` state
exists (ADR-0019 "M3-17 amendment").

**Live (criterion 5), 2026-11-04 22:27-22:28 UTC**, `uv run pytest -m live
tests/test_revsearch_web_parsers.py` on Windows 11, Chrome 156.0.8078.80, visible window, with
NASA's Blue Marble: Bing `ok`, 25 candidates, all with a picture address; Google Lens `ok`, 25
candidates, all with a picture address. Both tests passed.

## Follow-ups

- **Consent pages are unverified** (no consent dialog on the maintainer's network): a run from
  an EU network (M3-16, or any session there) should record one per engine and check
  `page_state` and the English "Reject all" label with `hl=en`/`setlang=en`.
- **Bing `setlang=en` is untested where Bing's interface is not English**: on this network
  Bing was English with or without it.
- **Google's layout varies** between sessions (a Ukrainian layout with `data-im` on 20 grid
  tiles on 2026-11-04, an English one with data only in the embedded block a day later); the
  parser reads both, and a `parse_failed` from the live test is the signal to record again.
- **Each poll parses a Lens page twice** (`parse` calls `page_state`, both decode the embedded
  data): on a live page of up to 10 MiB this costs CPU every 0.5 s while results settle; cache
  the decoded entries per HTML string if it shows (reviewer, non-blocking).
- **Verification pages are frequent for Lens** (most automated uploads on 2026-11-04): M3-16
  should record how often a person has to solve one, and `SKILL.md` (M6-01) should tell the
  person to expect it.
