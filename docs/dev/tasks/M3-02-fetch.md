# M3-02: `fetch.py` safe page and image fetching, visible text, dates and statements

- Status: done
- Tags: none
- Depends on: M3-01
- Read first: `docs/decisions/0014-reverse-search-engines-and-upload-policy.md` (decisions 5-6),
  `docs/decisions/0015-fetched-files-and-derived-origins.md` (sections 1-3),
  `docs/SCRIPT-CONTRACT.md` (sections 3, 4, 8, 9), `irr_common/http.py`, `irr_common/origin.py`,
  `irr_common/untrusted.py`, `irr_common/metadata.py` (`read_metadata`, AI declarations),
  `docs/DATA-SOURCES.md` ("Web services"), `tests/fixtures/http/README.md`

## Goal

The one script that brings outside content into a run. For each URL it records what the server
returned, the final URL after redirects (the origin of everything derived from it, ADR-0015),
the raw body, and for an HTML page its visible text as `.txt` (the only form a `read` quote may
cite, EVIDENCE-RULES section 4), the dates and credits the page states, and the AI statements it
contains. Images are fetched the same way and get their own metadata read. Every file is listed
with its sha256 in one recorded `irr.fetch/1` envelope, so the board can tell a fetched page
from a text the agent wrote (B-027).

## Deliverables

- `scripts/fetch.py` (new CLI) and `irr_common/fetch_model.py` (pydantic result models, no
  network imports, loadable by `board.py`).
- `irr_common/visible_text.py` (new): HTML to visible text with the standard library parser
  (`html.parser`), no third-party HTML library.
- `irr_common/untrusted.py`: `strip_invisible(text) -> str`, shared by `visible_text`,
  `intake.clean_text` and every external string in M3 outputs (B-056): removes Cc (except tab
  and line breaks in page text, which become spaces or newlines), Cf, Co, Cn, Zl, Zp, variation
  selectors (U+FE00-FE0F, U+E0100-E01EF), and the fillers U+115F, U+1160, U+3164, U+FFA0, U+2800.
- `irr_common/http.py` (B-004, B-005, B-006): `HttpClient(deadline_s=...)`, an overall deadline
  per call covering DNS, connect, redirects and body (default 60 s, exit 3 when exceeded); the
  connection uses the address that passed the private-address check (the checked IP is pinned
  for the connection, SNI and `Host` keep the name); responses with a `content-encoding` other
  than `identity`, `gzip` or `deflate` are refused, and decoded bodies are bounded by
  `max_bytes` while decoding (a compressed body cannot expand past the limit).
- `irr_common/robots.py` (new): RFC 9309 parser and check for the project user agent token
  `is-it-really-real`, cached per host for 24 hours through `HttpClient` (4xx: all allowed;
  5xx or transport error: all disallowed).
- `data/ai-statements.json` and `data/attribution-rules.json` (new, closed rule lists, ADR-0016
  section 3), listed in `data/README.md` with source and licence. Format of both:
  `{"schema": "irr.text-rules/1", "version": 1, "rules": [{"id": "...", "pattern": "...",
  "negations": ["..."]}]}`; `pattern` and each negation are Python regular expressions matched
  case-insensitively on whole words of the visible text after `strip_invisible`; a match is
  dropped when a negation matches within the 40 characters before it (for example "not",
  "no", "fake claim that" before "AI-generated"). First rules: "AI-generated", "generated
  (with|by) AI", "made with AI", "created (with|using) (Midjourney|DALL·E|Stable Diffusion|
  Firefly|Sora|Imagen)", platform AI labels; credits: "Photo:", "Photograph by", "©", "Credit:",
  "Courtesy of".
- `irr_common/gates/fetch.py` (new): `register_origin_resolver("irr.fetch/1", ...)` is added by
  M3-09; this task only registers no families and no predicates for `irr.fetch/1`.
- Tests `tests/test_fetch.py`, `tests/test_irr_common_visible_text.py`,
  `tests/test_irr_common_robots.py`, additions to `tests/test_irr_common_http.py`; recorded
  responses under `tests/fixtures/http/fetch/` (synthetic pages written for the tests, recorded
  through the fixture format; no third-party content).
- Docs: `docs/ARCHITECTURE.md` (inventory row `in progress`/`done`, run directory `pages/`),
  `docs/DATA-SOURCES.md` (fetch policy row), `docs/TESTING.md` (fixture pages).

## Interface

```
fetch.py --run DIR (--url URL ... | --candidates PATH [--top N]) [--out PATH] [--offline]
```

