# M4-09: `fetch.py`: robots answers in the replay cache, lazy-loaded page pictures

- Status: done
- Tags: none
- Depends on: M4-00
- Read first: `irr_common/robots.py`, `irr_common/http.py` (`_request`, what is cached),
  `irr_common/visible_text.py` (page facts, `image_urls`), `fetch.py`,
  `docs/decisions/0020-pictures-of-page-only-candidates.md` (sections 1-3), backlog B-109, B-113,
  `docs/VALIDATION.md` (M3: Linux replay, page pictures)

## Goal

A run recorded on one machine replays to the same items on another (B-109): a `robots.txt`
answer of 400-499 means "no rules" (RFC 9309) and is now cached like the answers that are, so
an offline replay no longer misses every URL of that host. And pictures that a page names only
in `srcset`, `<picture><source srcset>` or `data-src` become page pictures (B-113), after the
ones it names today, so `fetch.py --page-pictures K` and B-096's measure see them.

## Deliverables

- `irr_common/http.py`: `get(..., cache_client_errors: bool = False)`; when true, any answer
  with status 400-499 is cached for `ttl_s` (today only 404 and 410 are). Only `robots.py`
  passes it.
- `irr_common/robots.py`: passes `cache_client_errors=True`; docstring states why.
- `irr_common/visible_text.py` (collects the addresses) and `fetch.py` (`page_image_urls`,
  which resolves them against the response's final URL and drops duplicates): `image_urls`
  order becomes `og:image`, `twitter:image`,
  `<img src>` (document order, as now), then the largest candidate of each `srcset` (on `<img>`
  and `<picture><source>`, by `w` descriptor, else `x`, else the first; document order), then
  `data-src`, `data-lazy-src` and `data-original` on `<img>`; duplicates after URL resolution
  dropped (first position wins); at most 50, as now.
- `fetch_model.py`: no change of shape (`image_urls` stays a list of URLs).
- Tests: `tests/test_irr_common_http.py`, `tests/test_irr_common_robots.py`,
  `tests/test_irr_common_visible_text.py`, `tests/test_fetch.py`.

## Interface

`K` (`--page-pictures`, default 4) stays as ADR-0020 set it. M3-16 counted 19 of 34 hand-picked
copies within the first 4 `image_urls`, 3 more within 8, 9 at index 8 or later and 2 only in
`srcset`/`data-src` (B-113): doubling `K` doubles the picture fetches for 3 more copies, and the
2 lazy-loaded ones come after the `<img src>` list, so they are reached through a larger
`--page-pictures` that the agent chooses for a page it has looked at, not by default.

Offline with every URL a miss, `fetch.py` keeps exit 3 (`docs/SCRIPT-CONTRACT.md` section 6: an
offline miss is a dependency failure); with the robots answers cached, a replay of a recorded
run no longer reaches that state.

## Acceptance criteria

1. A recorded `robots.txt` answer of 403 (and 400, 401, 429): live, "no rules" as before; the
   answer is in the cache; offline, the host's URLs are fetched from the cache (no miss).
2. 404 and 410 behave as before; 5xx and network errors are not cached and still mean "disallow
   all".
3. Other callers of `get` cache 4xx answers as before (only 404, 410).
4. A page with `<img src=a>`, `<img srcset="b 480w, c 1200w">`, `<picture><source
   srcset="d 2x, e 1x"></picture>` and `<img data-src=f>`: `image_urls` is `[a, c, d, f]` after
   `og:image` and `twitter:image`; a URL already listed keeps its first position.
5. Relative URLs in `srcset` and `data-src` resolve against the page's final URL exactly as
   `src` does today (`fetch.py` `page_image_urls`; `<base>` is not read, for `src` either);
   `javascript:` and `data:` URLs are dropped as they are for `src`.
6. Existing fetch fixtures give the same `image_urls` where the page has no `srcset` or
   `data-*` pictures (regression).
7. `cases/ooc-0001` replays unchanged (`scripts/dev/run_case.py`).

## Out of scope

Pictures loaded by script, CSS backgrounds, changing `K`, `fetch.py`'s exit code for an all-miss
offline run.

## Decisions

- **429 under `cache_client_errors`.** AC1 lists 429 with the answers that mean "no rules", as
  RFC 9309 section 2.3.1.3 and the `robots.py` docstring do, but `HttpClient` retried a 429 and
  then raised UnavailableError, so a persistent 429 on `robots.txt` was "disallow all" and
  uncached. With `cache_client_errors=True` a 429 is still retried (backoff, `Retry-After`)
  and the last answer is returned and cached instead of raised. Other callers keep raising.
  The maintainer chose this reading on 2026-11-10 (option A of three: A, 429 is "no rules"
  cached 24 h, per RFC 9309; B, 429 is "disallow all" uncached, as before and as Google
  reads it; C, 429 is "disallow all" cached for 1 h so replays match), accepting that a host
  answering 429 is not asked again for 24 h.
- **Where the addresses live.** `PageFacts` keeps `images` (`<img src>`) and gains
  `srcset_images` and `lazy_images`, each in document order and as written; `page_image_urls`
  joins them in the spec's order. Lazy attributes are read per element in the order
  `data-src`, `data-lazy-src`, `data-original`, all of them (not only the first present).
- **`srcset` parsing.** The HTML parsing rules: a URL may contain commas (trailing ones end
  it), descriptors run to the next comma outside parentheses, and a candidate with an
  unknown, repeated, non-positive or conflicting descriptor (or `h` without `w`) is dropped
  rather than read as `1x`. Widths over 15 digits are invalid (Python's `int` refuses very
  long digit strings). `x` values follow the HTML "valid floating-point number" (no leading
  `+`, no trailing `.`) with an unambiguous pattern, and a descriptor over 32 characters is
  invalid without being matched: the reviewer measured 26 s for one 40,000-digit descriptor
  under the first, ambiguous pattern (quadratic backtracking on an untrusted page).
  `<source srcset>` counts only inside an open `<picture>`.
- **Cache key.** `cache_client_errors` is not part of the cache key: a plain `get` of a
  `robots.txt` URL within 24 h of a robots check gets its cached 4xx too (stated in `get`).

## Outcome

- `irr_common/http.py`: `get(..., cache_client_errors=False)`; when true every 4xx answer is
  cached for `ttl_s` and a persistent 429 is returned (after the usual retries) and cached
  instead of raised. `irr_common/robots.py` is the only caller that passes it.
- `irr_common/visible_text.py`: `PageFacts.srcset_images` (largest candidate per `srcset`, HTML
  parsing rules, linear time) and `lazy_images`; `fetch.py` `page_image_urls` joins them after
  `<img src>`. `K` unchanged. ADR-0020 (Updated line), `docs/DATA-SOURCES.md` updated.
- Deviation: a persistent 429 on `robots.txt` was "disallow all" before; it is now "no rules"
  as AC1 states (maintainer's choice, see Decisions).

## Follow-ups

- None blocking. Reviewer notes taken: the density pattern, the `<base>` test and the cache-key
  note in `get` are in this PR.
