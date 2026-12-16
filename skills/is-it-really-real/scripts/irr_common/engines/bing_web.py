"""Bing Visual Search in a local browser (`browsersearch.py --engine bing`, ADR-0019 as amended
in M3-17).

Reads the tiles of the default "Overview" view after the upload: each names the page
(`purl`), its title (`t`) and the picture's own address (`mediaurl=` inside the tile's Bing
link). Page order is the grid's reading order, top to bottom and then left to right, from each
tile container's position (`div.iacfmit`, `top:<px>` and `left:<%>`): the HTML lists the grid
column by column, so its own order would keep whole columns and drop the upper rows. These
are visual matches, so similar pictures are among them; `match.py` decides which are copies.
"Pages with this image" is not read: it shows a verification page to an automated
browser, and after one is solved Bing shows a text search instead (M3-17 findings).

The state is read from the page's structure, never from its wording, so it holds in any
interface language:

- `blocked`: Bing's verification page (`<div class="captcha">`);
- `results`: the visual-search tab bar (`div.vs_tab`) and at least one readable tile;
- never `no_results`: every upload in M3-17, random noise included, got visual matches, so
  Bing's markup for none is unknown; a tab bar without tiles (also a page still loading) is
  `unknown`, which ends `parse_failed` rather than claiming that nothing was found;
- `text_search` (M8-08): the tab bar and tiles, none of them readable, where no tile names a
  page (`purl`) or a picture (`mediaurl`) and every tile leads to Bing's own `/images/search`
  (its `m` data's `url`, or its `href`, directly or through a `/ck/a` redirect whose `u` is
  `a1` and the address in base64url). Bing sometimes answers an upload so: images for a text
  query of its own label for the picture, not visual matches (the M8-06 pilot, 14 of 35 calls;
  likely the headless variant of B-146, now seen with a window too). Its tiles are never read:
  they name no source page, and pictures for a label are not copies of this one. It says
  nothing about the picture; `browsersearch.py` searches again in a new profile;
- `consent`: Bing's cookie banner (`#bnp_container`) on a page that is none of the above;
- anything else `unknown`: among them the text search Bing shows after a verification page
  (it has no tab bar), and the Images home page (its tiles have no tab bar).

Tile attributes are page data, parsed as JSON, never run.
"""

import base64
import binascii
import json
import re
from collections.abc import Mapping
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from irr_common.engines import Hit
from irr_common.engines.web_common import Element, collect, keep, resolve

PARSER = "bing-web/2"  # 2: the text_search state (M8-08)
UPLOAD_URL = "https://www.bing.com/visualsearch?setlang=en"
BASE_URL = "https://www.bing.com/"
FILE_INPUT = "input[type=file]"
OWN_DOMAINS = frozenset({"bing.com", "bing.net", "microsoft.com", "msn.com"})
CONSENT_LABELS: tuple[str, ...] = ("Reject", "Reject all")

PageState = Literal["results", "no_results", "blocked", "consent", "text_search", "unknown"]

TILE_CLASS = "iacf_imglnk"
CELL_CLASS = "iacfmit"
TOP = re.compile(r"top:\s*(\d+(?:\.\d+)?)px")
LEFT = re.compile(r"left:\s*(\d+(?:\.\d+)?)%")
TAB_CLASS = "vs_tab"
BING_HOSTS = frozenset({"bing.com", "www.bing.com"})
SEARCH_PATH = "/images/search"
REDIRECT_PATH = "/ck/a"


def _classes(attrs: Mapping[str, str]) -> set[str]:
    return set(attrs.get("class", "").split())


def _interesting(tag: str, attrs: Mapping[str, str]) -> bool:
    classes = _classes(attrs)
    return (
        (tag == "a" and TILE_CLASS in classes and "m" in attrs)
        or (tag == "div" and CELL_CLASS in classes)
        or (tag == "div" and bool(classes & {TAB_CLASS, "captcha"}))
        or attrs.get("id") == "bnp_container"
    )


def _tile_hit(element: Element) -> Hit | None:
    """The hit a tile names, or None when its data is not the expected JSON object."""
    try:
        data = json.loads(element.attrs["m"])
    except (ValueError, RecursionError):  # not JSON, or nested too deeply to decode
        return None
    if not isinstance(data, dict):
        return None
    page = data.get("purl")
    if not isinstance(page, str) or not page.strip():
        return None
    image = None
    link = data.get("url")
    if isinstance(link, str):
        values = parse_qs(urlsplit(resolve(BASE_URL, link)).query).get("mediaurl", [])
        image = values[0] if values else None
    title = data.get("t")
    return Hit(
        page_url=resolve(BASE_URL, page),
        image_url=resolve(BASE_URL, image) if image else None,
        crawl_date=None,
        title=title if isinstance(title, str) else None,
    )


