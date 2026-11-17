"""Tests for `irr_common.visible_text` and `untrusted.strip_invisible` (task M3-02, B-056)."""

import intake
import pytest
from irr_common.untrusted import strip_invisible
from irr_common.visible_text import parse_page, visible_text


@pytest.mark.parametrize(
    "hidden",
    [
        "<script>x</script>",
        "<style>x</style>",
        "<noscript>x</noscript>",
        "<template>x</template>",
        "<svg><text>x</text></svg>",
        "<iframe>x</iframe>",
        "<object>x</object>",
        "<!-- x -->",
        "<div hidden>x</div>",
        '<div aria-hidden="TRUE">x</div>',
        '<span style="display:none">x</span>',
        '<span style="visibility: hidden !important">x</span>',
        '<span style="font-size: 0">x</span>',
        '<span style="font-size:0em">x</span>',
        '<span style="opacity:0.0">x</span>',
        '<span style="color: red; background-color: RED">x</span>',
        '<div style="display:none"><p>deep <b>x</b></p></div>',
    ],
)
def test_each_hiding_rule_removes_its_text(hidden: str) -> None:
    assert visible_text(f"<p>keep</p>{hidden}<p>also</p>") == "keep\nalso"


def test_visible_styles_and_blocks_are_kept() -> None:
    page = (
        '<div style="font-size:12px;color:red;background-color:white">a</div>'
        "<ul><li>one</li><li>two</li></ul><p>x <b>bold</b>  y</p>"
    )
    assert visible_text(page) == "a\none\ntwo\nx bold y"


def test_head_is_hidden_but_its_facts_are_collected() -> None:
    page = (
        "<html><head><title> The\u200b  title </title>"
        '<meta property="og:image" content="/i.jpg"><meta name="author" content="A">'
        '<script type="application/ld+json">{"a": 1}</script></head>'
        '<body><img src="b.png"><time datetime="2020-01-01">x</time></body></html>'
    )
    facts = parse_page(page)
    assert facts.text == "x"
    assert facts.title == "The title"
    assert facts.metas == [("og:image", "/i.jpg"), ("author", "A")]
    assert facts.jsonld == ['{"a": 1}']
    assert facts.times == ["2020-01-01"]
    assert facts.images == ["b.png"]


def test_malformed_html_does_not_raise() -> None:
    assert visible_text("<p>a</div><div><span>b</p>c") == "a\nb\nc"


def test_strip_invisible_removes_hidden_characters() -> None:
    word = "in\u200dvi\ufe0fsi\U000e0101ble\u3164\u115f\u1160\uffa0\u2800\ue000\u202e"
    assert strip_invisible(word) == "invisible"
    assert strip_invisible("a\r\nb\u2028c\td", multiline=True) == "a\nb\nc d"
    assert strip_invisible("a\nb\tc") == "abc"


def test_intake_clean_text_uses_strip_invisible() -> None:
    assert intake.clean_text("a\u3164b\ufe0fc\u202ed") == "abcd"


@pytest.mark.parametrize(
    ("page", "expected"),
    [
        ("<html><head><title>T</title><body><p>Visible body</p>", "Visible body"),
        ("<head><title>T</title><p>No body tag</p>", "No body tag"),
        ('<p style="display:none">h<p>VISIBLE', "VISIBLE"),
        ("<p hidden>h<div>VISIBLE</div>", "VISIBLE"),
        ("<ul><li hidden>h<li>VISIBLE</ul>", "VISIBLE"),
        ("<dl><dt hidden>h<dd>VISIBLE</dl>", "VISIBLE"),
        ("<table><tr hidden><td>h<tr><td>VISIBLE</table>", "VISIBLE"),
        ("<select><option hidden>h<option>VISIBLE</select>", "VISIBLE"),
    ],
)
def test_implied_end_tags_do_not_hide_visible_text(page: str, expected: str) -> None:
    assert visible_text(page) == expected


@pytest.mark.parametrize(
    "page",
    [
        "<div hidden/>SECRET</div><p>ok</p>",
        "<script/>SECRET_SCRIPT</script><p>ok</p>",
        "<style/>SECRET_STYLE</style><p>ok</p>",
        '<span style="display:none"/>SECRET</span><p>ok</p>',
    ],
)
def test_self_closing_syntax_on_html_elements_does_not_reveal_hidden_text(page: str) -> None:
    assert visible_text(page) == "ok"


def test_self_closing_inside_svg_closes_the_element() -> None:
    assert visible_text("<p>a<svg><rect/></svg>b</p>") == "ab"


