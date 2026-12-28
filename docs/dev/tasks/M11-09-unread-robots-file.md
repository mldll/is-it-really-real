# M11-09: A site that is down is not reported as one that refuses

- Status: done
- Tags: none
- Depends on: M11-06
- Read first: `irr_common/robots.py`, `fetch.py` (`Fetcher.fetch`, `summary_lines`, `page_gave`), `irr_common/fetch_model.py`
  (`Outcome`), `references/reading-results.md` ("Fetch records"), `references/claims-method.md` (step 6, and "Limits" in the
  report's draft), `docs/DATA-SOURCES.md` (row "Web pages and images"), `tests/test_irr_common_robots.py`, `tests/test_fetch.py`
  (AC5)

## Goal

The record of a page that was not requested says which of two things happened: the site's `robots.txt` refuses it, or nobody could
read the site's `robots.txt`. In both cases the skill asks for no page, as RFC 9309 says, and that stays. But both are stored as
`robots_disallowed`. On 2026-12-27 a statistics office's site was shut down and answered every request, `robots.txt` too, with
503. The report of a test run then said "the site's robots rules disallow it" and the answer that the site "blocks automated
fetching". Both are untrue statements about a named site. In the runs of the same day a government site that did not answer at all
was recorded the same way.

## Deliverables

- `irr_common/robots.py`, `irr_common/fetch_model.py`, `fetch.py` (outcome, summary line, module docstring).
- `references/reading-results.md` and `references/claims-method.md` (wording below); `docs/DATA-SOURCES.md`, row "Web pages and
  images".
- Tests in `tests/test_irr_common_robots.py` and `tests/test_fetch.py`.

## Interface

**A new outcome `robots_unreadable`** in `Outcome` of `irr.fetch/1`: the site's `robots.txt` gave no usable answer, so the page
was not requested. That is every case in which `RobotsChecker` disallows everything today without having read a rule: a 5xx
answer, no answer (network failure, time limit), an answer that the client refuses (too large, an encoding it does not take), any
other status that is neither 2xx nor 4xx. `robots_disallowed` stays for a rule that was read.

- `RobotsRules.disallow_all` is renamed `unreadable`; `allowed()` still gives False for every path.
- `Fetcher.fetch` returns `robots_unreadable` when the host's rules are `unreadable`. No other field of the item is set, as for
  `robots_disallowed`.
- Unchanged: a 4xx answer means no rules; offline without a recorded answer the item is `unavailable`; an address the client does
  not request is `refused`; what is cached, and for how long; one request for `robots.txt` per host and call.
- A record made before this change keeps its value. Nothing rewrites it.

**The summary line** of such an item ends with `robots.txt could not be read: page not requested`.

**The instructions.** `reading-results.md`, "Fetch records", names both outcomes:

> `robots_disallowed`: the site's rules do not let automated tools fetch this page. `robots_unreadable`: the site did not give its
> rules (it is down, slow, or answered with an error), so the page was not requested. This says nothing about what the site
> allows: report that the site could not be reached, never that it blocks or refuses.

`claims-method.md`, step 6, after the paragraph on what `fetch.py` prints:

> A page that was not fetched has a reason, and the report's "Limits" gives that one: `robots_disallowed`, the site does not let
> automated tools fetch it; `robots_unreadable` or `unavailable`, the site could not be reached (fetch it once more before you
> write the report); `http_error`, the site answered with that status.

## Acceptance criteria

1. `robots.txt` with 503, 500 and 304, with a network failure, over the client's size limit and in a refused encoding: every page
   of the host is `robots_unreadable`, no page is requested, and `robots.txt` is asked for once per call.
2. A `Disallow` rule that matches gives `robots_disallowed`, also `Disallow: /`; 404, 403 and 429 for `robots.txt` still allow
   all.
3. Offline without a recorded `robots.txt` the item is `unavailable`, as now.
4. A second `fetch.py` call in the same run asks for `robots.txt` again after an unreadable answer, and fetches the page if the
   site is back.
5. The summary counts both outcomes apart, and the line of an unreadable one ends as above.
6. A recorded output with `robots_disallowed` for a 5xx answer still loads, and its board still checks.
7. The two passages stand in the references (a test like the others for the method's phrases).
8. `bash scripts/dev/verify.sh` passes.

## Out of scope

- Fetching a page whose `robots.txt` could not be read, after a delay or at all.
- Recording the status or the error of the `robots.txt` request in the item.
- What a 403 for a page means (`http_error` is already told apart).

## Decisions

Decided by the maintainer on 2026-12-28, with the publication of this spec:

- **An outcome of its own**, not a note beside `robots_disallowed`: the outcome is what the summary counts and what an agent reads
  first, and a note could be passed over in the same way. The alternative, `unavailable`, is also what an offline run gives, so it
  would not say that `robots.txt` was the reason.

Noted during the implementation:

- **A final 3xx answer is cached, so criterion 4 holds for every unreadable answer but that one** (a 304, a 300, a 301 without an
  address). The client caches each answer below 400 for 24 hours, and the spec keeps what is cached. Such a site stays
  `robots_unreadable` for a day in that cache, also when it is fetched once more. 5xx answers, network failures, too large files and
  refused encodings are asked for again by the next call.
- **A `robots.txt` that redirects to an address the client does not request** (from https to http, for example) still makes the page
  `refused`, as before: "an address the client does not request is `refused`".

## Outcome

`RobotsRules.unreadable` (was `disallow_all`) marks a `robots.txt` without a usable answer, and `fetch.py` records the pages of that
host as `robots_unreadable`, with the reason at the end of the summary line. `robots_disallowed` is left for a rule that was read.
`reading-results.md`, `claims-method.md` (step 6) and `docs/DATA-SOURCES.md` say what each outcome means; the docstrings of
`fetch.py` and `irr_common/robots.py` hold it for contributors. No request, cache entry or old record changes.

## Follow-ups

- A final 3xx answer to `robots.txt` (a 304, a 300, a 301 without an address) is cached for 24 hours; do not cache it, so that the
  next call asks again - by: any
