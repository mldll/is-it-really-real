"""The one HTTP client every network-using script goes through (docs/SCRIPT-CONTRACT.md 8).

It is polite (timeouts, retries with backoff, a project user agent), cached on disk, safe
(http/https only, no private or local addresses, size limits, secrets redacted), logs every
request for the output envelope, and replays recorded fixtures offline without opening a
socket. Format of cache entries and fixtures: tests/fixtures/http/README.md.
"""

import contextlib
import ipaddress
import json
import os
import socket
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from types import TracebackType
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, JsonValue, ValidationError

import irr_common
from irr_common import envelope
from irr_common.cli import BadInputError, IrrError, RefusedError, UnavailableError
from irr_common.envelope import NetworkLog, NetworkRequest
from irr_common.hashing import sha256_bytes
from irr_common.jsonio import atomic_write_bytes, atomic_write_text, canonical_dumps

DEFAULT_USER_AGENT = (
    f"is-it-really-real/{irr_common.__version__} (+https://github.com/mldll/is-it-really-real)"
)
SECRET_PARAMS = frozenset({"key", "api_key", "apikey", "token", "access_token", "secret"})
REDACTED = "REDACTED"
KEPT_HEADERS = ("content-type", "content-length", "last-modified", "date", "etag")
MAX_REDIRECTS = 5
MAX_RETRY_AFTER_S = 30.0
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_ENTRY_FORMAT: Literal["irr.http-entry/1"] = "irr.http-entry/1"


@dataclass(frozen=True)
class HttpResponse:
    """A response as scripts see it, live or replayed.

    `url` is the final URL after redirects with secrets redacted; `headers` keeps only a
    lower-cased subset (KEPT_HEADERS). A response says what a server returned at
    `recorded_at`-time; it does not say the content is true or still online.
    """

    url: str
    status: int
    headers: dict[str, str]
    content: bytes
    from_cache: bool
    sha256: str


class OfflineMissError(UnavailableError):
    """Offline mode and no recorded response or cache entry for the request (exit 3)."""


class ResponseTooLargeError(RefusedError):
    """The response exceeds the client's byte limit (exit 4)."""


class BlockedAddressError(RefusedError):
    """The URL's scheme or address is not allowed (exit 4)."""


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
    """Parse with httpx, requiring `urlsplit` to agree so every accepted URL has its own key."""
    try:
        urlsplit(url)
        return httpx.URL(url)
    except (httpx.InvalidURL, ValueError):
        return None


def _redirect_target(current: str, location: str) -> tuple[str, bool]:
    """Resolve a Location header against `current`; return (target, is_cross_origin)."""
    target: str | None = None
    with contextlib.suppress(ValueError):
        target = urljoin(current, location)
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
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        return None
    delta = (when - envelope.utc_now()).total_seconds()
    return min(max(delta, 0.0), MAX_RETRY_AFTER_S)