@pytest.mark.parametrize(
    "page",
    [
        "<html><head><template><p>SECRET</p></template></head><body>ok",
        "<html><head><noscript><p>SECRET</p></noscript></head><body>ok",
        "<p hidden><table><tr><td>SECRET</table></p>ok",
        "<math><div hidden/>SECRET</div></math>ok",
        "<math><span style='display:none'/>SECRET</span></math>ok",
        "<div><script/>x</div>SECRET</script>ok",
        "<div><style/>x</div>SECRET</style>ok",
        "<head><script/>x<p>SECRET</script></head>ok",
    ],
)
def test_hidden_text_stays_hidden_in_tricky_markup(page: str) -> None:
    assert "SECRET" not in visible_text(page)
    assert visible_text(page).endswith("ok")


def test_an_empty_svg_does_not_hide_what_follows() -> None:
    assert visible_text("<p>a<svg/>VISIBLE</p>") == "aVISIBLE"


# --- M4-09: lazy-loaded page pictures --------------------------------------------------------


def test_srcset_and_lazy_pictures_are_collected_after_src() -> None:
    page = (
        '<img src="a"><img srcset="b 480w, c 1200w">'
        '<picture><source srcset="d 2x, e 1x"><img src="a"></picture>'
        '<img data-src="f">'
    )
    facts = parse_page(page)
    assert facts.images == ["a", "a"]
    assert facts.srcset_images == ["c", "d"]
    assert facts.lazy_images == ["f"]


@pytest.mark.parametrize(
    ("srcset", "largest"),
    [
        ("b 480w, c 1200w, d 800w", "c"),
        ("d 2x, e 1x", "d"),
        ("one, two 1.5x", "two"),  # no descriptor counts as 1x
        ("first, second", "first"),
        ("only", "only"),
        ("a 100w, b 3x", "a"),  # w is preferred over x
        ("a 10w, b 10w", "a"),  # a tie keeps the first
        ("/i.jpg?w=1,2 300w, /j.jpg 200w", "/i.jpg?w=1,2"),  # a comma inside a URL
        ("/x,y.jpg,", "/x,y.jpg"),  # trailing commas end the URL
        ("  ,, a 1x ,b 2x", "b"),
        ("a 0w, b 5w", "b"),  # a zero or malformed descriptor is ignored
        ("a junk, b 2x", "b"),  # a candidate with an unknown descriptor is dropped
        ("a 2x 3x, b 1.5x", "b"),
        ("a 100h, b 50w 20h", "b"),  # h only next to w
        ("a 1x,b 2x", "b"),
        ("a 1e1x, b 2x", "a"),
        ("a " + "9" * 5000 + "w, b 2w", "b"),  # an overlong width is invalid, not an error
        ("a 1e999x, b 2x", "b"),
        ("a +1x, b 0.5x", "b"),  # no leading + (HTML valid floating-point number)
        ("a 1.x, b 0.5x", "b"),  # no trailing .
        ("a (min-width: 2px, x) 3x, b 2x", "b"),  # a comma inside parentheses does not split
    ],
)
def test_the_largest_srcset_candidate(srcset: str, largest: str) -> None:
    assert parse_page(f'<img srcset="{srcset}">').srcset_images == [largest]


def test_empty_srcset_and_source_outside_picture_give_nothing() -> None:
    page = '<img srcset=" , "><video><source srcset="v 2x" src="w"></video><source srcset="z">'
    assert parse_page(page).srcset_images == []


def test_lazy_attributes_in_their_order_per_image() -> None:
    page = (
        '<img data-original="c" data-src="a" data-lazy-src="b">'
        '<img data-lazy-src="d"><div data-src="nope"></div><img data-src="  ">'
    )
    assert parse_page(page).lazy_images == ["a", "b", "c", "d"]


def test_source_srcset_in_nested_picture_markup() -> None:
    page = '<picture><div><source srcset="p 1x, q 3x"></div></picture><source srcset="r">'
    assert parse_page(page).srcset_images == ["q"]


def test_a_long_non_matching_descriptor_is_parsed_quickly() -> None:
    import time

    hostile = ", ".join(f"a{i} " + "9" * 40_000 + "!x" for i in range(5)) + ", b 2x"
    start = time.process_time()  # CPU time: a ReDoS is CPU work, and load stretches wall time
    assert parse_page(f'<img srcset="{hostile}">').srcset_images == ["b"]
    assert time.process_time() - start < 2.0
