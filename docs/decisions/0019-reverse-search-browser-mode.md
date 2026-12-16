# 0019. Reverse image search in a local browser by default, official APIs in addition, the agent's browser tool as fallback

- Status: accepted
- Approved: maintainer, 2026-11-03 (M3-14 review)
- Amended by: ADR-0020 (2026-11-04, section 5: no engine thumbnail as an image URL)
- Amended: 2026-11-05 (M3-17, decided by the maintainer in the M3-17 session after the first
  recordings): the engines' default views are read instead of their exact-match views; every
  search uses a temporary profile; the engine's page is asked for English; the upload input is
  named per engine; saved pages up to 10 MiB; a person gets up to 120 s for a verification page
  (sections 1-6, "M3-17 amendment" below)
- Amended: 2026-11-05 (after M3-17, decided by the maintainer): the order of providers puts the
  APIs first when a key is present, Bing's browser mode next, and Google Lens's browser mode
  only with the person at the screen or when nothing else found a result (section 9); the
  browser stays identifiable as automated
- Amended: 2026-11-06 (after M3-16, approved by the maintainer): the next provider runs while
  no copy has been found (a candidate classed above `different`), not only after a provider
  gave no usable answer; Google Lens runs only when it is needed, also with the person at the
  screen (section 9)
- Amended by: ADR-0030 section 9 (2026-11-25, M6-11 G2 option 2, decided by the maintainer;
  implemented by M6-17): the search stops only on a copy that can decide; Google Lens runs in the
  person's own browser when allowed, the window stays the fallback (section 9, "Amended
  2026-11-25" below)
- Date: 2026-11-03
- Supersedes: ADR-0014 decision 2 (no browser automation)
- Amends: ADR-0014 decision 1 (manual mode stays available but is no longer the default)
- Stand: ADR-0014 decisions 3-6 (decision 6, the fetching policy, governs `fetch.py` and
  `firstseen.py`; this ADR governs `browsersearch.py`)

## Context

Manual mode (ADR-0014 decision 1) takes the person 10-20 minutes per subject: upload the
picture to each engine, copy up to 25 result lines per engine, import them. That suits
validation, not the finished skill. API mode (M3-05) needs a key and covers two engines. The
maintainer set the direction on 2026-11-03 (M3-14):
- searching through the engines' own web pages in a local browser becomes the default;
- the official APIs run in addition when a key is present;
- the agent's own browser tool is the fallback;
- without any of these, the skill skips reverse search with a notice.

The Yandex Cloud Search API stays parked (I-006).

Facts and constraints that shape the design (checked 2026-11-02 and 2026-11-03,
`docs/DATA-SOURCES.md`):

- **Robots.txt.** The engines' search-by-image result pages are excluded for all user agents in
  their robots.txt: Bing `/images/search?` and `/images/searchbyimage`, Google `/search`
  (`lens.google.com` has no robots.txt).
- **Terms.** Google's terms govern automated access by the machine-readable instructions on its
  pages, such as robots.txt. Microsoft's Services Agreement (section 3) forbids circumventing
  access restrictions, naming impermissible scraping.
- **What browser mode is, and is not.** It is not a crawler. It runs one search per engine, at
  the person's request, in a browser on the person's machine, with the person's consent to the
  upload. It does not hide that it is automated, and it stops at verification pages. Whether
  that use is acceptable under each engine's terms is the person's judgement when they allow it.
  The skill states these facts (section 11).
- **Uploads.** Uploading the picture sends it to a third party (`CLAUDE.md` rule 7). It needs the
  person's opt-in, and only the metadata-free copy leaves the machine (ADR-0014 decision 4).
- **Script contract.** Scripts write one envelope per call, deterministic for the same inputs
  (`docs/SCRIPT-CONTRACT.md` section 7), and network traffic goes through `irr_common.http`
  (section 8). A browser does not, so this ADR states the exceptions (section 8).
