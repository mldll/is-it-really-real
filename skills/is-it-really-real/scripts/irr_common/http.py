"""The one HTTP client every network-using script goes through (docs/SCRIPT-CONTRACT.md 8).

It is polite (timeouts, retries with backoff, a project user agent), cached on disk, safe
(http/https only, no private or local addresses, size limits, secrets redacted), logs every
request for the output envelope, and replays recorded fixtures offline without opening a
socket. Format of cache entries and fixtures: tests/fixtures/http/README.md.

Each call has an overall deadline (`deadline_s`) over its redirects, retries and body, checked
between operations: the worst case is about `deadline_s + timeout_s` plus a host lookup (which
cannot be interrupted) and a `Retry-After` wait. Without a proxy, the address that passed the
private-address check is the one connected to: a network backend maps each checked host name to
that address, so a second DNS answer (rebinding) is never used; TLS still verifies the host
name. When the environment names a proxy (`HTTPS_PROXY`, `HTTP_PROXY`, `ALL_PROXY`, as in cloud
sessions), httpx's own transport and the proxy are used, the proxy resolves names, and only the
check applies; `allow_private` (tests) also uses httpx's transport, unpinned. Bodies are read
raw and decoded here (`gzip` and `deflate` only, any other `content-encoding` refused), each
inflation step bounded by `max_bytes`; a truncated compressed body is refused.
"""

import contextlib
import ipaddress
import json
import os
import socket
import time
import zlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpcore
import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, JsonValue, ValidationError

import irr_common
from irr_common import envelope
from irr_common.cli import BadInputError, IrrError, RefusedError, UnavailableError
from irr_common.envelope import NetworkLog, NetworkRequest
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes, atomic_write_text, canonical_dumps
from irr_common.urlforms import SECRET_PARAMS as SECRET_PARAMS  # re-exported for dev tools
from irr_common.urlforms import carries_secret, plain_host

DEFAULT_USER_AGENT = (
    f"is-it-really-real/{irr_common.__version__} (+https://github.com/mldll/is-it-really-real)"
)
REDACTED = "REDACTED"
KEPT_HEADERS = ("content-type", "content-length", "last-modified", "date", "etag")
MAX_REDIRECTS = 5
MAX_RETRY_AFTER_S = 30.0
HOST_INTERVAL_S = 1.0
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_ENTRY_FORMAT: Literal["irr.http-entry/1"] = "irr.http-entry/1"


@dataclass(frozen=True)
class HttpResponse:
    """A response as scripts see it, live or replayed.

    `url` is the final URL after redirects with secrets redacted; `redirects` are the URLs the
    request was redirected to, in order and redacted (the last is `url`; empty without a
    redirect, and for cache entries written before M5-06); `headers` keeps only a lower-cased
    subset (KEPT_HEADERS). A response says what a server returned at `recorded_at`-time; it
    does not say the content is true or still online.
    """

    url: str
    status: int
    headers: dict[str, str]
    content: bytes
    from_cache: bool
    sha256: str
    redirects: tuple[str, ...] = ()


class OfflineMissError(UnavailableError):
    """Offline mode and no recorded response or cache entry for the request (exit 3)."""


class ResponseTooLargeError(RefusedError):
    """The response exceeds the client's byte limit (exit 4)."""


class BlockedAddressError(RefusedError):
    """The URL's scheme or address is not allowed (exit 4)."""


class UnsupportedEncodingError(RefusedError):
    """The response uses a content encoding other than identity, gzip or deflate (exit 4)."""


class DeadlineExceededError(UnavailableError):
    """The call did not finish within the client's overall deadline (exit 3)."""


