# M3-15: `browsersearch.py` core: browser layer, flow, outputs, `doctor.py` (no engine parsers)

- Status: done
- Tags: none
- Depends on: M3-14 (ADR-0019 accepted), M3-05
- Read first: ADR-0019 (all of it), ADR-0014, ADR-0015 section 3, `docs/SCRIPT-CONTRACT.md`,
  `skills/is-it-really-real/scripts/revsearch.py`, `irr_common/revsearch_model.py`,
  `irr_common/engines/__init__.py`, `irr_common/gates/revsearch.py`, `irr_common/untrusted.py`,
  `irr_common/tools.py`, `doctor.py`, `tests/conftest.py`, `docs/TESTING.md`

## Goal

Everything of ADR-0019 that needs no engine: the shared helpers, the model fields, finding and
driving the browser, the search flow, outcomes, outputs and exit codes, `--from-page`,
`doctor.py`, the contract exceptions and the test guard. It is built and tested offline with a
fake browser layer and a fake engine adapter, so any session can do it. M3-17 adds the Bing and
Google Lens parsers on recorded pages, on a local machine.

## Interface

- **CLI, outcomes, exit codes, output fields, `params`, `inputs` and `network`:** exactly ADR-0019
  sections 1, 3, 4, 6 and 7.
- **`irr_common/revsearch_common.py`:** moved from `revsearch.py` with unchanged behaviour:
  `normalise_url`, `display_domain`, `choose_subject`, `first_keyframe`, `write_upload`,
  `candidates_from_hits`, `TITLE_CHARS`. One change: `candidates_from_hits` passes every title
  through `strip_invisible` before `bounded_text`, in all modes.
  - `revsearch.py` imports them from there.
  - The tests that used them through `revsearch` (`tests/test_revsearch.py`,
    `tests/test_revsearch_api.py`) import them from `irr_common.revsearch_common` (no
    re-exports).
- **`irr_common/revsearch_model.py`:**
  - `RevsearchResult.mode: Literal["links", "import", "api", "browser"] | None = None`;
  - `RevsearchResult.browser: BrowserSearch | None = None`;
  - `BrowserSearch` (`extra="forbid"`):
    - `parser: str`;
    - `browser: Literal["chrome", "msedge", "chromium"] | None`;
    - `browser_version: str | None`;
    - `headless: bool | None`;
    - `outcome: Literal["ok", "no_results", "blocked", "consent", "timeout", "parse_failed",
      "unavailable"]`;
    - `page: InputRef | None`;
    - `screenshot: InputRef | None`.
  - `revsearch.py` sets `mode` to `links`, `import` or `api`.
- **`irr_common/browser_find.py`** (standard library and `irr_common.tools` only):
  - `BrowserChoice(channel, version, executable)` (a frozen dataclass);
  - `find_browsers() -> list[BrowserChoice]` in the order chrome, msedge, chromium, as ADR-0019
    section 3 says;
  - `PLAYWRIGHT_VERSION: str`, the pinned version, used in the install hint
    `uvx playwright==<PLAYWRIGHT_VERSION> install chromium`.
