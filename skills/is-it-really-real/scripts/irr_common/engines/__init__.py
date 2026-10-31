"""Reverse image search API adapters (ADR-0014 decision 3, M3-05): TinEye and Google Cloud
Vision `WEB_DETECTION`. Each builds its request, sends it through `irr_common.http` (no network
of its own) and parses the answer into `Hit`s; `revsearch.py api` turns hits into candidates.
A hit is an engine's lead: it says the engine reported a similar picture there, not that the
page shows the picture, nor when it appeared."""

from dataclasses import dataclass

from irr_common.cli import UnavailableError


@dataclass(frozen=True)
class Hit:
    """One reported result, in the engine's order; URLs and title as the engine sent them."""

    page_url: str | None
    image_url: str | None
    crawl_date: str | None  # RFC 3339 UTC (TinEye only)
    title: str | None  # untrusted, HTML stripped (Vision only)


class KeyRefusedError(UnavailableError):
    """The engine refused the API key (HTTP 401 or 403): exit 3."""


class EngineError(UnavailableError):
    """The engine answered with an error or a body that is not its documented format: exit 3."""
