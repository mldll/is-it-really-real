# M3-20: `fetch.py` downloads the pictures of page-only candidates; `match.py` lists pages without a picture (ADR-0020)

- Status: done
- Tags: none
- Depends on: M3-19 (ADR-0020, accepted 2026-11-04)
- Environment: any (offline tests only; cloud sessions can run it)
- Read first: ADR-0020 (all), ADR-0018, ADR-0016 section 5, `docs/SCRIPT-CONTRACT.md`,
  `fetch.py` (`candidate_requests`, `fetch_all`, `Fetcher`), `irr_common/fetch_model.py`,
  `match.py` (`candidate_sources`, `_page_urls`, `compare_candidate`),
  `irr_common/match_model.py`, `irr_common/gates/fetch.py` (`_candidate_page`),
  `irr_common/engines/web_common.py` (`keep`), `tests/test_fetch.py`, `tests/test_match.py`

## Goal

A reverse-search candidate that names a page and no picture is matched through the pictures its
own page lists, without manual steps: `fetch.py` downloads the first `K` of them that pass a
size floor, `match.py` compares every one and lists the page-only candidates it could not
compare, and parsers no longer give an engine's thumbnail as a candidate's picture. No evidence
rule changes (ADR-0020 section 3).

## Deliverables

- `skills/is-it-really-real/scripts/fetch.py`: page pictures (ADR-0020 section 1).
- `skills/is-it-really-real/scripts/irr_common/fetch_model.py`: the outcome `too_small`, the
  field `page_image_index`, one fixed note, `MAX_ITEMS` 300.
- `skills/is-it-really-real/scripts/match.py`: `page_image_index` per row,
  `pages_without_picture`, comparison reuse by body sha256, summary line (ADR-0020 section 2).
- `skills/is-it-really-real/scripts/irr_common/match_model.py`: `PageWithoutPicture`, the two
  fields, `MAX_MATCH_CANDIDATES` 400.
- `skills/is-it-really-real/scripts/irr_common/engines/web_common.py`: `keep` drops image URLs
  on the engine's own domains (ADR-0020 section 4).
- Tests in `tests/test_fetch.py`, `tests/test_match.py`, `tests/test_revsearch_web_common.py`,
  and one end-to-end test in `tests/test_provenance_end_to_end.py`.
- Docs: `docs/ARCHITECTURE.md` (the `fetch.py` and `match.py` rows of the script inventory),
  the module docstrings and `--help` texts of both scripts (what a page picture means and does
  not mean).

## Interface

### `fetch.py`

- New flag `--page-pictures K` (int, default `DEFAULT_PAGE_PICTURES = 4`, `0 <= K <=
  MAX_PAGE_PICTURES = 8`, else exit 2). It is recorded in `params` as `page_pictures` for
  `--candidates` calls; `--url` calls ignore it and do not record it. For `--candidates`
  calls, the default `--out` name hashes the phase-1 URL list followed by the line
  `page-pictures=<K>`, so runs with different `K` on the same candidates do not write the same
  path.
- Constants: `PAGE_PICTURE_REQUESTS_PER_PAGE = 2` (times `K`), `MAX_PAGE_PICTURE_REQUESTS = 200`
  per call, `MIN_PICTURE_SHORT_PX = 100`, `MIN_PICTURE_LONG_PX = 200`,
  `SKIPPED_PICTURE_SUFFIXES = (".svg", ".ico")` (matched case-insensitively on the URL path,
  without the query). `MAX_PAGE_PICTURE_BYTES = 200 * 1024 * 1024`: the second phase
  stops (with the budget note) once the bodies it downloaded in this call, reused results not
  counted, reach this sum.
- `candidate_requests` stays as it is: it returns the first-phase requests (pages and typed
  image URLs). `MAX_URLS` (50) still bounds that list only.
