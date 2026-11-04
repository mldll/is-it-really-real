# M3-19: [ARCH] Pictures for browser-mode hits that name only a page

- Status: ready
- Tags: [ARCH]
- Depends on: M3-08 (found there), M3-14 (ADR-0019)
- Read first: ADR-0019 sections 4-6, ADR-0016 sections 1-3,
  `docs/dev/validation/M3-08-validate-provenance.md` ("Results", "Other observations"),
  `fetch.py` (`page_image_urls`, image requests),
  `match.py` (`candidate_sources`, `_page_urls`), EVIDENCE-RULES section 5 (groups, B-097),
  backlog B-096

## Goal

Question: how does a browser-mode hit that names only a page get the picture `match.py` compares?

ADR-0019 section 5 has the parsers return hits deduplicated by (page URL, image URL), and M3-17's
acceptance criteria ask for "image URLs where the page gives them". M3-08 ran the result views browser mode reads, in a real browser on six cases:

- Bing's "pages with this image" lists page addresses (behind `/ck/a` redirects), a size and a
  date, but no picture address. The picture shown is Bing's thumbnail on Bing's own domain.
- Lens's "exact matches" lists page addresses and titles, with thumbnails on Google's domains.
- TinEye lists picture addresses, but TinEye is not a browser-mode engine.

`fetch.py` downloads only picture addresses given in the candidates. It records a page's own
picture addresses in `image_urls`, but does not fetch them. So nearly every Bing and Lens hit
from browser mode would reach `match.py` without a picture and could never be matched or dated.
M3-08 filled the gap by hand, opening each page and picking its picture. Two of its five
`OUT_OF_CONTEXT` verdicts (C2, C6) rest only on copies found this way, and a third (C3) on one
of its two sites.

This task decides how a hit that names only a page gets its picture, before M3-17 builds the
parsers and M3-16 validates browser mode on the M3-08 cases. It produces an ADR (or an ADR-0019
amendment) and implementation specs, then stops for the maintainer.

## Facts from M3-08

- On the pages the engines returned, the matching picture was usually the page's `og:image` or
  one of its first large `<img>` sources. Some pages carried it only in a gallery further down,
  or loaded it by script (AutoWeek), and video pages had none.
- Picking by `match.py`'s own class dropped pages whose picture `match.py` cannot class
  (a different rendering, a neighbouring frame). Picking by ORB feature matching alone (at least
  25 inliers at any angle) kept them.
- `fetch.py` already parses each fetched page's picture addresses (`page_image_urls`: `og:image`,
  `twitter:image`, then `<img src>`, at most `MAX_IMAGE_URLS`).
- Those lists did not always hold the address of the matched picture (B-096 in the M3-08
  results): 3 to 7 genuine copies per case were not listed on their page, because the page
  names a resized variant of the address, or the list was capped at 50.

## Options

1. **`fetch.py` fetches a page-only hit's own pictures (recommended).** For a candidate with no
   image URL and a fetched page, also download the first `K` of the page's `image_urls`
   (`og:image` first, size floor, same `robots.txt`, limits and politeness), as image items of
   that candidate with `found_on` set to its page. `match.py` classes each; the candidate keeps
   its best row in the `irr.match/1` group (B-097: one picture counts once).
   - Pro: engine-independent and deterministic, and the picture comes from its own page's list
     (B-096's join holds for it, unlike for typed image addresses).
   - Con: up to `K` more downloads per hit, and more `match.py` time on unrelated pictures. A
     picture loaded only by script is missed.
   - To decide: `K`, the size floor, and how rows of one candidate are reported (all rows, or the
     best only).
2. **`browsersearch.py` opens each hit to read the engine's picture address.**
   - Con: more automated clicks on engine pages per search (ADR-0019 keeps them minimal), and it
     depends on engine page structure that changes often.
3. **Use the engine's thumbnail as the candidate picture.**
   - Con: it is on the engine's own domain (`OWN_DOMAINS`), small, and never archived under the
     page, so it gives no `EARLIER_COPY`. Rejected unless it is only a hint.
4. **A separate step (`pagepics.py`) picks a page's picture by ORB features before `fetch.py`.**
   - Con: a new script and contract for what option 1 does inside the existing fetch.

## Deliverables

- An ADR (or ADR-0019 amendment) with the chosen option and its parameters, approved by the
  maintainer.
- Implementation specs: the `fetch.py` (and, if needed, `match.py`) change as a regular task
  before M3-17, and updates to M3-17's acceptance criteria and M3-16's runbook outline.

## Acceptance criteria

1. The ADR names the option, its parameters (for option 1: `K`, the size floor, how one
   candidate's rows are reported) and what a page-only hit that still has no picture records.
2. It states the effect on B-096 and B-097 and on `match.py`'s time per case, using the M3-08
   numbers.
3. The implementation task is in `docs/dev/PLAN.md` before M3-17, with a spec any agent can
   implement without asking; M3-17's and M3-16's specs are updated.

## Out of scope

- Implementation (follow-up task).
- TinEye and API mode, which already give picture addresses.

## Decisions

## Outcome

## Follow-ups
