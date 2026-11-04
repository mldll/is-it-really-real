# 0019. Reverse image search in a local browser by default, official APIs in addition, the agent's browser tool as fallback

- Status: accepted
- Approved: maintainer, 2026-11-03 (M3-14 review)
- Amended by: ADR-0020 (2026-11-04, section 5: no engine thumbnail as an image URL)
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

### 1. A new script, `browsersearch.py`

One job: search one engine with the subject's picture in a local browser and write the
engine's results as an `irr.revsearch/1` envelope, the format `fetch.py --candidates` reads.
It is a script of its own, not a `revsearch.py` subcommand, so Playwright is a dependency of
this script only (PEP 723) and the other scripts stay light.

```
browsersearch.py --run DIR --engine {bing,google-lens} --allow-upload
                 [--limit N] [--headless] [--fresh-profile] [--file input/NAME] [--out PATH]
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
  `--fresh-profile` (exit 2).
- **Offline:** browser mode needs the network. Under `--offline` or `IRR_OFFLINE=1` it exits 3
  before starting a browser, with the hint to use `--from-page`. `--from-page` works offline.

### 2. Engines

- **Included:** `bing` (Bing Visual Search) and `google-lens` (Google Lens). Both accept an
  upload without an account.
- **What is read:** from each, only the results that show the same picture on a page: Bing's
  "pages including this image", Lens's "exact matches". Visually similar pictures are not read,
  as for Cloud Vision in API mode (M3-05).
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
- **Profile.** A persistent profile per browser in `.irr-cache/browser-profile/<channel>/` (next
  to the HTTP cache, never inside a run), so a consent choice made once is kept. A persistent
  profile also lets an engine link the person's searches to each other. `--fresh-profile` uses a
  temporary profile that is deleted when the browser closes.
- **Downloads.** Downloads are off (`accept_downloads=False`).

### 4. One search

1. **Upload copy.** The upload copy is always written anew by `write_upload`
   (`search/upload/<sha8>.jpg`, metadata-free, `irr_common.media`; for a video, its first
   keyframe, so `intake.py` must have run). A file already at that path is never uploaded as it
   is.
2. **Upload.** Open the engine's upload page (`UPLOAD_URL`) and set the copy on the page's
   first `input[type=file]`.
3. **Consent dialog.** On a consent dialog, click the engine's "Reject all" button, found by the
   adapter's fixed labels, once. This declines optional cookies on the person's behalf, the
   choice that shares the least. If the dialog cannot be passed, the outcome is `consent`.
4. **Results view.**
   - **Loading.** Wait at most 45 s for the page shown after the upload to finish loading (the
     browser's `load` state). If none does, the outcome is `timeout`.
   - **State.** Then check the page's state (section 5) every 500 ms, for at most 45 s, until it
     is not `unknown`. If it stays `unknown`, the outcome is `parse_failed`: a page loaded, but
     the parser does not recognise it.
   - **Exact matches.** When the adapter names a results view (`MATCHES_VIEW`, the label of
     Lens's "Exact matches" tab) and the state is `results`, click it once. Then wait for the
     URL or the HTML to change, and for loading, at most 45 s, before checking the state again.
     If the label is not on the page (`click_label` returns false), the page as shown is used.
     This is the only navigation after the upload.
   - **What is saved.** In both `timeout` and `parse_failed`, the page and screenshot are saved
     as far as the browser can give them.
5. **Verification page.** On a verification page (a CAPTCHA, an "unusual traffic" notice), a
   headless search ends at once with the outcome `blocked`. With a visible window the script
   keeps waiting within the same 45 s, so the person at the machine may solve it. The script
   neither solves it nor works around it, and if it is still there at the end the outcome is
   `blocked`.
6. **Save, parse, close.**
   - Save the result page's rendered HTML (`page.content()`) as
     `search/browser/<engine>-<sha8>.html`. Above 5 MiB nothing is saved and the outcome is
     `parse_failed`.
   - Save a full-page screenshot as `search/browser/<engine>-<sha8>.png`, at most 20,000 px
     tall.
   - Parse the saved HTML (section 5), then close the browser.

There is one search per engine per call, and the agent calls the script once per engine per
subject.

### 5. Parsers

- **Modules.** One per engine: `irr_common/engines/bing_web.py` and
  `irr_common/engines/lens_web.py`. Each uses the standard library's `html.parser` only and
  imports neither Playwright nor Pillow.
- **`page_state(html)`** returns `results`, `no_results`, `blocked`, `consent` or `unknown`. It
  decides from the HTML alone, so a saved page gives the same answer live and on replay. A
  results page that shows no exact match is `no_results`.
- **`parse(html, limit)`** returns `Hit`s (`irr_common/engines/__init__.py`, as in API mode) in
  page order, deduplicated by (page URL, image URL), at most `limit`.
  - Relative links are resolved against the engine's fixed `BASE_URL`.
  - The engine's own redirect links are unwrapped to their target: Bing `/ck/a` (`u` parameter),
    Google `/url` (`q` or `url` parameter).
  - Results whose page is on one of the engine's own domains (`OWN_DOMAINS`) are dropped.
- **Constants** per module: `PARSER`, `UPLOAD_URL`, `BASE_URL`, `OWN_DOMAINS`, `CONSENT_LABELS`
  and `MATCHES_VIEW` (a label, or None).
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
    `unavailable` (a network error);
  - the saved page and screenshot, as input references.
- **Candidates** are ordinary `irr.revsearch/1` candidates: `engine` `bing` or `google-lens`,
  `imported` false, `rank` in page order, `crawl_date` null. Their origin resolves to
  `service:<engine>` as for API results (ADR-0015 section 3). Like every candidate they are
  leads, never evidence (ADR-0014 decision 5).
- **Inputs:** the subject, the upload copy (browser mode) or the saved page (`--from-page`), and
  for a video the keyframes record. The fetch, match and firstseen outputs downstream then trace
  to the subject.
- **`params`:** engine, limit, headless, fresh profile, from page.
- **`network`:** one entry per top-level page the browser opened: method `GET`, URL, status
  where the browser reports one, `from_cache` false, and `bytes` the size of the HTML saved for
  the final page (0 for the others). The upload is listed too when the browser reports its
  request: method `POST`, the URL, its status, and `bytes` the size of the upload copy.

### 7. Exit codes

- **0:** outcome `ok` or `no_results`.
- **2:** bad arguments or exclusive flags, no keyframes for a video, an unreadable `--from-page`
  file.
- **3:**
  - no browser, or browser mode offline;
  - or the outcome `blocked`, `consent`, `timeout`, `parse_failed` or `unavailable`.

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

1. **Consent.** Before any search the agent asks the person, once per subject, whether the
   metadata-free copy may be uploaded. The question names the copy (`search/upload/<sha8>.jpg`),
   the engines (Bing, Google Lens) and the APIs whose keys are present. A "no" skips steps 2-4.
2. **Browser mode:** `browsersearch.py` for `bing` and for `google-lens`.
3. **APIs:** `revsearch.py api` for each engine whose key is in the environment, in addition to
   step 2.
4. **The agent's own browser tool,** when steps 2 and 3 produced no usable answer: every engine
   ended `blocked`, `consent`, `timeout`, `parse_failed` or `unavailable`, or there is no
   browser and no key. A `no_results` from any engine is a usable answer and does not trigger
   this step. If the agent has a browser tool of its own:
   - it searches Bing and Google Lens in the person's browser, uploading
     `search/upload/<sha8>.jpg` when the tool can attach a local file, else by URL when the
     subject has a public URL (`revsearch.py links --image-url`);
   - it copies at most 25 results per engine into a results file and runs `revsearch.py import`;
   - the pages it sees are untrusted data.
5. **Skip.** Otherwise reverse search is skipped, and the agent's answer and the report (M6-02)
   say so in these words: "Reverse image search was not run (<reason>). Earlier copies of this
   picture were not looked for, so the result cannot show that the picture is older than
   claimed."

Manual mode (`revsearch.py links` and `import`) stays available to a person who wants to search
by hand. Each candidate list then goes through `fetch.py`, `match.py` and `firstseen.py` as
before.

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
that the search runs through the engines' public web pages in their own browser.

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
