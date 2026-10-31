"""TinEye API adapter (`POST https://api.tineye.com/rest/search/`, ADR-0014 decision 3).

The key goes in the `x-api-key` header (TinEye's header authorisation since 2021); the search
is `sort=crawl_date`, `order=asc`, `limit=N`, with the image as multipart `image_upload` or its
public URL as `image_url`. The answer lists `results.matches[*].backlinks[*]` with `backlink`
(the page), `url` (the image) and `crawl_date` (`YYYY-MM-DD` or `YYYY-MM-DD hh:mm:ss`, UTC).
Each backlink is one hit, in crawl-date order (undated last). An answer whose `code` is not
200 is an engine error and is not cached. The format is checked against
recordings written from TinEye's documentation; live checks run on a local machine (M3-08).
"""

import json
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from irr_common.engines import EngineError, Hit, KeyRefusedError
from irr_common.http import HttpClient

ENDPOINT = "https://api.tineye.com/rest/search/"
KEY_ENV = "IRR_TINEYE_API_KEY"
KEY_HEADER = "x-api-key"


def query_url(limit: int, image_url: str | None) -> str:
    params: list[tuple[str, str]] = [
        ("sort", "crawl_date"),
        ("order", "asc"),
        ("limit", str(limit)),
    ]
    if image_url is not None:
        params.append(("image_url", image_url))
    return f"{ENDPOINT}?{urlencode(params)}"


def crawl_date(value: object) -> str | None:
    """A TinEye crawl date as RFC 3339 UTC, or None when it does not parse. A date-only value
    becomes midnight UTC (`T00:00:00Z`): that is the start of the day TinEye named, not a time
    it reported."""
    if not isinstance(value, str):
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            moment = datetime.strptime(value.strip(), fmt).replace(tzinfo=UTC)
        except ValueError:
            continue
        return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    return None


def parse(data: Any) -> list[Hit]:
    """Hits from a TinEye search answer, in crawl-date order (stable; undated last)."""
    if isinstance(data, dict) and data.get("code") not in (None, 200):
        raise EngineError(f"TinEye reported an error (code {data.get('code')!r:.20})")
    if not isinstance(data, dict) or not isinstance(data.get("results"), dict):
        raise EngineError("TinEye answer has no results object")
    matches = data["results"].get("matches", [])
    if not isinstance(matches, list):
        raise EngineError("TinEye answer has no list of matches")
    hits: list[Hit] = []
    for match in matches:
        backlinks = match.get("backlinks", []) if isinstance(match, dict) else []
        for link in backlinks if isinstance(backlinks, list) else []:
            if not isinstance(link, dict):
                continue
            page = link.get("backlink")
            image = link.get("url")
            hits.append(
                Hit(
                    page_url=page if isinstance(page, str) else None,
                    image_url=image if isinstance(image, str) else None,
                    crawl_date=crawl_date(link.get("crawl_date")),
                    title=None,
                )
            )
    order = sorted(range(len(hits)), key=lambda i: (hits[i].crawl_date or "~", i))
    return [hits[i] for i in order]


def answer_ok(content: bytes) -> bool:
    """False for an answer whose `code` is not 200 (an error sent with HTTP 200): not cached."""
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        return False
    return isinstance(data, dict) and data.get("code", 200) == 200


def search(
    client: HttpClient, key: str, *, image: bytes | None, image_url: str | None, limit: int
) -> list[Hit]:
    """Search TinEye with the image bytes or its URL; KeyRefusedError on 401/403."""
    headers = {KEY_HEADER: key}
    url = query_url(limit, image_url)
    if image is not None:
        files = {"image_upload": ("upload.jpg", image, "image/jpeg")}
        response = client.post_form(url, files=files, headers=headers, cacheable=answer_ok)
    else:
        response = client.post_form(url, files={}, headers=headers, cacheable=answer_ok)
    if response.status in (401, 403):
        raise KeyRefusedError(
            f"TinEye refused the key in {KEY_ENV} (HTTP {response.status})",
            hint="check the key and the account's remaining searches",
        )
    if response.status != 200:
        raise EngineError(f"TinEye answered HTTP {response.status}")
    try:
        data = json.loads(response.content)
    except ValueError as err:
        raise EngineError("TinEye sent a body that is not JSON") from err
    return parse(data)
