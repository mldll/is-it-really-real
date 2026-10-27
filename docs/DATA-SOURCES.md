# Data sources and external services

Every external dependency is listed here before code uses it. "Verify" means the terms, limits or
API details must be re-checked in the milestone's `-00` [ARCH] task before implementation; they
change often.

## Local tools and libraries (no network)

| Tool | Used by | Purpose | Notes |
|---|---|---|---|
| exiftool | `intake.py` | EXIF/XMP/IPTC metadata, maker notes | apt `libimage-exiftool-perl`; Pillow fallback for basic EXIF |
| ffmpeg / ffprobe | `keyframes.py`, `intake.py` | video probing, keyframe extraction | apt `ffmpeg` |
| c2pa-python | `intake.py`, `aigen.py` | read and validate C2PA manifests | PyPI `c2pa-python`; verify trust-list handling |
| Pillow, numpy | most scripts | image I/O, arrays | set `MAX_IMAGE_PIXELS` guard |
| OpenCV (headless) | `match.py`, `forensics.py` | ORB/SIFT features, homography, filters | PyPI `opencv-python-headless` |
| imagehash | `intake.py`, `match.py`, `keyframes.py` | pHash/dHash | PyPI `ImageHash` |
| astral or equivalent | `context.py` | sun position (azimuth/elevation) | pure computation |
| tldextract | `board.py` (`irr_common/origin.py`) | registrable domain of `domain:` origins | PyPI `tldextract`, pinned exactly (`==`, the snapshot decides stored origin keys); bundled Public Suffix List snapshot only (`suffix_list_urls=()`, no cache directory, ICANN section only), never fetched |

## Web services (media mode)

| Service | Used by | Auth / cost | Terms and risks | Domains (cloud allowlist) | Status |
|---|---|---|---|---|---|
| Wayback Machine CDX API | `firstseen.py` | none | rate limits; be polite (cache, backoff); `web.archive.org` resets connections from the cloud environment, `archive.org` endpoints (`archive.org/wayback/available`) work (`docs/dev/DEV-SETUP.md`) | `web.archive.org`, `archive.org` | verify |
| Wayback Save Page Now | `fetch.py` (optional) | none / account for higher limits | rate limited; opt-in only | `web.archive.org` | verify |
| archive.today | manual only | none | no API, CAPTCHAs; link generation only | n/a | — |
| Open-Meteo historical weather | `context.py` | none (non-commercial) | attribution required | `archive-api.open-meteo.com`, `api.open-meteo.com` | verify |
| Google Fact Check Tools API (claim search, image search) | `factcheck.py` | free API key | key handled as a secret, never committed | `factchecktools.googleapis.com` | verify |
| Google Lens / Google Images | `revsearch.py` browser mode | none | no official API; automated use may violate terms; CAPTCHAs; uploads subject media | not used from cloud sessions | verify |
| Yandex Images | `revsearch.py` browser mode | none | as above | not used from cloud sessions | verify |
| Bing visual search | `revsearch.py` browser mode | none | public API retired; browser only | not used from cloud sessions | verify |
| TinEye | `revsearch.py` API mode (optional) | paid API | official API; uploads subject media | `api.tineye.com` | verify |
| Fact-checker sites (AFP Fact Check, Full Fact, Snopes, EUvsDisinfo, StopFake, VoxCheck, others) | `factcheck.py` | none | link generation and fetch of individual pages only; respect robots.txt | per site | verify |

**Upload policy.** Reverse image search sends the subject media to a third party. `revsearch.py`
requires `--allow-upload` for browser and API modes; manual mode only prints search links. The
skill instructs the agent to ask the person before allowing uploads.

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
