# 0019. Reverse image search in a local browser by default, official APIs in addition, the agent's browser tool as fallback

- Status: proposed
- Date: 2026-11-03
- Supersedes: ADR-0014 decision 2 (no browser automation); ADR-0014 decisions 1 and 3-6 stand

## Context

Manual mode (ADR-0014 decision 1) takes the person 10-20 minutes per subject: upload the
picture to each engine, copy up to 25 result lines per engine, import them. That suits
validation, not the finished skill. API mode (M3-05) needs a key and covers two engines. The
maintainer set the direction on 2026-11-03 (M3-14): searching through the engines' own web
pages in a local browser becomes the default, the official APIs run in addition when a key is
present, the agent's own browser tool is the fallback, and without any of these the skill
skips reverse search with a notice. The Yandex Cloud Search API stays parked (I-006).

Constraints that shape the design:

- Uploading the picture sends it to a third party (`CLAUDE.md` rule 7): it needs the person's
  opt-in, and only the metadata-free copy leaves the machine (ADR-0014 decision 4).
- Scripts write one envelope per call, deterministic for the same inputs
  (`docs/SCRIPT-CONTRACT.md` section 7); network traffic goes through `irr_common.http`
  (section 8). A browser does not, so this ADR states the exception.
- CI and cloud sessions run no browser and cannot reach the engines; tests run offline.
- Result pages change without notice; a parser for them breaks from time to time.

## Decision

### 1. A new script, `browsersearch.py`

One job: search one engine with the subject's picture in a local browser and write the
engine's results as an `irr.revsearch/1` envelope, the format `fetch.py --candidates` reads.
It is a script of its own, not a `revsearch.py` subcommand, so Playwright is a dependency of
this script only (PEP 723) and the other scripts stay light.

```
browsersearch.py --run DIR --engine {bing,google-lens} --allow-upload
                 [--limit N] [--headless] [--fresh-profile] [--file input/NAME] [--out PATH]
browsersearch.py --run DIR --engine {bing,google-lens} --from-page PATH [--limit N] [--out PATH]
```

- Default output: `search/browsersearch-<engine>-<sha8>.json` (`<sha8>` of the subject).
- `--limit`: results kept, by rank; default 25, at most 50 (one `fetch.py` call takes 50 URLs,
  and each result gives two).
- `--from-page`: parse a saved result page (a file inside the run, for example one this script
  saved, or one the person saved from their own browser with "Save page as") with the engine's
  parser, without starting a browser and without uploading. This is the offline replay used by
  tests and by the Linux replay of validation runbooks, and it needs no `--allow-upload`.

### 2. Engines

`bing` (Bing Visual Search) and `google-lens` (Google Lens). Both accept an upload without an
account. From each, only the results that show the same picture on a page are read: Bing's
"pages including this image", Lens's "exact matches". Visually similar pictures are not read
(as in API mode, ADR-0014 decision 5, Cloud Vision). Not included: Yandex (I-006, and not
reachable everywhere without a VPN), TinEye's web page (TinEye is used through its API) and
Baidu (an index of Chinese-language pages; an idea for later).

### 3. Browser

- Playwright (Python, version pinned in the script header and `pyproject.toml`), Chromium-based
  browsers only. The first available of: installed Google Chrome (`channel="chrome"`), installed
  Microsoft Edge (`channel="msedge"`), Playwright's Chromium (`uvx playwright install chromium`).
  None available: exit 3 with the install hint.
- A visible window where a display exists (Windows and macOS always; Linux when `DISPLAY` or
  `WAYLAND_DISPLAY` is set), else headless; `--headless` forces headless. The person can watch
  what is uploaded and searched.
