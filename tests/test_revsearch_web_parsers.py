"""Tests for the Bing and Google Lens result-page parsers (task M3-17, ADR-0019 as amended).

Offline tests read the trimmed recorded pages in `tests/fixtures/browser/` (listed in its
README) and small synthetic pages for edge cases. The expected first results of each recorded
page were written from the page's screenshot, read by hand, not from the parser's output. The
`live` tests at the end run one real search per engine on the maintainer's machine.
"""

import base64
import json
import re
import shutil
from pathlib import Path
from typing import Any, get_args

import board
import browsersearch
import httpx
import pytest
from irr_common.cli import ExitCode, run_main
from irr_common.engines import bing_web, lens_web, web_common
from irr_common.rundir import RunDir

from tests.conftest import REPO_ROOT
from tests.fixtures.make_fixtures import MediaFixtures

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "browser"
ADAPTERS = {"bing": bing_web, "google-lens": lens_web}
RESULT_PAGES = sorted(FIXTURES.glob("*/results-*.html"))
ALL_PAGES = sorted(FIXTURES.glob("*/*.html"))
MAX_FIXTURE_BYTES = 200 * 1024
NAMED_BLOCK = '<script type="application/json" id="irr-lens-results">'

# (page URL, image URL) of the first results, in the order the screenshot shows them.
EXPECTED: dict[str, list[tuple[str, str | None]]] = {
    "bing/results-blue-marble.html": [
        ("https://www.ibtimes.com/what-ice-age-fossils-can-teach-us-about-climate-change-today-2552241",
         "https://d.ibtimes.com/en/full/2552232/earth-space.jpg"),
        ("https://observer.com/2024/11/nasa-microsoft-earth-data-ai/",
         "https://observer.com/wp-content/uploads/sites/2/2024/11/atlanticstorms_epc_20241006_lrg.jpg?quality=80&w=970"),
        ("https://www.pinterest.com/pin/586593920190252636/",
         "https://i.pinimg.com/736x/15/23/90/15239059951151815fc496b818db75a6.jpg"),
        ("https://wallpaperaccess.com/earth-space-hd",
         "https://wallpaperaccess.com/full/186464.jpg"),
        ("https://free-calendars-printable.com/print/real-image-of-earth-from-space/",
         "https://jooinn.com/images/earth-from-space-13.jpg"),
        ("https://utpaqp.edu.pe/post/photo-of-earth-from-space/",
         "https://png.pngtree.com/background/20230611/original/pngtree-nasa-s-spacecraft-shows-the-earth-as-seen-from-space-picture-image_3166301.jpg"),
    ],
    "bing/results-iss035e014466.html": [
        ("https://www.flickr.com/photos/nasa2explore/53197002395/",
         "https://live.staticflickr.com/65535/53197002395_3a61b23da5_b.jpg"),
        ("https://www.pinterest.com/pin/infinity-imagined--406520303834066927/",
         "https://i.pinimg.com/736x/c8/fd/30/c8fd300f088ac9ba572f3b6455f74d59.jpg"),
        ("https://www.pinterest.com/pin/reid-wiseman-on-twitter--318840848592860183/",
         "https://i.pinimg.com/736x/82/93/14/82931464cbd064c71854a1cd04a80836.jpg"),
        ("https://www.pinterest.com/pin/out-of-this-world--169588742191169602/",
         "https://i.pinimg.com/736x/96/73/32/9673328d2820d85691380a20ef1ce17b.jpg"),
        ("https://www.ebay.com/itm/362400999467",
         "https://i.ebayimg.com/images/g/ku4AAOSwAx9cUF2N/s-l400.jpg"),
        ("https://weathersats.com/methodology-of-tropical-cyclone-tc-observation-from-the-international-space-station-iss/",
         "https://weathersats.com/wp-content/uploads/2022/03/Hurricane-Space.jpg"),
    ],
    "google-lens/results-blue-marble.html": [
        ("https://en.wikipedia.org/wiki/The_Blue_Marble",
         "https://thumb.wikimedia.org/wikipedia/commons/thumb/7/70/The_Blue_Marble%2C_AS17-148-22727.jpg/1280px-The_Blue_Marble%2C_AS17-148-22727.jpg?utm_source=en.wikipedia.org&utm_campaign=index&utm_content=thumbnail"),
        ("https://www.nasa.gov/image-article/apollo-17-astronauts-capture-iconic-blue-marble-50-years-ago/",
         "https://www.nasa.gov/wp-content/uploads/2023/03/apollo_17_blue_marble_photo_dec_7_1972_as17-148-22727.jpg"),
        ("https://science.nasa.gov/earth/earth-observatory/the-blue-marble-from-apollo-17-1133/",
         "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/1000/1133/AS17-148-22727_lrg.jpg"),
        ("https://svs.gsfc.nasa.gov/30613/",
         "https://svs.gsfc.nasa.gov/vis/a030000/a030600/a030613/blue_marble_apollo_17_19721207.png"),
    ],
    "google-lens/results-iss035e014466.html": [
        # Its picture is on blogger.googleusercontent.com, one of Google's domains: page-only.
        ("https://www.friendsofnasa.org/2023/09/tropical-storm-jova-in-pacific-ocean.html", None),
        ("https://www.earthdata.nasa.gov/data/projects/camex-1",
         "https://earthdata.nasa.gov/s3fs-public/2024-11/camex-project-hero-1.jpg?VersionId=LPDbM.mAP8NyuJ5qv298YnB9BPFj6k_F"),
        ("https://www.space.com/37948-hurricane-harvey-astronaut-satellite-photos.html",
         "https://cdn.mos.cms.futurecdn.net/6U8mcjVnxohRAQTuTvonf9.jpeg"),
        ("https://www.nasa.gov/image-article/station-crew-sees-typhoon-from-space/",
         "https://www.nasa.gov/wp-content/uploads/2023/03/iss063e012660.jpg"),
    ],
}  # fmt: skip