class _PinningBackend(httpcore.NetworkBackend):
    """Connects to the address `HttpClient` checked for a host name, never to a fresh lookup.

    `pins` maps lowercase host names to the address that passed `_check_url`; a host without a
    pin is refused. The TLS handshake is unchanged (it still names and verifies the host).
    """

    def __init__(self, pins: dict[str, str], inner: httpcore.NetworkBackend | None = None):
        self._pins = pins
        self._inner = inner or httpcore.SyncBackend()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        address = self._pins.get(_pin_key(host))
        if address is None:
            raise httpcore.ConnectError(f"no checked address for host {host!r}")
        return self._inner.connect_tcp(
            address,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Any = None
    ) -> httpcore.NetworkStream:
        raise httpcore.ConnectError("unix sockets are not used")

    def sleep(self, seconds: float) -> None:
        self._inner.sleep(seconds)


def _environment_proxy() -> bool:
    """True when the environment names a proxy httpx would use (then no pinning, see above)."""
    return any(
        os.environ.get(name)
        for name in (
            "HTTPS_PROXY",
            "https_proxy",
            "HTTP_PROXY",
            "http_proxy",
            "ALL_PROXY",
            "all_proxy",
        )
    )


def _pin_key(host: str) -> str:
    return host.lower().rstrip(".")


def _pinned_transport(pins: dict[str, str]) -> httpx.HTTPTransport:
    """The default transport with its connection pool built on `_PinningBackend(pins)`."""
    transport = httpx.HTTPTransport()
    # httpx builds its pool without a network-backend option; the pool is replaced with one
    # that has the same TLS settings and the pinning backend (httpcore's public API).
    transport._pool = httpcore.ConnectionPool(
        ssl_context=httpx.create_ssl_context(), network_backend=_PinningBackend(pins)
    )
    return transport


class _Entry(BaseModel):
    """On-disk metadata for one cached or recorded response (`<key>.json` next to `<key>.body`)."""

    model_config = ConfigDict(extra="forbid")

    format: Literal["irr.http-entry/1"]
    key: str
    method: str
    request_url: str
    url: str
    status: int
    headers: dict[str, str]
    bytes: int
    sha256: str
    recorded_at: AwareDatetime
    redirects: list[str] = []  # M5-06; entries written before have none