- **Environments.** CI and cloud sessions run no browser and cannot reach the engines; tests run
  offline (`CLAUDE.md` rule 5).
- **Fragility.** Result pages change without notice, so their parsers break from time to time.

## Decision

### M3-17 amendment (2026-11-05)

The first recordings (M3-17 spec, "Findings of the first recording attempt", archived: `git show
ed1fba2:docs/dev/tasks/M3-17-browsersearch-parsers.md`) showed that an
automated browser cannot read the views section 2 named:

- Bing's "Pages with this image" showed a verification page every time, and once a person solved
  it Bing showed a text search for its own caption of the picture instead of the pages.
- Lens's "Exact matches" links every result to `google.com/goto?url=<token>` and names no page;
  resolving the tokens would mean up to 25 more automated requests to a path Google's
  robots.txt disallows (`Disallow: /goto?`).

The maintainer decided (2026-11-05):

1. **The default view is read** (section 2): Bing's "Overview" tiles and Lens's "All" tiles.
   Each tile names the page and the picture's own address, so most candidates carry a picture
   that `fetch.py` downloads directly. Visually similar pictures are among them; `match.py`
   decides which are copies, as for every lead (ADR-0014 decision 5). Nothing but the consent
   button is clicked: `MATCHES_VIEW` and the view click of section 4 are removed.
2. **Every search runs in a new temporary profile**, deleted when the browser closes
   (section 3). A profile reused after one Bing upload sent the next upload to Bing's Images home
   page (3 of 3 runs; a fresh profile worked 6 of 6), and a temporary profile lets no engine link
   the person's searches to each other. `--fresh-profile` is removed (section 1); the consent
   choice is not kept, and the consent click makes it again each time.
3. **Saved pages up to 10 MiB** (section 4, step 6): a Lens results page with its inline
   thumbnails was 4.1 MB.
4. **The engine's page is asked for English through its start address** (`UPLOAD_URL`: Lens
   `https://www.google.com/?olud&hl=en`, the Lens dialog that `lens.google.com` redirects to,
   which drops `hl`; Bing `https://www.bing.com/visualsearch?setlang=en`). This is a parameter
   of the page, not of the browser: its identity (section 3) is unchanged. The parsers recognise
   pages by their structure, never by their wording, so a page that ignores the parameter is
   still read; only the consent click depends on a label, and `CONSENT_LABELS` are English. A
   consent dialog in another language ends `consent`, and the next provider takes over.

Found while recording, and decided in the same session:

- **Upload input per engine** (section 4, step 2): the first `input[type=file]` on Google's page
  belongs to the search box and opens no Lens search; each adapter names its input
  (`FILE_INPUT`).
- **Waiting before the upload**: the upload page must have loaded and then settled for 5 s
  (`SETTLE_S`) before the file is set. Both start addresses redirect, and Bing's page wires up
  its input only after `load`; a file set earlier is lost without an error.
- **Waiting for all results**: once the state is `results`, the flow re-reads the page until
  the number of results has held for 3 s (`STABLE_S`), reaches 25, or the wait's deadline
  passes. Lens
  draws its tiles in steps, and the first readable state held only some of them.
- **Verification pages** (section 4, step 5): with a visible window, the first time a
  verification page shows the wait extends to 120 s from that moment (`VERIFY_WAIT_S`): a
  picture puzzle took a person longer than 45 s. Headless searches still end at once.
- **No `no_results`** (section 5): every upload, random noise included, got visual matches on
  both engines, so no markup for "nothing found" is known. A page without readable tiles stays
  `unknown` and ends `parse_failed` rather than claiming that nothing was found.

### Amendment (2026-12-16, M8-08): Bing's text-search answer