- New pure function `page_picture_plan(items, requests, k) -> list[list[Request]]`: from the
  first-phase items, one queue per page-only candidate, in candidate order (by rank, as
  `candidate_requests` orders them). Each queue holds the page item's `image_urls` without the
  skipped suffixes, each as `Request(url, candidate, found_on=<page final URL>,
  page_image_index=<index in image_urls>)`, cut to `2 * k` entries. A candidate is page-only
  when its first-phase requests hold its page URL and no image URL, and its page item is
  `kind == "page"`, `found_on is None`, `outcome == "fetched"`.
- Second phase, in `run_fetch` after the first phase: entries are taken in rounds, one per
  queue per round, in queue order. Every entry taken gives one second-phase item, whether its
  URL is fetched now or reuses a result already fetched in this call (either phase) through
  the shared map of `fetch_all` (no second network request). Both caps count these items, not
  network requests: at most `2 * k` per page (the queue length) and at most
  `MAX_PAGE_PICTURE_REQUESTS` per call. So the call never holds more than 100 + 200 items. A
  queue stops once it has `k` items that are `fetched` with `kind == "image"` (after the size
  floor), or when it is empty. The call stops once it holds `MAX_PAGE_PICTURE_REQUESTS`
  second-phase items. Every page item whose queue still held entries at that point gets the
  note "page pictures not requested: the call's budget is spent".
- `Request` gains `page_image_index: int | None = None`, passed to the item.
- Size floor: a per-request step after the shared fetch, applied only to items of requests
  with a `page_image_index`. `Fetcher._image` records the decoded size it already reads
  (Pillow `Image.open(...).size`) among the shared fields. When the item's shorter side is
  under 100 px or its longer side under 200 px, the page-picture item gets outcome
  `too_small`, `kind` `image`, `body` null, `sha1_base32` null and no statements. The stored
  file is never deleted: the same bytes of the same URL land on the same path
  (`pages/images/<sha256>-<url8>.<ext>`) in every call, and an item of another request or of
  an earlier output may list it. A URL reused from phase 1 (a typed image of another candidate
  that is below the floor) gets `too_small` on the page-picture item only; the typed item keeps
  its body. An unreadable header is handled as today (a fetched image with the existing note):
  `match.py` then classes it `undecodable`. Typed image URLs never get `too_small`. The size is
  not written to the envelope (no new field).
- `fetch.py` exits 2 as today when the first-phase list is empty. The offline check
  (`UnavailableError` when every first-phase URL is an offline miss) runs right after phase 1,
  on phase-1 misses only, so phase-2 misses never trigger it. Offline misses in the second
  phase give `unavailable` items, as for any URL.
- Summary: one more line, `page pictures: <n> fetched, <m> too small, <p> not fetched, for <q>
  page-only candidates` when `q > 0`.

### `irr.fetch/1` (`irr_common/fetch_model.py`)

- `Outcome` gains `"too_small"`.
- `FetchItem.page_image_index: Annotated[int, Field(ge=0, lt=MAX_IMAGE_URLS)] | None = None`.
  Its docstring says: the position of this URL in the `image_urls` of the candidate's page
  item; null for a URL the candidate names, and for every item written before ADR-0020.
- `FetchNote` gains `"page pictures not requested: the call's budget is spent"`.
- `MAX_ITEMS = 300`, with its comment updated (100 first-phase items plus 200 page-picture
  requests).
- `found_on` docstring: also the page's final URL for a page picture (display only, never an
  origin).

### `match.py` and `irr.match/1` (`irr_common/match_model.py`)

- `MatchCandidate.page_image_index: int | None = None`, copied from the fetch item.
- `PageWithoutPicture` (frozen, `extra="forbid"`): `candidate: CandidateRef`, `fetch:
  InputRef`, `page_url: str`, `reason: Literal["no_image_urls", "not_requested",
  "below_floor", "not_fetched"]`.
