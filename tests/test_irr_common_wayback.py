"""Tests for `irr_common.wayback`: CDX and availability parsing and queries (task M3-04)."""

import contextlib
import json
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from irr_common.http import HttpClient
from irr_common.wayback import (
    Capture,
    WaybackUnavailableError,
    availability_query_url,
    cdx_query_url,
    closest_snapshot,
    earliest_capture,
    parse_cdx,
    to_rfc3339,
)

PUBLIC_IP = "93.184.216.34"


def client(tmp_path: Path, respond: httpx.Response | Exception) -> HttpClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if isinstance(respond, Exception):
            raise respond
        return respond

    return HttpClient(
        tmp_path / "cache",
        transport=httpx.MockTransport(handler),
        resolver=lambda host: [PUBLIC_IP],
        sleep=lambda s: None,
        max_retries=1,
    )


@pytest.mark.parametrize(
    ("timestamp", "expected"),
    [
        ("20190501120000", "2019-05-01T12:00:00Z"),
        ("2019", None),  # short forms are not padded earlier
        ("201905", None),
        ("20190230000000", None),  # 30 February
        ("2019-05-01", None),
        ("", None),
        ("".join(chr(0xFF10 + d) for d in (2, 0, 1, 9)), None),  # full-width digits
    ],
)
def test_timestamps_become_rfc3339_utc(timestamp: str, expected: str | None) -> None:
    assert to_rfc3339(timestamp) == expected


def test_the_cdx_query_asks_for_one_earliest_200_capture_of_a_digest() -> None:
    url = cdx_query_url("https://img.example.org/a.jpg?x=1", digest="ABCD")
    parts = urlsplit(url)
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "web.archive.org",
        "/cdx/search/cdx",
    )
    assert parse_qsl(parts.query) == [
        ("url", "https://img.example.org/a.jpg?x=1"),
        ("matchType", "exact"),
        ("output", "json"),
        ("fl", "timestamp,statuscode,digest"),
        ("filter", "statuscode:200"),
        ("filter", "digest:ABCD"),
        ("limit", "1"),
    ]
    assert "digest:" not in cdx_query_url("https://x.org/", digest=None)


def test_the_availability_query_starts_at_the_archives_beginning() -> None:
    parts = urlsplit(availability_query_url("https://site.org/p?a=b"))
    assert parts.netloc == "archive.org"
    assert parse_qsl(parts.query) == [("url", "https://site.org/p?a=b"), ("timestamp", "19960101")]


def test_cdx_rows_are_parsed_in_order() -> None:
    data = [
        ["timestamp", "statuscode", "digest"],
        ["20190501120000", "200", "abcd"],
        ["bad", "200", "EFGH"],
        ["20200101000000", "200"],  # short row
        ["20210101000000", "200", "IJKL"],
    ]
    assert parse_cdx(data) == [
        Capture("2019-05-01T12:00:00Z", "200", "ABCD"),
        Capture("2021-01-01T00:00:00Z", "200", "IJKL"),
    ]
    assert parse_cdx([]) == []


@pytest.mark.parametrize("data", [{"a": 1}, [["timestamp", "digest"]], ["not a row"], "x"])
def test_other_shapes_are_unavailable(data: object) -> None:
    with pytest.raises(WaybackUnavailableError):
        parse_cdx(data)


def test_a_server_ignoring_the_digest_filter_cannot_give_another_digest(tmp_path: Path) -> None:
    rows = [["timestamp", "statuscode", "digest"], ["20100101000000", "200", "OTHER"]]
    with client(tmp_path, httpx.Response(200, json=rows)) as c:
        assert earliest_capture(c, "https://x.org/a.jpg", digest="WANTED") is None
        found = earliest_capture(c, "https://x.org/a.jpg", digest=None)
    assert found == Capture("2010-01-01T00:00:00Z", "200", "OTHER")


def test_an_empty_body_is_no_capture(tmp_path: Path) -> None:
    with client(tmp_path, httpx.Response(200, content=b"\n")) as c:
        assert earliest_capture(c, "https://x.org/a.jpg", digest=None) is None


