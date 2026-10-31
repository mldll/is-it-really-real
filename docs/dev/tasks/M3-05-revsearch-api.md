# M3-05: `revsearch.py` API mode (TinEye, Google Cloud Vision web detection)

- Status: done
- Tags: none
- Depends on: M3-01, M3-02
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

- **TinEye auth and format from the documentation as known, not re-read.** `services.tineye.com`
  and `api.tineye.com` are not reachable from cloud sessions and a web search did not return the
  reference page. The adapter uses the `x-api-key` header, `POST /rest/search/` with
  `sort=crawl_date&order=asc&limit=N` in the query and `image_upload` (multipart) or `image_url`;
  the answer's `results.matches[*].backlinks[*]` with `url`, `backlink`, `crawl_date`. M3-08
  checks this against a live answer on a local machine and re-records the fixtures.
- **No header redaction code.** `HttpClient` never stores, logs or hashes request headers, so a
  key header cannot reach the cache, the envelope or a fixture; tests search the bytes. The Vision
  key goes in `key=`, already in `SECRET_PARAMS`.
- **`HttpClient.post_form`** (multipart) with a boundary derived from the content, so the same
  upload gives the same body and cache key (offline replay of a recorded upload works).
- **Recordings use `--image-url`**: request bodies (cache keys) then do not depend on the JPEG
  encoder of the installed Pillow. They are produced by `tests/fixtures/revsearch_fixtures.py`
  through `HttpClient(record_dir=...)`; a test checks they are current.
- **Crawl-date order is applied by the adapter** (stable sort, undated last) as well as asked of
  TinEye, so a server ignoring `sort` cannot reorder candidates. Rank and `K<n>` ids follow the
  final order; an unparsable crawl date gives `crawl_date: null`, not a dropped candidate.
- **Hits without a usable http(s) URL are skipped with a warning**, as in an import; `--limit`
  caps the kept candidates as well as the request.
- **Vision per-request `error`** with code 401/403 (HTTP) or 7/16 (gRPC PERMISSION_DENIED,
  UNAUTHENTICATED) is a refused key; any other code an engine error; both exit 3.
- **Answers are cached without expiry** (`ttl_s=None`, as other recorded lookups): a repeated
  search of the same bytes is not billed again. 401/403 and 429/5xx are not cached (`http.py`),
  nor an error answer sent with HTTP 200 (a Vision per-request `error`, a TinEye `code` other
  than 200): `post_json`/`post_form` take a `cacheable(body)` predicate (review finding).
- **Engine error messages are not repeated** in stderr: they are external text. Vision code 7
  is reported as "refused the key or access to --image-url", since Vision uses it for both.
- **The Vision key is URL-encoded** (`urlencode`), so a key with `&` or `#` stays one redacted
  `key=` value.
- **A page-less Vision image already listed with its page is skipped** after URL normalisation
  (the adapter de-duplicates raw URLs, `candidates_from_hits` the normalised ones).
- **A date-only TinEye crawl date becomes midnight UTC**; the docstring says it is the start of
  the day TinEye named, not a time it reported (matters for I-007).
- **The `irr.revsearch/1` origin resolver accepts `vision`** (`service:vision`): `Engine` lists the
  link engines, `vision` is API-only.
- **`links` and `import` still load no HTTP client** (M3-01 test): the adapters and `http.py` are
  imported inside `api` only.
- **Live tests** (`-m live`) search by `IRR_LIVE_IMAGE_URL` with the engine's key and skip
  without either.


## Outcome

`revsearch.py api --engine tineye|vision --allow-upload` searches the two official APIs through
`irr_common/engines/` and `HttpClient` (new `post_form`, `cacheable`), writing the same
`irr.revsearch/1` candidates as an import (`imported: false`, TinEye crawl dates). Consent,
key handling, the metadata-free upload, refusals, retries, offline replay and the api → fetch
path are covered by `tests/test_revsearch_api.py`; `live` tests run with a key and
`IRR_LIVE_IMAGE_URL` on a local machine.

## Follow-ups

- M3-08 (live, local machine): confirm the TinEye `x-api-key` header, the field names, whether a
  search by `image_url` accepts the empty multipart body, and re-record both engines' fixtures
  from real answers.
- AC7 is tested through `fetch.candidate_requests` and `fetch.run_fetch`, not the `fetch.py`
  CLI (the CLI's own client cannot take a mock transport); the CLI path is covered in
  `tests/test_fetch.py` for imported candidates.