- `MatchResult.pages_without_picture: Annotated[list[PageWithoutPicture],
  Field(max_length=MAX_MATCH_CANDIDATES)] = []`, sorted by fetch path, then by the number of
  the candidate ID (`K2` before `K10`).
- New pure function `pages_without_picture(result: FetchResult, ref: InputRef) ->
  list[PageWithoutPicture]`. For each candidate of one fetch output that is page-only there
  (its fetched page item, as `_page_urls` finds it, and no item with `found_on` set and
  `page_image_index` null), and that has no item which `candidate_sources` keeps (fetched,
  `kind == "image"`, with a body), the reason is the first that applies:
  1. `no_image_urls`: the page item's `image_urls` is empty;
  2. `not_requested`: no item of the candidate has a `page_image_index`;
  3. `below_floor`: at least one such item is `too_small`;
  4. `not_fetched`: otherwise.
- Reuse: within one call, `compare_candidate` keeps a map from body sha256 to the `best`
  outcome across the subject pictures, and reuses it for a later row with the same body.
  Rows stay one per image item, in the same order, and the mask path is already keyed by the
  body's sha256.
- `MAX_MATCH_CANDIDATES = 400`.
- Summary: one more line when the list is not empty, `pages without a picture: <n>
  (no_image_urls <a>, not_requested <b>, below_floor <c>, not_fetched <d>)`. Each row line shows
  `#<page_image_index>` after the class for a page picture.

### `web_common.keep`

A hit's image URL (after unwrapping) whose registrable domain is in `own_domains` becomes
null, and the hit stays with its page URL. A hit left with neither URL is dropped.
Deduplication by (page URL, image URL) uses the cleaned values. The docstring says why
(ADR-0020 section 4).

## Acceptance criteria

1. **Page pictures fetched.** A `--candidates` call on a revsearch output with one page-only
   candidate, whose synthetic page lists an `og:image` (800x600 PNG, index 0), an icon
   (32x32, index 1), an SVG (index 2) and four more `<img>` (640x480 each, indexes 3 to 6),
   gives for that candidate image items with `page_image_index` 0, 1, 3, 4 and 5:
   - the icon is `too_small`, with no body;
   - the SVG is never requested (no item, no network entry);
   - indexes 0, 3, 4 and 5 are `fetched`, and index 6 is not requested (`K` = 4 reached);
   - every page-picture item has `found_on` equal to the page's final URL.
2. **Only page-only candidates.** A candidate with both URLs gets no page pictures, also when
   its image fetch fails (`http_error`, `robots_disallowed`). A candidate whose page was not
   fetched gets none. `--url` calls get none. `--page-pictures 0` gives the same items as
   today's code, apart from the new fields at their defaults.
3. **Limits and order.** With 30 page-only candidates and `K` = 8 (16 requests per page),
   exactly 200 second-phase requests are made, in rounds: every page's first picture is
   requested before any page's second. The pages left with requests get the budget note. The
   envelope validates with up to 300 items. `--page-pictures 9` and `-1` exit 2.
4. **Per-page cap and reuse.** A page listing 20 icons (all below the floor) gets exactly `2K`
   items (8 by default), all `too_small`. Fifty page-only candidates, each listing the same 16
   pictures of one site, with `K` = 8: the second phase holds exactly 200 items (reused URLs
   count), the envelope validates, and each picture is requested over the network once. A
   picture below the floor fetched in phase 1 as another candidate's typed image keeps its
   body and file there, and its page-picture item is `too_small`. Runs with `K` = 4 and `K` = 8
   on the same candidates write different default `--out` paths. With `MAX_PAGE_PICTURE_BYTES` patched to 1 MiB in the test and
   pictures of 300 KiB, the second phase stops after the fourth download and the remaining
   pages get the budget note.
5. **Politeness.** Page-picture requests go through `robots.txt` (a disallowed picture gives
   `robots_disallowed`), the throttle, size limits and the cache. A URL fetched in phase 1 for
   another candidate is not requested again (one network entry) but gets an item for this
   candidate too.
