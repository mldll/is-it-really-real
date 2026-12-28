"""`robots.txt` rules for the skill's page fetches (RFC 9309; ADR-0014 decision 6, M3-02).

`fetch.py` asks before every URL. The rules of the group for the product token
`is-it-really-real` apply, else those of the `*` group; the longest matching `allow` or
`disallow` path wins, and `allow` wins a tie. Paths may use `*` (any characters) and a final `$`
(end of the path). How the file was answered decides when it cannot be read: any 4xx answer
(429 included, after the client's retries) means "no rules" (everything allowed; RFC 9309
section 2.3.1.3). A 5xx answer, no answer, an answer the client refuses (too large, an encoding
it does not take) or any other status means "unreachable" (section 2.3.1.4): no page is fetched,
and the rules are `unreadable`, which is not a refusal by the site (M11-09). Answers are cached
for 24 hours by `irr_common.http` and once per host for the life of a checker. Every 4xx answer
is cached (`cache_client_errors=True`), not only 404 and 410 as for other callers: it is a final
answer here, and a run recorded on one machine must replay on another, where an uncached 403
would make every URL of that host an offline miss (B-109, M4-09).
5xx answers and network failures are not cached, so offline they stay unknown. A 3xx answer that
leads nowhere (a 304, a 301 without an address) is cached as every answer below 400 is.

Obeying `robots.txt` is a courtesy the skill keeps; it is not an access permission and does not
make a page's content reliable.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import urlsplit, urlunsplit

from irr_common.cli import BadInputError, RefusedError, UnavailableError
from irr_common.http import BlockedAddressError, HttpClient, OfflineMissError
from irr_common.urlforms import plain_host

PRODUCT_TOKEN = "is-it-really-real"  # noqa: S105 - the robots.txt product token, not a secret
MAX_ROBOTS_BYTES = 500 * 1024  # RFC 9309 section 2.5: parse at least 500 KiB
TTL_S = 24 * 3600


@dataclass(frozen=True)
class RobotsRules:
    """The rules that apply to the product token on one host.

    `rules` holds `(allow, path pattern)` pairs. `unreadable`: the site's `robots.txt` gave no
    usable answer, so nothing may be fetched. It says nothing about what the site allows; a
    `Disallow: /` that was read is a rule, not this.
    """

    rules: tuple[tuple[bool, str], ...] = ()
    unreadable: bool = False

    def allowed(self, path: str) -> bool:
        """Whether `path` (path and query of a URL) may be fetched under these rules."""
        if self.unreadable:
            return False
        best: tuple[int, bool] | None = None
        for allow, pattern in self.rules:
            if not pattern:
                continue  # an empty `Disallow:` allows everything; an empty `Allow:` does nothing
            if _pattern(pattern).match(path):
                length = len(pattern)
                if best is None or length > best[0] or (length == best[0] and allow):
                    best = (length, allow)
        return True if best is None else best[1]


_PATTERNS: dict[str, re.Pattern[str]] = {}


def _pattern(path: str) -> re.Pattern[str]:
    compiled = _PATTERNS.get(path)
    if compiled is None:
        anchored = path.endswith("$")
        body = path[:-1] if anchored else path
        regex = ".*".join(re.escape(part) for part in body.split("*"))
        compiled = _PATTERNS[path] = re.compile(regex + ("$" if anchored else ""))
    return compiled


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[tuple[bool, str]] = field(default_factory=list)


def parse_robots(text: str) -> RobotsRules:
    """The rules of `text` for PRODUCT_TOKEN, else for `*`; no matching group allows everything.

    Lines are `field: value` with `#` comments; unknown fields are ignored. Consecutive
    `user-agent` lines open one group; all groups naming the token (case-insensitively) are
    combined, as RFC 9309 asks.
    """
    groups: list[_Group] = []
    current: _Group | None = None
    in_agents = False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        name, sep, value = line.partition(":")
        if not sep:
            continue
        name, value = name.strip().lower(), value.strip()
        if name == "user-agent":
            if current is None or not in_agents:
                current = _Group()
                groups.append(current)
            current.agents.append(value.lower())
            in_agents = True
        elif name in ("allow", "disallow") and current is not None:
            current.rules.append((name == "allow", value))
            in_agents = False
        else:
            in_agents = False
    mine = [g for g in groups if PRODUCT_TOKEN in g.agents]
    chosen = mine or [g for g in groups if "*" in g.agents]
    return RobotsRules(rules=tuple(rule for group in chosen for rule in group.rules))


class RobotsChecker:
    """Answers "may this URL be fetched?" for one `HttpClient`, one `robots.txt` per host."""

    def __init__(self, client: HttpClient) -> None:
        self._client = client
        self._hosts: dict[str, RobotsRules] = {}

    def rules_for(self, url: str) -> RobotsRules:
        """The rules of the URL's host. OfflineMissError propagates: offline without a recorded
        `robots.txt` the answer is unknown, not "disallowed"."""
        parts = urlsplit(plain_host(url))  # the host the client requests the page from
        origin = f"{parts.scheme.lower()}://{parts.netloc.lower()}"
        cached = self._hosts.get(origin)
        if cached is not None:
            return cached
        robots_url = urlunsplit((parts.scheme.lower(), parts.netloc.lower(), "/robots.txt", "", ""))
        try:
            response = self._client.get(robots_url, ttl_s=TTL_S, cache_client_errors=True)
        except OfflineMissError, BlockedAddressError, BadInputError:
            raise  # unknown offline; a refused address is the page's refusal, not robots'
        except UnavailableError, RefusedError:
            rules = RobotsRules(unreadable=True)  # unreachable (RFC 9309 section 2.3.1.4)
        else:
            if 200 <= response.status < 300:
                text = response.content[:MAX_ROBOTS_BYTES].decode("utf-8", "replace")
                rules = parse_robots(text)
            elif 400 <= response.status < 500:
                rules = RobotsRules()  # unavailable: no rules
            else:
                rules = RobotsRules(unreadable=True)  # neither rules nor "no rules" (a 304)
        self._hosts[origin] = rules
        return rules

    def known(self, url: str) -> bool:
        """Whether the URL's host has been asked already (no request needed for it)."""
        parts = urlsplit(plain_host(url))
        return f"{parts.scheme.lower()}://{parts.netloc.lower()}" in self._hosts

    def allowed(self, url: str) -> bool:
        """Whether `url` may be fetched under its host's `robots.txt` (see `rules_for`). False
        also when that file was `unreadable`: then it is no statement of the site."""
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        return self.rules_for(url).allowed(path)
