# Recorded result pages (browser mode)

Trimmed result pages of Bing Visual Search and Google Lens for the parsers in
`skills/is-it-really-real/scripts/irr_common/engines/bing_web.py` and `lens_web.py` (M3-17,
ADR-0019 as amended). Tests: `tests/test_revsearch_web_parsers.py`.

## Pictures searched

Both are NASA photographs in the public domain (NASA media usage guidelines:
<https://www.nasa.gov/nasa-brand-center/images-and-media/>):

| Picture | Page | Notes |
|---|---|---|
| `blue-marble` | <https://images.nasa.gov/details/as17-148-22727> (AS17-148-22727, "The Blue Marble", 1972) | widely republished |
| `iss035e014466` | <https://images.nasa.gov/details/iss035e014466> (Expedition 35 Earth observation, 2013) | rarely republished |

The `~medium.jpg` rendition of each was the subject. Neither picture is committed.

## Files

All pages were recorded on 2026-11-04 (UTC) on Windows 11 with Google Chrome 156.0.8078.80 (Playwright
1.64.0, visible window), for parsers `bing-web/1` and `lens-web/1`. The result pages were saved
by `browsersearch.py --allow-upload` itself. The Bing verification page and the page after it
were saved the same day by an exploration script driving the same browser through
Playwright, because `browsersearch.py` reaches neither (it does not open "Pages with this
image"). The Google verification and consent pages are synthetic (in the test file): the
recorded verification page shows the machine's IP address, and no consent page appeared.

| File | State | What it is |
|---|---|---|
| `bing/results-blue-marble.html` | `results` | Bing Overview after uploading `blue-marble` |
| `bing/results-iss035e014466.html` | `results` | Bing Overview after uploading `iss035e014466` |
| `bing/blocked-challenge.html` | `blocked` | the verification page after clicking "Pages with this image" (`blue-marble`) |
| `bing/unknown-text-search-after-challenge.html` | `unknown` | the text search Bing showed once that verification was solved (`blue-marble`); it has no visual-search tab bar |
| `bing/text-search.html` | `text_search` | **synthetic** (M8-08): Bing's answer to an upload with images for a text query of its own label (see below) |
| `google-lens/results-blue-marble.html` | `results` | Lens "All" view after uploading `blue-marble` |
| `google-lens/results-iss035e014466.html` | `results` | Lens "All" view after uploading `iss035e014466` |

`bing/text-search.html` is written by hand, not recorded: it has the structure of the pages the
maintainer's pilot of the open mode saved on Windows on 2026-12-16 (14 of 35 Bing calls), which
stay private. It has the tab bar and eight tiles whose `m` data holds `istk`, `k`, `ns` and a
`url` to Bing's own `/images/search?q=...&id=...`, with no `purl`, no `t` and no `mediaurl`;
every label, key and address is invented. The live tiles also carry an `href` through Bing's
`/ck/a` redirect, which this folder's hygiene check forbids, so those are built in the test
file. Parser `bing-web/2` reads it as `text_search`.

No engine showed a page without matches: a picture of random noise got visual matches on both,
so there is no `no_results` fixture and the parsers never answer `no_results`.

## Trimming

Each page was trimmed with

```bash
uv run python scripts/dev/trim_result_page.py ENGINE SAVED.html tests/fixtures/browser/ENGINE/NAME.html
```

which rebuilds the page with only the elements, attributes and visible text the parsers read
(no scripts, styles, links, images, inline event handlers, session or tracking parameters),
drops Google's footer (it names the network's location from its IP address) and Bing's Rewards
counter, and writes nothing unless the trimmed page gives the same state and hits as the saved
one and stays within 200 KiB. Bing tiles keep their title, site, page and picture address, and their grid cells keep
the position style that gives the reading order.

The only script element left is the Lens results block,
`<script type="application/json" id="irr-lens-results">`: for each tile shown, the fields the
parser reads (`[0, tile id, thumbnail, picture, {"2003": [null, null, page, title]}]`), taken
from the data the live page embeds in a script. The parser reads it as JSON text, never runs it.

## Recording again

When a parser stops reading a live page (`parse_failed`), record new pages as `docs/TESTING.md`
("Browser mode") describes, trim them with the command above, update the expected lists in the
test file from the new screenshots, and bump the parser version.