def rel(path: Path) -> str:
    return path.relative_to(FIXTURES).as_posix()


def adapter_of(path: Path) -> Any:
    return ADAPTERS[path.parent.name]


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


# --- AC1: parsing the recorded result pages --------------------------------------------------


def test_every_recorded_result_page_has_an_expected_list() -> None:
    assert sorted(EXPECTED) == [rel(p) for p in RESULT_PAGES]
    assert {p.parent.name for p in RESULT_PAGES} == set(ADAPTERS)


@pytest.mark.parametrize("path", RESULT_PAGES, ids=rel)
def test_a_recorded_result_page_is_results_and_parses_in_page_order(path: Path) -> None:
    adapter = adapter_of(path)
    html = read(path)
    assert adapter.page_state(html) == "results"
    hits = adapter.parse(html, 25)
    expected = EXPECTED[rel(path)]
    assert [(h.page_url, h.image_url) for h in hits[: len(expected)]] == expected
    assert len(hits) == 25  # each page shows more than 25 tiles
    assert all(h.title for h in hits)


@pytest.mark.parametrize("path", RESULT_PAGES, ids=rel)
def test_recorded_hits_are_clean_unique_and_off_the_engine(path: Path) -> None:
    adapter = adapter_of(path)
    hits = adapter.parse(read(path), 25)
    pairs = [(h.page_url, h.image_url) for h in hits]
    assert len(pairs) == len(set(pairs))
    for hit in hits:
        assert hit.page_url is not None
        assert hit.page_url.startswith(("https://", "http://"))
        assert web_common.unwrap_redirect(hit.page_url) == hit.page_url
        assert web_common._registrable(hit.page_url) not in adapter.OWN_DOMAINS
        if hit.image_url is not None:
            assert web_common._registrable(hit.image_url) not in adapter.OWN_DOMAINS
            assert not re.search(r"tse\d*\.mm\.bing\.net|encrypted-tbn\d*\.gstatic", hit.image_url)


