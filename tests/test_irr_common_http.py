"""Tests for irr_common.http (M0-04 acceptance criteria 1-9).

No test opens a real socket: every client gets an injected transport and resolver, and an
autouse fixture makes socket connections and DNS lookups fail loudly (criterion 9).
"""

import gzip
import json
import socket
import zlib
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpcore
import httpx
import pytest
from irr_common import envelope
from irr_common import http as http_module
from irr_common.cli import BadInputError, ExitCode, UnavailableError
from irr_common.http import (
    BlockedAddressError,
    DeadlineExceededError,
    HttpClient,
    OfflineMissError,
    ResponseTooLargeError,
    UnsupportedEncodingError,
    cache_key,
    record_url,
    redact_url,
)

SECRET = "sk-very-secret-123"  # noqa: S105 - fake key for redaction tests
PUBLIC_IP = "93.184.215.14"
T0 = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _no_network(no_real_network: None) -> None:
    """Every test here runs with the shared guard of `tests/conftest.py`."""


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock(T0)
    monkeypatch.setattr(envelope, "utc_now", c)
    return c


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("IRR_OFFLINE", raising=False)
    monkeypatch.delenv("IRR_HTTP_FIXTURES", raising=False)


class Server:
    """A scripted mock transport that records every request it receives."""

    def __init__(self, *responses: httpx.Response | Callable[[httpx.Request], httpx.Response]):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError(f"unexpected request: {request.method} {request.url}")
        item = self.responses.pop(0)
        return item(request) if callable(item) else item

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


def failing_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"transport must not be used: {request.url}")

    return httpx.MockTransport(handler)


def public_resolver(host: str) -> list[str]:
    return [PUBLIC_IP]


class Sleeps:
    def __init__(self) -> None:
        self.calls: list[float] = []

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)


def make_client(tmp_path: Path, transport: httpx.BaseTransport, **kwargs: Any) -> HttpClient:
    kwargs.setdefault("resolver", public_resolver)
    kwargs.setdefault("sleep", Sleeps())
    kwargs.setdefault("offline", False)
    return HttpClient(tmp_path / "cache", transport=transport, **kwargs)


def ok(body: bytes = b"hello", **headers: str) -> httpx.Response:
    return httpx.Response(200, content=body, headers={"content-type": "text/plain", **headers})


def all_text_under(directory: Path) -> str:
    return "\n".join(
        p.read_bytes().decode("utf-8", "replace")
        for p in sorted(directory.rglob("*"))
        if p.is_file()
    )


# --- 1. caching -----------------------------------------------------------------------------


def test_live_get_is_cached_and_replayed(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"payload"))
    client = make_client(tmp_path, server.transport)
    first = client.get("https://example.org/a?b=2&a=1")
    second = client.get("https://example.org/a?a=1&b=2")
    assert len(server.requests) == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert first.content == second.content == b"payload"
    assert first.status == second.status == 200
    assert first.sha256 == second.sha256
    assert second.headers == {"content-length": "7", "content-type": "text/plain"}


def test_expired_cache_entry_triggers_new_request(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"old"), ok(b"new"))
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/x", ttl_s=60)
    clock.now = T0 + timedelta(seconds=59)
    assert client.get("https://example.org/x", ttl_s=60).content == b"old"
    clock.now = T0 + timedelta(seconds=61)
    fresh = client.get("https://example.org/x", ttl_s=60)
    assert fresh.content == b"new"
    assert fresh.from_cache is False
    assert len(server.requests) == 2


def test_ttl_none_never_expires(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"forever"))
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/x", ttl_s=None)
    clock.now = T0 + timedelta(days=3650)
    assert client.get("https://example.org/x", ttl_s=None).from_cache is True


def test_params_are_merged_into_the_cache_key(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"one"), ok(b"two"))
    client = make_client(tmp_path, server.transport)
    a = client.get("https://example.org/s", params={"q": "cats"})
    b = client.get("https://example.org/s?q=cats")
    c = client.get("https://example.org/s", params={"q": "dogs"})
    assert server.requests[0].url.params["q"] == "cats"
    assert (a.content, b.content, c.content) == (b"one", b"one", b"two")
    assert b.from_cache is True


def test_post_json_is_cached_by_body(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b'{"r":1}'), ok(b'{"r":2}'))
    client = make_client(tmp_path, server.transport)
    a = client.post_json("https://api.example.org/q", {"b": 1, "a": [1, 2]})
    b = client.post_json("https://api.example.org/q", {"a": [1, 2], "b": 1})
    c = client.post_json("https://api.example.org/q", {"a": [2, 1], "b": 1})
    assert server.requests[0].method == "POST"
    assert server.requests[0].headers["content-type"] == "application/json"
    assert json.loads(server.requests[0].content) == {"a": [1, 2], "b": 1}
    assert (a.from_cache, b.from_cache, c.from_cache) == (False, True, False)
    assert len(server.requests) == 2


def test_user_agent_and_extra_headers_sent_but_not_stored(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok())
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/h", headers={"Authorization": f"Bearer {SECRET}"})
    sent = server.requests[0]
    assert sent.headers["user-agent"].startswith("is-it-really-real/")
    assert sent.headers["authorization"] == f"Bearer {SECRET}"
    assert SECRET not in all_text_under(tmp_path / "cache")