- `--url` may repeat (at most 50 URLs per call); `--candidates` reads an `irr.revsearch/1`
  envelope of this run (recorded output) and fetches the page URL and image URL of its first
  `--top` candidates by rank (default 20, at most 50), and lists that envelope in `inputs`;
  each item records its `candidate` (the revsearch envelope's sha256 and the candidate ID, a key
  unique across imports), and an image item the page it was found on (`found_on`). A URL listed
  by several candidates is requested once but gets one item per candidate (same files).
- Default `--out`: `pages/fetch-<first 8 hex of sha256 of the sorted requested URLs>.json`.
- Files are named by the body's sha256 and the first 8 hex of the sha256 of the final URL, so
  one body served by two sites gives two files with two origins (ADR-0015 section 3): page
  bodies `pages/<sha256>-<url8>.html`, visible text `pages/<sha256>-<url8>.txt`, images
  `pages/images/<sha256>-<url8>.<ext>` (`ext` from the sniffed type,
  `irr_common.media.sniff_media_type`). Other content types are not stored.
- Image metadata (creator, credit, AI declarations) is read with `irr_common.metadata`
  (exiftool, Pillow fallback) without decoding pixels; images over the pixel limit of
  `irr_common.media` are stored and listed but their metadata is not read (note).

Result model (`irr_common/fetch_model.py`):

```python
class FetchedFile(BaseModel):
    path: str  # relative to the run, posix
    sha256: str
    bytes: int


class PageDate(BaseModel):
    source: Literal[
        "jsonld_date_published",
        "jsonld_date_modified",
        "og_published_time",
        "og_modified_time",
        "time_element",
        "http_last_modified",
    ]
    value: str | None  # RFC 3339 in UTC when it parses with a zone, else None
    raw: UntrustedText  # at most 100 characters


class Statement(BaseModel):
    rule: str  # rule ID from data/ai-statements.json or data/attribution-rules.json,
    # or a metadata field ("XMP-dc:Creator", "IPTC:Credit")
    excerpt: UntrustedText  # at most 300 characters around the match


class CandidateRef(BaseModel):
    revsearch_sha256: str  # the irr.revsearch/1 envelope the candidate comes from
    id: str  # its candidate ID, "K1".. (unique only within that envelope)


class FetchItem(BaseModel):
    requested_url: str  # as given, redacted (`http.redact_url`)
    final_url: str | None
    outcome: Literal[
        "fetched",
        "http_error",
        "robots_disallowed",
        "refused",
        "unavailable",
        "too_large",
        "unsupported_type",
    ]
    status: int | None
    content_type: str | None
    kind: Literal["page", "image"] | None
    body: FetchedFile | None
    text: FetchedFile | None  # pages only
    text_truncated: bool
    sha1_base32: str | None  # of the body: comparable with Wayback CDX `digest`
    title: UntrustedText | None
    dates: list[PageDate]  # sorted by (source, raw)
    attributions: list[Statement]  # credits and creators (ADR-0016 section 3)
    ai_statements: list[Statement]  # page text rules, or image metadata AI declarations
    image_urls: list[str]  # pages: og:image, twitter:image, <img src>, absolute, max 50
    candidate: CandidateRef | None  # revsearch envelope sha256 + candidate ID ("K3")
    found_on: str | None  # for its image URL: that candidate's typed page_url (display only;
    # never an origin: origins come from final URLs, ADR-0015 section 3)
    notes: list[FetchNote]  # closed Literal of fixed messages


class FetchResult(BaseModel):
    items: list[FetchItem]  # sorted by requested_url
    rules_sha256: str  # sha256 of ai-statements.json + attribution-rules.json
    user_agent: str
```

Limits: page body 5 MiB, image body 25 MiB (exit status per item `too_large`, never exit 4 for
the whole call), visible text 1,000,000 characters (`text_truncated`), 50 URLs per call, one
request per second per host, deadline 60 s per HTTP call (one URL with its redirects; the whole
CLI is bounded by the URL count). Exit codes: 0 when the envelope is written
(also when items failed: their `outcome` says why), 2 bad arguments or a candidates file that is
not a recorded `irr.revsearch/1` output, 3 offline miss for every URL, 4 only for an `--out`
refused by `RunDir.output_path`.