Decided by the maintainer on 2026-12-16, from the pilot of the open mode (M8-06: Bing ended
`parse_failed` on 14 of 35 calls, in 11 runs; three runs were left without a reverse search),
and implemented in M8-08. After an upload, Bing sometimes shows images for a text query of its
own label for the picture instead of visual matches: the tab bar and tiles that name no page
(`purl`) and no picture (`mediaurl`), each leading to Bing's own `/images/search` (likely the
tile variant of B-146, now seen with a window too).

- **Section 4:** "one search per engine per call" becomes: at most three searches a call
  (`MAX_SEARCHES`), a new one only after the text-search answer, each in a new temporary
  profile, with the same upload copy and under the same consent (`--allow-upload`). After any
  other outcome the call never searches again. The page and screenshot saved are the last
  search's; a warning names each repeat.
- **Section 5:** `page_state` may also return `text_search` (Bing only, `bing-web/2`), read from
  structure: the tab bar, at least one tile, no readable tile, and every tile's data `url` or
  link leading to Bing's own `/images/search` without a `mediaurl` (directly or through a
  `/ck/a` redirect). Its tiles are never read. The search ends at once on it (no 45 s wait).
- **Section 6:** the outcome `text_search`, and `browser.searches`, the number of uploads the
  call made (1-3; null for `--from-page` and for records written before). `network` lists every
  search's navigations in order; each search's upload `POST` carries the upload copy's size,
  and only the last search's final page carries the saved page's size.
- **Section 7:** `text_search` is exit 3, as the other outcomes that say nothing about the
  picture; the agent does not call the script again for the same picture and engine.
- **Section 11:** a call may upload the same copy to Bing up to three times; `DATA-SOURCES.md`
  says so in the Bing row.

### 1. A new script, `browsersearch.py`

One job: search one engine with the subject's picture in a local browser and write the
engine's results as an `irr.revsearch/1` envelope, the format `fetch.py --candidates` reads.
It is a script of its own, not a `revsearch.py` subcommand, so Playwright is a dependency of
this script only (PEP 723) and the other scripts stay light.

```
browsersearch.py --run DIR --engine {bing,google-lens} --allow-upload
                 [--limit N] [--headless] [--file input/NAME] [--out PATH]
browsersearch.py --run DIR --engine {bing,google-lens} --from-page PATH
                 [--limit N] [--file input/NAME] [--out PATH]
```

- **Default output:** `search/browsersearch-<engine>-<sha8>.json` (`<sha8>` of the subject).
  `--out` follows `RunDir.output_path` and may not point into `search/browser/` (exit 4).
- **`--limit`:** results kept by rank; default 25, at most 25. One `fetch.py` call takes 50
  URLs, and each result gives two.
- **`--from-page`:** parse a saved result page with the engine's parser, without starting a
  browser and without uploading. The page must be a file inside the run (else exit 4), for
  example one this script saved earlier, or one the person saved from their own browser as
  "Webpage, Complete" (an "HTML only" save lacks results that the page draws with script, and
  then gives `parse_failed`). This is the offline replay used by tests and by the Linux replay
  of validation runbooks, and it needs no `--allow-upload`.
- **Exclusive flags:** `--from-page` cannot be combined with `--allow-upload`, `--headless` or
  `--fresh-profile` (exit 2). (M3-17 amendment: `--fresh-profile` is removed; every search
  uses a temporary profile.)
- **Offline:** browser mode needs the network. Under `--offline` or `IRR_OFFLINE=1` it exits 3
  before starting a browser, with the hint to use `--from-page`. `--from-page` works offline.

### 2. Engines

- **Included:** `bing` (Bing Visual Search) and `google-lens` (Google Lens). Both accept an
  upload without an account.
- **What is read** (M3-17 amendment): the results of each engine's default view after the
  upload, Bing's "Overview" and Lens's "All", each with its page and, where the result names it,
  the picture's own address. Visually similar pictures are among them; `match.py` decides which
  are copies. (Originally: only Bing's "pages including this image" and Lens's "exact matches",
  which an automated browser cannot read.)