def test_parse_keeps_at_most_limit_hits() -> None:
    path = FIXTURES / "bing" / "results-blue-marble.html"
    assert len(bing_web.parse(read(path), 3)) == 3


def test_bing_reads_the_grid_by_rows_not_by_html_order() -> None:
    """Bing's HTML lists the grid column by column; the parser follows the grid's rows."""
    cell = (
        '<div class="iacfmit" style="left:{left}%;top:{top}px;">'
        '<a class="iacf_imglnk" m="{m}">x</a></div>'
    )
    tiles = [(0, 0, "a"), (0, 252, "b"), (17, 0, "c"), (17, 252, "d")]  # column by column
    grid = "".join(
        cell.format(left=left, top=top, m=json.dumps({"purl": f"https://{n}.org/p", "t": n})
                    .replace('"', "&quot;"))
        for left, top, n in tiles
    )  # fmt: skip
    html = f'<div class="vs_tab">Overview</div>{grid}'
    assert [h.page_url for h in bing_web.parse(html, 25)] == [
        "https://a.org/p", "https://c.org/p", "https://b.org/p", "https://d.org/p",
    ]  # fmt: skip


def _bing_page(*tiles: dict[str, Any] | str) -> str:
    cells = "".join(
        '<a class="iacf_imglnk" m="'
        + (t if isinstance(t, str) else json.dumps(t)).replace("&", "&amp;").replace('"', "&quot;")
        + '">t</a>'
        for t in tiles
    )
    return f'<div class="vs_tab">Overview</div><div class="vs_tab">Visual Matches</div>{cells}'


def test_bing_tiles_without_a_page_or_with_broken_data_are_skipped() -> None:
    html = _bing_page(
        "{not json",
        ["a", "list"],  # type: ignore[arg-type]
        {"t": "no page"},
        {"purl": "  ", "t": "blank page"},
        {"purl": "https://kept.org/a", "t": "Kept",
         "url": "/images/search?mediaurl=https%3a%2f%2fimg.kept.org%2fa.jpg"},
    )  # fmt: skip
    hits = bing_web.parse(html, 25)
    assert [(h.page_url, h.image_url, h.title) for h in hits] == [
        ("https://kept.org/a", "https://img.kept.org/a.jpg", "Kept")
    ]


def test_bing_thumbnails_and_redirects_never_become_image_or_page_urls() -> None:
    target = "https://news.example.org/story"
    wrapped = "https://www.bing.com/ck/a?!&&p=1&u=a1" + "aHR0cHM6Ly9uZXdzLmV4YW1wbGUub3JnL3N0b3J5"
    html = _bing_page(
        {"purl": wrapped, "t": "Wrapped",
         "url": "/images/search?mediaurl=https%3a%2f%2ftse1.mm.bing.net%2fth%3fid%3d1"},
        {"purl": "https://www.bing.com/images/search?q=x", "t": "Bing's own page"},
    )  # fmt: skip
    hits = bing_web.parse(html, 25)
    assert [(h.page_url, h.image_url) for h in hits] == [(target, None)]


def _lens_entry(tile: str, page: str | None, image: str | None, title: str = "T") -> list[Any]:
    return [0, tile, ["https://encrypted-tbn0.gstatic.com/images?q=tbn:1", 225, 225],
            [image, 800, 600] if image else None, {"2003": [None, "x", page, title]}]  # fmt: skip


def _lens_page(tiles: list[str], block: dict[str, Any], data_im: list[Any] | None = None) -> str:
    cells = "".join(f'<div id="e-{t}" role="button" data-sv-cpt="4">t</div>' for t in tiles)
    carousel = ""
    if data_im is not None:
        attr = (
            json.dumps(data_im, separators=(",", ":")).replace("&", "&amp;").replace('"', "&quot;")
        )
        carousel = f'<span data-im="{attr}">c</span>'
    data = json.dumps(block, separators=(",", ":"))
    return f"<div>{carousel}{cells}</div><script>var d={data};</script>"