def redact_url(url: str) -> str:
    """Return `url` with secret query values replaced by REDACTED and the query sorted.

    Parameters in SECRET_PARAMS (case-insensitive) are redacted and user:password info is
    dropped. Sorting makes equivalent URLs compare equal. The result is for keys and logs;
    it is not a URL that still works against an API that needs the key.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return "<unparsable URL>"
    query = sorted(
        (name, REDACTED if name.lower() in SECRET_PARAMS else value)
        for name, value in parse_qsl(parts.query, keep_blank_values=True)
    )
    netloc = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, netloc, parts.path, urlencode(query), parts.fragment))


def record_url(url: str) -> str:
    """`url` as a record names a request: unchanged when it carries no secret (no query name
    in SECRET_PARAMS, case-insensitive, and no user info), else `redact_url(url)`.

    `redact_url` sorts and re-encodes the query (`?tok` becomes `?tok=`), which suits cache keys
    and logs but no longer equals the address a page names, so a page/picture join on it misses
    (M5-07, N-3). A URL kept here is exactly what was requested; it says nothing about what the
    server answered (`final_url` and `redirects` stay as the HTTP layer recorded them).
    """
    return redact_url(url) if carries_secret(url) else url


def cache_key(method: str, url: str, body: bytes) -> str:
    """sha256 of `METHOD\\nredacted sorted URL\\nsha256(body)`: the identity of a request.

    Request headers are not part of the key, so two requests that differ only in headers
    share a cache entry.
    """
    material = f"{method.upper()}\n{redact_url(url)}\n{sha256_bytes(body)}"
    return sha256_bytes(material.encode("utf-8"))


def _default_resolver(host: str) -> list[str]:
    return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, None)})


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not ip.is_global or ip.is_multicast


def _is_ascii_digits(value: str) -> bool:
    """True for a non-empty run of 0-9 only (`str.isdigit` also accepts e.g. superscripts)."""
    return value.isascii() and value.isdigit()


def _same_origin(a: str, b: str) -> bool:
    ua, ub = httpx.URL(a), httpx.URL(b)
    return (ua.scheme, ua.host, ua.port) == (ub.scheme, ub.host, ub.port)


def _parse_url(url: str) -> httpx.URL | None:
    """Parse with httpx, requiring `urlsplit` to agree so every accepted URL has its own key.

    None also for a host in an `xn--` form that decodes to no name (`https://xn--a/`): httpx
    accepts such a URL and raises only when `host` is read (M10-04).
    """
    try:
        urlsplit(url)
        parsed = httpx.URL(url)
        _ = parsed.host  # idna's errors are UnicodeErrors, so ValueErrors
    except httpx.InvalidURL, ValueError:
        return None
    return parsed


def _redirect_target(current: str, location: str) -> tuple[str, bool]:
    """Resolve a Location header against `current`; return (target, is_cross_origin)."""
    target: str | None = None
    with contextlib.suppress(ValueError):
        target = plain_host(urljoin(current, location))
    if target is None or _parse_url(target) is None:
        raise UnavailableError(f"invalid redirect location from {redact_url(current)}")
    return target, not _same_origin(current, target)


def _retry_after_s(value: str | None) -> float | None:
    if not value:
        return None
    if _is_ascii_digits(value.strip()):
        return min(float(value.strip()), MAX_RETRY_AFTER_S)
    try:
        when = parsedate_to_datetime(value)
    except TypeError, ValueError:
        return None
    if when.tzinfo is None:
        return None
    delta = (when - envelope.utc_now()).total_seconds()
    return min(max(delta, 0.0), MAX_RETRY_AFTER_S)


class HttpClient:
    """Cached, offline-replayable HTTP client. One instance per script run.

    Online: cache (within `ttl_s`), else a live request whose response is cached (2xx/3xx,
    404, 410; with `get(..., cache_client_errors=True)` every 4xx) and, with `record_dir`,
    written as a fixture. Offline (`offline=True` or IRR_OFFLINE=1): fixtures, then cache
    regardless of age, else OfflineMissError; no socket is opened and no host is resolved. A
    successful response proves only what the server sent.

    Other 4xx responses are returned but not cached (unless `cache_client_errors`, see `get`).
    Transport errors, 429 and 5xx are retried up to `max_retries` times (backoff 1 s, 2 s, ...;
    a `Retry-After` in seconds or as an HTTP date replaces the backoff, capped at
    MAX_RETRY_AFTER_S); persistent 429/5xx and transport failures raise UnavailableError (a
    persistent 429 is returned instead under `cache_client_errors`). `timeout_s` applies per
    operation (connect, read, ...); `deadline_s` bounds the whole call, redirects, retries and
    body included (DeadlineExceededError, exit 3), checked between operations and between body
    chunks (a host lookup itself cannot be interrupted).
    """

    def __init__(
        self,
        cache_dir: Path,
        *,
        offline: bool | None = None,
        fixtures_dir: Path | None = None,
        record_dir: Path | None = None,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_s: float = 20.0,
        deadline_s: float = 60.0,
        max_bytes: int = 25 * 1024 * 1024,
        max_retries: int = 2,
        allow_private: bool = False,
        transport: httpx.BaseTransport | None = None,
        resolver: Callable[[str], list[str]] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if fixtures_dir is None and os.environ.get("IRR_HTTP_FIXTURES"):
            fixtures_dir = Path(os.environ["IRR_HTTP_FIXTURES"])
        self.cache_dir = cache_dir
        self.offline = os.environ.get("IRR_OFFLINE") == "1" if offline is None else offline
        self.fixtures_dir = fixtures_dir
        self.record_dir = record_dir
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.deadline_s = deadline_s
        self.max_bytes = max_bytes
        self.max_retries = max_retries
        self.allow_private = allow_private
        self._transport = transport
        self._resolver = resolver or _default_resolver
        self._sleep = sleep
        self._clock = clock
        self._pins: dict[str, str] = {}
        self._client: httpx.Client | None = None
        self._log = NetworkLog()

    @property
    def log(self) -> NetworkLog:
        """A copy of the request log, in call order, ready for the envelope's `network` field.

        One entry per call: retries and redirect hops are not listed separately. A call that
        reached the network and then failed is still logged (its last status, or `status`
        None after a transport error or a refused hop, body or redirect count). A call that
        fails before any network contact (refused scheme or first-hop address, failed host
        lookup) or an offline miss is not logged and does not set `used`.
        """
        return self._log.model_copy(deep=True)

    def get(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        ttl_s: int | None = 7 * 86400,
        cache_client_errors: bool = False,
    ) -> HttpResponse:
        """GET `url` (with `params` merged into its query). `ttl_s=None` never expires.

        `cache_client_errors=True` caches every 400-499 answer for `ttl_s`, not only 404 and
        410, and returns a 429 that persists after the retries instead of raising
        UnavailableError (so it is cached too). It is for a caller to whom any 4xx answer is a
        final answer (`robots.txt`, RFC 9309 section 2.3.1.3); a 4xx answer still proves only
        what the server sent at that time. The flag is not part of the cache key: a later plain
        `get` of the same URL within `ttl_s` gets the cached 4xx answer too.
        """
        if params:
            url = str(httpx.URL(url).copy_merge_params(dict(params)))
        return self._request(
            "GET", url, b"", headers, ttl_s, cache_client_errors=cache_client_errors
        )

    def post_json(
        self,
        url: str,
        payload: JsonValue,
        *,
        headers: Mapping[str, str] | None = None,
        ttl_s: int | None = None,
        cacheable: Callable[[bytes], bool] | None = None,
    ) -> HttpResponse:
        """POST `payload` as compact JSON with sorted keys (so equal payloads share a cache key).
        `cacheable(body)` false keeps a successful answer out of the cache (an API's error
        answer sent with HTTP 200, for example)."""
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
        merged = {"content-type": "application/json", **(headers or {})}
        return self._request("POST", url, body, merged, ttl_s, cacheable)

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def post_form(
        self,
        url: str,
        *,
        files: Mapping[str, tuple[str, bytes, str]],
        headers: Mapping[str, str] | None = None,
        ttl_s: int | None = None,
        cacheable: Callable[[bytes], bool] | None = None,
    ) -> HttpResponse:
        """POST `files` (field -> (file name, bytes, content type)) as multipart/form-data.

        The boundary is derived from the content, so the same upload gives the same body and the
        same cache key (fixtures replay). Request headers (an API key header, for example) are
        sent but never stored, logged or part of the cache key. `cacheable` as for `post_json`.
        """
        digest = sha256_bytes(
            b"".join(name.encode() + data for name, (_, data, _) in sorted(files.items()))
        )
        boundary = f"irr-{digest[:32]}"
        parts: list[bytes] = []
        for name, (filename, data, content_type) in sorted(files.items()):
            parts.append(
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                f'filename="{filename}"\r\nContent-Type: {content_type}\r\n\r\n'.encode()
                + data
                + b"\r\n"
            )
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        merged = {"content-type": f"multipart/form-data; boundary={boundary}", **(headers or {})}
        return self._request("POST", url, body, merged, ttl_s, cacheable)

    # --- internals ---------------------------------------------------------------------------

    def _request(
        self,
        method: str,
        url: str,
        body: bytes,
        headers: Mapping[str, str] | None,
        ttl_s: int | None,
        cacheable: Callable[[bytes], bool] | None = None,
        *,
        cache_client_errors: bool = False,
    ) -> HttpResponse:
        url = plain_host(url)  # httpx would lower-case a capital sigma to another site's letter
        self._check_url(url, resolve=False)
        key = cache_key(method, url, body)
        redacted = redact_url(url)
        if self.offline:
            for directory in (self.fixtures_dir, self.cache_dir):
                hit = _read_entry(directory, key, None)
                if hit is not None:
                    return self._logged(method, hit)
            raise OfflineMissError(
                f"offline: no recorded response for {method} {redacted} (cache key {key})",
                hint="run it once with network access, so the cache holds the answer, or unset "
                "IRR_OFFLINE",
            )
        hit = _read_entry(self.cache_dir, key, ttl_s)
        if hit is not None:
            return self._logged(method, hit)
        entry, content = self._live(
            method, url, body, headers or {}, key, return_429=cache_client_errors
        )
        client_error = 400 <= entry.status < 500
        if (
            entry.status < 400
            or entry.status in (404, 410)
            or (cache_client_errors and client_error)
        ) and (cacheable is None or cacheable(content)):
            _write_entry(self.cache_dir, entry, content)
        if self.record_dir is not None:
            _write_entry(self.record_dir, entry, content)
        return self._logged(method, _to_response(entry, content, from_cache=False))

    def _logged(self, method: str, response: HttpResponse) -> HttpResponse:
        self._log.requests.append(
            NetworkRequest(
                method=method,
                url=response.url,
                status=response.status,
                from_cache=response.from_cache,
                bytes=len(response.content),
                sha256=response.sha256,
            )
        )
        return response

    def _live(
        self,
        method: str,
        url: str,
        body: bytes,
        headers: Mapping[str, str],
        key: str,
        *,
        return_429: bool = False,
    ) -> tuple[_Entry, bytes]:
        redacted = redact_url(url)
        deadline = self._clock() + self.deadline_s
        self._check_url(url, resolve=True)  # first hop: refused before any network contact
        attempt = 0
        while True:
            self._log.used = True
            failure: str | None = None
            try:
                self._check_deadline(deadline, method, url)
                status, hops, resp_headers, content = self._send(
                    method, url, body, headers, deadline
                )
                final_url = hops[-1] if hops else url
            except httpx.HTTPError as err:
                if isinstance(err, httpx.TransportError) and attempt < self.max_retries:
                    self._sleep(float(2**attempt))
                    attempt += 1
                    continue
                failure = type(err).__name__
            except IrrError:
                # Refused redirect hop, oversized body, too many redirects: the network was
                # reached, so the call is logged before the error propagates.
                self._log_failure(method, redacted)
                raise
            if failure is not None:
                # Raised outside the except block so neither __cause__ nor __context__ keeps
                # the httpx exception, whose message may contain the unredacted URL.
                self._log_failure(method, redacted)
                raise UnavailableError(
                    f"request failed: {method} {redacted}: {failure}"
                    f" after {attempt + 1} attempt(s)",
                    hint="check network access or run with --offline",
                )
            if (status == 429 or status >= 500) and attempt < self.max_retries:
                wait = _retry_after_s(resp_headers.get("retry-after"))
                self._sleep(wait if wait is not None else float(2**attempt))
                attempt += 1
                continue
            if status >= 500 or (status == 429 and not return_429):
                self._log.requests.append(
                    NetworkRequest(
                        method=method,
                        url=redact_url(final_url),
                        status=status,
                        from_cache=False,
                        bytes=len(content),
                        sha256=sha256_bytes(content),
                    )
                )
                raise UnavailableError(
                    f"{method} {redacted} returned HTTP {status} after {attempt + 1} attempt(s)",
                    hint="the service may be down or rate limiting; try again later",
                )
            entry = _Entry(
                format=_ENTRY_FORMAT,
                key=key,
                method=method,
                request_url=redacted,
                url=redact_url(final_url),
                status=status,
                headers={k: resp_headers[k] for k in KEPT_HEADERS if k in resp_headers},
                bytes=len(content),
                sha256=sha256_bytes(content),
                recorded_at=envelope.utc_now(),
                redirects=[redact_url(hop) for hop in hops],
            )
            return entry, content

    def _log_failure(self, method: str, redacted: str) -> None:
        self._log.requests.append(
            NetworkRequest(
                method=method, url=redacted, status=None, from_cache=False, bytes=0, sha256=None
            )
        )

    def _check_deadline(self, deadline: float, method: str, url: str) -> None:
        if self._clock() > deadline:
            raise DeadlineExceededError(
                f"no answer within {self.deadline_s:g} s: {method} {redact_url(url)}",
                hint="the server is slow or the body is large; try again later",
            )

    def _send(
        self, method: str, url: str, body: bytes, headers: Mapping[str, str], deadline: float
    ) -> tuple[int, list[str], dict[str, str], bytes]:
        """Send one request, following redirects by hand so every hop passes `_check_url`.

        Returns the status, the URLs redirected to in order (the last is the final URL; empty
        without a redirect), the headers and the body. The caller checks the first hop.
        Redirects to another origin drop the caller's headers (they may carry credentials);
        https-to-http redirects are refused.
        """
        client = self._http()
        current = url
        hops: list[str] = []
        for hop in range(MAX_REDIRECTS + 1):
            if hop:
                self._check_url(current, resolve=True)
                self._check_deadline(deadline, method, url)
            request = client.build_request(method, current, content=body or None, headers=headers)
            try:
                response = client.send(request, stream=True)
            except UnicodeError:
                # httpx reads the host of a redirect's target while it sends (`next_request`, also
                # with redirects off) and closes the response. Refused as a URL given with such a
                # host is; not BadInputError: the caller's own URL was good.
                raise BlockedAddressError(
                    f"refused redirect to an invalid host from {redact_url(current)}"
                ) from None
            try:
                self._check_deadline(deadline, method, url)
                location = response.headers.get("location")
                if response.status_code in _REDIRECT_STATUSES and location:
                    target, cross_origin = _redirect_target(current, location)
                    if httpx.URL(current).scheme == "https" and httpx.URL(target).scheme == "http":
                        raise BlockedAddressError(
                            f"refused redirect from https to http: {redact_url(target)}"
                        )
                    if cross_origin:
                        headers = {}
                    current = target
                    hops.append(target)
                    if response.status_code == 303 or (
                        response.status_code in (301, 302) and method == "POST"
                    ):
                        method, body = "GET", b""
                        headers = {k: v for k, v in headers.items() if k.lower() != "content-type"}
                    if cross_origin and body:
                        raise BlockedAddressError(
                            "refused to resend a request body to another origin: "
                            f"{redact_url(target)}"
                        )
                    continue
                content = self._read_limited(response, url, deadline)
                resp_headers = {k.lower(): v for k, v in response.headers.items()}
                return response.status_code, hops, resp_headers, content
            finally:
                response.close()
        raise UnavailableError(f"too many redirects: {method} {redact_url(url)}")

    def _read_limited(self, response: httpx.Response, url: str, deadline: float) -> bytes:
        """The body, decoded here from `gzip` or `deflate`, never more than `max_bytes` long.

        The raw stream is read in chunks and inflated with a bounded output per step, so a small
        compressed body cannot expand in memory past the limit (ResponseTooLargeError).
        """
        declared = response.headers.get("content-length", "")
        if _is_ascii_digits(declared) and int(declared) > self.max_bytes:
            raise ResponseTooLargeError(
                f"response too large: {redact_url(url)} declares {declared} bytes"
                f" (limit {self.max_bytes})"
            )
        decoder = _decoder(response.headers.get("content-encoding", ""), url)
        buffer = bytearray()
        raw: Iterable[bytes]
        if response.is_stream_consumed:
            # Already read and decoded by httpx (a test transport's `content=`): only the size
            # limit applies. A live response is streamed raw and decoded below.
            raw, decoder = [response.content], None
        else:
            raw = response.iter_raw()
        for chunk in raw:
            self._check_deadline(deadline, response.request.method, url)
            data = chunk if decoder is None else decoder.feed(chunk, self.max_bytes - len(buffer))
            buffer += data
            if len(buffer) > self.max_bytes:
                raise ResponseTooLargeError(
                    f"response too large: {redact_url(url)} exceeds {self.max_bytes} bytes"
                )
        if decoder is not None:
            buffer += decoder.finish(self.max_bytes - len(buffer))
            if len(buffer) > self.max_bytes:
                raise ResponseTooLargeError(
                    f"response too large: {redact_url(url)} exceeds {self.max_bytes} bytes"
                )
        return bytes(buffer)

    def _check_url(self, url: str, *, resolve: bool) -> None:
        """Refuse non-http(s) schemes always, and local/private targets unless allowed.

        With `resolve`, the host is resolved, every address must be global, and the first one is
        pinned: the default transport connects to it (`_PinningBackend`), so DNS rebinding
        between the check and the connection is not possible.
        """
        parsed = _parse_url(url)
        if parsed is None:
            # Raised outside any except block: no parser exception stays in __context__.
            raise BadInputError(f"invalid URL: {redact_url(url)}")
        redacted = redact_url(url)
        if parsed.scheme not in ("http", "https"):
            raise BlockedAddressError(
                f"refused URL scheme {parsed.scheme or '(none)'!r}: {redacted}",
                hint="only http and https URLs are fetched",
            )
        host = parsed.host
        if not host:
            raise BlockedAddressError(f"refused URL without a host: {redacted}")
        if self.allow_private:
            return
        # Every literal IP is refused, not only private ones: services use host names. Other
        # numeric spellings (decimal, hex) are host names here; their resolved addresses are
        # checked like any other host's.
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise BlockedAddressError(
                f"refused literal IP address: {redacted}", hint="use a public host name"
            )
        if host == "localhost" or host.endswith(".localhost"):
            raise BlockedAddressError(f"refused local host: {redacted}")
        if not resolve:
            return
        try:
            addresses = self._resolver(host)
        except UnicodeError:  # an empty label or one over 63 characters: no host has that name
            raise BadInputError(f"invalid URL: {redacted}") from None
        except OSError as err:
            raise UnavailableError(
                f"cannot resolve host {host!r}: {err.strerror or err}",
                hint="check the host name and network access",
            ) from None
        if not addresses:
            raise UnavailableError(f"host {host!r} resolved to no addresses")
        for address in addresses:
            ip = ipaddress.ip_address(address.split("%", 1)[0])
            if _is_blocked_ip(ip):
                raise BlockedAddressError(
                    f"refused {redacted}: host {host!r} resolves to non-public address {ip}",
                    hint="private, loopback, link-local and reserved addresses are not fetched",
                )
        # The connection goes to this checked address (`_PinningBackend`), not to a new lookup.
        # Keyed by the ASCII host httpcore connects with (`xn--` form of an IDN name).
        self._pins[_pin_key(parsed.raw_host.decode("ascii"))] = addresses[0].split("%", 1)[0]

    def _default_transport(self) -> httpx.BaseTransport | None:
        """The pinning transport, or None (httpx's own, with the environment's proxy) when a
        proxy is configured or private addresses are allowed (see the module docstring)."""
        if self.allow_private or _environment_proxy():
            return None
        return _pinned_transport(self._pins)

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                transport=self._transport or self._default_transport(),
                timeout=self.timeout_s,
                follow_redirects=False,
                # identity: ask for uncompressed bodies; compressed ones are still decoded here,
                # bounded (`_read_limited`).
                headers={"user-agent": self.user_agent, "accept-encoding": "identity"},
            )
        return self._client


class Throttle:
    """At most one request per HOST_INTERVAL_S per host (skipped offline: nothing is sent).

    ADR-0014 decision 6: `fetch.py` and `firstseen.py` space their requests to one host by at
    least one second. Call `wait(url)` right before each request. It paces this process only.
    """

    def __init__(
        self,
        *,
        enabled: bool,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._enabled = enabled
        self._clock = clock
        self._sleep = sleep
        self._last: dict[str, float] = {}

    def wait(self, url: str) -> None:
        if not self._enabled:
            return
        host = (urlsplit(plain_host(url)).hostname or "").lower()
        last = self._last.get(host)
        now = self._clock()
        if last is not None and now - last < HOST_INTERVAL_S:
            self._sleep(HOST_INTERVAL_S - (now - last))
        self._last[host] = self._clock()


def _to_response(entry: _Entry, content: bytes, *, from_cache: bool) -> HttpResponse:
    return HttpResponse(
        url=entry.url,
        status=entry.status,
        headers=dict(entry.headers),
        content=content,
        from_cache=from_cache,
        sha256=entry.sha256,
        redirects=tuple(entry.redirects),
    )


def _read_entry(directory: Path | None, key: str, ttl_s: int | None) -> HttpResponse | None:
    """Return the stored response for `key`, or None if absent, corrupt or older than `ttl_s`."""
    if directory is None:
        return None
    meta_path = directory / f"{key}.json"
    if not meta_path.is_file():
        return None
    try:
        entry = _Entry.model_validate_json(meta_path.read_text(encoding="utf-8"))
        content = (directory / f"{key}.body").read_bytes()
    except OSError, ValueError, ValidationError:
        return None
    if entry.key != key or sha256_bytes(content) != entry.sha256:
        return None
    if ttl_s is not None and envelope.utc_now() - entry.recorded_at > timedelta(seconds=ttl_s):
        return None
    return _to_response(entry, content, from_cache=True)


def _write_entry(directory: Path, entry: _Entry, content: bytes) -> None:
    """Store body first, then metadata: an entry counts only once its `.json` exists."""
    directory.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(directory / f"{entry.key}.body", content)
    # `redirects` only when there is a chain, so an entry without one is written as before.
    exclude = {"redirects"} if not entry.redirects else set()
    atomic_write_text(
        directory / f"{entry.key}.json",
        canonical_dumps(entry.model_dump(mode="json", exclude=exclude)),
    )


class _Decoder:
    """Bounded inflation of a `gzip` or `deflate` body (zlib, gzip or raw deflate streams)."""

    def __init__(self, gzip: bool) -> None:
        self._gzip = gzip
        self._inflater: Any = None

    def _start(self, first: bytes) -> None:
        if self._gzip:
            wbits = 16 + zlib.MAX_WBITS
        elif len(first) >= 2 and first[0] & 0x0F == 8 and (first[0] * 256 + first[1]) % 31 == 0:
            wbits = zlib.MAX_WBITS  # deflate as servers send it: a zlib stream
        else:
            wbits = -zlib.MAX_WBITS  # raw deflate, which some servers send instead
        self._inflater = zlib.decompressobj(wbits)

    def feed(self, chunk: bytes, room: int) -> bytes:
        """Inflate `chunk`, producing at most `room + 1` bytes (one more signals the overflow)."""
        if not chunk:
            return b""
        if self._inflater is None:
            self._start(chunk)
        out = bytearray()
        data = chunk
        try:
            while data and len(out) <= room:
                out += self._inflater.decompress(data, room + 1 - len(out))
                data = self._inflater.unconsumed_tail
        except zlib.error as err:
            raise UnavailableError(f"corrupt compressed body: {err}") from None
        return bytes(out)

    def finish(self, room: int) -> bytes:
        if self._inflater is None:
            return b""
        try:
            rest = bytes(self._inflater.flush(max(room + 1, 1)))
        except zlib.error as err:
            raise UnavailableError(f"corrupt compressed body: {err}") from None
        if not self._inflater.eof and len(rest) <= room:
            raise UnavailableError("truncated compressed body")
        return rest


def _decoder(header: str, url: str) -> _Decoder | None:
    """A decoder for the `content-encoding` header, None for identity; other codings refused."""
    codings = [c.strip().lower() for c in header.split(",") if c.strip()]
    codings = [c for c in codings if c != "identity"]
    if not codings:
        return None
    if len(codings) == 1 and codings[0] in ("gzip", "x-gzip", "deflate"):
        return _Decoder(gzip=codings[0] != "deflate")
    raise UnsupportedEncodingError(
        f"refused content-encoding {header!r}: {redact_url(url)}",
        hint="only gzip and deflate are decoded",
    )