6. **Replay.** The same call replayed offline from the recorded responses gives an identical
   `result` (the same items in the same order) twice.
7. **Origins unchanged.** A `computed` item citing a page picture's match row resolves to the
   page's `domain:` origin, and an `observed` item citing its fetch item resolves to the same
   origin (the existing resolvers, unchanged). Two `NEAR_DUP` rows of one candidate count once
   per target and direction (one group).
8. **Rows.** `match.py` on that fetch output gives one row per fetched page picture, each with
   the candidate's `page_url`, its own `image_url` and `page_image_index`. A page showing the
   subject as `og:image` and as an inline copy gives two `NEAR_DUP` rows of one candidate.
9. **Pages without a picture.** One case per reason: a page with no `image_urls`
   (`no_image_urls`); `--page-pictures 0` (`not_requested`); a page with only icons
   (`below_floor`); a page whose pictures answer 404 (`not_fetched`). Each gives exactly one
   `pages_without_picture` entry with that reason. A page whose pictures are all `different`
   gives none, and a candidate with a typed image URL never gives one.
10. **Reuse.** Two rows with the same body bytes (two engines leading to one page) are compared
    once (a spy on `classify` counts calls per subject picture) and have equal class,
    alignment and hash distances. The envelope equals the one written without reuse (the
    function called with the map disabled in the test).
11. **Earlier records.** An `irr.fetch/1` and an `irr.match/1` envelope written before this task
    (an existing fixture, or one built without the new fields) still validate, with
    `page_image_index` null and `pages_without_picture` empty, and `firstseen.py` still reads
    them.
12. **Thumbnails.** `web_common.keep` turns a hit with an image URL on an own domain
    (`https://tse1.mm.bing.net/th?id=...` for Bing, `https://encrypted-tbn0.gstatic.com/...`
    for Lens) into a page-only hit. It keeps an image URL on another domain, and it drops a
    hit left with neither URL. `browsersearch.py --from-page` on the fake adapter's page with
    such a hit writes a candidate with `image_url` null.
13. **End to end.** In `tests/test_provenance_end_to_end.py`, a page-only candidate whose page
    lists a recompressed copy of the subject, followed through `fetch.py`, `match.py` and
    `firstseen.py` on recorded CDX answers (digest capture before the claim), gives
    `EARLIER_COPY` on the board and the verdict `OUT_OF_CONTEXT`, without an image URL in the
    revsearch input.
14. **Contract.** `verify.sh` passes. Both scripts' `--help` epilogs say what a page picture
    means: "a picture the page names; it says this page carries the file, not that it is the
    picture the engine matched".

## Out of scope

- Reading `srcset`, `data-src` or script-loaded pictures (B-113).
- Changing B-096's join for typed image URLs, or any gate, cap or group rule.
- The engine parsers (M3-17) and validation on real pages (M3-16).

## Decisions

- **Item order.** Phase-2 items join the phase-1 items and the whole list keeps the existing
  sort (requested URL, candidate ID), with `page_image_index` as the last key (null first), so
  `FetchResult`'s "sorted by requested URL and candidate" holds and replays give the same
  order. The rounds decide only which pictures are requested and in what order (the network
  log shows the rounds).
- **`run_fetch(page_pictures=None)`** is the function's default: no second phase and no
  `page-pictures=` line in the default output name, which is exactly the earlier behaviour for
  `--url` calls and for callers that build requests themselves (tests, the `ooc-0001`
  recordings generator). `fetch.py --candidates` passes `--page-pictures` (default 4) and
  records it in `params`.
- **The decoded size** is carried out of `Fetcher._image` in a private `_size` field that
  `Fetcher.fetch` pops into `Fetcher.sizes` (by URL), so it never reaches the item. Downloaded
  bytes per URL are kept in `Fetcher.downloaded`; the budget counts only URLs fetched (not
  reused) in the second phase, as the spec says.
