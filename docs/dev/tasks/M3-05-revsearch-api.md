# M3-05: `revsearch.py` API mode (TinEye, Google Cloud Vision web detection)

- Status: ready
- Tags: none
- Depends on: M3-01
- Read first: `docs/decisions/0014-reverse-search-engines-and-upload-policy.md` (decisions 3-5),
  `docs/DATA-SOURCES.md` (TinEye and Cloud Vision rows), `irr_common/http.py`
  (`SECRET_PARAMS`, header redaction), `irr_common/revsearch_model.py` (M3-01),
  `tests/fixtures/http/README.md`

## Goal

Search the web for the subject through two official APIs, only with the person's consent
(`--allow-upload`) and a key from the environment, sending a metadata-free copy rather than the
subject file. Results become the same `irr.revsearch/1` candidates as an import, with the
engine's crawl dates where it gives them. PLAN M3-05 was "browser mode and optional API mode";
ADR-0014 drops browser automation.

## Deliverables

- `revsearch.py api` subcommand; engine adapters `irr_common/engines/tineye.py` and
  `irr_common/engines/vision.py` (parse responses into `Candidate`s; no network of their own:
  requests go through `irr_common.http`).
- `irr_common/http.py`: header redaction for `X-Api-Key`-style headers and the two key names;
  `SECRET_PARAMS` gains nothing new if keys go in headers (Cloud Vision accepts the key as
  `key=` query, already redacted).
- Recorded responses: TinEye sandbox responses and Cloud Vision responses written from the
  documented response format with synthetic URLs (`tests/fixtures/http/revsearch/`), secrets
  stripped; `live` tests for each engine, skipped without a key.
- `docs/DATA-SOURCES.md`: TinEye and Cloud Vision rows with endpoints, cost, upload behaviour
  and the date checked; `api.tineye.com` noted as not on the cloud allowlist.
- PLAN line renamed: "M3-05 `revsearch.py` API mode (TinEye, Google Cloud Vision)".

## Interface

```
revsearch.py api --run DIR --engine tineye|vision --allow-upload [--image-url URL]
                 [--file input/<name>] [--limit N] [--out PATH] [--offline]
```

- Without `--allow-upload`: exit 4 before any file is written or request made, also with
  `--image-url`.
- Key: `IRR_TINEYE_API_KEY` or `IRR_GOOGLE_VISION_API_KEY`; missing → exit 3 with the variable
  name; never accepted as an argument, never written to the envelope, cache keys or fixtures.
- Upload: the metadata-free copy of M3-01 (`search/upload/<sha8>.jpg`, written if missing);
  `--image-url` sends the URL instead (TinEye `image_url`, Vision `imageUri`).
- TinEye: `POST /rest/search/` with `sort=crawl_date`, `order=asc`, `limit` (default 50, at most
  100); each backlink becomes a candidate (page URL = backlink page, image URL = backlink image,
  `crawl_date` = the backlink's crawl date as RFC 3339 UTC).
- Vision: `POST https://vision.googleapis.com/v1/images:annotate` with feature `WEB_DETECTION`,
  `maxResults` = limit; `pagesWithMatchingImages` become candidates (page URL; image URL from
  the page's first full, else partial, matching image), then `fullMatchingImages` not already
  listed, with `page_url: null`; `pageTitle` is stored as untrusted text with HTML stripped.
- `imported: False`, `engine` = `tineye` or `vision`; rank = position in the response.

## Acceptance criteria

1. No `--allow-upload` → exit 4, no file written, no request logged.
2. Missing key → exit 3 naming the variable; the key never appears in the envelope, the cache,
   recorded fixtures or stderr (search the bytes).
3. The uploaded bytes are the metadata-free copy (no EXIF, XMP or C2PA; sha256 in `upload`),
   never the subject file.
4. Recorded TinEye response → candidates in crawl-date order with `crawl_date`; recorded Vision
   response → candidates with page URLs and image URLs, titles untrusted and stripped of HTML.
5. HTTP 401/403 from an engine → exit 3 "key refused"; 429 → retried by the client, then exit 3.
6. Offline with recordings → same result as online; offline miss → exit 3.
7. The output is `irr.revsearch/1` and feeds `fetch.py --candidates` unchanged (an end-to-end
   test with recordings: api → fetch).
8. `--help` explains the upload, the cost, and that candidates are an engine's leads, not
   evidence.

## Out of scope

Yandex Cloud (`docs/dev/IDEAS.md` I-006), scraping services, browser automation (ADR-0014),
using `crawl_date` as a gate time (I-007).

## Decisions


## Outcome

## Follow-ups
