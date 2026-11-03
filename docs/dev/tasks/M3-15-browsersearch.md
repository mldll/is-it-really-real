# M3-15: `browsersearch.py`: reverse image search in a local browser (Bing, Google Lens)

- Status: ready (once ADR-0019 is accepted)
- Tags: none
- Depends on: M3-14 (ADR-0019 accepted), M3-05
- Environment: a local machine with network and Google Chrome, Microsoft Edge or Playwright's
  Chromium. Steps 1 and 7 (recording result pages, `live` tests) cannot run in cloud sessions,
  which cannot reach the engines. A cloud session that selects this task sets
  `Status: blocked`, `Blocked by: needs a local machine (M3-15 Environment)` and stops.
- Read first: ADR-0019 (all of it), ADR-0014, ADR-0015 section 3, `docs/SCRIPT-CONTRACT.md`,
  `skills/is-it-really-real/scripts/revsearch.py`, `irr_common/revsearch_model.py`,
  `irr_common/gates/revsearch.py`, `irr_common/untrusted.py`, `doctor.py`, `docs/TESTING.md`

## Goal

`browsersearch.py` searches Bing or Google Lens with the subject's metadata-free copy in a local
browser and writes the results as an `irr.revsearch/1` envelope that `fetch.py --candidates`
reads. Reverse search then needs no manual steps wherever a Chromium browser is installed
(ADR-0019).

## Deliverables

1. **Shared helpers moved to `irr_common`** (no behaviour change for `revsearch.py`, whose
   tests stay green): `normalise_url`, `display_domain`, `choose_subject`, `first_keyframe` and
   `write_upload` move from `revsearch.py` to a new `irr_common/revsearch_common.py`;
   `revsearch.py` imports them from there.
2. **`irr_common/revsearch_model.py`:** `RevsearchResult.mode` (`Literal["links", "import", "api",
   "browser"] | None = None`) and `RevsearchResult.browser: BrowserSearch | None = None`;
   `BrowserSearch` with `parser: str`, `browser: Literal["chrome", "msedge", "chromium"] | None`
   (None for `--from-page`), `browser_version: str | None`, `headless: bool | None`,
   `outcome: Literal["ok", "no_results", "blocked", "consent", "timeout", "parse_failed",
   "unavailable"]`, `page: InputRef | None`, `screenshot: InputRef | None`. `revsearch.py` sets
   `mode` in its three modes (`links`, `import`, `api`).
3. **Parsers** `irr_common/engines/bing_web.py` and `irr_common/engines/lens_web.py`, pure
   functions, no Playwright import:
   - `PARSER: str` (`"bing-web/1"`, `"lens-web/1"`);
   - `page_state(html: str, url: str) -> Literal["results", "no_results", "blocked", "consent",
     "unknown"]`;
   - `parse(html: str, limit: int) -> list[WebResult]`, where `WebResult` (in
     `revsearch_common`) has `page_url: str`, `image_url: str | None`, `title: str | None`, in
     page order, deduplicated by (page URL, image URL), at most `limit`;
   - `UPLOAD_URL: str`, the engine's search-by-image page, and `CONSENT_LABELS: tuple[str, ...]`,
     the visible labels of its "Reject all" button (English and the languages of the recorded
     pages).
   - Read only Bing's "pages including this image" results and Lens's "exact matches" results
     (ADR-0019 section 2). Use the HTML as saved; read no inline script except a JSON block the
     page itself embeds for its results, if that is where the URLs are.
4. **`browsersearch.py`** with the CLI, outcomes, outputs and exit codes of ADR-0019 sections 1,
   3, 4, 6 and 7. The browser part is a thin layer (`irr_common/browser.py`: find the channel,
   launch with the persistent or temporary profile, open, upload, wait, save the page and
   screenshot, close) that everything else does not import. Summary lines: engine, outcome,
   number of candidates, saved page and screenshot paths, and the note "results are leads;
   fetch.py, match.py and firstseen.py check them".
