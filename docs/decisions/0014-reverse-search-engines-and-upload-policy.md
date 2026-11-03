# 0014. Reverse image search: manual links by default, official APIs behind an upload opt-in, no browser automation

- Status: accepted; once ADR-0019 (proposed 2026-11-03) is accepted, decision 2 is superseded and
  decision 1 amended by it (manual mode stays available but is no longer the default)
- Approved: maintainer, 2026-10-30 (M3-00 review, all decisions as proposed)
- Date: 2026-10-30

## Context

M3 must find earlier copies of the subject on the web. The plan (PLAN M3-01, M3-05;
ARCHITECTURE "Script inventory") foresaw three `revsearch.py` modes: manual (search links and
result import), browser (automating the engines' web pages) and an optional paid API.

Re-checked on 2026-10-30 (DATA-SOURCES, sources linked there):

- **Google Lens / Google Images** has no public API; Google's terms forbid automated access
  without permission, and Google sued SerpApi, a Lens scraping service, on 2025-12-19.
- **Bing Search APIs**, Visual Search included, were retired on 2025-08-11; the replacement
  ("Grounding with Bing") is an LLM agent service, excluded by ADR-0001.
- **Google Cloud Vision `WEB_DETECTION`** is an official, paid API (first 1,000 units a month
  free, then USD 3.50 per 1,000): pages with full and partial matching images, visually similar
  images, best-guess labels; **no dates**. It accepts the image bytes or a public image URL.
  `vision.googleapis.com` is reachable from cloud sessions.
- **TinEye API** is an official, prepaid API (about USD 0.04 per search): matches with
  `backlinks[]`, each with a `crawl_date`; it accepts an upload or an image URL; a sandbox key
  returns fixed sample results. `api.tineye.com` is not on the cloud allowlist.
- **Yandex Cloud Search API `searchByImage`** is a new official API (billing account, about
  USD 7.50 per 1,000 searches); no dates.
- Uploading the subject sends it to a third party: the person's photo, possibly with location
  metadata, leaves the machine.

## Decision

1. **Manual mode is the default** (`revsearch.py links` and `revsearch.py import`, M3-01, no
   network). `links` prints the engines' search pages: for a subject with a public URL
   (`--image-url`), search-by-URL links for Google Lens, Bing, Yandex and TinEye; otherwise the
   upload pages and the local file to upload (the metadata-free copy of decision 4). `import`
   turns a list of result URLs that the person or the agent copied from an engine's page into
   an `irr.revsearch/1` candidate list. Nothing leaves the machine in this mode.
2. **No browser automation.** The project ships no code that drives the engines' web pages
   (Playwright or similar): it would break their terms, meet CAPTCHAs, and break with every
   page change. An agent that has its own browser tool may use the engines by hand, with the
   person's consent to the upload (`SKILL.md`, M6-01), and import what it found. PLAN M3-05
   becomes API mode only.
3. **API mode** (`revsearch.py api --engine tineye|vision`, M3-05) calls official APIs only:
   TinEye and Google Cloud Vision `WEB_DETECTION`. It requires `--allow-upload` (exit 4
   without, as SCRIPT-CONTRACT section 3 says), also when only a public URL is sent, and an API
   key from the environment (`IRR_TINEYE_API_KEY`, `IRR_GOOGLE_VISION_API_KEY`; never a CLI
   argument, never stored; added to `SECRET_PARAMS` and header redaction). Yandex Cloud stays
   out of M3 (billing and jurisdiction make it a poor default): `docs/dev/IDEAS.md` I-006.
   Scraping services (SerpApi and similar) are never used.
4. **What is uploaded.** API mode never sends the subject file itself: it sends a copy
   re-encoded by `irr_common.media` with no metadata (JPEG quality 90, longest side at most 2048
   px; for a video, each selected keyframe), written to `search/upload/` and recorded with its
   sha256 in the envelope. The person's GPS position, camera serial and C2PA manifest stay on
   the machine. `--image-url` sends the URL instead of bytes.
5. **Candidates are leads, not evidence.** `irr.revsearch/1` lists what an engine (or a person)
   reported: page URL, image URL, engine, rank, and for TinEye the engine's `crawl_date`. It has
   no gate predicates and declares no families, so it cannot be cited as `computed`; its origin
   resolver gives `service:<engine>` for API results and `agent` for imported ones (ADR-0015
   section 3). Pages and images are then fetched by `fetch.py` (M3-02), compared by `match.py`
   and dated by `firstseen.py`; only those outputs can carry tags.
6. **Fetching policy** (`fetch.py`, `firstseen.py`): GET only, no JavaScript, no cookies or
   logins, the project user agent; `robots.txt` is obeyed (RFC 9309: a 4xx `robots.txt` allows
   everything, a 5xx or network error disallows everything, cached at most 24 hours), and a
   disallowed URL is recorded as not fetched; at most one request per second per host; the
   Wayback Machine through the CDX API on `web.archive.org` with backoff on 429, falling back
   to the availability API on `archive.org` (backlog B-009). Save Page Now and archive.today are
   not called (archive.today links are printed for the person only).

## Consequences

- PLAN M3-05 is renamed "`revsearch.py` API mode (TinEye, Google Cloud Vision)"; DATA-SOURCES
  replaces the Google Lens, Yandex and Bing rows' "browser mode" with "manual links", adds the
  Cloud Vision and Yandex Cloud rows, and records the Bing retirement and the SerpApi lawsuit.
- Without an API key and consent the skill depends on the person or the agent doing the search
  by hand; regression cases (M3-07) use imported candidate lists.
- Cloud sessions cannot reach `api.tineye.com` or the CDX API; their recorded responses come from
  a local machine (TinEye sandbox key, Wayback CDX), and live tests are marked `live`.
- The uploaded copy loses metadata on purpose: an engine cannot use the subject's own EXIF to
  find it, which matters little for pixel-based search.

## Alternatives considered

- **Browser automation of Google Lens, Bing and Yandex** (the original M3-05): best coverage
  without keys, but against the engines' terms, CAPTCHA-bound and fragile; the legal risk falls
  on the person running the skill.
- **A scraping API (SerpApi)**: one key for Google Lens results, but it resells scraping that
  Google is litigating against; continuity and terms are uncertain.
- **Uploading the original file:** gives the engines its metadata too; nothing in the search
  needs it.
- **Allowing URL-only API calls without `--allow-upload`:** a "public" URL can be a private
  share link with a token; one consent rule for every outgoing request is simpler to state and
  test.
- **Yandex Cloud in M3:** coverage of Russian-language sources is useful for some cases, but
  it needs a billing account in a supported jurisdiction; parked with a trigger.