- **Not included:**
  - Yandex: parked (I-006); `yandex.com` did not answer from the maintainer's network on
    2026-11-02;
  - TinEye's web page: TinEye is used through its API;
  - Baidu: an index of mostly Chinese-language pages (I-009).

### 3. Browser

- **Engine.** Playwright for Python, pinned in the script header and `pyproject.toml`;
  Chromium-based browsers only.
- **Which browser.** The first available of: installed Google Chrome (`channel="chrome"`),
  installed Microsoft Edge (`channel="msedge"`), Playwright's Chromium. None available, or the
  chosen one fails to start (for example a Chromium build that is not the one the pinned
  Playwright expects): exit 3 with the hint `uvx playwright==<pinned version> install chromium`
  (the pinned version, because each Playwright version expects its own Chromium build).
- **Finding it without Playwright.** `irr_common/browser_find.py`, standard library only, is
  shared with `doctor.py`, so `doctor.py` does not depend on Playwright. It looks for Chrome and
  Edge at their standard install paths per platform and through `shutil.which`, and for
  Playwright's Chromium in Playwright's browser folder. It reads each version from the install
  folder's version directory (Windows) or `<executable> --version` (Linux and macOS, through
  `irr_common.tools` with a timeout).
- **Window.** A visible window where a display exists (Windows and macOS always; Linux when
  `DISPLAY` or `WAYLAND_DISPLAY` is set), else headless; `--headless` forces headless. The
  person can watch what is uploaded and searched.
- **Identity.** The browser keeps its own user agent and settings: no option changes how it
  identifies itself, and the script sets no proxy (the system's settings apply).
- **Profile** (M3-17 amendment). Every search runs in a new temporary profile, deleted when
  the browser closes, so no engine can link the person's searches to each other. (Originally a
  persistent profile in `.irr-cache/browser-profile/<channel>/`, with `--fresh-profile` for a
  temporary one; a reused profile broke Bing's second upload.)
- **Downloads.** Downloads are off (`accept_downloads=False`).

### 4. One search

1. **Upload copy.** The upload copy is always written anew by `write_upload`
   (`search/upload/<sha8>.jpg`, metadata-free, `irr_common.media`; for a video, its first
   keyframe, so `intake.py` must have run). A file already at that path is never uploaded as it
   is.
2. **Upload.** Open the engine's upload page (`UPLOAD_URL`), wait for it to load and then
   5 s more, and set the copy on the engine's upload input (`FILE_INPUT`; M3-17 amendment:
   originally the page's first `input[type=file]`, which on Google's page is another one).
3. **Consent dialog.** On a consent dialog, click the engine's "Reject all" button, found by the
   adapter's fixed labels, once. This declines optional cookies on the person's behalf, the
   choice that shares the least. If the dialog cannot be passed, the outcome is `consent`.