def test_corrupt_cache_body_is_treated_as_miss(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"good"), ok(b"good again"))
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/c")
    (body,) = (tmp_path / "cache").glob("*.body")
    body.write_bytes(b"tampered")
    again = client.get("https://example.org/c")
    assert again.from_cache is False
    assert again.content == b"good again"


# --- 2. offline replay ----------------------------------------------------------------------


def test_offline_replays_fixture_without_transport(tmp_path: Path, clock: Clock) -> None:
    fixtures = tmp_path / "fixtures"
    recorder = make_client(tmp_path, Server(ok(b"recorded")).transport, record_dir=fixtures)
    recorder.get("https://example.org/r")

    offline = HttpClient(
        tmp_path / "other-cache", offline=True, fixtures_dir=fixtures, transport=failing_transport()
    )
    resp = offline.get("https://example.org/r")
    assert resp.content == b"recorded"
    assert resp.from_cache is True
    assert offline.log.used is False


def test_offline_miss_raises_exit_3_and_never_uses_transport(tmp_path: Path) -> None:
    client = HttpClient(tmp_path / "cache", offline=True, transport=failing_transport())
    with pytest.raises(OfflineMissError) as info:
        client.get(f"https://example.org/missing?api_key={SECRET}")
    err = info.value
    assert err.code == ExitCode.UNAVAILABLE
    assert int(err.code) == 3
    assert "GET" in err.message
    assert "https://example.org/missing?api_key=REDACTED" in err.message
    assert cache_key("GET", f"https://example.org/missing?api_key={SECRET}", b"") in err.message
    assert SECRET not in err.message
    assert client.log.requests == []