- **`irr_common/browser.py`** (the only module that imports Playwright):
  - `class BrowserSession(Protocol)`:
    - `goto(url: str) -> int | None` (the HTTP status if reported);
    - `set_file(path: Path) -> None` (on the first `input[type=file]`);
    - `click_label(labels: Sequence[str]) -> bool` (clicks the first visible button or link
      whose text equals a label);
    - `wait_loaded(timeout_s: float) -> bool` (the browser's `load` state reached);
    - `url() -> str`;
    - `content() -> str`;
    - `screenshot(path: Path, max_height: int) -> None`;
    - `close() -> None`.
  - `launch(choice: BrowserChoice, *, headless: bool, profile_dir: Path | None) -> BrowserSession`.
    `profile_dir` None means a temporary profile, deleted on `close()`. Downloads are off.
- **Engine adapter** (a module in `irr_common/engines/`), with:
  - the constants `PARSER`, `UPLOAD_URL`, `BASE_URL`, `OWN_DOMAINS`, `CONSENT_LABELS` and
    `MATCHES_VIEW`;
  - `page_state(html: str) -> Literal["results", "no_results", "blocked", "consent",
    "unknown"]`;
  - `parse(html: str, limit: int) -> list[Hit]`.

  In this task `bing_web.py` and `lens_web.py` hold their constants. Their `page_state` returns
  `unknown` and their `parse` returns `[]`, with a docstring "parser added in M3-17". A real
  search with them therefore ends `parse_failed`, which is the intended state until M3-17.
- **`irr_common/engines/web_common.py`** (standard library and `irr_common.origin`), the helpers
  both parsers use:
  - `unwrap_redirect(url: str) -> str` (Bing `/ck/a?...&u=a1<base64url>`, Google
    `/url?q=` or `?url=`; anything else unchanged);
  - `resolve(base_url: str, href: str) -> str`;
  - `keep(hits: list[Hit], own_domains: frozenset[str], limit: int) -> list[Hit]`: unwrap,
    drop own domains (registrable domain, `irr_common.origin`), deduplicate by (page URL, image
    URL), keep page order, cut at `limit`;
  - an `html.parser`-based collector of elements by tag and attributes, for the parsers.
- **`browsersearch.py`:** the flow of ADR-0019 section 4 through `BrowserSession`, the adapter
  chosen by `--engine`, and `candidates_from_hits`.
  - `--help` says what results do not mean: "results are leads, not evidence; `no_results` is
    not evidence that no copy exists; `blocked`, `consent`, `timeout` and `parse_failed` say
    nothing about the picture".
  - Summary lines: engine, outcome, number of candidates, saved page and screenshot, and "results
    are leads; fetch.py, match.py and firstseen.py check them".
- **`doctor.py`:** the `browser` and `api keys` lines of ADR-0019 section 10, informational,
  through `browser_find.py`. `doctor.py` gains no Playwright dependency; the inline-dependency
  check passes.

## Deliverables

1. The modules and script above, with Playwright pinned in `browsersearch.py`'s PEP 723 header and
   in `pyproject.toml`.
2. The contract exceptions of ADR-0019 section 8 in `docs/SCRIPT-CONTRACT.md` sections 7-10.
3. Docs:
   - `docs/ARCHITECTURE.md`:
     - the script inventory, with a `browsersearch.py` row, and the `revsearch.py` row no
       longer saying "no browser automation";
     - the run layout (`search/browser/`);
     - the `irr_common` entries;
     - `.irr-cache/browser-profile/`.
   - `docs/DATA-SOURCES.md`: a Playwright row under local tools and libraries.
   - `docs/dev/DEV-SETUP.md`: the pinned install hint, in place of `uvx playwright install
     chromium`.
   - `docs/TESTING.md`: the fake browser layer, the fake adapter, and the guard.
4. Tests, all offline (`tests/test_browsersearch.py`, `tests/test_browser_find.py`,
   `tests/test_revsearch_web_common.py`, and changes to `tests/test_revsearch*.py`,
   `tests/test_doctor.py`, `tests/conftest.py`):
   - a fake `BrowserSession` that plays a scripted sequence of pages and records calls;
   - a fake adapter (`tests/fixtures/fake_web.py`) whose `page_state` and `parse` read simple
     marker pages;
   - an autouse fixture that makes `irr_common.browser.launch` and Playwright's
     `sync_playwright` fail the test unless it is marked `live`, and a test of that guard that
     runs `browsersearch.main` with a real `find_browsers` result.

## Acceptance criteria

1. **Choosing the browser.** With `find_browsers` stubbed: chrome is preferred over msedge over
   chromium. With none, or when `launch` raises: exit 3, the pinned install hint, no envelope.
2. **Window.** Headless is the default only on Linux without `DISPLAY` and `WAYLAND_DISPLAY`
   (environment stubbed); `--headless` forces it.
3. **Outcomes.** Scripted pages give these outcomes and exit codes, each with an envelope (page
   and screenshot where a page existed):
   - `ok` (exit 0) and `no_results` (exit 0);
   - `blocked`: headless at once; visible after the wait; exit 3;
   - `consent`: a consent page that stays after the one click; exit 3;
   - `timeout`: `wait_loaded` returns false (the waits shortened in tests); exit 3;
   - `parse_failed`: a loaded page that stays `unknown`, or HTML over 5 MiB, which is not
     saved; exit 3;
   - `unavailable`: the session raises a network error; exit 3.
4. **Consent click.** A consent page followed by a results page gives `ok`, with exactly one
   `click_label(CONSENT_LABELS)`.
5. **Results view.**
   - With `MATCHES_VIEW` set and the state `results`, the flow clicks it once, waits for the URL
     or HTML to change, and checks the state again.
   - If `click_label` returns false, the page as shown is used.
   - With `MATCHES_VIEW` None, nothing is clicked.
6. **Saved files.** The page and screenshot are written to `search/browser/<engine>-<sha8>.html`
   and `.png`, and listed as input references in `browser`. The screenshot call gets
   `max_height=20000`.
7. **Network.** One `GET` entry per page opened, the final one with `bytes` equal to the saved
   HTML's size, and a `POST` entry for the upload when the session reports it.
8. **Profile.** The profile is `.irr-cache/browser-profile/<channel>/` by default; with
   `--fresh-profile`, `launch` gets None and no profile folder remains afterwards.
9. **Candidates.** From the fake adapter's hits:
   - candidates `K1..Kn`: `engine` the engine, `imported` false, `rank` 1..n, `crawl_date`
     null;
   - titles stripped of invisible characters and cut to 300 characters, as `UntrustedText`;
   - URLs normalised;
   - `--limit` keeps the first N; a limit below 1 or above 25 is exit 2.
10. **Helpers.** `unwrap_redirect`, `resolve` and `keep` handle Bing and Google redirect links, an
    engine's own domains, duplicates and relative links (table tests).
11. **Upload consent and copy.**
    - Browser mode without `--allow-upload`: exit 4, no launch.
    - The uploaded file is always a fresh `write_upload` copy: a file with EXIF placed at
      `search/upload/<sha8>.jpg` beforehand is replaced, and the uploaded file has no metadata.
    - For a video, the first keyframe; without keyframes, exit 2.
12. **Offline.** `--offline` or `IRR_OFFLINE=1` in browser mode: exit 3 with the `--from-page`
    hint, no launch.
13. **`--from-page`.**
    - A marker page inside the run gives the envelope, with `browser` fields null except
      `parser`, the outcome, and `page`.
    - The same page twice gives the same `result`.
    - A path outside the run is exit 4; combined with `--allow-upload`, `--headless` or
      `--fresh-profile` it is exit 2.
14. **Paths.** `--out` into `search/browser/` is exit 4.
15. **Downstream.**
    - `fetch.py --candidates` accepts the envelope;
    - its inputs include the subject (`traces_to_subject`);
    - the candidates' origin resolves to `service:bing` or `service:google-lens`.
16. **Compatibility.** An `irr.revsearch/1` envelope without `mode` and `browser` validates; all
    `revsearch.py` tests pass, and its envelopes carry `mode`.
17. **`doctor.py`.** The `browser` line names the browser found (from `find_browsers`, stubbed)
    or `none` with the hint. The `api keys` line says `set` or `not set` per key, never the
    value. Exit code unchanged.
18. **Contract.** `verify.sh` passes, including mypy for win32 and the inline-dependency check
    (Playwright only in `browsersearch.py`'s header); `--help` contains the meaning text.

## Out of scope

The Bing and Google Lens parsers and recorded pages (M3-17); `SKILL.md` (M6-01, B-103); the
report (M6-02, B-104).

## Decisions

- **Playwright 1.64.0**, the newest release older than two weeks on 2026-11-04 (1.64.1 was
  newer), pinned with `==` in `browsersearch.py`'s header, `pyproject.toml` and
  `browser_find.PLAYWRIGHT_VERSION`; a test keeps the three equal and checks that no other
  script header names Playwright.
- **`BrowserSession.navigations()`** was added to the protocol of the spec. The network log of
  ADR-0019 section 6 needs the top-level pages the browser opened, with their method and
  status; the Playwright session collects them from main-frame navigation responses (an upload
  form's `POST` included when the browser reports it).
- **`irr_common/browser.py` imports Playwright inside `launch` and the session methods.** The
  protocol, `Navigation` and the errors (`BrowserStartError`, `BrowserNetworkError`) are then
  usable without Playwright installed; it stays the only module that imports it (a test).
- **A results page the parser reads nothing from is `parse_failed`**, never `ok` with no
  candidates: `page_state` said `results`, so an empty parse means the parser no longer reads
  the page (ADR-0019 "Consequences"), with a warning in the envelope.
- **Order of checks in browser mode:** `--limit` and the exclusive flags (exit 2), then
  `--allow-upload` (exit 4), offline (exit 3), `--out` (exit 4), finding a browser (exit 3), the
  upload copy (exit 2 for a video without keyframes), then the launch: nothing is written
  before a browser is found.
- **The flow's waits** use one 45 s deadline for the state checks after loading (the wait after
  a consent click, polling and a visible verification page all share it) and one fresh 45 s
  deadline for the results-view click (waiting for the change, for loading and the state checks
  after it), as ADR-0019 section 4 says; `browsersearch.clock`, `sleep`, `WAIT_S` and `POLL_S`
  are module attributes so tests shorten them (review finding: the consent wait first took a
  full 45 s of its own).
- **Every Playwright error in the session becomes BrowserNetworkError** (outcome
  `unavailable`, the envelope still written): an unreachable page, a closed window, a file input
  or button that is gone, a failed screenshot, Chromium's `chrome-error://` page. `content()`
  first waits out a page that is still navigating (up to 10 s). A driver or browser that does
  not start is BrowserStartError (exit 3 with the hint), and the hint also names a profile held
  by another browser (two searches at once share `browser-profile/<channel>/`). Tested over a
  fake Playwright object in `tests/test_browser_session.py`, with the temporary profile's
  deletion on close and on a failed start (review findings).
- **Screenshots are capped at 4000 px wide** as well as 20,000 px tall.
- **`--from-page` checks the file size with `stat()`** before reading; a page over 5 MiB is
  hashed and listed but not read.
- **Titles that are empty after stripping become `null`** (`candidates_from_hits`), in all
  modes: an empty string is no title.
- **`click_label` also tries the `tab` role**, besides buttons and links: the Lens "Exact
  matches" view is a tab on some layouts.
- **The guard also patches `async_playwright`.**
- **The consent dialog** is handled where it shows after the upload (the state checks); a
  dialog over the upload page itself does not stop `set_input_files`, which needs no click.
- **`--out` refuses `search/browser/`, `search/upload/` and `search/imported/`**, and
  `revsearch.py` now also refuses `search/browser/`, so no envelope can replace a saved page.
- **`doctor.py`'s `browser` check** is `WARN` with the install hint when no browser is found
  and `OK` otherwise; `api keys` is always `OK` and names each variable as `set` or `not set`.
  Both are informational (`required: false`). `Environment.find_browsers` is injectable.
- **`browser_find`** reads Playwright's browser folder from `PLAYWRIGHT_BROWSERS_PATH` or the
  per-platform default and takes the newest `chromium-<revision>` build; whether it is the build
  the pinned Playwright expects shows only at launch (exit 3 with the hint), as ADR-0019 says.
- **Engine constants in the stubs** (M3-17 confirms them on recorded pages): Bing
  `UPLOAD_URL` `https://www.bing.com/visualsearch`, own domains `bing.com`, `bing.net`,
  `microsoft.com`, `msn.com`, consent labels "Reject", "Reject all", no results view; Lens
  `UPLOAD_URL` `https://lens.google.com/`, own domains `google.com`, `gstatic.com`,
  `googleusercontent.com`, consent label "Reject all", results view "Exact matches".

## Outcome

`browsersearch.py` runs the ADR-0019 flow through `irr_common/browser.py` (the only Playwright
import; `BrowserSession` protocol, persistent or temporary profile, every error translated),
finds the browser with `irr_common/browser_find.py` (shared with `doctor.py`, which gains the
`browser` and `api keys` lines), and writes `irr.revsearch/1` with `mode: browser` and the
`browser` record, the saved page and screenshot in `search/browser/`. `--from-page` parses a
saved page offline. The shared helpers moved to `irr_common/revsearch_common.py`; `revsearch.py`
sets `mode`. `engines/web_common.py` holds the parser helpers; `bing_web.py` and `lens_web.py`
hold their constants, with parsers in M3-17 (until then a live search ends `parse_failed`).
Offline tests use a fake session, a fake adapter, a fake Playwright object and an autouse guard.

## Follow-ups

- **M3-17, Lens `page_state`:** after the "Exact matches" click the flow returns as soon as the
  URL or HTML changes and the state is `results`; live pages change their HTML by script almost
  at once, so `lens_web.page_state` must return `unknown` unless the exact-matches view is the
  active one, or the default view would be parsed.
- **M3-17, network log:** uploads sent by XHR or `fetch` (likely for both engines) are not
  navigations and do not appear in `network`; if the final navigation is a `POST`, the saved
  page's size goes to the last `GET`. Check on the recorded flows and record what the log
  shows in `docs/DATA-SOURCES.md`.
- **M3-16 (validation):** two engines searched at once with the same browser share its
  profile, and Chromium's profile lock fails the second launch (exit 3, the hint names it);
  the agent runs them one after the other (`SKILL.md`, M6-01), or with `--fresh-profile`.
