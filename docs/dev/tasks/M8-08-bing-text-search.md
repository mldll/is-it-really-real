# M8-08: Bing's text-search answer: recognised, and searched again in a new profile

- Status: done
- Tags: none
- Depends on: M8-07
- Read first: ADR-0019 sections 4, 5 and 11 and its amendments, `scripts/browsersearch.py` (`run_search`,
  `browser_search`, `results_of`, `STATE_OUTCOME`), `scripts/irr_common/engines/bing_web.py`,
  `scripts/irr_common/revsearch_model.py` (`BrowserOutcome`, `BrowserSearch`), `scripts/irr_common/report_build.py`
  (`FAILED_STATUSES`), `references/search-strategy.md` (stage 2 and the browser outcomes), `tests/test_browsersearch.py`,
  `tests/test_revsearch_web_parsers.py`, `tests/fixtures/browser/README.md`

## Goal

`browsersearch.py --engine bing` recognises the page Bing sometimes shows after an upload instead of visual
matches: images for a text query of Bing's own label for the picture. It then starts the search again in a new
temporary profile, at most three searches in one call. It records how many it made, and when every one got that
page it ends with an outcome that says so. That outcome is not `parse_failed`, which says the parser could not
read a page of results.

Found by the maintainer's pilot of the open mode (2026-12-16, 24 unattended runs on Windows, a window per search):
- Bing ended `parse_failed` on 14 of 35 calls, in 11 runs;
- 3 runs got that page twice and were left without a reverse search;
- the saved pages were all of this variant.

**The variant, read from the saved pages' structure** (the pages are private and stay on the maintainer's machine):
- it has the visual-search tab bar and about 40 tiles (`a.iacf_imglnk` with an `m` attribute inside
  `div.iacfmit`), like a results page;
- each tile's `m` JSON has no `purl` and no `t`; it holds `istk`, `k`, `ns` and `url`, where `url` is Bing's own
  `/images/search?q=...&id=...`;
- each tile's `href` is Bing's redirect `/ck/a?...&u=a1<base64url>`, which decodes to that same Bing
  `/images/search` address;
- no `mediaurl` appears on the page.

So the tiles are pictures for a text query and name no source page; reading them as candidates would be wrong.
It is likely the headless tile variant that `docs/DATA-SOURCES.md` records under B-146 (tiles with neither `purl`
nor `mediaurl`, `istk` keys), now seen with a window too.
Today `page_state` gives `unknown` for this page, `run_search` waits the full 45 s, and the outcome is
`parse_failed`. In the pilot, a second call of the script, with a new profile, got visual matches 8 times out of 11.

## Deliverables

**`scripts/irr_common/engines/bing_web.py`**:
- `PageState` gains `"text_search"`. `page_state` returns it when all of these hold:
  - the tab bar is there;
  - at least one tile is there;
  - no tile's `m` holds a `purl`;
  - every tile leads to Bing's own `/images/search`, through `m.url` or its `href`, directly or through a `/ck/a`
    redirect whose `u` is `a1` followed by base64url of that address.

  This is read from structure, never from wording. A page with at least one readable tile stays `results`.
- The module docstring names the state and why its tiles are never read.
- `PARSER` becomes `bing-web/2`.

**`scripts/irr_common/revsearch_model.py`**:
- `BrowserOutcome` gains `"text_search"`.
- `BrowserSearch` gains `searches: int | None = None`: the number of uploads the call made (1-3) for a live
  search; None for `--from-page` (no upload) and for records written before this task, so they still validate.
- The docstring says that `text_search` says nothing about the picture.

**`scripts/browsersearch.py`**:
- Its own `PageState` Literal (used by `_state`) gains `"text_search"`, as `bing_web`'s does.
- `STATE_OUTCOME["text_search"] = "text_search"`. `run_search` returns it as soon as the page is in that state (no
  45 s wait).
- `browser_search` runs up to `MAX_SEARCHES = 3` searches. After a search that ends `text_search`, it closes the
  browser, launches a new temporary profile and searches again with the same upload copy. It stops at the first
  other outcome.