def test_lens_reads_tiles_in_page_order_from_the_embedded_data() -> None:
    block = {
        "k2": _lens_entry("tileBBBBBB", "https://b.org/p", "https://b.org/i.jpg", "B"),
        "k1": _lens_entry("tileAAAAAA", "https://a.org/p", "https://a.org/i.jpg", "A"),
        "k3": _lens_entry("tileNOTSHOWN", "https://hidden.org/p", None),
    }
    html = _lens_page(["tileAAAAAA", "tileBBBBBB"], block)
    hits = lens_web.parse(html, 25)
    assert [(h.page_url, h.image_url, h.title) for h in hits] == [
        ("https://a.org/p", "https://a.org/i.jpg", "A"),
        ("https://b.org/p", "https://b.org/i.jpg", "B"),
    ]


def test_lens_carousel_tiles_and_duplicates() -> None:
    carousel = _lens_entry("tileCCCCCC", "https://c.org/p", "https://c.org/i.jpg")
    block = {"k": _lens_entry("tileCCCCCC", "https://c.org/p", "https://c.org/i.jpg")}
    html = _lens_page(["tileCCCCCC"], block, data_im=carousel)
    assert [h.page_url for h in lens_web.parse(html, 25)] == ["https://c.org/p"]


def test_lens_tiles_without_a_readable_entry_are_skipped() -> None:
    block = {
        "k1": [0, "tileNOPAGE00", None, None, {"2003": [None, "x", None, "no page"]}],
        "k2": [0, "tileNOOBJECT", None, None],
        "k3": _lens_entry(
            "tileGOOGLE00", "https://ok.org/p", "https://lh3.googleusercontent.com/x"
        ),
    }
    html = _lens_page(["tileMISSING0", "tileNOPAGE00", "tileNOOBJECT", "tileGOOGLE00"], block)
    html = html.replace("</script>", '[0,"tileBROKEN00",[ not json</script>')
    hits = lens_web.parse(html, 25)
    assert [(h.page_url, h.image_url) for h in hits] == [("https://ok.org/p", None)]


def test_lens_goto_links_are_never_read() -> None:
    html = '<a href="/goto?url=CAESZAHr">Some page</a><a href="https://www.google.com/url?q=https://x.org">x</a>'
    assert lens_web.page_state(html) == "unknown"
    assert lens_web.parse(html, 25) == []


def test_the_picture_of_the_page_only_lens_hit_is_on_googles_domain() -> None:
    """The recorded page-only hit lost its picture address to ADR-0020 section 4, not to the
    parser: the page's data names one on googleusercontent.com (with spaces in its path)."""
    html = read(FIXTURES / "google-lens" / "results-iss035e014466.html")
    block = json.loads(html.split(NAMED_BLOCK, 1)[1].split("</script>", 1)[0])
    entry = next(e for e in block.values() if "friendsofnasa" in e[4]["2003"][2])
    assert " " in entry[3][0]
    assert web_common._registrable(entry[3][0].replace(" ", "%20")) == "googleusercontent.com"


def test_an_engine_hosted_picture_with_spaces_is_still_dropped() -> None:
    block = {
        "k": _lens_entry(
            "tileSPACES00", "https://p.org/a b", "https://lh3.googleusercontent.com/a b.jpg"
        )
    }
    hits = lens_web.parse(_lens_page(["tileSPACES00"], block), 25)
    assert [(h.page_url, h.image_url) for h in hits] == [("https://p.org/a%20b", None)]


# --- AC2: other states -----------------------------------------------------------------------


def test_recorded_bing_verification_page_is_blocked() -> None:
    assert bing_web.page_state(read(FIXTURES / "bing" / "blocked-challenge.html")) == "blocked"


