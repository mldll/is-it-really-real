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
| OpenCV (headless) | `match.py`, `forensics.py` | ORB/SIFT features, homography, filters | PyPI `opencv-python-headless` |
| C2PA Trust List, C2PA TSA Trust List | `intake.py` (`irr_common/c2pa_trust.py`) | trust anchors for `Trusted` manifests and timestamps | <https://github.com/c2pa-org/conformance-public/tree/main/trust-list> (PEM and JSON), CC BY 4.0; bundled snapshot (commit `295f13b`, 2026-10-28) in `skills/is-it-really-real/data/c2pa/` with sha256, never fetched at run time (ADR-0013); refreshing it is a skill release. The frozen interim trust list (`contentauth/verify-site`, Apache-2.0) is not bundled; reasons in `data/c2pa/README.md` |
| perceptual hashes (pHash, dHash) | `intake.py`, `match.py`, `keyframes.py` | near-duplicate fingerprints | own numpy implementation in `irr_common/perceptual.py`, parity-tested against <https://pypi.org/project/ImageHash/> 4.3 (`tests/test_irr_common_perceptual.py`; dev dependency for that test only, Python >= 3.12: ImageHash needs scipy and PyWavelets, whose current releases require Python >= 3.12) |
| astral or equivalent | `context.py` | sun position (azimuth/elevation) | pure computation |
| tldextract | `board.py` (`irr_common/origin.py`) | registrable domain of `domain:` origins | PyPI `tldextract`, pinned exactly (`==`, the snapshot decides stored origin keys); bundled Public Suffix List snapshot only (`suffix_list_urls=()`, no cache directory, ICANN section only), never fetched |

From task M2-09, CI installs exiftool and ffmpeg from Ubuntu packages (Linux) and Chocolatey
packages pinned by version (Windows), [ADR 0010](decisions/0010-ci-system-tools-restored.md) (proposed).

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