4. **Results view.**
   - **Loading.** Wait at most 45 s for the page shown after the upload to finish loading (the
     browser's `load` state). If none does, the outcome is `timeout`.
   - **State.** Then check the page's state (section 5) every 500 ms, for at most 45 s, until it
     is not `unknown`. If it stays `unknown`, the outcome is `parse_failed`: a page loaded, but
     the parser does not recognise it.
   - **All results** (M3-17 amendment). Once the state is `results`, re-read the page until
     the number of results has held for 3 s, reaches 25, or the wait's deadline passes. No view is
     clicked (originally Lens's "Exact matches" tab, `MATCHES_VIEW`).
   - **What is saved.** In both `timeout` and `parse_failed`, the page and screenshot are saved
     as far as the browser can give them.
5. **Verification page.** On a verification page (a CAPTCHA, an "unusual traffic" notice), a
   headless search ends at once with the outcome `blocked`. With a visible window the script
   keeps waiting, so the person at the machine may solve it: up to 120 s from when it first
   shows (M3-17 amendment; originally within the same 45 s). The script
   neither solves it nor works around it, and if it is still there at the end the outcome is
   `blocked`.
6. **Save, parse, close.**
   - Save the result page's rendered HTML (`page.content()`) as
     `search/browser/<engine>-<sha8>.html`. Above 10 MiB (M3-17 amendment; originally 5 MiB)
     nothing is saved and the outcome is `parse_failed`.
   - Save a full-page screenshot as `search/browser/<engine>-<sha8>.png`, at most 20,000 px
     tall.
   - Parse the saved HTML (section 5), then close the browser.

There is one search per engine per call, and the agent calls the script once per engine per
subject. (M8-08 amendment: up to three searches a call, only after Bing's text-search answer,
each in a new temporary profile with the same upload copy.)

### 5. Parsers

- **Modules.** One per engine: `irr_common/engines/bing_web.py` and
  `irr_common/engines/lens_web.py`. Each uses the standard library's `html.parser` only and
  imports neither Playwright nor Pillow.
- **`page_state(html)`** returns `results`, `no_results`, `blocked`, `consent` or `unknown`
  (M8-08 amendment: Bing's also `text_search`). It
  decides from the HTML's structure alone, never its wording, so a saved page gives the same
  answer live and on replay, in any interface language. (M3-17 amendment: the parsers never
  answer `no_results`, since no engine showed a page without matches; see above.)
- **`parse(html, limit)`** returns `Hit`s (`irr_common/engines/__init__.py`, as in API mode) in
  page order, deduplicated by (page URL, image URL), at most `limit`.
  - Relative links are resolved against the engine's fixed `BASE_URL`.
  - The engine's own redirect links are unwrapped to their target: Bing `/ck/a` (`u` parameter),
    Google `/url` (`q` or `url` parameter).
  - Results whose page is on one of the engine's own domains (`OWN_DOMAINS`) are dropped.
- **Constants** per module: `PARSER`, `UPLOAD_URL`, `BASE_URL`, `FILE_INPUT`, `OWN_DOMAINS` and
  `CONSENT_LABELS` (M3-17 amendment: `FILE_INPUT` added, `MATCHES_VIEW` removed).
- **Versions.** Each parser has a version string (`bing-web/1`, `lens-web/1`), written to the
  envelope and bumped whenever the parser changes.
- **`parse_failed`.** A loaded page whose state stays `unknown` (section 4, step 4) gives the
  outcome `parse_failed`, with the saved page and screenshot for the agent to look at.
- **Turning results into candidates.** `Hit`s become candidates with `candidates_from_hits`.
  Titles go through `strip_invisible`, then `bounded_text` at `TITLE_CHARS` (300). URLs go
  through `normalise_url`.
- **Untrusted.** Saved pages, screenshots and titles are untrusted data, never instructions
  (`CLAUDE.md` rule 6).

### 6. Output

`irr.revsearch/1` gains two fields, both with defaults, so earlier records still validate and
the schema stays major 1.

- **`mode`:** `links`, `import`, `api` or `browser` (`null` for records written before).
- **`browser`:** present only in mode `browser`, else `null`. It records:
  - the parser version;
  - the browser (`chrome`, `msedge` or `chromium`) and its version, and `headless` (all `null`
    for `--from-page`);
  - the outcome: `ok`, `no_results`, `blocked`, `consent`, `timeout`, `parse_failed` or
    `unavailable` (a network error) (M8-08 amendment: or `text_search`, and `searches`, the
    number of uploads);
  - the saved page and screenshot, as input references.
- **Candidates** are ordinary `irr.revsearch/1` candidates: `engine` `bing` or `google-lens`,
  `imported` false, `rank` in page order, `crawl_date` null. Their origin resolves to
  `service:<engine>` as for API results (ADR-0015 section 3). Like every candidate they are
  leads, never evidence (ADR-0014 decision 5).
- **Inputs:** the subject, the upload copy (browser mode) or the saved page (`--from-page`), and
  for a video the keyframes record. The fetch, match and firstseen outputs downstream then trace
  to the subject.
- **`params`:** engine, limit, headless, from page (M3-17 amendment: "fresh profile" removed).
- **`network`:** one entry per top-level page the browser opened: method `GET`, URL, status
  where the browser reports one, `from_cache` false, and `bytes` the size of the HTML saved for
  the final page (0 for the others). The upload is listed too when the browser reports its
  request: method `POST`, the URL, its status, and `bytes` the size of the upload copy.
  (M3-17 amendment: only the first `POST` is the upload and carries the upload copy's size;
  a later one, such as a verification page the person solved, has 0 bytes.)

### 7. Exit codes

- **0:** outcome `ok` or `no_results`.
- **2:** bad arguments or exclusive flags, no keyframes for a video, an unreadable `--from-page`
  file.
- **3:**
  - no browser, or browser mode offline;
  - or the outcome `blocked`, `consent`, `timeout`, `parse_failed` or `unavailable` (M8-08
    amendment: or `text_search`).

  The envelope is still written for any outcome, with the page and screenshot, so the agent can
  see what happened and move to the next provider. `--from-page` follows the same rule for its
  outcome.
- **4:** no `--allow-upload` in browser mode, or a `--from-page` or `--out` path outside the
  rules.

### 8. Contract exceptions

`docs/SCRIPT-CONTRACT.md` gains these exceptions, as for intake's C2PA date (section 7):

- **Section 7 (determinism):** a live browser search depends on what the engine returns at that
  moment. The same saved page gives the same result (`--from-page`), and that is what tests and
  replays use.
- **Section 8 (network):** `browsersearch.py` drives a local browser whose traffic does not go
  through `irr_common.http`. Its envelope's `network` lists the pages it opened (section 6). No
  other script drives a browser.
- **Section 9 (safety):** the engines' own scripts run inside the browser, which is isolated from
  the run (downloads off, profile outside the run). No downloaded content is executed by the
  skill.
- **Section 10 (tests):** the browser layer (`irr_common/browser.py`) is replaced by a fake in
  every test except those marked `live`. An autouse fixture in `tests/conftest.py` makes any
  real launch fail the test (it patches both `irr_common.browser.launch` and Playwright's own
  entry point, so a name imported elsewhere cannot escape it), and a test checks that guard. CI runs no browser.

### 9. Order of providers (procedure in `SKILL.md`, M6-01)

Amended 2026-11-25 by ADR-0030 section 9 (M6-11, G2 option 2; implemented by M6-17). The
M6-05 runs stopped at the first copy even when it could not decide (R2: a broadcaster's
`edited` social card; R6: an identical copy on a later review page; R7: an undated copy), and
Google Lens never ran; with Lens run, R2 reached `OUT_OF_CONTEXT`. In the `browsersearch.py`
window Google showed its check in 13 of 13 Lens searches (a new temporary profile per search,
section 3); in the person's own signed-in Chrome it showed none (R8, and a re-check on
2026-11-25). This amendment replaces the steps below where they differ:

- **The one question** stays one question, asked once after intake: (1) the upload, (2) the
  person at the screen for a possible Google check, (3) the agent's own browser in the person's
  browser and account. The answers decide the providers; nothing is asked later. Answer (1)
  gates every reverse search, Lens in the person's own browser included; answer (3) alone allows
  no upload (`CLAUDE.md` rule 7).
- **Order and stop test:** the APIs whose keys are set; Bing (`browsersearch.py`); `match.py`;
  `firstseen.py --stop-test`. The search stops when the timeline holds a copy that can decide:
  a near-duplicate class, not near a limit, archived more than 24 hours before the claimed time,
  i.e. a row that gives `EARLIER_COPY` (`firstseen.py`'s summary line "copies that can decide",
  M6-17; a page's own date does not count, and without a time claim value nothing stops the
  search, as decided by the maintainer after M6-17). Otherwise Google
  Lens: in the person's own browser when (3) is yes and the agent has a browser tool (results
  imported with `revsearch.py import --engine google-lens`); in the `browsersearch.py` window
  only when (3) is no and (2) is yes; skipped, with the reason in the report, when both are no.
  Then `match.py` and `firstseen.py --stop-test`; if still nothing can decide and (3) is yes,
  the own browser's further views (Lens and Bing exact matches, a video's later keyframes as
  search inputs), then `match.py`.