def test_the_text_search_bing_shows_after_a_verification_page_is_unknown() -> None:
    html = read(FIXTURES / "bing" / "unknown-text-search-after-challenge.html")
    assert bing_web.page_state(html) == "unknown"
    assert bing_web.parse(html, 25) == []


# --- M8-08: Bing's text-search answer -------------------------------------------------------


TEXT_SEARCH = FIXTURES / "bing" / "text-search.html"
LABEL_SEARCH = "/images/search?q=invented+label&id=SYNTHETIC9"


def _redirect(target: str) -> str:
    """Bing's `/ck/a` redirect to `target` (`u` is `a1` and base64url, unpadded)."""
    encoded = base64.urlsafe_b64encode(target.encode("utf-8")).decode("ascii").rstrip("=")
    return f"https://www.bing.com/ck/a?!&&p=0&u=a1{encoded}"


def _tiles_page(*tiles: tuple[dict[str, Any] | str, str | None]) -> str:
    """A page with the tab bar and one tile per (`m` data, `href`)."""
    cells = "".join(
        '<a class="iacf_imglnk" m="'
        + (m if isinstance(m, str) else json.dumps(m)).replace("&", "&amp;").replace('"', "&quot;")
        + '"'
        + (f' href="{href.replace("&", "&amp;")}"' if href is not None else "")
        + ">t</a>"
        for m, href in tiles
    )
    return f'<div class="vs_tab">Overview</div><div class="vs_tab">Related</div>{cells}'


def test_m8_08_the_text_search_fixture_is_its_own_state_and_gives_no_hit() -> None:
    """AC1: the synthetic fixture (tiles with `istk`, `k`, `ns` and `url` only) is
    `text_search`, and none of its tiles becomes a hit."""
    html = read(TEXT_SEARCH)
    assert html.count('class="iacf_imglnk"') == 8
    assert bing_web.page_state(html) == "text_search"
    assert bing_web.parse(html, 25) == []
    assert bing_web.PARSER == "bing-web/2"


KEYS = {"istk": "S1", "k": "1", "ns": "VisualSearch"}


@pytest.mark.parametrize(
    "tile",
    [
        ({**KEYS, "url": LABEL_SEARCH}, None),
        ({**KEYS, "url": "https://www.bing.com" + LABEL_SEARCH}, None),
        (KEYS, _redirect("https://www.bing.com" + LABEL_SEARCH)),
        (KEYS, _redirect(LABEL_SEARCH)),
        (KEYS, LABEL_SEARCH),
        ({**KEYS, "url": LABEL_SEARCH}, _redirect("https://www.bing.com" + LABEL_SEARCH)),
    ],
    ids=["m-url", "m-url-absolute", "href-redirect", "href-redirect-relative", "href-direct",
         "both"],
)  # fmt: skip
def test_m8_08_a_tile_counts_through_its_data_or_its_link(
    tile: tuple[dict[str, Any], str | None],
) -> None:
    """AC1: a tile leads to Bing's own image search through `m.url` or its `href`, directly or
    through a `/ck/a` redirect whose `u` decodes from `a1` and base64url."""
    html = _tiles_page(tile, tile)
    assert bing_web.page_state(html) == "text_search"
    assert bing_web.parse(html, 25) == []


