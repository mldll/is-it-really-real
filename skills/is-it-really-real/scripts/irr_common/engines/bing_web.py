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
- `consent`: Bing's cookie banner (`#bnp_container`) on a page that is neither of the above;
- anything else `unknown`: among them the text search Bing shows after a verification page,
  and the Images home page (its tiles have no tab bar).

Tile attributes are page data, parsed as JSON, never run.
"""

import json
import re
from collections.abc import Mapping
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from irr_common.engines import Hit
from irr_common.engines.web_common import Element, collect, keep, resolve

PARSER = "bing-web/1"
UPLOAD_URL = "https://www.bing.com/visualsearch?setlang=en"
BASE_URL = "https://www.bing.com/"
FILE_INPUT = "input[type=file]"
OWN_DOMAINS = frozenset({"bing.com", "bing.net", "microsoft.com", "msn.com"})
CONSENT_LABELS: tuple[str, ...] = ("Reject", "Reject all")

PageState = Literal["results", "no_results", "blocked", "consent", "unknown"]

TILE_CLASS = "iacf_imglnk"
CELL_CLASS = "iacfmit"
TOP = re.compile(r"top:\s*(\d+(?:\.\d+)?)px")
LEFT = re.compile(r"left:\s*(\d+(?:\.\d+)?)%")
TAB_CLASS = "vs_tab"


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
        return "results" if _tiles(elements) else "unknown"
    if any(e.attrs.get("id") == "bnp_container" for e in elements):
        return "consent"
    return "unknown"


def parse(html: str, limit: int) -> list[Hit]:
    """Hits from the tiles of a Bing visual-search page, in page order: page URL, the picture's
    own address where the tile names one off Bing's domains, and title (`web_common.keep`)."""
    if page_state(html) != "results":
        return []
    return keep(_tiles(collect(html, _interesting)), OWN_DOMAINS, limit)