- It never searches again after `blocked`, `consent`, `timeout`, `parse_failed` or `unavailable`.
- **Saved page.** `save_page` runs after every search, each overwriting the same paths, so the page and
  screenshot kept are the last search's. `clean_lost` reads the last page only.
- **Warnings.** One per earlier search: "search <n> of <m>: Bing answered with a text search for its label, not
  visual matches; searched again in a new profile".
- **Network log.** `network.requests` holds every search's navigations, in order. `network_log` gives each
  search's upload (the first `POST` of that search) the upload copy's size, so three uploads show as three. It
  gives the saved page's size to the last `GET` of the last search, and 0 to the rest, as now.
- The epilog's exit codes name `text_search` under exit 3. `MEANING` and the module docstring describe the repeat.

**`scripts/irr_common/report_build.py`, `report_model.py`**: `text_search` is in `FAILED_STATUSES`, and the status
column shows it. A run whose only reverse search ended `text_search` accepts `--search-skipped failed`.

**Documents**:
- **ADR-0019**: an amendment, "Amendment (<date>, M8-08): Bing's text-search answer".
  - Section 4's "one search per engine per call" becomes: at most three, only after the text-search answer, each
    in a new temporary profile, with the same upload copy and the same consent.
  - Section 5 gains the state.
  - Section 6 (output and network): `searches`, and each upload `POST` with the copy's size.
  - Section 7 names `text_search` under exit 3.
  - Section 11's statement of what browser mode does says so.
- **`SKILL.md` step 3**: "Retry a failed search (exit 3)" gains the exception: not after `text_search`, where the
  script has already searched three times. The body is at 299 of its 300 lines, so the edit adds no line.
- **`references/search-strategy.md`**: the outcome `text_search` in the list of browser outcomes. After it the
  script has already searched three times; do not call it again for the same picture and engine; go on to the
  next stage.
- **`references/media-method.md`** (the exit codes) and **`references/reading-results.md`** (the outcomes that
  say nothing about the picture): `text_search`.
- **`docs/DATA-SOURCES.md`**, the Bing row:
  - parser `bing-web/2`;
  - up to three uploads of the same copy in one call, only after the text-search answer;
  - the variant, tied to the B-146 note.
- **`docs/ARCHITECTURE.md`**: the `browsersearch.py` row.
- **`tests/fixtures/browser/README.md`** and a synthetic fixture.

## Interface

- `bing_web.page_state(html) -> Literal["results", "no_results", "blocked", "consent", "text_search", "unknown"]`.
- `BrowserOutcome` adds `"text_search"`; `BrowserSearch.searches: int | None` (1-3 for a live search, None for
  `--from-page` and older records).
- `browsersearch.MAX_SEARCHES = 3`.
- Exit code: 3 for `text_search`, as for the other outcomes that say nothing about the picture.

## Acceptance criteria

1. **The fixture.** `tests/fixtures/browser/bing/text-search.html` is synthetic, built by hand from the structure
   above, with invented labels and URLs only. With it:
   - `page_state` gives `text_search` and `parse` gives no hit;
   - its `/ck/a` tiles decode through `u=a1<base64url>`;
   - tiles with only `m.url` also count;
   - the existing results fixtures still give `results` and their hits.
2. A page with the tab bar and a mix of `purl` tiles and text-search tiles is `results`, with the `purl` tiles as
   hits. A page with the tab bar and no tiles stays `unknown`, and so does the existing
   `unknown-text-search-after-challenge.html`: the text search Bing shows after a verification page has no
   visual-search tab bar, and it is not this state.
3. With `FakeSession`:
   - a text-search page then a results page gives `ok`, `searches: 2`, the second search's candidates, page and
     screenshot, one warning, and two launches each with a new temporary profile; `network.requests` holds both
     searches' navigations, and each search's upload `POST` carries the upload copy's size;
   - three text-search pages give `text_search`, `searches: 3`, exit 3, two warnings and three launches, with
     three upload `POST`s at the copy's size;
   - a fourth search is never started;
   - `blocked`, `consent`, `timeout`, `parse_failed` and `unavailable` give `searches: 1` and one launch.