class HttpClient:
    """Cached, offline-replayable HTTP client. One instance per script run.

    Online: cache (within `ttl_s`), else a live request whose response is cached (2xx/3xx,
    404, 410) and, with `record_dir`, written as a fixture. Offline (`offline=True` or
    IRR_OFFLINE=1): fixtures, then cache regardless of age, else OfflineMissError; no socket
    is opened and no host is resolved. A successful response proves only what the server sent.

    Other 4xx responses are returned but not cached. Transport errors, 429 and 5xx are retried
    up to `max_retries` times (backoff 1 s, 2 s, ...; a `Retry-After` in seconds or as an HTTP
    date replaces the backoff, capped at MAX_RETRY_AFTER_S); persistent 429/5xx and transport
    failures raise UnavailableError. `timeout_s` applies per operation (connect, read, ...); it
    is not an overall deadline for the call.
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
        max_bytes: int = 25 * 1024 * 1024,
        max_retries: int = 2,
        allow_private: bool = False,
        transport: httpx.BaseTransport | None = None,
        resolver: Callable[[str], list[str]] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if fixtures_dir is None and os.environ.get("IRR_HTTP_FIXTURES"):
            fixtures_dir = Path(os.environ["IRR_HTTP_FIXTURES"])
        self.cache_dir = cache_dir
        self.offline = os.environ.get("IRR_OFFLINE") == "1" if offline is None else offline
        self.fixtures_dir = fixtures_dir
        self.record_dir = record_dir
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self.max_bytes = max_bytes
        self.max_retries = max_retries
        self.allow_private = allow_private
        self._transport = transport
        self._resolver = resolver or _default_resolver
        self._sleep = sleep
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
    ) -> HttpResponse:
        """GET `url` (with `params` merged into its query). `ttl_s=None` never expires."""
        if params:
            url = str(httpx.URL(url).copy_merge_params(dict(params)))
        return self._request("GET", url, b"", headers, ttl_s)

    def post_json(
        self,
        url: str,
        payload: JsonValue,
        *,
        headers: Mapping[str, str] | None = None,
        ttl_s: int | None = None,
    ) -> HttpResponse:
        """POST `payload` as compact JSON with sorted keys (so equal payloads share a cache key)."""
        body = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
        ).encode("utf-8")
        merged = {"content-type": "application/json", **(headers or {})}
        return self._request("POST", url, body, merged, ttl_s)

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    # --- internals ---------------------------------------------------------------------------

    def _request(
        self,
        method: str,
        url: str,
        body: bytes,
        headers: Mapping[str, str] | None,
        ttl_s: int | None,
    ) -> HttpResponse:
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
                hint="record it on a machine with network access (tests/fixtures/http/README.md)"
                " or unset IRR_OFFLINE",
            )
        hit = _read_entry(self.cache_dir, key, ttl_s)
        if hit is not None:
            return self._logged(method, hit)
        entry, content = self._live(method, url, body, headers or {}, key)
        if entry.status < 400 or entry.status in (404, 410):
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
        self, method: str, url: str, body: bytes, headers: Mapping[str, str], key: str
    ) -> tuple[_Entry, bytes]:
        redacted = redact_url(url)
        self._check_url(url, resolve=True)  # first hop: refused before any network contact
        attempt = 0
        while True:
            self._log.used = True
            failure: str | None = None
            try:
                status, final_url, resp_headers, content = self._send(method, url, body, headers)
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
                    hint="check network access (docs/dev/DEV-SETUP.md) or run with --offline",
                )
            if status == 429 or status >= 500:
                if attempt < self.max_retries:
                    wait = _retry_after_s(resp_headers.get("retry-after"))
                    self._sleep(wait if wait is not None else float(2**attempt))
                    attempt += 1
                    continue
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
            )
            return entry, content

    def _log_failure(self, method: str, redacted: str) -> None:
        self._log.requests.append(
            NetworkRequest(
                method=method, url=redacted, status=None, from_cache=False, bytes=0, sha256=None
            )
        )

    def _send(
        self, method: str, url: str, body: bytes, headers: Mapping[str, str]
    ) -> tuple[int, str, dict[str, str], bytes]:
        """Send one request, following redirects by hand so every hop passes `_check_url`.

        The caller checks the first hop. Redirects to another origin drop the caller's headers
        (they may carry credentials); https-to-http redirects are refused.
        """
        client = self._http()
        current = url
        for hop in range(MAX_REDIRECTS + 1):
            if hop:
                self._check_url(current, resolve=True)
            request = client.build_request(method, current, content=body or None, headers=headers)
            response = client.send(request, stream=True)
            try:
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
                content = self._read_limited(response, url)
                resp_headers = {k.lower(): v for k, v in response.headers.items()}
                return response.status_code, current, resp_headers, content
            finally:
                response.close()
        raise UnavailableError(f"too many redirects: {method} {redact_url(url)}")

    def _read_limited(self, response: httpx.Response, url: str) -> bytes:
        declared = response.headers.get("content-length", "")
        if _is_ascii_digits(declared) and int(declared) > self.max_bytes:
            raise ResponseTooLargeError(
                f"response too large: {redact_url(url)} declares {declared} bytes"
                f" (limit {self.max_bytes})"
            )
        buffer = bytearray()
        for chunk in response.iter_bytes():
            buffer += chunk
            if len(buffer) > self.max_bytes:
                raise ResponseTooLargeError(
                    f"response too large: {redact_url(url)} exceeds {self.max_bytes} bytes"
                )
        return bytes(buffer)

    def _check_url(self, url: str, *, resolve: bool) -> None:
        """Refuse non-http(s) schemes always, and local/private targets unless allowed.

        With `resolve`, the host is resolved and every address must be global. This check
        does not pin the address httpx then connects to (DNS rebinding is not prevented).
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

    def _http(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                transport=self._transport,
                timeout=self.timeout_s,
                follow_redirects=False,
                # identity: no compressed bodies, so decoding cannot inflate past max_bytes.
                headers={"user-agent": self.user_agent, "accept-encoding": "identity"},
            )
        return self._client


def _to_response(entry: _Entry, content: bytes, *, from_cache: bool) -> HttpResponse:
    return HttpResponse(
        url=entry.url,
        status=entry.status,
        headers=dict(entry.headers),
        content=content,
        from_cache=from_cache,
        sha256=entry.sha256,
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
    except (OSError, ValueError, ValidationError):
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
    atomic_write_text(
        directory / f"{entry.key}.json", canonical_dumps(entry.model_dump(mode="json"))
    )
