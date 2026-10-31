# M3-04: `firstseen.py` timeline from archive captures and page dates

- Status: done
- Tags: none
- Depends on: M3-03, M3-09
- Read first: `docs/decisions/0016-matching-timeline-and-provenance-tags.md` (sections 2, 3, 5),
  `docs/decisions/0014-reverse-search-engines-and-upload-policy.md` (decision 6),
  `docs/DATA-SOURCES.md` (Wayback rows), `docs/dev/DEV-SETUP.md` (cloud network notes),
  `irr_common/match_model.py`, `irr_common/fetch_model.py`, `irr_common/http.py`

## Goal

Date every copy that `match.py` found and pick the earliest one. The only date the gates use is
an archive capture of the candidate image URL whose content digest equals the fetched bytes:
a third-party record that those exact bytes existed then (ADR-0016 section 2). Page
publication dates and page captures are shown next to it. The record of the earliest copy
carries what its page and image state about credit and AI generation, so `ORIGIN_TRACED` and
`ORIGIN_AI` can be computed from one cited object (B-015).

## Deliverables

- `scripts/firstseen.py` (new CLI), `irr_common/firstseen_model.py` (pydantic only, loadable by
  `board.py`), `irr_common/wayback.py` (new: CDX and availability queries through
  `irr_common.http`, parsing, base-32 SHA-1 comparison).
- `irr_common/gates/firstseen.py`: `register_families("irr.firstseen/1", {"firstseen"})` and the
  origin resolver with group `irr.match/1` (one candidate cited through match and firstseen
  counts once, B-065) through M3-09's API: a candidate or `earliest` → `domain:` of its page
  fetch item's final URL; anything else None. Predicates are M3-06.
- Recorded responses `tests/fixtures/http/wayback/` written from the CDX README format with
  synthetic URLs (offline tests); real recordings come from a local machine in M3-08 (cloud
  sessions cannot reach `web.archive.org`, backlog B-009).
- Tests `tests/test_firstseen.py`, `tests/test_irr_common_wayback.py`; a `live` test for one
  public CDX query.
- Docs: ARCHITECTURE (inventory, `timeline/`), DATA-SOURCES (Wayback rows re-verified in M3-00:
  CDX only on `web.archive.org`, 429 protections since 2026-09, availability API on
  `archive.org`), DEV-SETUP (recording CDX fixtures locally).

## Interface

```
firstseen.py --run DIR --match PATH [--out PATH] [--offline]
```

- `--match`: a recorded `irr.match/1` output of this run. Candidates of every class except
  `different` and `undecodable` are dated.
- Wayback lookups per candidate (at most 100 candidates, one request per second):
  - image: `GET https://web.archive.org/cdx/search/cdx?url=<image_url>&output=json&fl=timestamp,statuscode,digest&filter=statuscode:200&filter=digest:<sha1_base32>&limit=1`
    (earliest first): the row gives `archived_at`; when it is empty, a second query without the
    digest filter and `limit=1` tells `digest_mismatch` (captures exist, none of these bytes)
    from `none`;
  - page: the same query for `page_url` with `limit=1` gives `page_first_archived_at`;
  - when the CDX call fails (429, reset, timeout) after the client's retries, the availability
    API `https://archive.org/wayback/available?url=<url>&timestamp=19960101` is asked for the
    page only (it returns one closest capture and no digest, so it can give
    `page_first_archived_at` but never `archived_at`), and the candidate gets
    `archive_status: "unavailable"` (B-009). "Unavailable" and "no capture" stay distinct.
- `inputs`: the match envelope and each fetch envelope it names. A candidate's page and image
  fetch items are joined by `candidate` (revsearch envelope sha256 and candidate ID) within the
  same `irr.fetch/1` envelope (`requested_url` is redacted and cannot be a key).
- These are documented API calls, not page fetches: `robots.txt` applies to `fetch.py` (ADR-0014
  decision 6), not here.
- Default `--out`: `timeline/firstseen-<sha8>.json`.

```python
class TimelineCandidate(BaseModel):
    id: str  # the match candidate ID ("M3")
    cls: MatchClass  # JSON key "class", from irr.match/1
    page_url: str | None
    image_url: str
    archived_at: str | None  # RFC 3339 UTC; digest-matched capture of the image URL
    archive_status: Literal["found", "none", "digest_mismatch", "unavailable"]
    page_first_archived_at: str | None
    declared_published_at: PageDate | None  # earliest parsable declared date of the page
    attributions: list[Statement]  # from the page's and the image's fetch items
    ai_statements: list[Statement]


class Earliest(BaseModel):
    candidate: str  # TimelineCandidate.id
    archived_at: str
    page_url: str | None
    image_url: str
    attributions: list[Statement]
    ai_statements: list[Statement]


class FirstseenResult(BaseModel):
    candidates: list[TimelineCandidate]  # sorted by (archived_at or "~", id)
    earliest: Earliest | None  # ADR-0016 section 2: copies showing the whole subject
    rules_sha256: str  # copied from the fetch envelopes (one value, else exit 2)
    wayback: Literal["cdx", "availability_only", "offline"]
```

## Acceptance criteria

1. A candidate whose image CDX rows include a digest equal to its `sha1_base32` gets
   `archived_at` from the earliest such row and `archive_status: found`; rows with other digests
   only → `digest_mismatch`, `archived_at: null`; no rows → `none`.
2. A recorded CDX reset falls back to the availability API: `page_first_archived_at` from its
   closest snapshot, `archive_status: unavailable`, `wayback: availability_only`, never
   `archived_at`.
