# 0020. A candidate that names only a page is compared through the pictures its page lists

- Status: accepted
- Approved: maintainer, 2026-11-04 (M3-19 review, all decisions as proposed:
  `K` = 4, every page picture its own row, the `LOCAL_EDIT` risk decided in M4-00 with M3-16's
  numbers)
- Date: 2026-11-04
- Amends: ADR-0019 section 5 (what a parser may give as a hit's image URL)
- Stand: ADR-0014 decision 6 (fetching policy), ADR-0016 sections 1-3, ADR-0018 (one picture
  counts once; ties), EVIDENCE-RULES section 5 (no rule changes)
- Amended by: [ADR-0023](0023-provenance-rule-decisions-from-m3.md), 2026-11-06 (section 3: page
  pictures give no `LOCAL_EDIT`)
- Updated: 2026-11-10 (M4-09, M4-00 decision 11): `image_urls` also lists, after `<img src>`,
  the largest candidate of each `srcset` (on `<img>` and `<picture><source>`), then `data-src`,
  `data-lazy-src` and `data-original` on `<img>` (B-113); `K` stays 4

## Context

`match.py` compares the subject with fetched images only. `fetch.py` downloads the image URL a
candidate names, and for a page it records the page's picture addresses (`image_urls`:
`og:image`, `twitter:image`, then `<img src>` in document order, at most 50) without fetching
them. A candidate that names a page and no picture therefore never reaches `match.py`, and so
never gives `NEAR_DUP`, `EARLIER_COPY`, `ORIGIN_TRACED` or `ORIGIN_AI`.

M3-08 (2026-11-04, six cases; `docs/VALIDATION.md`, M3) showed that
this is the normal case for browser mode (ADR-0019):

- Bing's "pages with this image" lists page addresses (behind `/ck/a` redirects), sizes and
  dates; its only picture is Bing's own thumbnail. Lens's "exact matches" lists pages and titles,
  with thumbnails on Google's domains. TinEye, which gives picture addresses, is used only
  through its API.
- In the run, each Bing and Lens page was opened and its picture picked by hand. Two of the five
  `OUT_OF_CONTEXT` verdicts (C2, C6) rest only on copies found that way, and a third (C3) on one
  of its two sites.
- The matching picture was usually the page's `og:image` or one of its first large `<img>`
  sources. Some pages carried it only in a gallery further down or loaded it by script, and
  video pages had none.
- Picking by `match.py`'s class dropped pages whose picture `match.py` cannot class; picking by
  ORB features alone kept them.
- B-096 counted genuine copies whose typed image address was not in their page's
  `image_urls` (3 to 7 per case): the page names a resized variant of the address, or more than
  50 pictures.
- Times (Windows): `fetch.py` 4-155 s per case (all calls), `firstseen.py` 3-101 s; `match.py`
  was not timed.

Measured for this decision (Linux container, 4 cores, OpenCV 4.14.0, synthetic photo-like
pictures, `align.align_pair` and `align.pixel_class` per pair): an unrelated picture costs
0.26-0.44 s (0.44 s when its aspect ratio equals the subject's, since `scaled` is then compared
block by block before it fails), a resized genuine copy 0.01 s, a crop inside a picture four
times larger 0.72 s (the area-reduced fallback with its ECC refinement).

## Decision

### 1. `fetch.py` downloads the pictures of a page-only candidate

- **Which candidates.** A candidate with a page URL and no image URL whose page item in the same
  call is fetched as a page (`kind` `page`, `found_on` null, outcome `fetched`). This holds for
  every source of candidates: browser mode, API hits without a picture (Cloud Vision's
  `pagesWithMatchingImages` may have none), and imported lines with a page only. A candidate
  that names an image URL is fetched as today, also when that fetch fails. URLs given with
  `--url` have no candidate and get no page pictures.
- **Which pictures.** The page item's own `image_urls`, in their order (`og:image`,
  `twitter:image`, then `<img src>`; since M4-09 followed by the largest `srcset` candidates and
  the `data-src`, `data-lazy-src` and `data-original` values). URLs whose path ends in `.svg` or `.ico` (any case) are
  skipped without a request: `match.py` cannot compare them. Only the candidate's own page is
  read; pages reached through a page picture are never read for pictures.
