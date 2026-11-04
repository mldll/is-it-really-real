"""Google Lens in a local browser (`browsersearch.py --engine google-lens`, ADR-0019 as amended
in M3-17).

Reads the tiles of the default "All" view after the upload, in page order. These include
visually similar pictures; `match.py` decides which are copies. "Exact matches" is not read: its
results link only to `google.com/goto?url=<token>`, a path Google's robots.txt disallows, and
name no page (M3-17 findings). The grid's tiles link through `/goto` too, so a tile's page and
picture come from its data entry, never from its link:

- a tile is an element whose id is `e-<tile id>` (the grid), or one with a `data-im` attribute
  (the overview carousel);
- its entry is a JSON array `[0, "<tile id>", [thumbnail, w, h], [picture, w, h], ...,
  {"2003": [null, _, page URL, title, ...]}]`, found in the tile's `data-im` attribute or in the
  results data the page embeds in a script block. The entry is decoded as JSON text, never run;
  a tile without a readable entry is skipped.

The upload goes to the Lens dialog's own input (`FILE_INPUT`): the page's first
`input[type=file]` belongs to the search box and opens no Lens search.

The state is read from the page's structure, never from its wording, so it holds in any
interface language:

- `blocked`: Google's "unusual traffic" page (`form#captcha-form` or a `g-recaptcha` box);
- `consent`: Google's consent page (a form posting to `consent.google.com`);
- `results`: at least one tile with a readable entry;
- never `no_results`: every upload in M3-17, random noise included, got visual matches, so
  Google's markup for none is unknown; a page whose tiles are not drawn yet is `unknown`, so the
  flow keeps waiting, and a page that never shows tiles ends `parse_failed` rather than
  claiming that nothing was found;
- anything else `unknown`.
"""

import json
import re
from collections.abc import Mapping
from typing import Any, Literal

from irr_common.engines import Hit
from irr_common.engines.web_common import Element, collect, keep, resolve

PARSER = "lens-web/1"
# The Lens dialog over Google's home page, in English: `lens.google.com` redirects here but
# drops `hl` (M3-17).
UPLOAD_URL = "https://www.google.com/?olud&hl=en"
BASE_URL = "https://www.google.com/"
FILE_INPUT = "input[type=file][name=encoded_image]"
OWN_DOMAINS = frozenset({"google.com", "gstatic.com", "googleusercontent.com"})
CONSENT_LABELS: tuple[str, ...] = ("Reject all",)

PageState = Literal["results", "no_results", "blocked", "consent", "unknown"]

PAGE_KEY = "2003"  # the entry's object holding [_, _, page URL, title, ...]
TILE_ID = re.compile(r"e-([A-Za-z0-9_-]{8,32})")
ENTRY_START = re.compile(r'\[0,"([A-Za-z0-9_-]{8,32})",\[')
_DECODER = json.JSONDecoder()


def _classes(attrs: Mapping[str, str]) -> set[str]:
    return set(attrs.get("class", "").split())


def _interesting(tag: str, attrs: Mapping[str, str]) -> bool:
    return (
        "data-im" in attrs
        or TILE_ID.fullmatch(attrs.get("id", "")) is not None
        or (tag == "form" and attrs.get("id") == "captcha-form")
        or (tag == "div" and "g-recaptcha" in _classes(attrs))
        or (tag == "form" and attrs.get("action", "").startswith("https://consent.google."))
    )


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) and value.strip() else None


def _entry_hit(data: Any) -> Hit | None:
    """The hit an entry names, or None when it is not the expected array or names no page."""
    if not isinstance(data, list):
        return None
    image = None
    if len(data) > 3 and isinstance(data[3], list) and data[3]:
        image = _text(data[3][0])
    entry = next((d[PAGE_KEY] for d in data if isinstance(d, dict) and PAGE_KEY in d), None)
    if not isinstance(entry, list) or len(entry) < 3:
        return None
    page = _text(entry[2])
    if page is None:
        return None
    return Hit(
        page_url=resolve(BASE_URL, page),
        image_url=resolve(BASE_URL, image) if image else None,
        crawl_date=None,
        title=_text(entry[3]) if len(entry) > 3 else None,
    )


def _embedded_entries(html: str) -> dict[str, Any]:
    """Tile id -> entry, for every entry array in the page's text (script blocks included),
    decoded as JSON data; the first readable entry per id wins."""
    entries: dict[str, Any] = {}
    for match in ENTRY_START.finditer(html):
        if match.group(1) in entries:
            continue
        try:
            value, _ = _DECODER.raw_decode(html, match.start())
        except (ValueError, RecursionError):  # not JSON, or nested too deeply to decode
            continue
        entries[match.group(1)] = value
    return entries


def _tiles(html: str, elements: list[Element]) -> list[Hit]:
    embedded: dict[str, Any] | None = None
    hits: list[Hit] = []
    seen: set[str] = set()
    for element in elements:
        data: Any = None
        tile = TILE_ID.fullmatch(element.attrs.get("id", ""))
        if "data-im" in element.attrs:
            try:
                data = json.loads(element.attrs["data-im"])
            except (ValueError, RecursionError):
                continue
            tile_id = data[1] if isinstance(data, list) and len(data) > 1 else None
        elif tile is not None:
            tile_id = tile.group(1)
            if embedded is None:
                embedded = _embedded_entries(html)
            data = embedded.get(tile_id)
        else:
            continue
        if not isinstance(tile_id, str) or tile_id in seen:
            continue
        hit = _entry_hit(data)
        if hit is not None:
            seen.add(tile_id)
            hits.append(hit)
    return hits


def page_state(html: str) -> PageState:
    """The state of a Google page from its structure alone (see the module docstring)."""
    elements = collect(html, _interesting)
    if any(
        e.attrs.get("id") == "captcha-form" or "g-recaptcha" in _classes(e.attrs) for e in elements
    ):
        return "blocked"
    if any(e.tag == "form" and "action" in e.attrs for e in elements):
        return "consent"
    return "results" if _tiles(html, elements) else "unknown"


def parse(html: str, limit: int) -> list[Hit]:
    """Hits from the tiles of a Lens results page, in page order: page URL, the picture's own
    address where it lies off Google's domains, and title (`web_common.keep`)."""
    if page_state(html) != "results":
        return []
    return keep(_tiles(html, collect(html, _interesting)), OWN_DOMAINS, limit)