- **The byte budget counts every body read**, not only kept ones: an error body by its length,
  and a body over the size limit without a declared length by the limit (it was read that far
  before it was refused). Without this, 200 hostile picture URLs could transfer 200 x 25 MiB
  (review finding).
- **`Request.image`** marks a candidate's own image URL (`candidate_requests`), so a candidate
  that names only an image URL is never page-only in `fetch.py`, also when that URL answers
  with HTML (review finding). `match.py` keeps the existing `_page_urls` rule (a page item with
  `found_on` null), which such an HTML answer satisfies: that candidate can then appear in
  `pages_without_picture`, consistent with the origins `_page_urls` and `_candidate_page` give
  (Follow-ups).
- **The summary's page-only count** counts candidates that got page pictures or the budget note;
  a page-only candidate whose page names no picture (or only `.svg`/`.ico`) is counted by
  `match.py` in `pages_without_picture` instead.
- **`--page-pictures` is range-checked only for `--candidates` calls**; `--url` ignores it.
- **`match.py` exits 2** when more than 400 pages without a picture are listed (the model's
  limit), as it does for more than 400 rows.
- **A `too_small` item** keeps `final_url`, `status`, `content_type` and `kind` `image`; its
  `body`, `sha1_base32`, statements and notes are emptied.
- **`match.py` reuse** caches `None` for an undecodable body too, so a second row with the same
  undecodable bytes is not decoded again; `run_match(reuse=False)` exists for the equality test.
- **`candidate_sources`** gains an optional `missing` list it fills with
  `pages_without_picture` per fetch output (each output once), so the fetch envelopes are read
  once; the list is sorted in `run_match`.
- **Tests** for `fetch.py` and `match.py` live in a new `tests/test_page_pictures.py` (one module
  for ADR-0020) rather than in `tests/test_fetch.py` and `tests/test_match.py`; AC7 and AC13 are
  in `tests/test_provenance_end_to_end.py` (its `Copy` gains `page_only` and `inline`), AC12 in
  `tests/test_revsearch_web_common.py` and `tests/test_browsersearch.py`. The group of AC7 is
  read from `board.py rank --json`, where the two items form one `schema:irr.match/1` group.
- **`claim.sh` could not claim this task** (exit 1, "not an unchecked task"): under
  `set -o pipefail`, `grep -q` exits at the first match and `git show` dies of SIGPIPE (141),
  now that `PLAN.md` is 43 KB. The claim was made with a patched copy; the fix is a separate
  `fix/claim-sigpipe` PR.

## Outcome

`fetch.py --candidates` fetches up to `--page-pictures K` (default 4) of the pictures a
page-only candidate's page names, in rounds across pages, with the size floor (`too_small`), the
per-page (2K), per-call (200 items) and byte (200 MiB) budgets and the budget note.
`irr.fetch/1` gains `too_small`, `page_image_index`, the note and `MAX_ITEMS` 300. `match.py`
reports every page picture as a row with `page_image_index`, lists `pages_without_picture`
with a reason, and compares each body once per call; `irr.match/1` gains both fields and
`MAX_MATCH_CANDIDATES` 400. `web_common.keep` turns engine thumbnails into page-only hits. No
evidence rule changed: page pictures resolve to their page's origin and count once per group.

## Follow-ups

- An image-only candidate whose image URL answers with HTML counts as having a page in
  `match.py` (`_page_urls`) and `irr_common/gates/fetch.py` (`_candidate_page`), and can be
  listed in `pages_without_picture`; tagging the request role in `irr.fetch/1` would settle it
  for both (with B-096, M4-00).
- AC11 checks an old `irr.fetch/1` record by model validation only; `firstseen.py` was run on a
  rewritten old `irr.match/1` record whose fetch record has the new field.
- AC5 relies on page pictures sharing `Fetcher.fetch` for the throttle, size limit and cache; no
  page-picture-specific test of each.
