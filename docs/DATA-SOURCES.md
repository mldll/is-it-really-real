# Data sources and external services

Every external dependency is listed here before code uses it. "Verify" means the terms, limits or
API details must be re-checked in the milestone's `-00` [ARCH] task before implementation; they
change often.

## Local tools and libraries (no network)

| Tool | Used by | Purpose | Notes |
|---|---|---|---|
| exiftool | `intake.py` | EXIF/XMP/IPTC/QuickTime metadata, maker notes | <https://exiftool.org/>; apt `libimage-exiftool-perl`, Homebrew, winget `OliverBetz.ExifTool`; minimum version 12.38 (fixes for CVE-2021-22204 and CVE-2022-23935; older versions exit 3). Invocation (`irr_common/metadata.py`): `exiftool -charset filename=utf8 -@ -` with the arguments `-j -G1 -a -n -- <absolute path>` one per line on stdin (UTF-8), because Windows recodes command-line arguments to the ANSI code page and loses non-ASCII file names (exiftool's "Windows Unicode file names" section recommends a UTF-8 argument file); no shell, timeout 60 s, stdout limit 32 MiB (exit 4 above it). `System:*` and `ExifTool:*` groups and binary placeholders are dropped. Pillow fallback for EXIF, the first XMP packet (at most 1 MiB, no DTD or entities) and PNG text |
| ffmpeg / ffprobe | `keyframes.py` | video probing, keyframe extraction | <https://ffmpeg.org/>; apt `ffmpeg`, Homebrew, winget `Gyan.FFmpeg`; untrusted video is decoded only with time and size limits, the demuxer forced from the sniffed container and `-protocol_whitelist file` (no URLs, playlists or concat files); needs ffmpeg 5.1 or newer (`-fps_mode`) |
| c2pa-python | `intake.py` (`irr_common/c2pa_read.py`), `aigen.py` | read and validate C2PA manifests | <https://pypi.org/project/c2pa-python/> (source <https://github.com/contentauth/c2pa-python>), MIT or Apache-2.0, bundles the c2pa-rs library (0.38.0 = SDK 0.91.0). Pinned exactly to the newest release with Windows, Linux and macOS wheels: 0.38.0 (checked 2026-10-28: 0.38.1 has no Windows wheel, 0.38.2 no wheels and no sdist; the Windows wheel is about 87 MB). Settings go per Reader through a `c2pa.Context` (`c2pa_settings`): remote manifest and OCSP fetching off, `core.allowed_network_hosts` empty, redirects off, CAWG identity assertions not decoded; trust through `trust.anchors` (the `trust.trust_anchors` form is deprecated in 0.91.0 and removed in 0.92.0). Verified offline 2026-10-28 (`tests/test_irr_common_c2pa.py`): a remote manifest is reported only through the error message and never requested; a generated CA reads `Valid` + `signingCredential.untrusted`, `Trusted` when configured; ingredient validation is the parent's recorded results corrected by the reader's `ingredientDeltas`; claim signers are checked against every anchor set whatever its kind (`data/c2pa/README.md`) |
| Pillow, numpy | most scripts | image I/O, arrays | images decoded through `irr_common.media` only: pixel limit 200 Mpx (exit 4), decoders limited to JPEG/MPO, PNG, GIF, WebP, TIFF and AVIF (when the Pillow build has it) |
| OpenCV (headless) | `match.py` (`irr_common/align.py`), `forensics.py` | ORB features, RANSAC similarity transforms, resampling, block differences, PNG masks | PyPI `opencv-python-headless` (<https://pypi.org/project/opencv-python-headless/>), Apache-2.0; pinned exactly to 4.14.0.94 (wheels for Windows, Linux and macOS; works with numpy 2.5; 4.12 caps numpy below 2.3), in `pyproject.toml` and the header of `match.py`. Results can differ in the last digits between builds and platforms: one thread and a fixed RNG seed (0) make them repeat on one machine; tests assert classes and rounded numbers, never bytes. A missing OpenCV is exit 3 |
| C2PA Trust List, C2PA TSA Trust List | `intake.py` (`irr_common/c2pa_trust.py`) | trust anchors for `Trusted` manifests and timestamps | <https://github.com/c2pa-org/conformance-public/tree/main/trust-list> (PEM and JSON), CC BY 4.0; bundled snapshot (commit `295f13b`, 2026-10-28) in `skills/is-it-really-real/data/c2pa/` with sha256, never fetched at run time (ADR-0013); refreshing it is a skill release. The frozen interim trust list (`contentauth/verify-site`, Apache-2.0) is not bundled; reasons in `data/c2pa/README.md` |
| perceptual hashes (pHash, dHash) | `intake.py`, `match.py`, `keyframes.py` | near-duplicate fingerprints | own numpy implementation in `irr_common/perceptual.py`, parity-tested against <https://pypi.org/project/ImageHash/> 4.3 (`tests/test_irr_common_perceptual.py`; dev dependency for that test only, Python >= 3.12: ImageHash needs scipy and PyWavelets, whose current releases require Python >= 3.12) |
| astral or equivalent | `context.py` | sun position (azimuth/elevation) | pure computation |
| tldextract | `board.py` (`irr_common/origin.py`) | registrable domain of `domain:` origins | PyPI `tldextract`, pinned exactly (`==`, the snapshot decides stored origin keys); bundled Public Suffix List snapshot only (`suffix_list_urls=()`, no cache directory, ICANN section only), never fetched |
| Playwright for Python | `browsersearch.py` (`irr_common/browser.py` only) | drives a local Chromium-based browser (installed Chrome, else Edge, else Playwright's Chromium) for browser-mode reverse search | <https://pypi.org/project/playwright/>, pinned exactly (`playwright==1.64.0`) in `browsersearch.py`'s header and `pyproject.toml`; each Playwright version expects its own Chromium build: `uvx playwright==1.64.0 install chromium`. Found without starting it by `irr_common/browser_find.py` (also used by `doctor.py`). Downloads off, persistent profile in `.irr-cache/browser-profile/<channel>/`, no option changes the browser's identity (ADR-0019 section 3) |

From task M2-09, CI installs exiftool and ffmpeg from Ubuntu packages (Linux) and Chocolatey
packages pinned by version (Windows), [ADR 0010](decisions/0010-ci-system-tools-restored.md).

## Web services (media mode)

Re-checked on 2026-10-30 for M3 (ADR-0014). Several primary pages could not be opened from the
cloud session; such facts are marked (snippet) and are re-checked in M3-08 from a local machine.

| Service | Used by | Auth / cost | Terms and risks | Domains (cloud allowlist) | Status |
|---|---|---|---|---|---|
| Wayback Machine CDX API | `firstseen.py` (`irr_common/wayback.py`, M3-04: `fl=timestamp,statuscode,digest`, `filter=statuscode:200`, `filter=digest:<base-32 SHA-1>`, `limit=1`) | none | `GET https://web.archive.org/cdx/search/cdx` (<https://github.com/internetarchive/wayback/blob/master/wayback-cdx-server/README.md>): `url`, `matchType`, `from`/`to`, `output=json` (first row = field names), `fl` (`timestamp`, `original`, `mimetype`, `statuscode`, `digest`, `length`), `filter`, `collapse`, `limit` (results ascending by time); no published rate limit; since 2026-09 the Internet Archive answers high-volume automated traffic with HTTP 429 (blog post 2026-09-15, snippet): one request per second, cache, honour `Retry-After`. **Not served on `archive.org`** (404), and `web.archive.org` resets connections from the cloud environment: CDX fixtures are recorded on a local machine (B-009) | `web.archive.org` (not reachable from cloud sessions) | verified 2026-10-30 |
| Wayback availability API | `firstseen.py` (fallback when the CDX server fails: page captures only, `timestamp=19960101`; never `archived_at`, it has no digest) | none | `GET https://archive.org/wayback/available?url=&timestamp=` (<https://archive.org/help/wayback_api.php>): the one closest snapshot, no digest; "subject to change" | `archive.org` (reachable) | verified 2026-10-30 |
| Wayback Save Page Now 2 | not used (`docs/dev/IDEAS.md` I-008) | account S3 keys | publishes the URL to a public archive; rate limited | `web.archive.org` | — |
| archive.today | manual links only | none | no API, CAPTCHAs | n/a (blocked from cloud sessions) | — |
| Google Lens / Google Images | `revsearch.py links` (manual); `browsersearch.py --engine google-lens` (browser mode, ADR-0019, M3-15) | none | no official API. Browser mode uploads the metadata-free copy on the Lens search-by-image page and reads its "exact matches". Terms: Google Terms of Service (<https://policies.google.com/terms>, "Don't abuse our services": automated access is governed by the machine-readable instructions on Google's pages, such as robots.txt); `www.google.com/robots.txt` disallows `/search` for all user agents; `lens.google.com/robots.txt` answers 404. Limits: none published; browser mode runs one search per engine per subject (ADR-0019). Google sued SerpApi (a Lens scraping service) on 2025-12-19 (snippet) | not used from cloud sessions | verified 2026-11-03 |
| Bing visual search | `revsearch.py links` (manual); `browsersearch.py --engine bing` (browser mode, ADR-0019, M3-15) | none | Bing Search APIs retired on 2025-08-11 (<https://learn.microsoft.com/en-us/lifecycle/announcements/bing-search-api-retirement>, snippet); the replacement is an LLM agent service, excluded by ADR-0001. Browser mode uploads the metadata-free copy on Bing Visual Search and reads "pages including this image". Terms: Microsoft Services Agreement (<https://www.microsoft.com/en-us/servicesagreement>, effective 2026-09-30), section 3 (Code of Conduct): do not circumvent restrictions on access to the services, "impermissible scraping" given as an example; `www.bing.com/robots.txt` disallows `/images/search?` and `/images/searchbyimage` for all user agents. Limits: none published; browser mode runs one search per engine per subject (ADR-0019) | not used from cloud sessions | verified 2026-11-03 |
| Yandex Images | `revsearch.py links` (manual) | none | web UI only in the skill; the official Yandex Cloud Search API `searchByImage` (billing account, about USD 7.50 per 1,000, <https://yandex.cloud/en/docs/search-api/operations/search-images-by-pic>) is parked (`docs/dev/IDEAS.md` I-006) | not used from cloud sessions | verified 2026-10-30 |
| TinEye API | `revsearch.py api --engine tineye` (`irr_common/engines/tineye.py`, M3-05, opt-in `--allow-upload`, key in `IRR_TINEYE_API_KEY`) | prepaid, about USD 200 per 5,000 searches (snippet) | official API (<https://services.tineye.com/developers/tineyeapi/>): `POST https://api.tineye.com/rest/search/?sort=crawl_date&order=asc&limit=N` (N ≤ 100, default 50), multipart `image_upload` (the metadata-free copy `search/upload/<sha8>.jpg`) or query `image_url`; key in the `x-api-key` header (never stored: `HttpClient` keeps no request headers); answer `results.matches[*].backlinks[*]` (`url` = image, `backlink` = page, `crawl_date` `YYYY-MM-DD[ hh:mm:ss]`, read as UTC); 401/403 → exit 3 "refused the key"; fixtures in `tests/fixtures/http/revsearch/` written from the documented format (`tests/fixtures/revsearch_fixtures.py`) | `api.tineye.com` (not on the cloud allowlist; the documentation host `services.tineye.com` is not reachable either) | 2026-10-31: auth header and field names from the documentation as known, not re-read live; checked on a local machine in M3-08 |
| Google Cloud Vision `WEB_DETECTION` | `revsearch.py api --engine vision` (`irr_common/engines/vision.py`, M3-05, opt-in `--allow-upload`, key in `IRR_GOOGLE_VISION_API_KEY`) | API key; first 1,000 units a month free, then USD 3.50 per 1,000 (snippet) | official API, `POST https://vision.googleapis.com/v1/images:annotate?key=` (the `key` query parameter is redacted in cache keys, logs and fixtures; discovery document rev. 20261023), one request with base64 `content` (the metadata-free copy) or `source.imageUri`, feature `WEB_DETECTION` with `maxResults` = `--limit`: `pagesWithMatchingImages` (candidates: page URL, first full else partial matching image, `pageTitle` with HTML stripped, untrusted), then `fullMatchingImages` not listed (candidates without a page); `partialMatchingImages` alone, `visuallySimilarImages` and `bestGuessLabels` are not used; **no dates**; `score` deprecated; `imageUri` unreliable for external hosts; a per-request `error` with code 401/403/7/16 → exit 3 "refused the key", other codes → exit 3; synchronous requests not persisted (<https://cloud.google.com/vision/docs/data-usage>, snippet) | `vision.googleapis.com` (reachable) | verified 2026-10-30; adapter 2026-10-31 |
| Web pages and images | `fetch.py` (M3-02) | none | GET only, no JavaScript or cookies, project user agent, `robots.txt` obeyed (RFC 9309: 4xx allows all, 5xx or network error disallows all, cached at most 24 h), one request per second per host (ADR-0014 decision 6); through `irr_common.http`: an overall deadline of 60 s per call, the checked address pinned for the connection when no proxy is configured (no DNS rebinding; behind a proxy, as in cloud sessions, the proxy resolves names), `gzip`/`deflate` decoded with a bounded output, other encodings refused; page bodies up to 5 MiB, images up to 25 MiB | per site (most news sites are blocked from cloud sessions) | — |
| Open-Meteo historical weather | `context.py` | none (non-commercial) | attribution required | `archive-api.open-meteo.com`, `api.open-meteo.com` | verify (M5) |
| Google Fact Check Tools API (claim search, image search) | `factcheck.py` | free API key | key handled as a secret, never committed | `factchecktools.googleapis.com` | verify (M5) |
| Fact-checker sites (AFP Fact Check, Full Fact, Snopes, EUvsDisinfo, StopFake, VoxCheck, others) | `factcheck.py`, `fetch.py` | none | link generation and fetch of individual pages only; respect robots.txt | per site | verify (M5) |

**Upload policy.** Reverse image search sends the subject media to a third party. `revsearch.py`
requires `--allow-upload` for API mode (also for a URL-only request) and then sends a copy
re-encoded without metadata, never the subject file; manual mode only prints search links
(ADR-0014). The skill instructs the agent to ask the person before allowing uploads.

## Models (optional, downloaded on first use)

| Model | Used by | Purpose | Notes |
|---|---|---|---|
| CLIP or DINOv2 image embeddings | `match.py` (optional re-ranking) | semantic similarity for heavily edited copies | Hugging Face download; not required for core matching |
| Open AI-image detectors | `aigen.py` plugin (optional) | AI-generation signal | output is `detector` kind, capped; document false-positive rates measured in M4-06 |

Model domains for cloud sessions: `huggingface.co`, `cdn-lfs.huggingface.co`, `*.hf.co`.

## Claims mode (M8, planned)

| Source | Purpose | Notes |
|---|---|---|
| Google Fact Check Tools API | existing fact-checks for a claim | free key |
| EUvsDisinfo database | known pro-Kremlin disinformation cases | searchable website |
| StopFake, VoxCheck, national fact-checkers | regional debunks | websites; no public APIs found |
| CheckFirst `pravda-network` (GitHub) | known propaganda-network domains, updated frequently | machine-readable lists |
| VIGINUM Portal Kombat domain list | known propaganda-network domains | official CSV |
| `domain-quality-ratings` aggregate (GitHub) | domain reliability priors | research dataset; priors only, never verdicts |
| X Community Notes public data | notes on posts | bulk download |
| RDAP / WHOIS | domain age | new domains are a risk signal |

## Recording fixtures

Every service used in code needs recorded responses in `tests/fixtures/http/` so tests run
offline (see `docs/TESTING.md`). Record with real requests on a local machine, strip secrets, and
note the recording date in the fixture's metadata.
