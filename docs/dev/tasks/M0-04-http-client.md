# M0-04: `irr_common.http` - cached HTTP client with offline replay

- Status: done
- Tags: none
- Depends on: M0-03
- Read first: `docs/SCRIPT-CONTRACT.md` (network, safety), `docs/TESTING.md` (recorded responses)

## Goal

One HTTP client used by every network-using script: polite (timeouts, retries, user agent),
cached, safe (scheme, size and private-address limits, secret redaction), loggable into the
envelope, and fully replayable offline from recorded fixtures.

## Deliverables

- `skills/is-it-really-real/scripts/irr_common/http.py`
- `tests/test_irr_common_http.py`
- `tests/fixtures/http/README.md` describing the recording format
- Runtime dependency `httpx>=0.27` (`uv add httpx`)

## Interface

```python
@dataclass(frozen=True)
class HttpResponse:
    url: str            # final URL, secrets redacted
    status: int
    headers: dict[str, str]   # lower-cased; subset: content-type, content-length, last-modified, date, etag
    content: bytes
    from_cache: bool
    sha256: str

class OfflineMissError(UnavailableError)     # exit 3; message names method + redacted URL + cache key
class ResponseTooLargeError(RefusedError)    # exit 4
class BlockedAddressError(RefusedError)      # exit 4

class HttpClient:
    def __init__(
        self,
        cache_dir: Path,
        *,
        offline: bool | None = None,          # None -> env IRR_OFFLINE == "1"
        fixtures_dir: Path | None = None,      # None -> env IRR_HTTP_FIXTURES, if set
        record_dir: Path | None = None,        # when set, write every live response as a fixture
        user_agent: str = "is-it-really-real/<version> (+https://github.com/<owner>/is-it-really-real)",
        timeout_s: float = 20.0,
        max_bytes: int = 25 * 1024 * 1024,
        max_retries: int = 2,
        allow_private: bool = False,
        transport: httpx.BaseTransport | None = None,      # tests inject httpx.MockTransport
        resolver: Callable[[str], list[str]] | None = None, # host -> IPs; default socket.getaddrinfo
        sleep: Callable[[float], None] = time.sleep,
    ) -> None
    def get(self, url: str, *, params: Mapping[str, str] | None = None,
            headers: Mapping[str, str] | None = None, ttl_s: int | None = 7 * 86400) -> HttpResponse
    def post_json(self, url: str, payload: JsonValue, *, headers: Mapping[str, str] | None = None,
                  ttl_s: int | None = None) -> HttpResponse
    @property
    def log(self) -> NetworkLog
```

Rules:

- **Cache key:** sha256 of `METHOD + "\n" + redacted URL with sorted query + "\n" + sha256(body)`.
  Entries: `<key>.json` (metadata incl. `recorded_at`) + `<key>.body`. `ttl_s=None` = never expires.
- **Redaction:** query parameters named `key`, `api_key`, `apikey`, `token`, `access_token`,
  `secret` (case-insensitive) become `REDACTED` in cache keys, logs, fixtures and `HttpResponse.url`.
  Request headers are never stored.
- **Offline:** look up `fixtures_dir`, then `cache_dir`; on a miss raise `OfflineMissError`.
  Never open a socket (tests assert this by using a transport that fails on use).
- **Safety:** only `http`/`https`; literal IPs, `localhost`, and hosts resolving to loopback,
  private, link-local or reserved addresses are refused unless `allow_private=True` (resolution
  only when online). Responses larger than `max_bytes` (by header or while streaming) are refused.
- **Retries:** on connect errors, 429 and 5xx: up to `max_retries` with exponential backoff
  (1 s, 2 s, ...), honouring `Retry-After` up to 30 s, via the injectable `sleep`.
- **Log:** every call appends a `NetworkRequest` (redacted URL, status, `from_cache`, bytes,
  sha256) and sets `used=True` when a live request was made.

## Acceptance criteria

1. A live GET (mock transport) is cached; the same GET again is served from cache with
   `from_cache=True` and no transport call; an expired entry triggers a new request.
2. In offline mode a recorded fixture is replayed; a miss raises `OfflineMissError` (exit 3) and
   the transport is never called.
3. `record_dir` writes fixtures that a second client in offline mode replays byte-identically.
4. API keys in query strings never appear in cache files, fixtures, logs, `HttpResponse.url` or
   exception messages.
5. `file://`, `ftp://`, `http://127.0.0.1/`, `http://localhost/`, `http://[::1]/`, and a hostname
   whose (injected) resolver returns `10.0.0.5` are refused with exit code 4; `allow_private=True`
   permits them.
6. A response over `max_bytes` is refused both when `content-length` says so and when the body
   exceeds the limit while streaming.
7. 503 then 200 succeeds after one retry with the expected sleep; 429 with `Retry-After: 5` sleeps
   5 s; persistent 500 fails after `max_retries` with an `UnavailableError`.