- **How many.** At most `K` pictures per page that pass the size floor (`--page-pictures K`,
  default 4, 0 to 8; 0 turns page pictures off), from at most `2K` requests per page (8 by
  default), and at most 200 page-picture items per call. Both caps count items, so a picture
  URL already fetched in the call (reused, no second download) uses them up too, and a call
  never holds more than 300 items. Page pictures also stop once their bodies downloaded in the
  call reach 200 MiB (`MAX_PAGE_PICTURE_BYTES`; each picture stays under the 25 MiB image
  limit), so the worst case stays near today's (50 x 25 MiB). Requests go in rounds: the next
  picture of each page that still needs one, in candidate order, then the round after. The
  first pictures of every page are fetched before the call's budget can run out, and
  consecutive requests go to different hosts, so the one-request-per-second-per-host limit
  rarely waits.
- **Size floor.** A fetched picture whose shorter side is below 100 px or whose longer side is
  below 200 px gets the new outcome `too_small` on its page-picture item, keeps no body there,
  and does not count towards `K`. The downloaded file is not deleted: the same bytes of the same
  URL land on one path in every call, and another item or output may list it.
  This drops icons, avatars, logos and tracking pixels. The smallest subject in M3-08 was 474x246
  px, so a copy at half its size still passes.
- **Politeness.** Each request goes through the same `robots.txt` check, throttle, size limits,
  cache and offline replay as every other `fetch.py` request (ADR-0014 decision 6). A URL that
  another request of the call already fetched is not fetched again; the candidate gets its own
  item for it.
- **Record.** Each page picture is an ordinary `irr.fetch/1` item of the candidate, with
  `found_on` set to the page item's final URL and a new field `page_image_index`: the URL's
  position in that page item's `image_urls`. Items requested as a candidate's own image URL, and
  every item written before this ADR, have `page_image_index` null. A page item whose page
  pictures stopped because the call's budget was spent gets a fixed note, "page pictures not
  requested: the call's budget is spent".

Meaning: a page picture is a picture the page itself names. It says that this page carries
that file, not that it is the picture the engine matched, and not that it shows the subject:
`match.py` decides that by pixels.

### 2. `match.py`: every page picture is a row; pages without a picture are listed

- **Rows.** Every fetched page picture is compared and reported as its own row, as every
  fetched image is today. The row carries the candidate, the candidate's page URL, its own
  image URL and `page_image_index`. A page that shows one picture at two sizes (a 1200 px
  `og:image` and an 800 px inline copy) gives two rows of one candidate. Each has its own
  archive lookup in `firstseen.py`, so the variant the Wayback Machine captured is not lost.
- **No best-row selection.** Reporting only the best row would hide the other copies' archive
  lookups. It would also need a ranking among rows of the same class, which the class table
  does not give. Counting needs no selection either (section 3).
