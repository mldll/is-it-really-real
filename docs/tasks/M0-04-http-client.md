# M0-04: `irr_common.http` - cached HTTP client with offline replay

- Status: ready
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

## Outcome

## Follow-ups