def _decoded_target(encoded: str) -> str | None:
    """A `/ck/a` redirect's `u` value (`a1` and base64url) decoded, else None."""
    if not encoded.startswith("a1"):
        return None
    data = encoded[2:]
    try:
        return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None


def _image_search_target(link: str) -> dict[str, list[str]] | None:
    """The query of Bing's own `/images/search` that `link` leads to, directly or through one
    `/ck/a` redirect (see the module docstring); None when it leads anywhere else."""
    for _ in range(2):
        try:
            parts = urlsplit(resolve(BASE_URL, link))
        except ValueError:
            return None
        if (parts.hostname or "").lower() not in BING_HOSTS:
            return None
        query = parse_qs(parts.query)
        if parts.path == SEARCH_PATH:
            return query
        if parts.path != REDIRECT_PATH:
            return None
        target = _decoded_target(query.get("u", [""])[0])
        if target is None:
            return None
        link = target
    return None


def _text_search_tile(element: Element) -> bool:
    """Whether a tile is one of the text-search answer's: its data names no page (`purl`), its
    data's `url` or its `href` leads to Bing's own image search, and none of its links names
    a picture (`mediaurl`): a tile that names a picture belongs to some other page, which stays
    `unknown` rather than being uploaded to again."""
    try:
        data = json.loads(element.attrs["m"])
    except (ValueError, RecursionError):
        return False
    if not isinstance(data, dict) or "purl" in data:
        return False
    links = [link for link in (data.get("url"), element.attrs.get("href")) if isinstance(link, str)]
    if any("mediaurl" in link.casefold() for link in links):
        return False
    targets = [_image_search_target(link) for link in links]
    if any(target is not None and "mediaurl" in target for target in targets):
        return False
    return any(target is not None for target in targets)


def _position(cell: Element | None) -> tuple[float, float]:
    """A grid cell's (top, left), or (inf, inf) when it has none (kept after placed tiles)."""
    style = cell.attrs.get("style", "") if cell is not None else ""
    top, left = TOP.search(style), LEFT.search(style)
    if top is None or left is None:
        return (float("inf"), float("inf"))
    return (float(top.group(1)), float(left.group(1)))


def _tiles(elements: list[Element]) -> list[Hit]:
    """The tiles' hits in reading order (see the module docstring); ties keep HTML order."""
    cell_of: dict[int, Element] = {}
    for element in elements:
        if element.tag == "div" and CELL_CLASS in _classes(element.attrs):
            for child in element.children:
                cell_of[id(child)] = element
    placed: list[tuple[tuple[float, float], int, Hit]] = []
    for index, element in enumerate(elements):
        if element.tag == "a" and TILE_CLASS in _classes(element.attrs):
            hit = _tile_hit(element)
            if hit is not None:
                placed.append((_position(cell_of.get(id(element))), index, hit))
    return [hit for _, _, hit in sorted(placed, key=lambda item: (item[0], item[1]))]


def page_state(html: str) -> PageState:
    """The state of a Bing page from its structure alone (see the module docstring)."""
    elements = collect(html, _interesting)
    classes = set().union(*(_classes(e.attrs) for e in elements)) if elements else set()
    if "captcha" in classes:
        return "blocked"
    if TAB_CLASS in classes:
        if _tiles(elements):
            return "results"
        tiles = [e for e in elements if e.tag == "a" and TILE_CLASS in _classes(e.attrs)]
        if tiles and all(_text_search_tile(tile) for tile in tiles):
            return "text_search"
        return "unknown"
    if any(e.attrs.get("id") == "bnp_container" for e in elements):
        return "consent"
    return "unknown"


def parse(html: str, limit: int) -> list[Hit]:
    """Hits from the tiles of a Bing visual-search page, in page order: page URL, the picture's
    own address where the tile names one off Bing's domains, and title (`web_common.keep`)."""
    if page_state(html) != "results":
        return []
    return keep(_tiles(collect(html, _interesting)), OWN_DOMAINS, limit)