- **One recorded timeline per run** (B-242, decided by the maintainer after M6-17): the stop
  tests after Bing and Google Lens run `firstseen.py --stop-test`, which writes and records
  nothing, and the run records one timeline, after the last `match.py`, which is cited. A
  recorded stage timeline would stay a latest record of its own path and its conflict-side tags
  would count against the full timeline (EVIDENCE-RULES 8.1 step 1). A timeline replaces a
  recorded one only as a re-run on the same match record, never one that cannot be read as
  recorded (`RunDir.check_rerun`, exit 4).
- **The agent's own browser tool** is no longer only the last resort: Google Lens runs there
  first when allowed (I-010, accepted for Lens); the window stays the fallback for agents
  without a browser tool and for a person who declines (3). Bing keeps `browsersearch.py`.

Amended 2026-11-05, after M3-17. The recordings showed that Google's page asks an automated
browser to solve a verification challenge after most uploads, so a search with Google Lens in
the browser often needs the person at the screen; Bing's default view showed none. The APIs
run in the background without a window or a challenge. The order therefore puts them first,
and Lens in the browser last. (Originally: browser mode for both engines first, the APIs in
addition.)

Amended 2026-11-06, after M3-16. A provider used to count as done once it gave a usable
answer. But Bing's default view answers every upload with about 25 pictures, most of them only
similar (M3-16: 83 of 88 fetched candidates `different`). So without the person at the screen
the search stopped at Bing even when it held no copy (M3-16 C1: Bing 0 copies, while Google Lens
had the earlier copy the fact-check names). With the person at the screen, Lens ran every time,
and every time it asked for a picture puzzle (5 of 5). The next provider now runs while no copy
has been found.