4. `run_search` returns `text_search` without waiting for the 45 s deadline (a fake clock shows no wait beyond
   one poll).
5. A Lens search is unchanged: `lens_web` has no such state, and `searches` is 1.
6. A record of `irr.revsearch/1` without `searches` (written before this task) still validates, with None.
7. The report shows `text_search` in the reverse-search table as a search that did not run.
   `report.py --search-skipped failed` is accepted for a run whose only reverse search ended so.
8. `--from-page` on the fixture gives `text_search` and `searches: null` (no browser, no upload, no repeat).
9. **Documents** (`tests/test_skill_docs.py`):
   - `SKILL.md` step 3, `search-strategy.md`, `media-method.md` and `reading-results.md` name `text_search`;
   - `SKILL.md`'s body stays under 300 lines.
10. The full verify passes (`verify.sh`, tools required), with `mypy --platform win32`.

## Out of scope

- Reading the text-search tiles as candidates: they are not visual matches.
- Retrying after a verification page, a consent page or a timeout: ADR-0019 keeps those as they are.
- Google Lens.
- A live search: the maintainer's re-check counts how often the variant appears and whether the second or third
  search gets visual matches.

## Decisions

Decided by the maintainer on 2026-12-16 (from the pilot's findings):
- Recognise the variant and search again in the script, up to three searches a call, each in a new temporary
  profile; never read the variant's tiles.
- The task is done in M8, before the milestone's close.

Proposed defaults, for the implementer to confirm or change with a reason:
- **A new outcome `text_search`**, not `parse_failed`. The parser read the page correctly; the engine answered
  with something else. The schema stays `irr.revsearch/1`: a new outcome value and an optional field with a
  default.
- **The same upload copy for each search:** the person agreed to one copy going to Bing, and the copy is written
  once per call (ADR-0019 section 4.1).
- **No pause between searches** beyond the new browser's start: the pilot's second calls came about a minute later
  and got results, but nothing showed that a pause helps.

Confirmed in the implementation (2026-12-16): the three defaults above, unchanged. Also chosen:
- **A tile must not name a picture.** A tile counts toward `text_search` only when its link names no `mediaurl`
  as well as no `purl`: a page whose tiles name pictures is some other variant, and it stays `unknown` (one
  upload, `parse_failed`) rather than being uploaded again.
- **The `/ck/a` tiles are built in the test file.** The fixture folder's hygiene check refuses `/ck/a?` in any
  fixture (Bing's tracking redirect), so `tests/fixtures/browser/bing/text-search.html` holds the `m.url` tiles,
  and `tests/test_revsearch_web_parsers.py` builds the redirect tiles (absolute and relative targets).
- **A repeat whose browser does not start** ends the call with the earlier search's outcome (`text_search`), its
  page and a warning, rather than exit 3 without a record: the search that ran is still recorded.
- `MAX_SEARCHES` is `revsearch_model.MAX_BROWSER_SEARCHES`, which also bounds `searches` (1-3) in the model.

## Outcome

`bing_web.page_state` reads Bing's text-search answer as `text_search` (`bing-web/2`); `browsersearch.py` searches
again in a new temporary profile with the same upload copy, at most `MAX_SEARCHES` (3), and records
`browser.searches`, a warning per repeat and every search's navigations; `text_search` is exit 3 and a failed
status in the report. Documents: SKILL.md step 3, three references, the ADR-0019 amendment, DATA-SOURCES,
ARCHITECTURE, the fixtures README. Deviations (Decisions): a tile naming a picture never counts; the `/ck/a` tiles
are built in the test file; a repeat whose browser does not start keeps the earlier search's record.

## Follow-ups

- The maintainer's re-check (M8-06 runbook): whether ending on the first poll that shows `text_search` is enough,
  or the state should hold for one more poll (reviewer's note), by M8-99.