Visible text rules (`irr_common.visible_text.visible_text(html: str) -> str`): drop `head`,
`script`, `style`, `noscript`, `template`, `svg`, `iframe`, `object`, comments, and elements
with `hidden`, `aria-hidden="true"`, or an inline `style` with `display:none`,
`visibility:hidden`, `font-size:0`, `opacity:0`, or `color` equal to `background-color`; block
elements end a line; whitespace runs collapse; `strip_invisible` last. Stylesheet rules are not
evaluated (a class hidden by CSS stays visible: documented limitation, `untrusted: true` covers
it).

## Acceptance criteria

1. A recorded page fetch writes `.html`, `.txt` and an envelope listing both with their sha256,
   the final URL after a recorded redirect, `outcome: fetched` and the status.
2. Hidden content (each rule above, one fixture element each) is absent from `.txt`; visible
   text in the same page is present; a zero-width joiner, a variation selector and U+3164 inside
   a word are removed (B-056), and `intake.clean_text` uses the same function.
3. Dates: a fixture with JSON-LD `datePublished`, `article:published_time`, `<time datetime>`
   and a `Last-Modified` header yields four `PageDate`s with UTC values; a date without a zone
   has `value: null` and its raw text.
4. Attributions and AI statements: fixtures matching each rule of the two data files yield
   their rule IDs; a page saying "not AI-generated" yields no AI statement (the rule list's
   negation guard); an image whose XMP declares `trainedAlgorithmicMedia` yields the metadata
   declaration as an AI statement, and its `XMP-dc:Creator` as an attribution.
5. `robots.txt`: disallowed path → `robots_disallowed`, no request for the page; a 404
   `robots.txt` → fetched; a 503 `robots.txt` → disallowed; the robots answer is cached.
6. `--candidates` fetches page and image URLs of the top N candidates of an `irr.revsearch/1`
   output, and refuses (exit 2) a file that is not a recorded output of that schema.
7. Limits: a page over 5 MiB is `too_large` and stores nothing; a gzip body that expands past
   `max_bytes` is refused while decoding (B-006); a `content-encoding: br` response is refused;
   a slow server that exceeds the 60 s deadline is `unavailable` (B-005, `MockTransport` with a
   fake clock).
8. DNS pinning (B-004): a resolver that returns a public address for the check and a private
   one afterwards cannot reach the private one (the pinned address is used).
9. Offline: with `--offline` and no fixture for a URL, that item is `unavailable`; with no
   fixture for any URL, exit 3.
10. Determinism: two offline runs give byte-identical `result`; items sorted; envelope `network`
    lists every request.
11. The envelope is a recorded output (`RunDir.write_output`); `.txt` and `.html` files are not
    envelopes and are listed only by it.
12. Contract tests: `--help` says what a fetched page means and does not mean (a page states
    things; nothing here checks them), exit codes as above, no network outside `irr_common.http`.

## Out of scope

Reverse search (M3-01, M3-05), comparing images (M3-03), archive lookups (M3-04), board rules
on fetched files (M3-09). JavaScript rendering, logins, cookies, Save Page Now (ADR-0014
decision 6).

## Decisions