def test_offline_from_environment(
    tmp_path: Path, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixtures = tmp_path / "fixtures"
    make_client(tmp_path, Server(ok(b"env")).transport, record_dir=fixtures).get(
        "https://example.org/e"
    )
    monkeypatch.setenv("IRR_OFFLINE", "1")
    monkeypatch.setenv("IRR_HTTP_FIXTURES", str(fixtures))
    client = HttpClient(tmp_path / "empty-cache", transport=failing_transport())
    assert client.offline is True
    assert client.get("https://example.org/e").content == b"env"


def test_offline_uses_cache_after_fixtures(tmp_path: Path, clock: Clock) -> None:
    make_client(tmp_path, Server(ok(b"cached")).transport).get("https://example.org/k", ttl_s=1)
    clock.now = T0 + timedelta(days=30)
    offline = HttpClient(tmp_path / "cache", offline=True, transport=failing_transport())
    resp = offline.get("https://example.org/k", ttl_s=1)
    assert resp.content == b"cached"
    assert resp.from_cache is True


def test_offline_never_resolves_hosts(tmp_path: Path) -> None:
    def resolver(host: str) -> list[str]:
        raise AssertionError("offline mode must not resolve hosts")

    client = HttpClient(
        tmp_path / "cache", offline=True, transport=failing_transport(), resolver=resolver
    )
    with pytest.raises(OfflineMissError):
        client.get("https://example.org/x")


# --- 3. recording ---------------------------------------------------------------------------


def test_recorded_fixtures_replay_byte_identically(tmp_path: Path, clock: Clock) -> None:
    body = bytes(range(256)) * 50
    fixtures = tmp_path / "fixtures"
    server = Server(
        httpx.Response(
            200,
            content=body,
            headers={"content-type": "image/jpeg", "etag": '"abc"', "x-private": "dropped"},
        ),
        ok(b'{"ok":true}'),
    )
    live = make_client(tmp_path, server.transport, record_dir=fixtures)
    got = live.get("https://example.org/img.jpg")
    posted = live.post_json("https://api.example.org/p", {"q": 1})

    replay = HttpClient(
        tmp_path / "fresh-cache", offline=True, fixtures_dir=fixtures, transport=failing_transport()
    )
    again = replay.get("https://example.org/img.jpg")
    assert again.content == got.content == body
    assert again.sha256 == got.sha256
    assert again.headers == got.headers
    assert "x-private" not in again.headers
    assert again.status == 200
    assert replay.post_json("https://api.example.org/p", {"q": 1}).content == posted.content

    meta_files = sorted(fixtures.glob("*.json"))
    assert len(meta_files) == 2
    meta = json.loads(meta_files[0].read_text(encoding="utf-8"))
    assert meta["recorded_at"] == "2026-01-01T12:00:00Z"


# --- 4. redaction ---------------------------------------------------------------------------


def test_redact_url() -> None:
    url = f"https://u:pw@example.org/p?Key={SECRET}&q=x&ACCESS_TOKEN={SECRET}&apikey=1&z=2"
    red = redact_url(url)
    assert SECRET not in red
    assert "pw" not in red
    assert red == (
        "https://example.org/p?ACCESS_TOKEN=REDACTED&Key=REDACTED&apikey=REDACTED&q=x&z=2"
    )


def test_api_keys_never_leak(tmp_path: Path, clock: Clock) -> None:
    fixtures = tmp_path / "fixtures"
    server = Server(
        lambda r: httpx.Response(302, headers={"location": f"/final?token={SECRET}"}),
        ok(b"done"),
        httpx.Response(500),
        httpx.Response(500),
        httpx.Response(500),
    )
    client = make_client(tmp_path, server.transport, record_dir=fixtures)
    resp = client.get("https://example.org/start", params={"key": SECRET, "q": "a"})
    assert server.requests[0].url.params["key"] == SECRET  # the real request carries it
    assert SECRET not in resp.url
    assert resp.url == "https://example.org/final?token=REDACTED"

    with pytest.raises(UnavailableError) as info:
        client.get(f"https://example.org/fail?secret={SECRET}")
    assert SECRET not in str(info.value)
    assert SECRET not in (info.value.hint or "")

    log_json = client.log.model_dump_json()
    assert "REDACTED" in log_json
    assert SECRET not in log_json
    assert SECRET not in all_text_under(tmp_path / "cache")
    assert SECRET not in all_text_under(fixtures)


def test_transport_error_message_is_redacted(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot connect to {request.url}", request=request)

    client = make_client(tmp_path, httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(UnavailableError) as info:
        client.get(f"https://example.org/x?api_key={SECRET}")
    assert SECRET not in str(info.value)
    assert info.value.__cause__ is None


# --- 5. address safety ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.org/file",
        "http://127.0.0.1/",
        "http://localhost/",
        "http://api.localhost/",
        "http://[::1]/",
        "http://10.0.0.5/",
        "http://169.254.169.254/latest/meta-data",
        "http://0.0.0.0/",
    ],
)
def test_unsafe_urls_are_refused(tmp_path: Path, url: str) -> None:
    client = make_client(tmp_path, failing_transport())
    with pytest.raises(BlockedAddressError) as info:
        client.get(url)
    assert info.value.code == ExitCode.REFUSED
    assert int(info.value.code) == 4
    assert client.log.requests == []


def test_hostname_resolving_to_private_address_is_refused(tmp_path: Path) -> None:
    client = make_client(
        tmp_path, failing_transport(), resolver=lambda host: [PUBLIC_IP, "10.0.0.5"]
    )
    with pytest.raises(BlockedAddressError, match=r"10\.0\.0\.5"):
        client.get("https://intranet.example.org/")


def test_redirect_to_private_address_is_refused(tmp_path: Path) -> None:
    server = Server(httpx.Response(301, headers={"location": "https://127.0.0.1/admin"}))
    client = make_client(tmp_path, server.transport)
    with pytest.raises(BlockedAddressError):
        client.get("https://example.org/r")
    assert len(server.requests) == 1


def test_scheme_is_refused_even_offline(tmp_path: Path) -> None:
    client = HttpClient(tmp_path / "cache", offline=True, transport=failing_transport())
    with pytest.raises(BlockedAddressError):
        client.get("file:///etc/passwd")


@pytest.mark.parametrize(
    "url", ["http://127.0.0.1/", "http://localhost/", "http://[::1]/", "http://intranet/"]
)
def test_allow_private_permits_local_addresses(tmp_path: Path, clock: Clock, url: str) -> None:
    server = Server(ok(b"local"))
    client = make_client(
        tmp_path, server.transport, allow_private=True, resolver=lambda h: ["10.0.0.5"]
    )
    assert client.get(url).content == b"local"


def test_allow_private_still_refuses_other_schemes(tmp_path: Path) -> None:
    client = make_client(tmp_path, failing_transport(), allow_private=True)
    with pytest.raises(BlockedAddressError):
        client.get("file:///etc/passwd")


def test_unresolvable_host_is_unavailable(tmp_path: Path) -> None:
    def resolver(host: str) -> list[str]:
        raise OSError("Name or service not known")

    client = make_client(tmp_path, failing_transport(), resolver=resolver)
    with pytest.raises(UnavailableError, match="resolve"):
        client.get("https://no-such-host.example/")


# --- 6. size limits -------------------------------------------------------------------------


def test_too_large_by_content_length(tmp_path: Path) -> None:
    server = Server(httpx.Response(200, content=b"x" * 10, headers={"content-length": "999"}))
    client = make_client(tmp_path, server.transport, max_bytes=100)
    with pytest.raises(ResponseTooLargeError) as info:
        client.get("https://example.org/big")
    assert int(info.value.code) == 4
    assert not any((tmp_path / "cache").glob("*.body"))


def test_too_large_while_streaming_stops_reading(tmp_path: Path) -> None:
    consumed = 0

    def endless() -> Iterator[bytes]:
        nonlocal consumed
        while True:
            consumed += 1
            yield b"y" * 10

    server = Server(httpx.Response(200, content=endless()))
    client = make_client(tmp_path, server.transport, max_bytes=100)
    with pytest.raises(ResponseTooLargeError):
        client.get("https://example.org/stream")
    assert consumed == 11  # stopped at the first chunk past the limit
    assert not any((tmp_path / "cache").glob("*.body"))


def test_body_at_the_limit_is_accepted(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(200, content=b"z" * 100))
    client = make_client(tmp_path, server.transport, max_bytes=100)
    assert len(client.get("https://example.org/exact").content) == 100


# --- 7. retries -----------------------------------------------------------------------------


def test_503_then_200_retries_once_with_backoff(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(503), ok(b"finally"))
    client = make_client(tmp_path, server.transport, sleep=sleeps)
    resp = client.get("https://example.org/flaky")
    assert resp.content == b"finally"
    assert sleeps.calls == [1.0]
    assert len(server.requests) == 2


def test_429_honours_retry_after(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(429, headers={"retry-after": "5"}), ok())
    client = make_client(tmp_path, server.transport, sleep=sleeps)
    client.get("https://example.org/limited")
    assert sleeps.calls == [5.0]


def test_retry_after_is_capped_at_30s(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(429, headers={"retry-after": "3600"}), ok())
    make_client(tmp_path, server.transport, sleep=sleeps).get("https://example.org/limited")
    assert sleeps.calls == [30.0]


def test_persistent_500_fails_after_max_retries(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(500), httpx.Response(500), httpx.Response(500))
    client = make_client(tmp_path, server.transport, sleep=sleeps, max_retries=2)
    with pytest.raises(UnavailableError, match="500") as info:
        client.get("https://example.org/down")
    assert int(info.value.code) == 3
    assert sleeps.calls == [1.0, 2.0]
    assert len(server.requests) == 3
    assert not any((tmp_path / "cache").glob("*.json"))


def test_connect_error_is_retried(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()

    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    server = Server(boom, ok(b"up"))
    client = make_client(tmp_path, server.transport, sleep=sleeps)
    assert client.get("https://example.org/c").content == b"up"
    assert sleeps.calls == [1.0]


def test_404_is_returned_not_retried(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(404, content=b"nope"))
    client = make_client(tmp_path, server.transport, sleep=sleeps)
    resp = client.get("https://example.org/gone")
    assert resp.status == 404
    assert sleeps.calls == []


# --- 8. request log -------------------------------------------------------------------------


def test_log_lists_requests_in_order(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"a"), ok(b"bb"))
    client = make_client(tmp_path, server.transport)
    assert client.log.used is False
    client.get("https://example.org/1")
    client.get("https://example.org/1")
    client.get(f"https://example.org/2?token={SECRET}")
    log = client.log
    assert log.used is True
    assert [(r.method, r.url, r.from_cache, r.status, r.bytes) for r in log.requests] == [
        ("GET", "https://example.org/1", False, 200, 1),
        ("GET", "https://example.org/1", True, 200, 1),
        ("GET", "https://example.org/2?token=REDACTED", False, 200, 2),
    ]
    assert all(r.sha256 and len(r.sha256) == 64 for r in log.requests)


def test_log_is_a_copy(tmp_path: Path, clock: Clock) -> None:
    client = make_client(tmp_path, Server(ok()).transport)
    snapshot = client.log
    client.get("https://example.org/1")
    assert snapshot.requests == []
    assert len(client.log.requests) == 1


def test_failed_live_request_is_logged(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(500))
    client = make_client(tmp_path, server.transport, max_retries=0)
    with pytest.raises(UnavailableError):
        client.get("https://example.org/down")
    (entry,) = client.log.requests
    assert (entry.status, entry.from_cache) == (500, False)
    assert client.log.used is True


def test_cache_key_spec() -> None:
    import hashlib

    expected_input = (
        "GET\nhttps://example.org/p?a=1&key=REDACTED&z=2\n" + hashlib.sha256(b"").hexdigest()
    )
    expected = hashlib.sha256(expected_input.encode()).hexdigest()
    assert cache_key("GET", f"https://example.org/p?z=2&key={SECRET}&a=1", b"") == expected


# --- edge cases -----------------------------------------------------------------------------


def test_retry_after_http_date(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    when = "Thu, 01 Jan 2026 12:00:07 GMT"  # T0 + 7 s
    server = Server(httpx.Response(503, headers={"retry-after": when}), ok())
    make_client(tmp_path, server.transport, sleep=sleeps).get("https://example.org/d")
    assert sleeps.calls == [7.0]


def test_unparsable_retry_after_falls_back_to_backoff(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(429, headers={"retry-after": "soon"}), ok())
    make_client(tmp_path, server.transport, sleep=sleeps).get("https://example.org/d")
    assert sleeps.calls == [1.0]


def test_too_many_redirects(tmp_path: Path) -> None:
    loop = [httpx.Response(302, headers={"location": "/again"}) for _ in range(6)]
    client = make_client(tmp_path, Server(*loop).transport)
    with pytest.raises(UnavailableError, match="too many redirects"):
        client.get("https://example.org/again")


def test_303_after_post_becomes_get(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(303, headers={"location": "/result"}), ok(b"res"))
    client = make_client(tmp_path, server.transport)
    resp = client.post_json("https://api.example.org/submit", {"a": 1})
    assert [r.method for r in server.requests] == ["POST", "GET"]
    assert server.requests[1].content == b""
    assert "content-type" not in server.requests[1].headers
    assert resp.url == "https://api.example.org/result"


def test_invalid_url_is_bad_input(tmp_path: Path) -> None:
    client = make_client(tmp_path, failing_transport())
    with pytest.raises(BadInputError):
        client.get("http://exa\x00mple.org/")


def test_corrupt_cache_metadata_is_ignored(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok(b"one"), ok(b"two"))
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/m")
    (meta,) = (tmp_path / "cache").glob("*.json")
    meta.write_text("{broken", encoding="utf-8")
    assert client.get("https://example.org/m").content == b"two"


def test_context_manager_closes_client(tmp_path: Path, clock: Clock) -> None:
    with make_client(tmp_path, Server(ok()).transport) as client:
        client.get("https://example.org/x")
        assert client._client is not None
    assert client._client is None


def test_default_resolver_uses_getaddrinfo(monkeypatch: pytest.MonkeyPatch) -> None:
    from irr_common import http

    def fake(host: str, port: object) -> list[tuple[Any, ...]]:
        return [(0, 0, 0, "", ("10.1.2.3", 0)), (0, 0, 0, "", ("10.1.2.3", 0))]

    monkeypatch.setattr(socket, "getaddrinfo", fake)
    assert http._default_resolver("example.org") == ["10.1.2.3"]


# --- review follow-ups ----------------------------------------------------------------------


def test_cross_origin_redirect_drops_caller_headers(tmp_path: Path, clock: Clock) -> None:
    server = Server(
        httpx.Response(302, headers={"location": "https://other.example.net/x"}), ok(b"x")
    )
    client = make_client(tmp_path, server.transport)
    client.get("https://api.example.org/x", headers={"Authorization": f"Bearer {SECRET}"})
    assert server.requests[0].headers["authorization"] == f"Bearer {SECRET}"
    assert "authorization" not in server.requests[1].headers
    assert server.requests[1].headers["user-agent"].startswith("is-it-really-real/")


def test_same_origin_redirect_keeps_caller_headers(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(302, headers={"location": "/y"}), ok(b"y"))
    client = make_client(tmp_path, server.transport)
    client.get("https://api.example.org/x", headers={"X-Api-Key": "k"})
    assert server.requests[1].headers["x-api-key"] == "k"


@pytest.mark.parametrize(
    ("start", "location"),
    [
        ("https://api.example.org/x", "http://api.example.org/x"),
        ("https://api.example.org/x", "HTTP://api.example.org/x"),
        ("HTTPS://api.example.org/x", "http://api.example.org/x"),
    ],
)
def test_https_to_http_redirect_is_refused(tmp_path: Path, start: str, location: str) -> None:
    server = Server(httpx.Response(302, headers={"location": location}))
    client = make_client(tmp_path, server.transport)
    with pytest.raises(BlockedAddressError, match="https to http"):
        client.get(start)
    assert len(server.requests) == 1


@pytest.mark.parametrize(
    ("responses", "error"),
    [
        ([httpx.Response(302, headers={"location": "https://127.0.0.1/"})], BlockedAddressError),
        ([httpx.Response(200, content=b"x" * 200)], ResponseTooLargeError),
        (
            [httpx.Response(302, headers={"location": "/loop"}) for _ in range(6)],
            UnavailableError,
        ),
    ],
    ids=["blocked-hop", "too-large", "too-many-redirects"],
)
def test_failures_after_network_contact_are_logged(
    tmp_path: Path, responses: list[httpx.Response], error: type[Exception]
) -> None:
    client = make_client(tmp_path, Server(*responses).transport, max_bytes=100)
    with pytest.raises(error):
        client.get(f"https://example.org/loop?key={SECRET}")
    log = client.log
    assert log.used is True
    assert [(r.url, r.status, r.from_cache) for r in log.requests] == [
        ("https://example.org/loop?key=REDACTED", None, False)
    ]


def test_refused_first_hop_is_not_logged_and_not_used(tmp_path: Path) -> None:
    client = make_client(tmp_path, failing_transport(), resolver=lambda h: ["10.0.0.1"])
    with pytest.raises(BlockedAddressError):
        client.get("https://intranet.example.org/")
    assert client.log.used is False
    assert client.log.requests == []


def test_transport_error_keeps_no_exception_context(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"fail {request.url}", request=request)

    client = make_client(tmp_path, httpx.MockTransport(handler), max_retries=0)
    with pytest.raises(UnavailableError) as info:
        client.get(f"https://example.org/x?api_key={SECRET}")
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


def test_error_messages_are_redacted(tmp_path: Path) -> None:
    def messages(client: HttpClient, url: str) -> str:
        with pytest.raises(Exception) as info:  # noqa: PT011 - any IrrError subclass
            client.get(url)
        err = info.value
        return f"{err} {getattr(err, 'hint', '')}"

    blocked = make_client(tmp_path, failing_transport())
    assert SECRET not in messages(blocked, f"http://127.0.0.1/?token={SECRET}")
    assert SECRET not in messages(blocked, f"ftp://example.org/?token={SECRET}")
    big = make_client(
        tmp_path, Server(httpx.Response(200, content=b"x" * 50)).transport, max_bytes=10
    )
    assert SECRET not in messages(big, f"https://example.org/?token={SECRET}")
    assert SECRET not in messages(blocked, f"http://exa\x00mple.org/?token={SECRET}")


def test_non_ascii_digit_headers_do_not_crash(tmp_path: Path, clock: Clock) -> None:
    sleeps = Sleeps()
    server = Server(
        httpx.Response(429, headers={b"retry-after": b"\xb2"}),
        httpx.Response(200, content=b"ok", headers={b"content-length": b"\xb2"}),
    )
    resp = make_client(tmp_path, server.transport, sleep=sleeps).get("https://example.org/u")
    assert sleeps.calls == [1.0]
    assert resp.content == b"ok"


def test_invalid_redirect_location_is_unavailable(tmp_path: Path) -> None:
    # httpx rejects the header itself (RemoteProtocolError, a transport error).
    server = Server(httpx.Response(302, headers={"location": "http://[::1/"}))
    client = make_client(tmp_path, server.transport, max_retries=0)
    with pytest.raises(UnavailableError, match="RemoteProtocolError"):
        client.get("https://example.org/x")


def test_redact_url_unparsable() -> None:
    assert redact_url(f"http://[::1/?key={SECRET}") == "<unparsable URL>"


def test_empty_resolution_is_refused(tmp_path: Path) -> None:
    client = make_client(tmp_path, failing_transport(), resolver=lambda h: [])
    with pytest.raises(UnavailableError, match="no addresses"):
        client.get("https://example.org/")


def test_accept_encoding_identity(tmp_path: Path, clock: Clock) -> None:
    server = Server(ok())
    make_client(tmp_path, server.transport).get("https://example.org/")
    assert server.requests[0].headers["accept-encoding"] == "identity"


def test_cross_origin_307_with_body_is_refused(tmp_path: Path) -> None:
    server = Server(httpx.Response(307, headers={"location": "https://other.example.net/p"}))
    client = make_client(tmp_path, server.transport)
    with pytest.raises(BlockedAddressError, match="request body"):
        client.post_json("https://api.example.org/p", {"secret": "payload"})
    assert len(server.requests) == 1


def test_same_origin_307_keeps_body(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(307, headers={"location": "/q"}), ok(b"done"))
    client = make_client(tmp_path, server.transport)
    client.post_json("https://api.example.org/p", {"a": 1})
    assert [r.method for r in server.requests] == ["POST", "POST"]
    assert json.loads(server.requests[1].content) == {"a": 1}


@pytest.mark.parametrize("url", ["http://a]b.org/", "http://user@[x/"])
def test_urls_urlsplit_rejects_are_bad_input(tmp_path: Path, url: str) -> None:
    client = make_client(tmp_path, failing_transport())
    with pytest.raises(BadInputError) as info:
        client.get(url)
    assert info.value.__context__ is None


# --- M3-02: deadline, address pinning, content encodings (B-004, B-005, B-006) --------------


class _Stream(httpx.SyncByteStream):
    def __init__(self, *chunks: bytes) -> None:
        self.chunks = chunks

    def __iter__(self) -> Iterator[bytes]:
        yield from self.chunks


class FakeClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_the_deadline_covers_a_slow_body(tmp_path: Path) -> None:
    clock = FakeClock()

    class SlowStream(httpx.SyncByteStream):
        def __iter__(self) -> Iterator[bytes]:
            for _ in range(5):
                clock.now += 20
                yield b"x" * 10

    server = Server(httpx.Response(200, stream=SlowStream()))
    client = make_client(tmp_path, server.transport, clock=clock, deadline_s=60)
    with pytest.raises(DeadlineExceededError) as exc:
        client.get("https://example.org/slow")
    assert exc.value.code == 3
    assert client.log.requests[-1].status is None  # the failed call is logged


def test_the_deadline_covers_redirect_hops(tmp_path: Path) -> None:
    clock = FakeClock()

    def hop(request: httpx.Request) -> httpx.Response:
        clock.now += 40
        return httpx.Response(302, headers={"location": "https://example.org/next"})

    server = Server(hop, hop, ok())
    client = make_client(tmp_path, server.transport, clock=clock, deadline_s=60)
    with pytest.raises(DeadlineExceededError):
        client.get("https://example.org/start")


def test_a_fast_call_is_within_the_deadline(tmp_path: Path) -> None:
    client = make_client(tmp_path, Server(ok()).transport, clock=FakeClock(), deadline_s=60)
    assert client.get("https://example.org/a").content == b"hello"


def test_each_hop_pins_the_address_it_checked(tmp_path: Path) -> None:
    answers = iter([[PUBLIC_IP], ["93.184.215.15"]])
    calls: list[str] = []

    def resolver(host: str) -> list[str]:
        calls.append(host)
        return next(answers)

    server = Server(httpx.Response(302, headers={"location": "https://b.example.org/x"}), ok())
    client = make_client(tmp_path, server.transport, resolver=resolver)
    client.get("https://a.example.org/x")
    assert calls == ["a.example.org", "b.example.org"]  # one lookup per hop, never a second one
    assert client._pins == {"a.example.org": PUBLIC_IP, "b.example.org": "93.184.215.15"}


class RecordingBackend(httpcore.NetworkBackend):
    def __init__(self) -> None:
        self.connected: list[tuple[str, int]] = []

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        self.connected.append((host, port))
        raise httpcore.ConnectError("test backend")


def test_the_pinning_backend_connects_to_the_pinned_address_only() -> None:
    inner = RecordingBackend()
    backend = http_module._PinningBackend({"example.org": PUBLIC_IP}, inner)
    with pytest.raises(httpcore.ConnectError):
        backend.connect_tcp("Example.ORG.", 443)
    assert inner.connected == [(PUBLIC_IP, 443)]
    with pytest.raises(httpcore.ConnectError, match="no checked address"):
        backend.connect_tcp("rebound.example.org", 443)
    assert inner.connected == [(PUBLIC_IP, 443)]


def test_a_rebinding_answer_after_the_check_is_never_used(tmp_path: Path) -> None:
    """The resolver is asked once per hop; its first answer is public, a later one private.
    The default transport would connect to the pinned public address (the backend test above),
    and no second lookup happens that could return the private one."""
    answers = iter([[PUBLIC_IP], ["10.0.0.5"]])
    server = Server(ok())
    client = make_client(tmp_path, server.transport, resolver=lambda host: next(answers))
    client.get("https://example.org/a")
    assert client._pins == {"example.org": PUBLIC_IP}
    assert next(answers) == ["10.0.0.5"]  # never consumed by the client


PROXY_VARS = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")


def no_proxy(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in PROXY_VARS:
        monkeypatch.delenv(name, raising=False)


def test_the_default_transport_uses_the_pinning_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_proxy(monkeypatch)
    client = HttpClient(tmp_path / "cache", offline=False)
    pool = client._http()._transport._pool  # type: ignore[attr-defined]  # httpx internals, read in a test
    assert isinstance(pool._network_backend, http_module._PinningBackend)


def test_with_an_environment_proxy_httpx_and_the_proxy_are_used(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    no_proxy(monkeypatch)
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.org:3128")
    client = HttpClient(tmp_path / "cache", offline=False)
    http = client._http()
    assert http._mounts  # the proxy mount httpx builds from the environment
    assert not isinstance(
        getattr(http._transport, "_pool", None) and http._transport._pool._network_backend,  # type: ignore[attr-defined]  # internals, read in a test
        http_module._PinningBackend,
    )


def test_a_live_call_connects_to_the_pinned_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """End to end through the real default transport: the TCP connection goes to the address
    the check pinned, for an IDN host too (pinned under its `xn--` name)."""
    no_proxy(monkeypatch)
    inner = RecordingBackend()
    monkeypatch.setattr(httpcore, "SyncBackend", lambda: inner)
    client = HttpClient(
        tmp_path / "cache", offline=False, resolver=lambda host: [PUBLIC_IP], max_retries=0
    )
    for url in ("https://example.org/a", "https://b\u00fccher.example/a"):
        with pytest.raises(UnavailableError):
            client.get(url)
    assert inner.connected == [(PUBLIC_IP, 443), (PUBLIC_IP, 443)]
    assert set(client._pins) == {"example.org", "xn--bcher-kva.example"}


@pytest.mark.parametrize("encoding", ["br", "zstd", "gzip, br", "compress"])
def test_other_content_encodings_are_refused(tmp_path: Path, encoding: str) -> None:
    server = Server(
        httpx.Response(200, stream=_Stream(b"x"), headers={"content-encoding": encoding})
    )
    client = make_client(tmp_path, server.transport)
    with pytest.raises(UnsupportedEncodingError) as exc:
        client.get("https://example.org/a")
    assert exc.value.code == 4


def test_each_inflation_step_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every `decompress` call is given a `max_length` within the room left, so one small
    compressed chunk can never produce more than the limit in memory (B-006)."""
    real = zlib.decompressobj
    steps: list[tuple[int, int]] = []

    class Spy:
        def __init__(self, wbits: int) -> None:
            self._d = real(wbits)

        def decompress(self, data: bytes, max_length: int = 0) -> bytes:
            out = self._d.decompress(data, max_length)
            steps.append((max_length, len(out)))
            return out

        def __getattr__(self, name: str) -> Any:
            return getattr(self._d, name)

    monkeypatch.setattr(zlib, "decompressobj", Spy)
    bomb = gzip.compress(b"\0" * 20_000_000)
    server = Server(httpx.Response(200, stream=_Stream(bomb), headers={"content-encoding": "gzip"}))
    client = make_client(tmp_path, server.transport, max_bytes=100_000)
    with pytest.raises(ResponseTooLargeError):
        client.get("https://example.org/bomb")
    assert steps
    assert all(0 < limit <= 100_001 and produced <= limit for limit, produced in steps)


def test_a_truncated_gzip_body_is_unavailable(tmp_path: Path) -> None:
    packed = gzip.compress(b"x" * 10_000)[:-20]
    server = Server(
        httpx.Response(200, stream=_Stream(packed), headers={"content-encoding": "gzip"})
    )
    client = make_client(tmp_path, server.transport)
    with pytest.raises(UnavailableError, match="truncated"):
        client.get("https://example.org/t")


def test_a_compressed_body_cannot_expand_past_the_limit(tmp_path: Path) -> None:
    bomb = gzip.compress(b"\0" * 5_000_000)
    assert len(bomb) < 10_000
    server = Server(httpx.Response(200, stream=_Stream(bomb), headers={"content-encoding": "gzip"}))
    client = make_client(tmp_path, server.transport, max_bytes=1_000_000)
    with pytest.raises(ResponseTooLargeError):
        client.get("https://example.org/bomb")


@pytest.mark.parametrize(
    ("encoding", "pack"),
    [
        ("gzip", gzip.compress),
        ("x-gzip", gzip.compress),
        ("deflate", zlib.compress),
        ("deflate", lambda data: zlib.compress(data)[2:-4]),  # raw deflate
        ("identity", lambda data: data),
    ],
)
def test_gzip_and_deflate_are_decoded_in_chunks(
    tmp_path: Path, encoding: str, pack: Callable[[bytes], bytes]
) -> None:
    data = bytes(range(256)) * 400
    packed = pack(data)
    chunks = [packed[i : i + 100] for i in range(0, len(packed), 100)]
    server = Server(
        httpx.Response(200, stream=_Stream(*chunks), headers={"content-encoding": encoding})
    )
    client = make_client(tmp_path, server.transport)
    assert client.get("https://example.org/a").content == data


def test_a_corrupt_compressed_body_is_unavailable(tmp_path: Path) -> None:
    server = Server(
        httpx.Response(
            200, stream=_Stream(b"not gzip at all"), headers={"content-encoding": "gzip"}
        )
    )
    client = make_client(tmp_path, server.transport)
    with pytest.raises(UnavailableError):
        client.get("https://example.org/a")


# --- M4-09: client errors cached only when the caller asks ----------------------------------


@pytest.mark.parametrize("status", [400, 401, 403, 418, 451])
def test_other_4xx_answers_are_not_cached_by_default(
    tmp_path: Path, clock: Clock, status: int
) -> None:
    server = Server(httpx.Response(status), httpx.Response(status))
    client = make_client(tmp_path, server.transport)
    assert client.get("https://example.org/x").status == status
    assert client.get("https://example.org/x").from_cache is False
    assert len(server.requests) == 2
    assert not any((tmp_path / "cache").glob("*.json"))


@pytest.mark.parametrize("status", [404, 410])
@pytest.mark.parametrize("flag", [False, True])
def test_404_and_410_are_cached_with_or_without_the_flag(
    tmp_path: Path, clock: Clock, status: int, flag: bool
) -> None:
    server = Server(httpx.Response(status))
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/x", cache_client_errors=flag)
    again = client.get("https://example.org/x", cache_client_errors=flag)
    assert (again.status, again.from_cache) == (status, True)
    assert len(server.requests) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 418, 451])
def test_cache_client_errors_caches_every_4xx_for_ttl(
    tmp_path: Path, clock: Clock, status: int
) -> None:
    server = Server(httpx.Response(status, content=b"no"), httpx.Response(status))
    client = make_client(tmp_path, server.transport)
    client.get("https://example.org/x", ttl_s=60, cache_client_errors=True)
    again = client.get("https://example.org/x", ttl_s=60, cache_client_errors=True)
    assert (again.status, again.from_cache, again.content) == (status, True, b"no")
    offline = make_client(tmp_path, failing_transport(), offline=True)
    assert offline.get("https://example.org/x").status == status
    clock.now = T0 + timedelta(seconds=61)
    assert (
        client.get("https://example.org/x", ttl_s=60, cache_client_errors=True).from_cache is False
    )
    assert len(server.requests) == 2


def test_cache_client_errors_caches_a_persistent_429_after_the_retries(
    tmp_path: Path, clock: Clock
) -> None:
    sleeps = Sleeps()
    server = Server(httpx.Response(429), httpx.Response(429, headers={"retry-after": "3"}))
    client = make_client(tmp_path, server.transport, sleep=sleeps, max_retries=1)
    first = client.get("https://example.org/x", cache_client_errors=True)
    assert (first.status, first.from_cache) == (429, False)
    assert sleeps.calls == [1.0]  # retried as before; the last answer is returned, not raised
    again = client.get("https://example.org/x", cache_client_errors=True)
    assert (again.status, again.from_cache) == (429, True)
    assert len(server.requests) == 2


def test_a_persistent_429_still_fails_without_the_flag(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(429), httpx.Response(429))
    client = make_client(tmp_path, server.transport, max_retries=1)
    with pytest.raises(UnavailableError, match="429"):
        client.get("https://example.org/x")
    assert not any((tmp_path / "cache").glob("*.json"))


def test_cache_client_errors_never_caches_5xx(tmp_path: Path, clock: Clock) -> None:
    server = Server(httpx.Response(503), httpx.Response(503))
    client = make_client(tmp_path, server.transport, max_retries=1)
    with pytest.raises(UnavailableError, match="503"):
        client.get("https://example.org/x", cache_client_errors=True)
    assert not any((tmp_path / "cache").glob("*.json"))


# --- M5-08 (N-3): record_url ------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/opengraph-image?00e45b2b8eeb2e8b",  # a bare query key (Aos Fatos)
        "https://example.org/p?b=2&a=1",  # unsorted
        "https://example.org/p?q=a+b&x=%20",
        "https://example.org/plain",
    ],
)
def test_record_url_keeps_a_url_without_secrets_as_requested(url: str) -> None:
    assert record_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        f"https://example.org/p?key={SECRET}",
        f"https://example.org/p?a=1&API_KEY={SECRET}",
        f"https://example.org/p?Token={SECRET}&b",
        f"https://user:{SECRET}@example.org/p",
    ],
)
def test_record_url_redacts_a_url_with_a_secret_or_user_info(url: str) -> None:
    recorded = record_url(url)
    assert recorded == redact_url(url)
    assert SECRET not in recorded