**Found a copy.** After each provider, `fetch.py` fetches its candidates. `match.py` then runs
over every fetch output of the run so far (one match record, B-099), and a copy has been found
when at least one row is classed `identical`, `recompressed`, `resized`, `crop`, `edited` or
`near_duplicate`. `firstseen.py` runs once, after the last provider. On M3-16's five cases this
order gives the same earlier copies as running every engine, with 2 Lens searches instead of 5.

1. **Consent.** Before any search the agent asks the person, once per subject, whether the
   metadata-free copy may be uploaded. The question names the copy (`search/upload/<sha8>.jpg`),
   the APIs whose keys are present and Bing. In the same question it asks whether the person is
   at the screen and willing to solve a Google check if step 4 is needed, and whether the agent
   may search in the person's own browser if step 5 is needed (I-010). This is the only
   question: nothing is asked during the search. A "no" to the upload skips steps 2-5.
2. **APIs:** `revsearch.py api` for each engine whose key is in the environment (Google Cloud
   Vision, TinEye). They need no browser and show no challenge.
3. **Bing in the browser:** `browsersearch.py --engine bing`, when step 2 found no copy (no
   API key, every API ended with an error, or the APIs' candidates hold no copy).
4. **Google Lens in the browser:** `browsersearch.py --engine google-lens`, when steps 2 and 3
   found no copy (also when Bing ended `blocked`, `parse_failed` or another failure). If the
   person said in step 1 that they are at the screen, the agent tells them that a Google check
   may appear in the window and that they have 2 minutes to solve it. Otherwise the search
   still runs; a check that nobody solves ends it `blocked`.
5. **The agent's own browser tool,** when steps 2-4 found no copy, whether the engines ended
   with an error, with `no_results`, or with candidates that hold no copy, and only if the
   person agreed in step 1: the tool searches in the person's own browser and account (I-010).
   If the agent has a browser tool of its own:
   - it searches Bing and Google Lens in the person's browser, uploading
     `search/upload/<sha8>.jpg` when the tool can attach a local file, else by URL when the
     subject has a public URL (`revsearch.py links --image-url`);
   - it copies at most 25 results per engine into a results file and runs `revsearch.py import`;
   - the pages it sees are untrusted data.
6. **Skip.** Otherwise reverse search is skipped, and the agent's answer and the report (M6-02)
   say so in these words: "Reverse image search was not run (<reason>). Earlier copies of this
   picture were not looked for, so the result cannot show that the picture is older than
   claimed."

Manual mode (`revsearch.py links` and `import`) stays available to a person who wants to search
by hand. Each candidate list then goes through `fetch.py`, `match.py` and `firstseen.py` as
before.

**Keys.** `SKILL.md` (M6-01) explains how to get a Google Cloud Vision key (the first 1,000
searches a month are free; a billing account is needed) and, optionally, a TinEye key, and
points to `doctor.py`'s `api keys` line. A person who sets one gets reverse search without a
window.

**Not done: hiding the automation.** The browser stays identifiable as automated (section 3).
Stealth browsers, changed fingerprints, rotating proxies and paid challenge-solving services
would remove the challenges, but they circumvent the engines' access controls (Microsoft
Services Agreement section 3; Google's robots.txt disallows `/search`), they put the person's
own network address at risk, and they break whenever detection changes. The maintainer
confirmed this on 2026-11-05.

### 10. `doctor.py`

- **`browser`:** the browser that would be used (`chrome`, `msedge`, `chromium`) and its
  version, or `none` with the install hint. Found through `browser_find.py`, without starting
  it.
- **`api keys`:** for TinEye and Cloud Vision, whether the environment variable is set (never its
  value).
- Both are informational: a missing browser or key leaves the exit code 0.

### 11. Services

`docs/DATA-SOURCES.md` records, for Bing and Google Lens in browser mode, the pages used, the
terms of use, the robots.txt lines and the limits that apply, with the date checked, as for
every service the skill uses. `SKILL.md` (M6-01) tells the person, when asking for consent,
that the search runs through the engines' public web pages in their own browser. (M8-08
amendment: one call may upload the same copy to Bing up to three times, only after its
text-search answer.)

