"""Wayback Machine lookups: CDX captures and the availability API (ADR-0016 section 2, M3-04).

All requests go through `irr_common.http.HttpClient` (cache, retries, `Retry-After`, offline
replay). The CDX server answers on `web.archive.org` only; it lists captures earliest first, and
its `digest` is the base-32 SHA-1 of the captured bytes, so a query filtered by a digest finds
the earliest capture of exactly those bytes. The availability API on `archive.org` gives one
closest capture and no digest. These are documented APIs, not page fetches: `robots.txt` does
not apply to them (ADR-0014 decision 6). Formats: `docs/DATA-SOURCES.md` (Wayback rows).

A capture says that the archive stored a URL's response at that time, not when a picture was
taken or first published; no capture does not mean the URL did not exist.

`pagespeed_original` derives the name a picture had before mod_pagespeed rewrote it (M6-14), so
`firstseen.py` can look that name up too: a site serves the rewritten name today while the
archive stored the original.
"""

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit, urlunsplit

from irr_common.cli import RefusedError, UnavailableError
from irr_common.http import HttpClient

CDX_URL = "https://web.archive.org/cdx/search/cdx"
AVAILABILITY_URL = "https://archive.org/wayback/available"
AVAILABILITY_FROM = "19960101"  # ask for the capture closest to the archive's start
CDX_FIELDS = "timestamp,statuscode,digest"
TTL_S = 7 * 86400
# mod_pagespeed's rewritten file name: `x<escaped original>.pagespeed.<filter>.<hash>.<ext>`
# (a two-letter filter code such as `ic` or `ce`, a web-safe base-64 hash).
_PAGESPEED_NAME = re.compile(r"x(?P<name>[^/]+)\.pagespeed\.[a-z]{2}\.[A-Za-z0-9_-]+\.[A-Za-z0-9]+")
_PAGESPEED_PERCENT = re.compile(r",P([0-9A-Fa-f]{2})")  # `,P20` stands for `%20`


class WaybackUnavailableError(UnavailableError):
    """The archive did not answer usefully (transport error, 429 or 5xx after retries, an
    unexpected status or body, or an offline miss). Not the same as "no capture"."""


@dataclass(frozen=True)
class Capture:
    """One CDX row: when the archive stored the URL, the HTTP status and the content digest."""

    archived_at: str  # RFC 3339 UTC
    status: str
    digest: str