8. The log lists every request in order with correct `from_cache` flags.
9. No test opens a real socket (use a transport that raises if called unexpectedly).

## Out of scope

Browser automation (M3-05), HTML parsing (M3-02), rate limiting across processes.

## Decisions

- All literal IP hosts are refused unless `allow_private=True` (not only private ones): legitimate
  services use host names, and it closes encodings such as decimal or IPv4-mapped forms.
  Resolved addresses must be global (`is_global` and not multicast; IPv4-mapped IPv6 unwrapped).
- Redirects are followed by hand (at most 5) so every hop passes the scheme and address checks.
  303, and 301/302 after a POST, switch to GET without a body. A redirect to another origin
  (scheme, host or port) drops the caller's request headers, which may carry credentials; an
  https-to-http redirect is refused (`BlockedAddressError`; schemes compared case-insensitively),
  and so is a 307/308 that would resend a request body to another origin.
- A URL is accepted only if both `httpx.URL` and `urlsplit` parse it, so every accepted URL has
  its own redacted form and cache key; others are `BadInputError`.
- Scheme checks also apply offline; host resolution happens only online.
- Offline replay ignores `ttl_s` (stale cache is better than a miss); fixtures are checked before
  the cache. Online, fixtures are not consulted.
- Cached statuses: 2xx/3xx, 404 and 410. Other 4xx are returned but not cached; 429/5xx are
  retried and then raise `UnavailableError`. With `record_dir`, every final live response is
  recorded.
- Retries apply to httpx transport errors, 429 and 5xx; other httpx errors (decoding, invalid
  URL) are not retried. Backoff 1 s, 2 s, ...; `Retry-After` in seconds or as an HTTP date,
  capped at 30 s; an unparsable value falls back to backoff.
- Log: one `NetworkRequest` per call (retries and redirect hops are not listed separately). A call
  that fails after reaching the network is still logged: with the last status after persistent
  429/5xx, and with `status: null` after a transport error, a refused redirect hop, an oversized
  body or too many redirects. A call refused before any network contact (scheme, first-hop
  address) or an offline miss makes no request: not logged, and `used` stays false.
- `UnavailableError` from transport failures carries only the exception type name and is raised
  outside the `except` block, so neither `__cause__` nor `__context__` holds the httpx
  exception (its message can contain the unredacted URL).
- Requests send `Accept-Encoding: identity`, so a compressed body cannot inflate far past
  `max_bytes` while being decoded. Numeric headers (`Retry-After`, `Content-Length`) must be ASCII
  digits; other values are ignored. A resolver result with no addresses is `UnavailableError`.
  `redact_url` returns `<unparsable URL>` for URLs `urlsplit` cannot parse.
- Redaction also drops `user:password@` from URLs. The query is sorted (by name, then value) in
  redacted URLs, so `HttpResponse.url` shows the sorted form.
- The cache/fixture format is one `<key>.json` + `<key>.body` pair, shared by the cache and by
  fixtures (`tests/fixtures/http/README.md`); entries whose body hash does not match are ignored.
- `jsonio.atomic_write_bytes` was added (and `atomic_write_text` now uses it) for cache bodies.
- `HttpClient` creates its `httpx.Client` lazily (never in offline mode) and supports `close()`
  and use as a context manager.
- The import allowlist test for `irr_common` now also allows `httpx`.

## Outcome

Built `irr_common/http.py` (`HttpClient`, `HttpResponse`, `redact_url`, `cache_key`, and the
three error types) with the interface above, `tests/test_irr_common_http.py` (55 tests, all
through `httpx.MockTransport` with an autouse guard that fails any real socket or DNS call;
~99% line coverage), and `tests/fixtures/http/README.md`. `httpx>=0.27` is a runtime
dependency. Decisions above record where the spec left room.

## Follow-ups

- DNS rebinding is not prevented: the address checked by the resolver is not pinned for the
  connection httpx opens. Pinning needs a custom transport; consider it before any script fetches
  URLs taken from untrusted pages at scale (M3-02).
- `timeout_s` is per operation (connect, read, ...), not an overall deadline, and the default
  resolver (`getaddrinfo`) has no timeout; a slow-drip server can hold a call for long. Add an
  overall deadline if M3 fetching shows the need.
- `Accept-Encoding: identity` only helps with servers that honour it; a server that sends
  `content-encoding: gzip` anyway is still decoded by httpx, and one decoded chunk can overshoot
  `max_bytes` by the compression ratio (bounded, but large). Close it by refusing non-identity
  encodings or decoding `iter_raw()` incrementally with a bound, before M3-02 fetches arbitrary pages.
- Redaction covers exactly the parameter names in the spec. Names such as `client_secret`,
  `api-key`, `subscription-key` or `sig`, and credentials in headers (`X-Goog-Api-Key`), are
  not redacted in URLs; extend `SECRET_PARAMS` when a data source in `docs/DATA-SOURCES.md` uses
  one (M5-00 for the Fact Check Tools API key).
