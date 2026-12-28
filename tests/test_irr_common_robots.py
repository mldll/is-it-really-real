"""Tests for `irr_common.robots` (RFC 9309; task M3-02)."""

from pathlib import Path

import httpx
import pytest
from irr_common.http import HttpClient, OfflineMissError
from irr_common.robots import RobotsChecker, parse_robots

ROBOTS = """
# comment
User-agent: Googlebot
Disallow: /

User-agent: *
Disallow: /private
Allow: /private/open
Disallow: /*.pdf$
Disallow: /tmp*/x

User-agent: other
User-agent: IS-IT-REALLY-REAL
Disallow: /mine
"""


def test_the_products_group_is_used_when_it_exists() -> None:
    rules = parse_robots(ROBOTS)
    assert not rules.allowed("/mine/page")
    assert rules.allowed("/private")  # the * group does not apply


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        ("/private/a", False),
        ("/private/open/b", True),  # longer allow wins
        ("/doc.pdf", False),
        ("/doc.pdf?x=1", True),  # $ anchors the end
        ("/tmp123/x", False),  # noqa: S108 - a robots.txt path, not a file
        ("/public", True),
    ],
)
def test_star_group_longest_match_wildcards(path: str, allowed: bool) -> None:
    rules = parse_robots(ROBOTS.split("User-agent: other")[0])
    assert rules.allowed(path) is allowed


def test_allow_wins_a_tie_and_empty_disallow_allows() -> None:
    rules = parse_robots("User-agent: *\nDisallow: /a\nAllow: /a\n")
    assert rules.allowed("/a/b")
    assert parse_robots("User-agent: *\nDisallow:\n").allowed("/anything")
    assert parse_robots("").allowed("/anything")


def checker(tmp_path: Path, *responses: httpx.Response) -> tuple[RobotsChecker, list[str]]:
    seen: list[str] = []
    queue = list(responses)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return queue.pop(0)

    client = HttpClient(
        tmp_path / "cache",
        offline=False,
        transport=httpx.MockTransport(handler),
        resolver=lambda host: ["93.184.216.34"],
        sleep=lambda s: None,
        max_retries=0,
    )
    return RobotsChecker(client), seen


def test_a_404_allows_everything_and_is_asked_once(tmp_path: Path) -> None:
    robots, seen = checker(tmp_path, httpx.Response(404))
    assert robots.allowed("https://example.org/a")
    assert robots.allowed("https://example.org/b?q=1")
    assert seen == ["https://example.org/robots.txt"]


@pytest.mark.parametrize("status", [304, 500, 503])
def test_a_status_without_rules_is_unreadable_and_asked_once(tmp_path: Path, status: int) -> None:
    """M11-09: no page may be fetched, and no rule was read that says so."""
    robots, seen = checker(tmp_path, httpx.Response(status))
    assert not robots.allowed("https://example.org/a")
    assert not robots.allowed("https://example.org/b")
    assert robots.rules_for("https://example.org/a").unreadable
    assert seen == ["https://example.org/robots.txt"]


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(404),
        httpx.Response(200, content=b"User-agent: *\nDisallow: /\n"),
        httpx.Response(200, content=b""),
    ],
    ids=["404", "disallow all", "empty"],
)
def test_an_answer_that_settles_the_rules_is_not_unreadable(
    tmp_path: Path, answer: httpx.Response
) -> None:
    robots, _ = checker(tmp_path, answer)
    assert not robots.rules_for("https://example.org/a").unreadable


def test_disallow_all_is_a_rule_that_was_read(tmp_path: Path) -> None:
    robots, _ = checker(tmp_path, httpx.Response(200, content=b"User-agent: *\nDisallow: /\n"))
    assert not robots.allowed("https://example.org/")
    assert not robots.allowed("https://example.org/a")


def test_rules_from_a_200_apply_with_the_query(tmp_path: Path) -> None:
    robots, _ = checker(tmp_path, httpx.Response(200, content=b"User-agent: *\nDisallow: /*?q=\n"))
    assert robots.allowed("https://example.org/a")
    assert not robots.allowed("https://example.org/a?q=1")


# --- M4-09: robots answers in the replay cache ----------------------------------------------


def offline_checker(tmp_path: Path) -> RobotsChecker:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"offline must not reach the transport: {request.url}")

    client = HttpClient(tmp_path / "cache", offline=True, transport=httpx.MockTransport(handler))
    return RobotsChecker(client)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 410, 429])
def test_a_4xx_means_no_rules_and_replays_offline(tmp_path: Path, status: int) -> None:
    robots, seen = checker(tmp_path, httpx.Response(status))
    assert robots.allowed("https://example.org/a")
    assert seen == ["https://example.org/robots.txt"]
    assert len(list((tmp_path / "cache").glob("*.json"))) == 1
    replay = offline_checker(tmp_path)
    assert replay.allowed("https://example.org/a")
    assert replay.rules_for("https://example.org/b").rules == ()


@pytest.mark.parametrize("status", [500, 503])
def test_a_5xx_is_not_cached_and_is_unknown_offline(tmp_path: Path, status: int) -> None:
    robots, _ = checker(tmp_path, httpx.Response(status))
    assert not robots.allowed("https://example.org/a")
    assert not any((tmp_path / "cache").glob("*.json"))
    with pytest.raises(OfflineMissError):
        offline_checker(tmp_path).allowed("https://example.org/a")


def test_a_network_error_is_not_cached_and_disallows_everything(tmp_path: Path) -> None:
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    client = HttpClient(
        tmp_path / "cache",
        offline=False,
        transport=httpx.MockTransport(boom),
        resolver=lambda host: ["93.184.216.34"],
        sleep=lambda s: None,
        max_retries=0,
    )
    robots = RobotsChecker(client)
    assert not robots.allowed("https://example.org/a")
    assert robots.rules_for("https://example.org/a").unreadable
    assert not any((tmp_path / "cache").glob("*.json"))
