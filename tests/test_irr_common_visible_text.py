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