3. `earliest` is the candidate with the smallest `archived_at` among `identical`,
   `recompressed`, `resized`, and `crop` with `covers_subject` (ties by ID); an `edited`, a
   `near_duplicate` and a crop smaller than the subject are dated but never `earliest`; no such
   dated candidate → `earliest: null` (ADR-0016 section 2).
4. `earliest` carries the attributions and AI statements of its page and image fetch items;
   `rules_sha256` is copied from them, and fetch envelopes with different rule hashes are exit 2.
5. Declared dates and page captures are recorded but never set `archived_at` (a page date in
   2015 on a candidate without an image capture leaves it undated for the gates).
6. Tracing: `inputs` list the match and fetch envelopes; the output traces to the subject
   through the match output.
7. Politeness: requests are spaced at least one second apart per host (fake clock), and 429 with
   `Retry-After` is honoured by `irr_common.http`.
8. Offline: every recorded response replayed; a miss for a candidate gives
   `archive_status: unavailable` for it; `wayback: offline` when `--offline` is set.
9. Determinism: same inputs and recordings give the same `result`.
10. `--help` states that `archived_at` is when an archive first stored those exact bytes, not
    when the picture was taken or first published, and that an empty result does not mean the
    picture is new.

## Out of scope

Gate predicates (M3-06), Save Page Now and archive.today (ADR-0014 decision 6), TinEye crawl
dates as gate inputs (they are shown in `irr.revsearch/1` only; `docs/dev/IDEAS.md` I-007).

## Decisions

- **Pacing.** `Throttle`, the per-host pacing of `fetch.py`, moved to `irr_common/http.py`
  (`HOST_INTERVAL_S`), so `firstseen.py` uses the same pacing. `fetch.py` imports it from there.
- **Image digest.** The digest of a candidate image is computed from the fetched file. Its
  sha256 is checked against the match record first; a missing or changed file is exit 2. The
  fetch item's `sha1_base32` is not trusted alone.
- **Joins.** The image fetch item is the one whose body is the match candidate's image, by path
  and sha256. The page is the first `page` item of the same candidate, with `found_on` None, in
  the same envelope; this is the M3-03 audit rule. A match record that names a fetch output not
  listing its image is exit 2.
- **CDX queries.** The second, digest-free query keeps `filter=statuscode:200`, so
  `digest_mismatch` means status-200 captures exist, none of these bytes. The client also
  filters returned rows by digest, so a server that ignores the filter cannot date other bytes.
  An empty CDX body counts as no rows.
- **When the archive fails.**
  - A CDX failure on the image gives `unavailable` for that candidate. A CDX failure on the
    page falls back to the availability API, which never sets `archived_at`.
  - `wayback` is `offline` with `--offline`, `availability_only` when any CDX request failed,
    else `cdx`. A run where everything failed still writes its record.
- **Declared date.** `declared_published_at` is the earliest dated `jsonld_date_published`,
  `og_published_time` or `time_element` of the page item. Modified dates and `Last-Modified`
  are not publication dates.
- **Ordering.** Ties of `archived_at`, and the order of candidates, use the candidate's number
  (M2 before M10) rather than the plain string.
- **Model.** `TimelineCandidate.covers_subject` (from the match alignment) is added, so the
  M3-06 predicates and readers see why a crop is or is not eligible for `earliest`.
- **Recordings.** The offline recordings are generated through `HttpClient`'s own recording
  path from a `MockTransport` serving the CDX README format with synthetic URLs
  (`tests/fixtures/wayback_fixtures.py`); a test checks they are current. The tests build match
  records directly, as recorded `irr.match/1` outputs over fixed image bytes, so the digests do
  not depend on an image encoder.

- **Review fixes.**
  - Malformed, deeply nested or oversized Wayback answers, and refused redirects, give
    `unavailable` for that candidate instead of exit 70 or 4.
  - `covers_subject` is True for whole-frame classes.
  - A page item needs a `final_url`.
  - `tldextract` left the header.
- **Audit fixes.**
  - Rows that are not status 200 never count; the server's filter is not trusted alone.
  - CDX queries send `matchType=exact`, so an image URL ending in `*` is not a prefix query.
  - Wayback timestamps must have 14 digits: padding a short form would move a capture
    earlier.

## Outcome

- **`firstseen.py`** writes `irr.firstseen/1`:
  - digest-matched `archived_at` of the image URL;
  - page captures, falling back to the availability API;
  - declared publication dates, statements, and the earliest whole-subject copy.
- **New modules:** `irr_common/wayback.py` and `firstseen_model.py` (pydantic only).
- **`gates/firstseen.py`:** family `firstseen` and a resolver in the `irr.match/1` group.
- **`Throttle`** moved to `irr_common/http.py`.
- **Recordings:** synthetic Wayback recordings with their generator, and a currency test.
- **Reviewer:** one blocking finding, crashes on malformed answers, fixed.
- **Evidence-auditor:** 2 real gaps fixed; 3 rule questions as strict xfails (B-099 new;
  B-096 and B-097 extended to firstseen); 37 attacks hold.

## Follow-ups

- **B-099:** the earliest copy depends on which fetch outputs the match record used.
- **Pacing:** it waits before requests the cache answers, and the HTTP client's retries are
  paced by its backoff (reviewer notes); refine if runs with many cached candidates get slow.
- **Cache trust:** cached and fixture answers are trusted like live ones (the
  `IRR_HTTP_FIXTURES` variable, the `.irr-cache` entries); the record then says `cdx` (auditor
  note, out of scope like ledger forging).
- **Video subjects:** the earliest copy of a video subject can be a still of one keyframe
  (close to B-098).