@pytest.mark.parametrize(
    "tiles",
    [
        [(KEYS, _redirect("https://news.example.org/story"))],  # a redirect off Bing
        [({**KEYS, "url": "/images/search?view=detailV2&mediaurl=https%3a%2f%2fa.org%2fp.jpg"},
          None)],  # names a picture: not the text-search answer
        [({**KEYS, "url": "/images/search?view=detailV2&mediaurl=https%3a%2f%2fa.org%2fp.jpg"},
          LABEL_SEARCH)],  # one link names a picture, the other does not
        [(KEYS, _redirect("https://www.bing.com/images/search?mediaurl=https%3a%2f%2fa.org%2fp.jpg"))],
        [({**KEYS, "url": "/search?q=label"}, None)],  # Bing's web search, not its image search
        [({**KEYS, "url": "https://www.bing.com.example.net" + LABEL_SEARCH}, None)],
        [(KEYS, "https://www.bing.com/ck/a?!&&p=0&u=a1%%%")],  # undecodable
        [({**KEYS, "url": LABEL_SEARCH}, None), ("{not json", None)],  # one tile unknown
        [({**KEYS, "url": LABEL_SEARCH}, None), (KEYS, None)],  # one tile leads nowhere
        [],  # the tab bar and no tile (also a page still loading)
    ],
    ids=["redirect-off-bing", "names-a-picture", "a-link-names-a-picture",
         "redirect-names-a-picture", "web-search", "look-alike-host",
         "undecodable", "broken-tile", "tile-without-link", "no-tiles"],
)  # fmt: skip
def test_m8_08_other_tab_bar_pages_stay_unknown(
    tiles: list[tuple[dict[str, Any] | str, str | None]],
) -> None:
    """AC2: only a page whose every tile leads to Bing's own image search is `text_search`."""
    html = _tiles_page(*tiles)
    assert bing_web.page_state(html) == "unknown"
    assert bing_web.parse(html, 25) == []


def test_m8_08_one_readable_tile_makes_the_page_results() -> None:
    """AC2: a mix of `purl` tiles and text-search tiles is `results`, the `purl` tiles hits."""
    html = _tiles_page(
        ({**KEYS, "url": LABEL_SEARCH}, None),
        ({"purl": "https://kept.org/a", "t": "Kept",
          "url": "/images/search?mediaurl=https%3a%2f%2fimg.kept.org%2fa.jpg"}, None),
        (KEYS, _redirect(LABEL_SEARCH)),
    )  # fmt: skip
    assert bing_web.page_state(html) == "results"
    assert [(h.page_url, h.image_url) for h in bing_web.parse(html, 25)] == [
        ("https://kept.org/a", "https://img.kept.org/a.jpg")
    ]


def test_m8_08_the_text_search_after_a_verification_page_stays_unknown() -> None:
    """AC2: that page has no visual-search tab bar, so it is not this state."""
    html = read(FIXTURES / "bing" / "unknown-text-search-after-challenge.html")
    assert 'class="vs_tab"' not in html
    assert bing_web.page_state(html) == "unknown"


def test_m8_08_lens_has_no_text_search_state() -> None:
    """AC5."""
    assert "text_search" not in get_args(lens_web.PageState)
    assert "text_search" in get_args(bing_web.PageState)


GOOGLE_SORRY = """<html><body><div><form id="captcha-form" action="index" method="post">
<div class="g-recaptcha"></div></form><div>About this page</div></div></body></html>"""
GOOGLE_CONSENT = """<html><body><form action="https://consent.google.com/save" method="POST">
<button>Reject all</button><button>Accept all</button></form></body></html>"""
BING_CONSENT = """<html><body><div id="bnp_container"><button id="bnp_btn_reject">Reject</button>
</div><div>Images home</div></body></html>"""
UNRELATED = (
    "<html><body><h1>Example Domain</h1><a href='https://www.iana.org/'>More</a></body></html>"
)


@pytest.mark.parametrize(
    ("adapter", "html", "state"),
    [
        (lens_web, GOOGLE_SORRY, "blocked"),
        (lens_web, GOOGLE_CONSENT, "consent"),
        (bing_web, BING_CONSENT, "consent"),
        (bing_web, UNRELATED, "unknown"),
        (lens_web, UNRELATED, "unknown"),
        (bing_web, '<div class="vs_tab">Overview</div><div>loading</div>', "unknown"),
        (lens_web, '<div id="e-tileAAAAAA" role="button">tile drawn, no data yet</div>', "unknown"),
    ],
    ids=["lens-blocked", "lens-consent", "bing-consent", "bing-unrelated", "lens-unrelated",
         "bing-tabs-without-tiles", "lens-tiles-without-data"],
)  # fmt: skip
def test_other_page_states(adapter: Any, html: str, state: str) -> None:
    assert adapter.page_state(html) == state
    assert adapter.parse(html, 25) == []