@pytest.mark.parametrize(
    "respond",
    [
        httpx.Response(503),
        httpx.Response(429),
        httpx.Response(403),
        httpx.Response(200, content=b"<html>blocked</html>"),
        httpx.ConnectError("reset"),
    ],
    ids=["503", "429", "403", "html", "reset"],
)
def test_failures_are_unavailable_not_no_capture(
    tmp_path: Path, respond: httpx.Response | Exception
) -> None:
    with client(tmp_path, respond) as c, pytest.raises(WaybackUnavailableError):
        earliest_capture(c, "https://x.org/a.jpg", digest=None)


def test_the_closest_snapshot_needs_status_200(tmp_path: Path) -> None:
    def body(status: str, available: bool = True) -> dict[str, object]:
        closest = {"available": available, "timestamp": "20150101000000", "status": status}
        return {"url": "x", "archived_snapshots": {"closest": closest}}

    with client(tmp_path / "a", httpx.Response(200, json=body("200"))) as c:
        assert closest_snapshot(c, "https://x.org/") == "2015-01-01T00:00:00Z"
    with client(tmp_path / "b", httpx.Response(200, json=body("404"))) as c:
        assert closest_snapshot(c, "https://x.org/") is None
    with client(tmp_path / "c", httpx.Response(200, json=body("200", available=False))) as c:
        assert closest_snapshot(c, "https://x.org/") is None
    with client(tmp_path / "d", httpx.Response(200, json={"archived_snapshots": {}})) as c:
        assert closest_snapshot(c, "https://x.org/") is None
    bad = httpx.Response(200, content=json.dumps([1]).encode())
    with client(tmp_path / "e", bad) as c, pytest.raises(WaybackUnavailableError):
        closest_snapshot(c, "https://x.org/")


@pytest.mark.parametrize(
    "body",
    [
        {"archived_snapshots": [1]},
        {"archived_snapshots": "x"},
        {"archived_snapshots": {"closest": 3}},
    ],
)
def test_malformed_availability_answers_are_unavailable_or_none(
    tmp_path: Path, body: object
) -> None:
    with (
        client(tmp_path, httpx.Response(200, json=body)) as c,
        contextlib.suppress(WaybackUnavailableError),  # either answer is fine: never a crash
    ):
        assert closest_snapshot(c, "https://x.org/") is None


def test_a_deeply_nested_body_is_unavailable(tmp_path: Path) -> None:
    deep = httpx.Response(200, content=b"[" * 100_000)
    with client(tmp_path, deep) as c, pytest.raises(WaybackUnavailableError):
        earliest_capture(c, "https://x.org/a.jpg", digest=None)


def test_an_oversized_answer_is_unavailable(tmp_path: Path) -> None:
    big = HttpClient(
        tmp_path / "cache",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"[]" + b" " * 4096)),
        resolver=lambda host: [PUBLIC_IP],
        max_bytes=1024,
    )
    with big as c, pytest.raises(WaybackUnavailableError):
        earliest_capture(c, "https://x.org/a.jpg", digest=None)


def test_the_earliest_of_several_matching_rows_wins(tmp_path: Path) -> None:
    rows = [
        ["timestamp", "statuscode", "digest"],
        ["20200101000000", "200", "SAME"],
        ["20120101000000", "200", "SAME"],
        ["20100101000000", "200", "OTHER"],
    ]
    with client(tmp_path, httpx.Response(200, json=rows)) as c:
        found = earliest_capture(c, "https://x.org/a.jpg", digest="same")
    assert found == Capture("2012-01-01T00:00:00Z", "200", "SAME")


def test_rows_that_are_not_status_200_never_count(tmp_path: Path) -> None:
    rows = [["timestamp", "statuscode", "digest"], ["20100101000000", "404", "SAME"]]
    with client(tmp_path, httpx.Response(200, json=rows)) as c:
        assert earliest_capture(c, "https://x.org/a.jpg", digest="SAME") is None
        assert earliest_capture(c, "https://x.org/a.jpg", digest=None) is None
