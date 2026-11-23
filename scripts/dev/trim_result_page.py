"""Trim a saved Bing or Google Lens result page into a committable test fixture (M3-17).

Usage:
    uv run python scripts/dev/trim_result_page.py ENGINE IN.html OUT.html
    (ENGINE: bing or google-lens)

The page is rebuilt from its elements, keeping only what the parsers
(`irr_common/engines/bing_web.py`, `lens_web.py`) read and the visible text:

- dropped with all they contain: `<footer>` and the containers in `DROP_IDS`: Google's footer
  names the network's location ("From your IP address"), Bing's `#id_h` the Microsoft Rewards
  counter (Bing's `<header>` is kept: its verification box sits inside it);
- kept: the `style` of Bing's grid cells (`div.iacfmit`), which gives the tiles' order;
- removed: `<script>`, `<style>`, `<svg>`, `<noscript>`, `<template>`, comments, `<link>` and
  `<meta>` elements, and every attribute outside `KEEP_ATTRS`; with them go inline event
  handlers (`on*=`), links and their tracking and session parameters (Bing `/ck/a`, Google
  `/goto` and `/url`), `data:` thumbnails and styles;
- Bing: each tile's `m` JSON keeps only its title (`t`), site (`dm`), page (`purl`) and a link
  reduced to its `mediaurl` parameter;
- Google Lens: the results data the page embeds in a script is replaced by one
  `<script type="application/json" id="irr-lens-results">` block holding, for each tile shown,
  only the fields the parser reads (`[0, id, thumbnail, picture, {"2003": [null, null, page,
  title]}]`).

The output is checked against the parser: the same state and the same hits as the input, in
the same order; the script exits 1 (and writes nothing) when they differ, or when the result
is above 200 KiB.
"""

import json
import sys
from html import escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills/is-it-really-real/scripts"))

from irr_common.engines import bing_web, lens_web
from irr_common.result_page import DROP_IDS
from irr_common.result_page import DROP_TAGS as FOOTER_TAGS

MAX_BYTES = 200 * 1024
DROP_WITH_CONTENT = frozenset({"script", "style", "svg", "noscript", "template", "head"})
DROP_TAGS = frozenset({"link", "meta", "img", "input", "iframe", "source", "picture"})
VOID = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
                  "source", "track", "wbr"})  # fmt: skip
KEEP_ATTRS = frozenset({"id", "class", "role", "m", "data-im", "data-sv-cpt", "aria-current",
                        "action", "method", "name", "lang"})  # fmt: skip
# The same containers browsersearch.py drops when it saves a page (irr_common/result_page.py).
DROP_CONTAINERS = FOOTER_TAGS
ADAPTERS = {"bing": bing_web, "google-lens": lens_web}
RESULTS_BLOCK_ID = "irr-lens-results"


def _bing_tile(value: str) -> str:
    """A Bing tile's `m` JSON reduced to the fields the parser reads."""
    data = json.loads(value)
    link = data.get("url", "")
    media = parse_qs(urlsplit(link).query).get("mediaurl", [])
    reduced = {key: data[key] for key in ("t", "dm", "purl") if key in data}
    if media:
        reduced["url"] = "/images/search?" + urlencode({"view": "detailV2", "mediaurl": media[0]})
    return json.dumps(reduced, ensure_ascii=False, sort_keys=True)


def _lens_entry(entry: Any) -> Any:
    """A Lens results entry reduced to the fields the parser reads."""
    page = next(
        d[lens_web.PAGE_KEY] for d in entry if isinstance(d, dict) and lens_web.PAGE_KEY in d
    )
    thumbnail = entry[2] if len(entry) > 2 else None
    picture = entry[3] if len(entry) > 3 else None
    return [0, entry[1], thumbnail, picture, {lens_web.PAGE_KEY: [None, None, page[2], page[3]]}]