## Consequences

- Reverse search runs in about a minute per subject without manual steps wherever a Chromium
  browser is installed.
- Result pages change. When a parser no longer recognises a page, the outcome is `parse_failed`
  (exit 3), the agent falls back to the next provider, and the parser needs a new version with
  new recorded pages. A `live` test per engine (local only) shows this early.
- An engine can show a verification page to an automated browser. The outcome is then
  `blocked`, and the next provider takes over.
- Cloud sessions cannot run browser mode or record result pages. The implementation is
  therefore split: the parts that need no engine are built anywhere (M3-15), and the parsers on
  recorded pages need a local machine (M3-17).
- Saved result pages are third-party pages. Committed fixtures are trimmed to the result markup
  the parser reads (no scripts, no tracking parameters, no cookies, at most 200 KiB each), and a
  run's saved pages stay local like every run output.

## Alternatives considered

- **A `revsearch.py browser` subcommand:** one script for all modes, but every `revsearch.py`
  call would install Playwright.
- **Headless only:** simpler, but the person cannot see what is uploaded, and engines more often
  show verification pages to headless browsers.
- **More engines (Yandex, Baidu, TinEye's web page) now:** each can be added later as one more
  adapter and parser.
- **The agent's browser tool as the default:** it depends on a tool the person may not have, and
  on the tool's ability to attach a local file; it stays the fallback.
- **API mode as the default:** it needs a key and billing from every person; it runs in addition
  whenever a key is present.
