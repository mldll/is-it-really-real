"""A saved result page loses its footer and session tokens (B-115, M6-01 acceptance criterion 7).

`irr_common.result_page.clean` runs before `browsersearch.py` writes the page; the parsers must
read the same state and hits from the cleaned page on every recorded fixture page.
"""

from pathlib import Path

import pytest
from irr_common import result_page
from irr_common.engines import bing_web, lens_web

from tests.conftest import REPO_ROOT

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "browser"
ALL_PAGES = sorted(FIXTURES.glob("*/*.html"))
ADAPTERS = {"bing": bing_web, "google-lens": lens_web}
# Google's footer line as the live page shows it (M3-17); the place is made up.
GOOGLE_FOOTER = (
    '<div id="sfooter"><div id="fbar"><span>Springfield</span> - '
    '<span>From your IP address</span> - <a href="/maps">Update location</a></div></div>'
)
BING_REWARDS = '<span id="id_h"><span class="points">1234</span></span>'


def _engine(page: Path) -> str:
    return page.parent.name


def test_every_fixture_page_is_found() -> None:
    assert {p.parent.name for p in ALL_PAGES} == set(ADAPTERS)
    assert len(ALL_PAGES) >= 6


@pytest.mark.parametrize("page", ALL_PAGES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_parsing_a_cleaned_fixture_page_gives_the_same_state_and_hits(page: Path) -> None:
    adapter = ADAPTERS[_engine(page)]
    html = page.read_text(encoding="utf-8")
    cleaned = result_page.clean(html)
    assert adapter.page_state(cleaned) == adapter.page_state(html)
    assert adapter.parse(cleaned, 25) == adapter.parse(html, 25)


@pytest.mark.parametrize("page", ALL_PAGES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_a_footer_and_tokens_added_to_a_fixture_page_are_removed(page: Path) -> None:
    """The live page's footer, Rewards counter and token attributes are gone after `clean`,
    and the parsers still read what they read from the page without them."""
    adapter = ADAPTERS[_engine(page)]
    html = page.read_text(encoding="utf-8")
    body = html.index("<body") + html[html.index("<body") :].index(">") + 1
    dirty = (
        html[:body]
        + BING_REWARDS
        + '<p data-ved="2ahUKEwi" class="x" ping="/url?sa=t&amp;ved=1">kept text</p>'
        + html[body:].replace("</body>", f"<footer>{GOOGLE_FOOTER}</footer>{GOOGLE_FOOTER}</body>")
    )
    cleaned = result_page.clean(dirty)
    for gone in ("From your IP address", "Springfield", "1234", "data-ved", "ping=", "2ahUKEwi"):
        assert gone not in cleaned
    assert '<p class="x">kept text</p>' in cleaned
    assert adapter.page_state(cleaned) == adapter.page_state(html)
    assert adapter.parse(cleaned, 25) == adapter.parse(html, 25)


def test_nested_containers_are_cut_whole_and_the_rest_is_kept_byte_for_byte() -> None:
    html = (
        "<html><body><div id='a'>A</div>"
        "<footer><footer>inner</footer><div>x</div>still footer</footer>"
        '<div id="b" nonce=abc data-ei=\'q\' title="t &amp; u">B</div>'
        '<img src=x.png data-ig="1"/></body></html>'
    )
    assert result_page.clean(html) == (
        "<html><body><div id='a'>A</div>"
        '<div id="b" title="t &amp; u">B</div>'
        "<img src=x.png /></body></html>"
    )


def test_a_container_that_is_never_closed_is_kept() -> None:
    """Cutting to the end of the page could cut the results; such a page keeps its footer."""
    html = "<body><footer>From your IP address<script>results</script>"
    assert result_page.clean(html) == html


def test_a_token_name_inside_another_attribute_value_is_not_cut() -> None:
    html = """<a m='{"t": "x data-ved=1"}' data-ved="2">t</a>"""
    assert result_page.clean(html) == """<a m='{"t": "x data-ved=1"}'>t</a>"""


def test_the_parsers_read_no_attribute_the_cleaner_removes() -> None:
    """The cleaner only removes what neither parser reads (their attribute names)."""
    for module in (bing_web, lens_web):
        source = Path(module.__file__ or "").read_text(encoding="utf-8")
        for name in result_page.TOKEN_ATTRS:
            assert f'"{name}"' not in source, (module.__name__, name)
        for tag_id in result_page.DROP_IDS:
            assert f'"{tag_id}"' not in source, (module.__name__, tag_id)