class Trimmer(HTMLParser):
    def __init__(self, engine: str) -> None:
        super().__init__(convert_charrefs=True)
        self.engine = engine
        self.out: list[str] = []
        self.skip = 0
        self.dropping = 0  # depth inside a dropped header or footer
        self.tile_ids: list[str] = []

    def _attrs(self, tag: str, attrs: list[tuple[str, str | None]]) -> str:
        kept = []
        for name, value in attrs:
            if value is None:
                continue
            if (
                name == "style"
                and self.engine == "bing"
                and "iacfmit" in (dict(attrs).get("class") or "").split()
            ):
                kept.append(f' style="{escape(value, quote=True)}"')
                continue
            if name not in KEEP_ATTRS:
                continue
            if name == "m" and self.engine == "bing":
                if "purl" not in value:
                    continue
                value = _bing_tile(value)
            if name == "data-im":
                value = json.dumps(
                    _lens_entry(json.loads(value)), ensure_ascii=False, separators=(",", ":")
                )
            if name == "id":
                match = lens_web.TILE_ID.fullmatch(value)
                if match:
                    self.tile_ids.append(match.group(1))
                elif tag not in ("form", "div"):
                    continue
            kept.append(f' {name}="{escape(value, quote=True)}"')
        return "".join(kept)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.dropping:
            if tag not in VOID:
                self.dropping += 1
            return
        if (tag in DROP_CONTAINERS or dict(attrs).get("id") in DROP_IDS) and tag not in VOID:
            self.dropping = 1
            return
        if tag in DROP_WITH_CONTENT and tag not in VOID:
            self.skip += 1
            return
        if self.skip or tag in DROP_TAGS:
            return
        self.out.append(f"<{tag}{self._attrs(tag, attrs)}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.dropping or self.skip or tag in DROP_TAGS or tag in DROP_WITH_CONTENT:
            return
        self.out.append(f"<{tag}{self._attrs(tag, attrs)}>")

    def handle_endtag(self, tag: str) -> None:
        if self.dropping:
            if tag not in VOID:
                self.dropping -= 1
            return
        if tag in DROP_WITH_CONTENT and tag not in VOID:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag in DROP_TAGS or tag in VOID:
            return
        self.out.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if not self.skip and not self.dropping and data.strip():
            self.out.append(escape(" ".join(data.split()), quote=False))


def trim(engine: str, html: str) -> str:
    trimmer = Trimmer(engine)
    trimmer.feed(html)
    trimmer.close()
    body = "".join(trimmer.out)
    if engine == "google-lens":
        embedded = lens_web._embedded_entries(html)
        block = {
            tile: _lens_entry(embedded[tile])
            for tile in dict.fromkeys(trimmer.tile_ids)
            if tile in embedded and lens_web._entry_hit(embedded[tile]) is not None
        }
        if block:
            data = json.dumps(block, ensure_ascii=False, separators=(",", ":")).replace(
                "</", "<\\/"
            )
            body += f'<script type="application/json" id="{RESULTS_BLOCK_ID}">{data}</script>'
    return f'<!doctype html>\n<html lang="en"><body>{body}</body></html>\n'


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] not in ADAPTERS:
        print(__doc__, file=sys.stderr)
        return 2
    engine, source, target = argv[0], Path(argv[1]), Path(argv[2])
    html = source.read_text(encoding="utf-8")
    trimmed = trim(engine, html)
    adapter = ADAPTERS[engine]
    before, after = adapter.parse(html, 25), adapter.parse(trimmed, 25)
    size = len(trimmed.encode("utf-8"))
    print(f"{target}: {size} bytes, state {adapter.page_state(trimmed)}, {len(after)} hits")
    if before != after or adapter.page_state(html) != adapter.page_state(trimmed):
        print("error: the trimmed page parses differently from the original", file=sys.stderr)
        return 1
    if size > MAX_BYTES:
        print(f"error: above {MAX_BYTES} bytes", file=sys.stderr)
        return 1
    target.write_text(trimmed, encoding="utf-8", newline="\n")  # only a page that passed
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
