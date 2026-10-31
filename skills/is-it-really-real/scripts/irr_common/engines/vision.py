"""Google Cloud Vision `WEB_DETECTION` adapter (ADR-0014 decision 3).

`POST https://vision.googleapis.com/v1/images:annotate?key=<key>` (the key query parameter is
redacted by `irr_common.http`) with one request: the image as base64 `content` or its public URL
as `source.imageUri`, feature `WEB_DETECTION` with `maxResults`. Hits: every
`pagesWithMatchingImages` entry (the page URL; its first full, else partial, matching image;
`pageTitle` with HTML stripped, untrusted), then every `fullMatchingImages` URL not already
listed, without a page. Vision gives no dates. A per-request `error` is reported as an engine
error (401/403 codes as a refused key) and the answer is not cached.
"""

import base64
import json
from typing import Any
from urllib.parse import urlencode

from irr_common.engines import EngineError, Hit, KeyRefusedError
from irr_common.http import HttpClient
from irr_common.visible_text import visible_text

ENDPOINT = "https://vision.googleapis.com/v1/images:annotate"
KEY_ENV = "IRR_GOOGLE_VISION_API_KEY"


def payload(*, image: bytes | None, image_url: str | None, limit: int) -> dict[str, Any]:
    source: dict[str, Any] = (
        {"content": base64.b64encode(image).decode("ascii")}
        if image is not None
        else {"source": {"imageUri": image_url}}
    )
    feature = {"type": "WEB_DETECTION", "maxResults": limit}
    return {"requests": [{"image": source, "features": [feature]}]}


def _first_url(entries: Any) -> str | None:
    if isinstance(entries, list):
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("url"), str):
                return str(entry["url"])
    return None


def parse(data: Any) -> list[Hit]:
    """Hits from an `images:annotate` answer with one response."""
    responses = data.get("responses") if isinstance(data, dict) else None
    if not isinstance(responses, list) or len(responses) != 1 or not isinstance(responses[0], dict):
        raise EngineError("Vision answer has no single response")
    response = responses[0]
    error = response.get("error")
    if isinstance(error, dict):
        code = error.get("code")
        if code in (401, 403, 7, 16):  # HTTP or gRPC PERMISSION_DENIED / UNAUTHENTICATED
            # Vision's own message is external text and is not repeated here.
            raise KeyRefusedError(
                f"Cloud Vision refused the key in {KEY_ENV} or access to --image-url (code {code})",
                hint="check the key and its API restrictions; with --image-url, the host may "
                "not let Google fetch the picture (upload the copy instead)",
            )
        raise EngineError(f"Cloud Vision reported an error (code {code})")
    web = response.get("webDetection", {})
    if not isinstance(web, dict):
        raise EngineError("Vision answer has no webDetection object")
    hits: list[Hit] = []
    seen: set[str] = set()
    for page in web.get("pagesWithMatchingImages", []) or []:
        if not isinstance(page, dict) or not isinstance(page.get("url"), str):
            continue
        image = _first_url(page.get("fullMatchingImages")) or _first_url(
            page.get("partialMatchingImages")
        )
        raw_title = page.get("pageTitle")
        title = visible_text(raw_title) if isinstance(raw_title, str) else None
        hits.append(
            Hit(page_url=page["url"], image_url=image, crawl_date=None, title=title or None)
        )
        if image is not None:
            seen.add(image)
    for entry in web.get("fullMatchingImages", []) or []:
        url = entry.get("url") if isinstance(entry, dict) else None
        if isinstance(url, str) and url not in seen:
            seen.add(url)
            hits.append(Hit(page_url=None, image_url=url, crawl_date=None, title=None))
    return hits


def answer_has_no_error(content: bytes) -> bool:
    """False for an answer that reports a per-request `error` (sent with HTTP 200): such an
    answer (a quota, a timeout, a refused key) is not cached, so a later run asks again."""
    try:
        data = json.loads(content)
    except (ValueError, RecursionError):
        return False
    responses = data.get("responses") if isinstance(data, dict) else None
    if not isinstance(responses, list):
        return False
    return not any(isinstance(r, dict) and "error" in r for r in responses)


def search(
    client: HttpClient, key: str, *, image: bytes | None, image_url: str | None, limit: int
) -> list[Hit]:
    """Ask Cloud Vision for web matches of the image bytes or its URL."""
    response = client.post_json(
        f"{ENDPOINT}?{urlencode([('key', key)])}",
        payload(image=image, image_url=image_url, limit=limit),
        cacheable=answer_has_no_error,
    )
    if response.status in (401, 403):
        raise KeyRefusedError(
            f"Cloud Vision refused the key in {KEY_ENV} (HTTP {response.status})",
            hint="check the key, its API restrictions and the project's billing",
        )
    if response.status != 200:
        raise EngineError(f"Cloud Vision answered HTTP {response.status}")
    try:
        data = json.loads(response.content)
    except ValueError as err:
        raise EngineError("Cloud Vision sent a body that is not JSON") from err
    return parse(data)