5. **`doctor.py`:** the informational `browser` line of ADR-0019 section 10, warning only.
6. **Docs:**
   - `docs/SCRIPT-CONTRACT.md` sections 7 and 8, the exceptions of ADR-0019 section 8;
   - `docs/ARCHITECTURE.md` script inventory;
   - `docs/DATA-SOURCES.md`: the browser-mode rows exist from M3-14; update the parser version
     and the date checked;
   - `docs/dev/DEV-SETUP.md`: the browser requirement (already listed) and `uvx playwright
     install chromium`;
   - `docs/TESTING.md`: the recorded result pages and how to record them again.
7. **Recorded result pages** (local machine, step 1 of the work below) in
   `tests/fixtures/browser/<engine>/`:
   - a result page with matches, a page with no results, and, if one is met, a verification
     page and a consent page;
   - each trimmed to the markup the parser reads: no `<script>` except a results JSON block the
     parser needs, no tracking parameters, no cookies, at most 200 KiB;
   - recorded by searching with public-domain pictures (for example NASA pictures from
     `images.nasa.gov`) whose page URLs are named in `tests/fixtures/browser/README.md` with the
     date, the browser version and the parser version.
8. **Tests:**
   - `tests/test_browsersearch.py` and `tests/test_revsearch_web_parsers.py`, offline, no
     browser: everything below except AC 9;
   - `live` tests (marked `live`, local only): one real search per engine with a public-domain
     picture, expecting outcome `ok` or `blocked` and, for `ok`, at least one candidate with a
     page URL.

## Work order

1. On the local machine, record the result pages of deliverable 7 with a throwaway driver (or
   the browser layer of deliverable 4 as soon as it opens and saves pages), then trim them.
2. Write the parser tests on those pages, then the parsers.
3. Model fields, the move of the helpers, the script, `doctor.py`, the docs.
4. `live` tests last; run them once and record the result in "Outcome".

## Acceptance criteria

1. **Parsers.** On each recorded result page, `parse` returns the results in page order with
   page URLs (and image URLs where the page gives them), each normalised as `revsearch.py import`
   does; `page_state` returns `results`. On the no-results, verification and consent pages
   (recorded or synthetic) it returns `no_results`, `blocked` and `consent`. On an unrelated HTML
   page it returns `unknown`.
2. **`--from-page`.** On a recorded page: exit 0, an envelope with `mode` `browser`,
   `browser.outcome` `ok`, `browser.parser` the parser's version, candidates `K1..Kn` with
   `engine` the engine, `imported` false, `rank` 1..n, `crawl_date` null, titles as
   `UntrustedText`. On a verification page: exit 3 and outcome `blocked`. On an unrelated page:
   exit 3 and outcome `parse_failed`. The same page twice gives the same `result`
   (determinism).
3. **`fetch.py` reads it.** `fetch.py --candidates` accepts the envelope, and the candidates'
   origin resolves to `service:bing` or `service:google-lens`.
4. **Limit.** `--limit` keeps the first N results by rank; values below 1 or above 50 are exit 2.
5. **Consent to upload.** Browser mode without `--allow-upload` is exit 4 and starts no browser
   (tested with the browser layer replaced by a stub that fails the test if called).
6. **No browser.** With no channel found (stubbed), exit 3 with the install hint, and no
   envelope.
7. **Upload copy.** Browser mode uploads `search/upload/<sha8>.jpg` (metadata-free, as
   `revsearch.py` writes it), never the subject file; for a video, the first keyframe; without
   keyframes, exit 2 (the stub records the path it was given).
8. **Earlier records.** An `irr.revsearch/1` envelope written before this task (without `mode`
   and `browser`) still validates; `revsearch.py`'s tests pass, and its envelopes now carry
   `mode`.
9. **`live`.** One real search per engine on the local machine gives `ok` with at least one
   candidate, or `blocked` with a screenshot; the result is recorded in "Outcome".
10. **`doctor.py`.** The `browser` line names the channel found, or `none` with the hint; a
    missing browser leaves the exit code 0.
11. **Contract.** `verify.sh` passes, including mypy for win32; the script's PEP 723 header lists
    `playwright` (pinned) and the inline-dependency check passes.

## Out of scope

- Yandex, Baidu, TinEye's web page.
- The provider order and the skip notice in `SKILL.md` (M6-01, backlog B-103).
- The validation on real cases (M3-16).

## Decisions

## Outcome

## Follow-ups