def to_rfc3339(timestamp: str) -> str | None:
    """A Wayback timestamp (`YYYYMMDDhhmmss`, 14 digits, UTC) as RFC 3339 UTC, or None when it
    does not parse. Shorter forms are refused, not padded: padding would move a capture to the
    start of its period, earlier than the archive recorded."""
    if not timestamp.isascii() or not timestamp.isdigit() or len(timestamp) != 14:
        return None
    try:
        moment = datetime.strptime(timestamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def cdx_query_url(url: str, *, digest: str | None, ok_only: bool = True) -> str:
    """The CDX query for the earliest capture of `url` (one row), optionally of one digest."""
    # matchType=exact: a URL ending in `*` would otherwise be a prefix query (M3-04 audit).
    params: list[tuple[str, str]] = [
        ("url", url),
        ("matchType", "exact"),
        ("output", "json"),
        ("fl", CDX_FIELDS),
    ]
    if ok_only:
        params.append(("filter", "statuscode:200"))
    if digest is not None:
        params.append(("filter", f"digest:{digest}"))
    params.append(("limit", "1"))
    return f"{CDX_URL}?{urlencode(params)}"


def pagespeed_original(url: str) -> str | None:
    """The URL a mod_pagespeed name was rewritten from, or None for any other URL.

    The scheme read (M6-14, G25): an `http(s)` URL without query or fragment whose file name is
    `x` + the original name + `.pagespeed.<filter>.<hash>.<ext>`, the original name written with
    `,P<hex>` for each `%<hex>`; the same scheme, host and directory. A name with any other
    comma escape, a size prefix (`300x200x...`), no leading `x`, or an original name `.` or
    `..` derives nothing: it is looked up as given. Scheme, host and directory are kept as
    given. The derived URL is a name only: it may never have existed or may serve other bytes
    (mod_pagespeed often re-encodes the picture), so a capture under it counts only when its
    digest equals the fetched bytes.
    """
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.query or parts.fragment:
        return None
    directory, slash, leaf = parts.path.rpartition("/")
    found = _PAGESPEED_NAME.fullmatch(leaf) if slash else None
    if found is None or "," in _PAGESPEED_PERCENT.sub("", found["name"]):
        return None
    name = _PAGESPEED_PERCENT.sub(lambda m: f"%{m[1]}", found["name"])
    if name in (".", ".."):  # not a file name mod_pagespeed writes (M6-14 audit)
        return None
    return urlunsplit((parts.scheme, parts.netloc, f"{directory}/{name}", "", ""))


def availability_query_url(url: str) -> str:
    """The availability API query for the capture of `url` closest to the archive's start."""
    return f"{AVAILABILITY_URL}?{urlencode([('url', url), ('timestamp', AVAILABILITY_FROM)])}"


def _json(client: HttpClient, url: str) -> Any:
    try:
        response = client.get(url, ttl_s=TTL_S)
    except (UnavailableError, RefusedError) as err:  # transport, 429/5xx, deadline, offline
        # miss, an oversized body or a refused redirect: this answer is unusable, not "none"
        raise WaybackUnavailableError(f"Wayback request failed: {err.message}") from err
    if response.status != 200:
        raise WaybackUnavailableError(f"Wayback answered HTTP {response.status} for {url}")
    if not response.content.strip():
        return []  # the CDX server sends an empty body when nothing matches
    try:
        return json.loads(response.content)
    except (ValueError, UnicodeDecodeError, RecursionError) as err:
        raise WaybackUnavailableError(f"Wayback sent a body that is not JSON for {url}") from err


def parse_cdx(data: Any) -> list[Capture]:
    """Rows of a CDX JSON answer (`output=json`: the first row names the fields), in order.

    Raises WaybackUnavailableError for a shape that is not a CDX answer; rows with a timestamp
    that does not parse are skipped.
    """
    if not isinstance(data, list):
        raise WaybackUnavailableError("CDX answer is not a JSON list")
    if not data:
        return []
    header = data[0]
    if not isinstance(header, list) or not all(isinstance(h, str) for h in header):
        raise WaybackUnavailableError("CDX answer has no field-name row")
    index = {name: i for i, name in enumerate(header)}
    if not {"timestamp", "statuscode", "digest"} <= set(index):
        raise WaybackUnavailableError(f"CDX answer lacks fields: {header}")
    captures: list[Capture] = []
    for row in data[1:]:
        if not isinstance(row, list) or len(row) != len(header):
            continue
        values = [str(v) for v in row]
        moment = to_rfc3339(values[index["timestamp"]])
        if moment is not None:
            captures.append(
                Capture(moment, values[index["statuscode"]], values[index["digest"]].upper())
            )
    return captures


def earliest_capture(client: HttpClient, url: str, *, digest: str | None) -> Capture | None:
    """The earliest status-200 capture of `url` (of exactly `digest`, when given), or None."""
    rows = parse_cdx(_json(client, cdx_query_url(url, digest=digest)))
    rows = [r for r in rows if r.status == "200"]  # the server's filter is not trusted alone
    if digest is not None:
        rows = [r for r in rows if r.digest == digest.upper()]
    return min(rows, key=lambda r: r.archived_at) if rows else None


def closest_snapshot(client: HttpClient, url: str) -> str | None:
    """`archived_at` of the availability API's closest snapshot of `url` to the archive's start
    (status 200 only), or None when it reports none. It carries no digest."""
    data = _json(client, availability_query_url(url))
    if not isinstance(data, dict):
        raise WaybackUnavailableError("availability answer is not a JSON object")
    snapshots = data.get("archived_snapshots")
    if snapshots is None or snapshots == {}:
        return None
    if not isinstance(snapshots, dict):
        raise WaybackUnavailableError("availability answer has no snapshot object")
    closest = snapshots.get("closest")
    if not isinstance(closest, dict) or closest.get("available") is not True:
        return None
    if str(closest.get("status", "")) != "200":
        return None
    timestamp = closest.get("timestamp")
    return to_rfc3339(timestamp) if isinstance(timestamp, str) else None