- **Pages without a picture.** `irr.match/1` gains `pages_without_picture`: one entry per
  page-only candidate of the given fetch outputs that has no compared row, with the candidate,
  the fetch output, the page URL and a reason. A candidate is page-only in a fetch output when
  that output holds its fetched page item and no item requested as its image URL (`found_on`
  set and `page_image_index` null). The reason is the first that applies:
  - `no_image_urls`: the page names no picture (a video page, or a picture loaded by script);
  - `not_requested`: no page picture was requested (`--page-pictures 0`, every URL skipped by
    extension, or the call's budget spent);
  - `below_floor`: at least one page picture was `too_small`, and none was kept as an image;
  - `not_fetched`: otherwise (`robots.txt`, HTTP errors, answers that are not images).

  A page whose pictures are all `different` is not in this list: its rows show that the page
  was compared and showed no copy. The summary prints the count per reason.
- **Speed.** `match.py` compares each distinct image body (by sha256) once per subject picture
  and reuses the outcome for every row with that body (two engines often return the same page).
  This changes no output.
- **Limit.** `MAX_MATCH_CANDIDATES` rises from 200 to 400 rows per call, and `irr.fetch/1`'s
  `MAX_ITEMS` from 100 to 300 (100 as today plus the 200 page-picture requests). Both are
  validation limits: earlier records still validate. One `match.py` call should take every
  fetch output of the run, since the earliest copy is chosen within one match record (B-099).
  With the default `K` = 4, Bing and Lens give at most 200 rows and leave 200 for other
  providers. With `K` = 8 they alone can reach 400, and `match.py` then exits 2 (as above 200
  today), so a `K` = 8 rerun passes only the browser-mode fetch outputs.

### 3. Effect on the evidence rules (none changed)

- **Origin.** A page picture is an image item of a candidate whose page was fetched in the same
  output. The `irr.fetch/1` resolver already gives it that page's origin (ADR-0018), and its
  match and firstseen rows have the page's origin too (ADR-0016 section 5).
- **B-097, one picture counts once.** Every row of one candidate has the same origin and counts
  in the `irr.match/1` group with the candidate's fetch items (ADR-0018). So two or four rows of
  one page count once per target and direction, as one row does today. Merge links between
  `NEAR_DUP` rows of one candidate join an origin with itself and change nothing.
- **B-096, image and page joined by the candidate key alone.** A page picture comes from its
  page's own list, so the join B-096 proposes ("only when the page lists the image URL") holds
  for it by construction. Page-only hits therefore do not depend on typed image addresses and
  are unaffected by B-096's outcome in M4-00. B-096 stays open for typed image URLs (imports,
  API hits, and browser hits whose result names a picture address off the engine's domains),
  and its strict xfail is unchanged.
- **A page picture cited as a fetched file.** Cited directly as a file (EVIDENCE-RULES section
  5, rule 3), a page picture takes the domain of its own final URL, often a CDN, not the
  page's. This is today's rule for every fetched image, unchanged.
- **Earliest copy and ties (ADR-0018).** Rows of one page with different image URLs are copies
  that differ. If two of them are archived in the same second, the record has no earliest copy,
  the cautious result, as for B-107. One URL that two engines both lead to stays "one copy
  listed twice" and keeps its lowest candidate ID. A new case becomes common: one picture URL
  listed by two different pages (two articles of one site, or a picture hotlinked by another
  site). Both rows get the same `archived_at` from one CDX lookup but different `page_url`s, so
  if that capture is the earliest, the record has no earliest copy. `EARLIER_COPY` is not
  affected (it is per row). M3-16 counts these ties.
- **`LOCAL_EDIT` risk.** An `og:image` is often a social card with the publisher's overlay
  (a logo, a caption bar). Against the subject it can be `edited` (one local region). Archived
  before every unedited copy, it would give `LOCAL_EDIT` on a genuine subject. Typed image URLs
  carry the same risk today, but page pictures put `og:image` first on every page. The
  consequence would be a false `MANIPULATED` verdict (`LOCAL_EDIT` supports `H:manipulated`).
  Proposed: no rule change now. M3-16 records every `edited` row from a page picture with what
  differs, and M4-00 decides with those numbers (with the `LOCAL_EDIT` risk M3-08 could not
  measure). An interim option for the maintainer: no `LOCAL_EDIT` from a row with a
  `page_image_index` until M4-00 decides (an `og:image` overlay then gives no tag, at the cost
  of a real edit found only on a page picture).

### 4. Parsers give no engine thumbnail as an image URL (ADR-0019 section 5)

`web_common.keep` sets a hit's image URL to null when the URL lies on one of the engine's own
registrable domains (`OWN_DOMAINS`), and keeps the hit with its page URL. An engine's thumbnail
is small and hosted under the engine, and it was never archived as the page's picture, so it can
give no `EARLIER_COPY` (option 3 below). It would also stop the page's own pictures from being
fetched. A parser gives an image URL only when the result names the picture's address on
another domain. Deduplication by (page URL, image URL) then applies to the cleaned values.

### 5. Effect on time (estimates, measured in M3-16)

Per engine, a browser search gives at most 25 hits, so one `fetch.py --top 25` call adds at most
100 counted page pictures from at most 200 requests:

- **`fetch.py`.** About 3 to 6 picture downloads per page (the floor drops icons and logos)
  means 75 to 150 extra requests per engine. Requests go in rounds across hosts and pictures are
  mostly 0.1-0.5 MB, so this adds roughly 1 to 2 minutes per engine call. M3-08's 60-155 s per
  case becomes about 3 to 5 minutes for both engines.
- **`match.py`.** Up to 2 x 25 x 4 = 200 rows per subject picture, fewer after deduplication by
  body. At 0.3-0.45 s per unrelated pair and up to 0.7 s for a crop of a much larger picture,
  this is about 1 to 1.5 minutes per still subject and about 3 to 4 minutes for a video with
  three keyframes. By the same per-pair times, a case with M3-08's 21 candidates takes about
  10 s today. These are lower bounds: the per-pair times come from synthetic pictures of at
  most 3600 px, and real pictures reach 6616 px (M3-08 C1).
- **`firstseen.py`.** It looks up only rows above `different`, about 1 to 2 per page that
  carries a copy, so its time grows with the copies found, as today, at most about twofold
  when a page shows the picture at two sizes.

## Consequences

- Bing and Lens hits from browser mode reach `match.py` without manual steps, so browser mode
  can stand in for M3-08's hand-picking. M3-16 measures how many hand-picked pictures of M3-08
  lie within the first `K` page pictures.
- A picture loaded only by script, carried only in `srcset` or `data-src`, or placed after the
  first `2K` addresses is missed. Its page is then listed in `pages_without_picture` (reason
  `no_image_urls` or `below_floor`) or has only `different` rows. Reading `srcset` and
  `data-src` into `image_urls` is follow-up B-113 (decided with M3-16's numbers, since it also
  changes B-096's measure; done in M4-09: they come after `<img src>`, so they are reached
  through a larger `--page-pictures` the agent chooses for a page, not by default).
- More unrelated pictures are compared (about three per page). M3-08 had no unrelated picture
  above `different`. M3-16 counts unrelated page pictures above `different`, and M4-00 revisits
  the thresholds if any appear.
- A run downloads more bytes from more sites, at the same per-host rate and under the same
  `robots.txt` rules. Uploads are unchanged: nothing about the subject leaves the machine.
- Schemas: `irr.fetch/1` gains the outcome `too_small`, the field `page_image_index` and one
  fixed note. `irr.match/1` gains `page_image_index` per row and `pages_without_picture`. All are
  additive with defaults, so both schemas stay major 1.
- Implementation: task M3-20 (cloud-capable, before M3-17). M3-17 keeps engine thumbnails out
  of image URLs and adds a replay check, and M3-16 measures the numbers above.

## Alternatives considered

- **`browsersearch.py` opens each hit to read the engine's picture address (option 2):** more
  automated clicks on engine pages per search than ADR-0019 allows (one navigation after the
  upload), and it depends on engine page structure that changes often. Even then the address
  could be the engine's thumbnail.
- **The engine's thumbnail as the candidate's picture (option 3):** on the engine's own domain
  (`OWN_DOMAINS`), small, and never archived under the page, so it gives no `EARLIER_COPY`. A
  thumbnail match does not show that the page carries the picture.
- **A separate `pagepics.py` that picks a page's picture by ORB features before `fetch.py`
  (option 4):** a new script and contract for what section 1 does inside the existing fetch. It
  also adds a judgement step (which picture is "the" picture) in front of `match.py`. M3-08
  picked by ORB alone to keep pictures `match.py` cannot class, but such a picture gives no
  class above `different`, so no evidence either way: comparing every page picture in
  `match.py` loses nothing that ORB-only picking would gain.
- **Report only the best row per candidate:** fewer rows, but it hides archive lookups of the
  other sizes of the same picture, and it needs a ranking among rows of one class that
  ADR-0016's table does not give.
- **A larger `K` (all 50 addresses):** finds gallery pictures, but at 0.3-0.45 s per unrelated
  pair it multiplies `match.py`'s time by about 12, with many more unrelated comparisons. `K` is
  a flag, so M3-16 can measure a larger value on the cases where 4 missed the copy.
- **A size floor relative to the subject:** `fetch.py` would need to read the subject, which is
  not its job. The fixed floor drops only pictures far smaller than any M3-08 subject, on which
  ORB rarely finds 25 inliers.