def test_text_in_scripts_and_comments_decides_no_state() -> None:
    html = '<script>var s=\'<div class="captcha">\';</script><!-- <form id="captcha-form"> -->'
    assert bing_web.page_state(html) == "unknown"
    assert lens_web.page_state(html) == "unknown"


@pytest.mark.parametrize("adapter", [bing_web, lens_web], ids=["bing", "google-lens"])
def test_no_parser_ever_answers_no_results(adapter: Any) -> None:
    """No engine showed a page without matches in M3-17 (random noise got visual matches), so
    no markup is known for one; a page without tiles stays `unknown` (ends `parse_failed`)."""
    for path in ALL_PAGES:
        assert adapter.page_state(read(path)) != "no_results"


# --- AC3: replay with browsersearch.py --from-page -------------------------------------------


@pytest.fixture
def run_dir(tmp_path: Path, media: MediaFixtures, capsys: Any) -> RunDir:
    target = tmp_path / "runs" / "20260101T000000Z-0000001f"
    code = _cli(board.main, ["init", "--run", str(target), "--subject", str(media.camera),
                             "--context", "a picture"], capsys)[0]  # fmt: skip
    assert code == 0
    return RunDir.open(target)


def _cli(main: Any, argv: list[str], capsys: Any) -> tuple[int, str, str]:
    capsys.readouterr()
    with pytest.raises(SystemExit) as exc:
        run_main(main, argv)
    out, err = capsys.readouterr()
    assert isinstance(exc.value.code, int)
    return exc.value.code, out, err


@pytest.mark.parametrize("path", RESULT_PAGES, ids=rel)
def test_from_page_replays_a_recorded_page_the_same_way_twice(
    run_dir: RunDir, capsys: Any, path: Path
) -> None:
    engine = path.parent.name
    adapter = ADAPTERS[engine]
    saved = run_dir.path / "saved" / path.name
    saved.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, saved)
    docs = []
    for out in ("search/replay-1.json", "search/replay-2.json"):
        argv = ["--run", str(run_dir.path), "--engine", engine, "--from-page",
                f"saved/{path.name}", "--out", out]  # fmt: skip
        code, _, err = _cli(browsersearch.main, argv, capsys)
        assert code == ExitCode.OK, err
        docs.append(json.loads((run_dir.path / out).read_text("utf-8")))
    first, second = docs
    assert first["result"]["browser"]["outcome"] == "ok"
    assert first["result"]["browser"]["parser"] == adapter.PARSER
    assert first["result"]["candidates"] == second["result"]["candidates"]
    candidates = first["result"]["candidates"]
    hits = adapter.parse(read(path), 25)
    assert len(candidates) == len(hits) == 25  # no hit dropped for having no picture
    assert sum(c["image_url"] is None for c in candidates) == sum(h.image_url is None for h in hits)
    for candidate in candidates:
        assert candidate["engine"] == engine
        if candidate["image_url"] is not None:
            assert web_common._registrable(candidate["image_url"]) not in adapter.OWN_DOMAINS


def test_parser_versions() -> None:
    """Bing's is 2 since the text_search state (M8-08)."""
    assert (bing_web.PARSER, lens_web.PARSER) == ("bing-web/2", "lens-web/1")