- **Address pinning through httpcore's network backend.** `_PinningBackend` maps each checked
  host name (its ASCII `xn--` form) to the address that passed `_check_url`; the default
  transport's pool is rebuilt with it (httpx's `HTTPTransport` has no backend option, so its
  `_pool` is replaced). TLS still names and verifies the host. **With an environment proxy**
  (`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, set in cloud sessions) httpx's own transport and the
  proxy are used and the proxy resolves names; only the check applies (a custom transport would
  turn httpx's environment proxies off, reviewer finding). `allow_private` (tests only) also uses
  httpx's transport. `httpcore` joins `pyproject.toml`, the import allowlist (`http.py`) and the
  headers of `doctor.py` and `fetch.py`.
- **Bodies are read raw and decoded here** (`gzip`, `x-gzip`, `deflate` as zlib or raw stream),
  each inflation step bounded by the room left under `max_bytes`; a response that httpx has
  already read (a test transport's `content=`) is taken as decoded. `accept-encoding: identity`
  is still sent.
- **The deadline is checked between operations and chunks** with an injectable clock; a host
  lookup cannot be interrupted, so it counts but cannot be cut short.
- **Recorded responses are generated by the tests** (`MockTransport` + `record_dir` into a
  temporary fixture directory, replayed offline by the CLI) instead of committed under
  `tests/fixtures/http/fetch/`: the pages are synthetic and written in the test, so committing
  their bytes would only duplicate them.
- **Robots offline:** without a recorded `robots.txt` the item is `unavailable` (the answer is
  unknown), not `robots_disallowed`; tests record `robots.txt` with the pages.
- **Rule matching:** a rule matches from a word start (`(?<!\w)` is prepended); patterns end
  their own words (`\b`), so `©` and `Photo:` work. Each rule gives its first match not preceded
  by a negation within 40 characters.
- **Image metadata** is read for credits (`XMP-dc:Creator`, `XMP-photoshop:Credit`,
  `XMP-dc:Rights`, `IPTC:By-line`, `IPTC:Credit`, `IFD0:Artist`, `IFD0:Copyright`) and AI
  declarations (`metadata:<rule>`); the pixel limit is checked from the header (`Image.open`
  reads no pixels).
- **Kind detection:** an image is what `sniff_media_type` says from the body's first bytes; a
  page is `text/html` or `application/xhtml+xml`, or a body starting with `<!doctype html` or
  `<html`; anything else is `unsupported_type` and stores nothing.
- The cache is `.irr-cache/` next to the run directory (`irr-runs/.irr-cache/`), shared across
  runs as ARCHITECTURE says.
- **Pages are downloaded up to the image limit** (25 MiB, one client per call) and marked
  `too_large` above 5 MiB before anything is stored: the type is known only from the body.
- **External strings in the envelope:** URLs (`requested_url`, `final_url`, `found_on`,
  `image_urls`) are percent-encoded down to visible ASCII and at most 2048 characters (a longer
  image URL is left out), so a hidden character shows as `%E2%80%8B` instead of being removed
  (the URL still names the same resource); `content_type` loses invisible characters and is cut
  at 200 characters; text fields are `UntrustedText`.
- **Charsets:** only text encodings named by the header or a `<meta charset>` are used
  (`idna`, `rot13` or `base64` fall back to UTF-8 with replacements and a note).
- **Robots and refused addresses:** a URL the client refuses (literal IP, private address) is
  `refused`, not `robots_disallowed`; the `robots.txt` request is throttled like a page request.
- **Truncated compressed bodies** are refused (`unavailable`), not stored as complete.
- Both rule sets read the same visible text (cut at 1,000,000 characters when longer).
- The deadline is checked between operations: the worst case of a call is about
  `deadline_s + timeout_s`, plus a host lookup and a `Retry-After` wait (http.py docstring).
- Implementation and tests were written in the same session; the tests encode every criterion.

## Outcome

- `scripts/fetch.py` (`irr.fetch/1`): pages (raw HTML, visible text `.txt`, title, dates,
  credits, AI statements, image URLs) and images (SHA-1 in CDX digest form, metadata credits and
  AI declarations), robots.txt obeyed, one request per second per host, per-item outcomes.
- `irr_common/visible_text.py` (stdlib parser, implied end tags, raw-text `<script/>`),
  `irr_common/robots.py` (RFC 9309), `irr_common/fetch_model.py`, `untrusted.strip_invisible`
  (also used by `intake.clean_text`), `data/ai-statements.json`, `data/attribution-rules.json`,
  `irr_common/gates/fetch.py` (no families, no predicates).
- `irr_common/http.py`: overall deadline (B-005), address pinning without a proxy (B-004),
  raw bodies decoded with bounded steps, other encodings refused, truncated bodies refused
  (B-006).
- Two `reviewer` passes: 6 + 4 blocking findings (proxy bypass, an untested decoding bound,
  hidden-text leaks and losses in the parser, a charset crash, uncleaned URLs), all fixed with
  tests. Deviation: recorded responses are generated by the tests (Decisions).

## Follow-ups

- With a proxy configured, hosts matched by `NO_PROXY` (and `http://` URLs when only
  `HTTPS_PROXY` is set) go direct through httpx's transport without pinning; pin them too, or
  keep it documented - by: any.
- `doctor.py` decides proxy versus pinning from `os.environ`, not its injectable
  `Environment.environ` - by: any.
- `network.requests[].url` (from server `Location` headers) is not passed through
  `fetch.safe_url` - by: M3-04 (the next script that adds requests to an envelope).
- Visible-text limitations beyond those documented: closed `<details>` content and MathML text
  show; `p`/`li` are not implicitly closed through inline wrappers (visible text can be lost);
  text after a `<title>` in head is dropped - by: M3-08 (measure on real pages).
- `_Decoder` chooses zlib or raw deflate from the first chunk (a one-byte first chunk is taken
  as raw), and a multi-member gzip body is cut after the first member - by: any.
- A `Retry-After` wait (up to 30 s) is not shortened to the deadline - by: any.
