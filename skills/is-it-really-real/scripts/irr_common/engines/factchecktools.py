"""Google Fact Check Tools API adapter (`v1alpha1`; ADR-0026 section 7, M5-03).

`GET https://factchecktools.googleapis.com/v1alpha1/claims:search` with `query`,
`languageCode`, `maxAgeDays`, `pageSize`, or `claims:imageSearch` with `imageUri`,
`languageCode`, `pageSize`; `pageToken` follows `nextPageToken`. The key goes in the
`X-goog-api-key` header only (never a URL, so never a log, cache key or envelope); with the key
value `proxy` no key header is sent at all, because the cloud environment's network secret adds
it. Answers: `claims[*]` (text search) or `results[*].claim` (image search), each claim with
`text`, `claimant`, `claimDate` and `claimReview[*]` (`publisher.name`, `publisher.site`, `url`,
`title`, `reviewDate`, `textualRating`, `languageCode`); discovery document revision 20261108.

A row is what Google's ClaimReview index holds. Any site owner can publish such markup, so a
row is a lead: not a vetted fact-check, and not evidence about the subject.
"""

import json
from dataclasses import dataclass
from typing import Any

from irr_common.engines import EngineError, KeyRefusedError
from irr_common.http import HttpClient

BASE_URL = "https://factchecktools.googleapis.com/v1alpha1/"
SEARCH_URL = BASE_URL + "claims:search"
IMAGE_SEARCH_URL = BASE_URL + "claims:imageSearch"
KEY_ENV = "IRR_FACTCHECK_API_KEY"
KEY_HEADER = "X-goog-api-key"
PROXY_KEY = "proxy"  # the key value that means: send no key header, the proxy adds it
MAX_PAGE_SIZE = 50
MAX_PAGES = 10
_REFUSED_HINT = (
    "check the key and that the Fact Check Tools API is enabled for its project; "
    "`factcheck.py links` needs no key"
)


@dataclass(frozen=True)
class ReviewRow:
    """One review of one claim, fields as the API sent them (None when absent or not text)."""

    claim_text: str | None
    claimant: str | None
    claim_date: str | None
    publisher_name: str | None
    publisher_site: str | None
    url: str | None
    title: str | None
    textual_rating: str | None
    review_date: str | None
    language: str | None


def key_headers(key: str) -> dict[str, str]:
    """The request headers for `key`: none for `proxy` (in any letter case), else the key
    header."""
    return {} if key.strip().casefold() == PROXY_KEY else {KEY_HEADER: key}


def query_params(
    *,
    query: str | None,
    image_url: str | None,
    language: str | None,
    max_age_days: int | None,
    page_size: int,
    page_token: str | None = None,
) -> tuple[str, dict[str, str]]:
    """The endpoint and query parameters of one request. Nothing else is ever sent: the text
    or the public picture URL, the language, the age limit and paging. Never a key."""
    params: dict[str, str] = {"pageSize": str(page_size)}
    if image_url is not None:
        url = IMAGE_SEARCH_URL
        params["imageUri"] = image_url
    else:
        url = SEARCH_URL
        params["query"] = query or ""
        if max_age_days is not None:
            params["maxAgeDays"] = str(max_age_days)
    if language is not None:
        params["languageCode"] = language
    if page_token is not None:
        params["pageToken"] = page_token
    return url, params


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _claims(data: Any) -> list[Any]:
    """The claim objects of one answer page (`claims`, or `results[*].claim`)."""
    if not isinstance(data, dict):
        raise EngineError("the Fact Check Tools answer is not a JSON object")
    claims = data.get("claims")
    if claims is None and "results" in data:
        results = data["results"]
        if not isinstance(results, list):
            raise EngineError("the Fact Check Tools answer's `results` is not a list")
        claims = [entry.get("claim") if isinstance(entry, dict) else None for entry in results]
    if claims is None:
        return []  # no match: the API answers `{}`
    if not isinstance(claims, list):
        raise EngineError("the Fact Check Tools answer's `claims` is not a list")
    return claims


def parse(data: Any) -> tuple[list[ReviewRow], str | None]:
    """The review rows of one answer page, in the API's order, and its `nextPageToken`.
    Raises EngineError (exit 3) for an answer that is not the documented shape."""
    rows: list[ReviewRow] = []
    for claim in _claims(data):
        if not isinstance(claim, dict):
            continue
        reviews = claim.get("claimReview")
        for review in reviews if isinstance(reviews, list) else []:
            if not isinstance(review, dict):
                continue
            publisher = review.get("publisher")
            publisher = publisher if isinstance(publisher, dict) else {}
            rows.append(
                ReviewRow(
                    claim_text=_text(claim.get("text")),
                    claimant=_text(claim.get("claimant")),
                    claim_date=_text(claim.get("claimDate")),
                    publisher_name=_text(publisher.get("name")),
                    publisher_site=_text(publisher.get("site")),
                    url=_text(review.get("url")),
                    title=_text(review.get("title")),
                    textual_rating=_text(review.get("textualRating")),
                    review_date=_text(review.get("reviewDate")),
                    language=_text(review.get("languageCode")),
                )
            )
    token = data.get("nextPageToken") if isinstance(data, dict) else None
    return rows, _text(token)


def _key_invalid(body: bytes) -> bool:
    """Whether a 400 answer says the key is not valid (`ErrorInfo.reason` `API_KEY_INVALID`)."""
    try:
        data = json.loads(body)
    except (ValueError, RecursionError):
        return False
    error = data.get("error") if isinstance(data, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    return isinstance(details, list) and any(
        isinstance(detail, dict) and detail.get("reason") == "API_KEY_INVALID" for detail in details
    )


def search(
    client: HttpClient,
    key: str,
    *,
    query: str | None,
    image_url: str | None,
    language: str | None,
    max_age_days: int | None,
    limit: int,
) -> list[ReviewRow]:
    """Ask the index for reviews of a text, or of a public picture URL: at most `limit` rows,
    following `nextPageToken` (at most MAX_PAGES pages).

    Raises KeyRefusedError (exit 3, "refused the key") for HTTP 403 and for 400 with
    `API_KEY_INVALID`, EngineError (exit 3) for any other status or an undocumented body;
    `HttpClient` raises UnavailableError (exit 3) for a persistent 429 or 5xx and for an
    offline miss. Google's own error text is external and is not repeated.
    """
    headers = key_headers(key)
    rows: list[ReviewRow] = []
    token: str | None = None
    for _ in range(MAX_PAGES):
        url, params = query_params(
            query=query,
            image_url=image_url,
            language=language,
            max_age_days=max_age_days,
            page_size=limit,
            page_token=token,
        )
        response = client.get(url, params=params, headers=headers or None)
        if response.status == 403 or (response.status == 400 and _key_invalid(response.content)):
            raise KeyRefusedError(
                f"the Fact Check Tools API refused the key in {KEY_ENV} (HTTP {response.status})",
                hint=_REFUSED_HINT,
            )
        if response.status != 200:
            raise EngineError(f"the Fact Check Tools API answered HTTP {response.status}")
        try:
            data = json.loads(response.content)
        except (ValueError, RecursionError) as err:
            raise EngineError("the Fact Check Tools API sent a body that is not JSON") from err
        page, token = parse(data)
        rows += page
        if token is None or len(rows) >= limit:
            break
    return rows[:limit]