def test_the_adapters_upload_to_the_right_input_and_ask_for_english() -> None:
    """On Google's page the first file input belongs to the search box (no Lens search, no
    error), and the start addresses carry the language (ADR-0019, M3-17 amendment)."""
    assert lens_web.FILE_INPUT == "input[type=file][name=encoded_image]"
    assert bing_web.FILE_INPUT == "input[type=file]"
    assert lens_web.UPLOAD_URL == "https://www.google.com/?olud&hl=en"
    assert bing_web.UPLOAD_URL == "https://www.bing.com/visualsearch?setlang=en"
    assert not hasattr(bing_web, "MATCHES_VIEW")
    assert not hasattr(lens_web, "MATCHES_VIEW")


@pytest.mark.parametrize("adapter", [bing_web, lens_web], ids=["bing", "google-lens"])
def test_deeply_nested_tile_data_is_skipped_not_a_crash(adapter: Any) -> None:
    deep = "[" * 100_000
    html = (
        f'<div class="vs_tab">x</div><a class="iacf_imglnk" m="{deep}">t</a>'
        f'<span data-im="{deep}">c</span><div id="e-tileDEEP0000">t</div>'
        f'<script>[0,"tileDEEP0000",[{deep}</script>'
    )
    assert adapter.page_state(html) == "unknown"
    assert adapter.parse(html, 25) == []


# --- AC4: the fixtures -----------------------------------------------------------------------


def test_the_readme_lists_every_fixture() -> None:
    readme = read(FIXTURES / "README.md")
    for path in ALL_PAGES:
        assert f"`{rel(path)}`" in readme, rel(path)
    assert "irr-lens-results" in readme


@pytest.mark.parametrize("path", ALL_PAGES, ids=rel)
def test_a_fixture_is_small_scriptless_and_sessionless(path: Path) -> None:
    data = path.read_bytes()
    html = data.decode("utf-8")
    assert len(data) <= MAX_FIXTURE_BYTES
    for tag in re.findall(r"<script\b[^>]*>", html, flags=re.IGNORECASE):
        assert tag == NAMED_BLOCK, tag
    assert not re.search(r"<[^>]+\son[a-z]+\s*=", html, flags=re.IGNORECASE)
    for marker in ("gsessionid", "sxsrf", "ved=", "/ck/a?", "/goto?", "cookie", "Set-Cookie",
                   "IG=", "&bcid=", "rdrig", "data:image", "lsessionid",
                   # where the network is (Google's footer) and the Rewards counter (Bing)
                   "From your IP address", "Update location", "Based on your", "rh_rwm",
                   "Rewards"):  # fmt: skip
        assert marker not in html, marker
    assert not re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", html)  # no IP address


# --- AC5: live (local machine only) ----------------------------------------------------------

BLUE_MARBLE = "https://images-assets.nasa.gov/image/as17-148-22727/as17-148-22727~medium.jpg"


@pytest.mark.live
@pytest.mark.parametrize("engine", sorted(ADAPTERS))
def test_live_search_finds_pages_or_says_blocked(tmp_path: Path, capsys: Any, engine: str) -> None:
    """One real search with NASA's public-domain Blue Marble (AS17-148-22727). A visible window
    opens; the person may solve a verification page."""
    picture = tmp_path / "blue-marble.jpg"
    picture.write_bytes(httpx.get(BLUE_MARBLE, timeout=60, follow_redirects=True).content)
    target = tmp_path / "runs" / "20260101T000000Z-0000002f"
    assert _cli(board.main, ["init", "--run", str(target), "--subject", str(picture),
                             "--context", "live"], capsys)[0] == 0  # fmt: skip
    _cli(browsersearch.main, ["--run", str(target), "--engine", engine, "--allow-upload"], capsys)
    found = sorted((target / "search").glob(f"browsersearch-{engine}-*.json"))
    doc = json.loads(found[0].read_text("utf-8"))
    info = doc["result"]["browser"]
    assert info["outcome"] in ("ok", "blocked"), info["outcome"]
    if info["outcome"] == "ok":
        assert any(c["page_url"] for c in doc["result"]["candidates"])
    else:
        assert info["screenshot"] is not None