- The browser keeps its own user agent and settings: no options that change how it identifies
  itself, and no proxy set by the script (the system's settings apply).
- A persistent profile in `.irr-cache/browser-profile/` (next to the HTTP cache, never inside
  a run), so a consent choice made once is kept; `--fresh-profile` uses a temporary profile
  that is deleted afterwards.

### 4. One search

1. The upload copy is the metadata-free copy that `revsearch.py` writes
   (`search/upload/<sha8>.jpg`, `irr_common.media`; for a video, its first keyframe, so
   `intake.py` must have run). `browsersearch.py` writes it the same way when it is missing.
2. Open the engine's search-by-image page and set the copy on its file input.
3. A consent dialog: click the engine's "Reject all" button, found by the engine adapter's fixed
   labels, once; if it cannot be passed, the outcome is `consent`.
4. Wait for the result page, at most 45 s (`timeout` after that).
5. A verification page (a CAPTCHA, an "unusual traffic" notice): the outcome is `blocked`. The
   script neither solves nor waits it out; with a visible window the person may solve it and
   run the command again.
6. Save the result page's HTML (`search/browser/<engine>-<sha8>.html`, at most 5 MiB) and a
   full-page screenshot (`search/browser/<engine>-<sha8>.png`) in the run, then parse the saved
   HTML with the engine's parser (section 5). Close the browser.

One search per engine per call, and the agent calls it once per engine per subject. Navigation
waits for the page's own loading; no request is repeated.

### 5. Parsers

One module per engine, `irr_common/engines/bing_web.py` and `irr_common/engines/lens_web.py`, each
with pure functions on the saved HTML (and the final URL): `parse(html, limit)` returns the
results in page order (page URL, image URL if the page gives one, title), and
`page_state(html, url)` returns `results`, `no_results`, `blocked` or `consent`. Each carries a
version string (`bing-web/1`, `lens-web/1`) that is written to the envelope and bumped whenever
the parser changes. A page that is neither a recognised result page nor one of the other states
gives the outcome `parse_failed`, with the saved page and screenshot for the agent to look at.
Titles are `UntrustedText` (hidden text stripped, length-limited), and URLs go through the same
normalisation as imported results (`revsearch.normalise_url`).

### 6. Output

`irr.revsearch/1` gains two fields, both with defaults, so earlier records still validate and
the schema stays major 1:

- `mode`: `links`, `import`, `api` or `browser` (default `null` for records written before).
- `browser` (only in mode `browser`, else `null`): the parser version, the browser
  (`chrome`, `msedge` or `chromium`, with its version), `headless`, the outcome
  (`ok`, `no_results`, `blocked`, `consent`, `timeout`, `parse_failed`, `unavailable`), and the
  saved page and screenshot as input references.

Candidates are ordinary `irr.revsearch/1` candidates: `engine` `bing` or `google-lens`,
`imported` false, `rank` in page order, `crawl_date` null. Their origin resolves to
`service:<engine>` as for API results (ADR-0015 section 3); like every candidate they are leads,
never evidence (ADR-0014 decision 5).

### 7. Exit codes

- 0: outcome `ok` or `no_results`.
- 2: bad arguments, no keyframes for a video, an unreadable `--from-page` file.
- 3: no browser available; or the outcome `blocked`, `consent`, `timeout`, `parse_failed` or
  `unavailable` (a network error). The envelope is still written, with the outcome, page and
  screenshot, so the agent can see what happened and move to the next provider.
- 4: no `--allow-upload` in browser mode; an `--out` path outside the rules.

### 8. Contract exceptions

`docs/SCRIPT-CONTRACT.md` gains, as for intake's C2PA date (section 7):

- **Section 7 (determinism):** a live browser search depends on what the engine returns at that
  moment. The same saved page gives the same result (`--from-page`), and that is what tests and
  replays use.
- **Section 8 (network):** `browsersearch.py` drives a local browser whose traffic does not go
  through `irr_common.http`. Its envelope's `network` lists the top-level pages it opened (URL and
  HTTP status where the browser reports one). No other script drives a browser.

### 9. Order of providers (procedure in `SKILL.md`, M6-01)

With the person's consent to the upload, the agent runs, for each subject:

1. `browsersearch.py` for `bing` and for `google-lens`;
2. `revsearch.py api` for each engine whose key is in the environment, in addition to step 1;
3. when neither step 1 nor step 2 gave a candidate (every engine `blocked`, `consent`,
   `timeout`, `parse_failed` or `unavailable`, or no browser) and the agent has a browser tool
   of its own: the agent searches Bing and Google Lens in the person's browser, uploading
   `search/upload/<sha8>.jpg` when the tool can attach a local file, else by URL when the
   subject has a public URL (`revsearch.py links --image-url`), copies at most 25 results per
   engine into a results file and runs `revsearch.py import`;
4. otherwise it skips reverse search and says so in its answer, in these words: "Reverse image
   search was not run (<reason>). Earlier copies of this picture were not looked for, so the
   result cannot show that the picture is older than claimed."

Without consent to the upload, steps 1-3 are skipped, and the reason in step 4 says so. Each
candidate list then goes through `fetch.py`, `match.py` and `firstseen.py` as before.

### 10. `doctor.py`

A new informational line `browser`: the channel that would be used (`chrome`, `msedge`,
`chromium`) and its version, or `none` with the install hint. A missing browser is a warning,
not a failure (exit 0): browser mode is one of several providers.

### 11. Services

`docs/DATA-SOURCES.md` records, for Bing and Google Lens in browser mode, the pages used, the
terms of use and the robots.txt that apply to them, with the date checked, as for every service
the skill uses. The person enables browser mode for a subject by allowing the upload.

## Consequences

- Reverse search runs in about a minute per subject without manual steps wherever a Chromium
  browser is installed; manual mode stays available for testing and for agents without either.
- Result pages change: when a parser no longer recognises a page, the outcome is `parse_failed`
  (exit 3), the agent falls back to the next provider, and the parser needs a new version with
  new recorded pages. A `live` test per engine (local only) shows this early.
- An engine can show a verification page to an automated browser; the outcome is `blocked` and
  the next provider takes over. Nothing in the script tries to avoid it.
- Cloud sessions cannot run browser mode; the implementation task needs a local machine to
  record the result pages its tests use.
- Saved result pages are third-party pages: committed fixtures are trimmed to the result
  markup the parser reads (no scripts, no tracking parameters, no cookies, at most 200 KiB
  each), and the run's saved pages stay local like every run output.

## Alternatives considered

- **A `revsearch.py browser` subcommand:** one script for all modes, but every `revsearch.py`
  call would install Playwright.
- **Headless only:** simpler, but the person cannot see what is uploaded, and engines more often
  show verification pages to headless browsers.
- **More engines (Yandex, Baidu, TinEye's web page) now:** Yandex is parked (I-006), TinEye is
  covered by its API, Baidu indexes mostly Chinese-language pages; each can be added later as one
  more adapter and parser.
- **The agent's browser tool as the default:** it depends on a tool the person may not have, and
  on the tool's ability to attach a local file; it stays the fallback.
- **API mode as the default:** needs a key and billing from every person; it runs in addition
  whenever a key is present.
