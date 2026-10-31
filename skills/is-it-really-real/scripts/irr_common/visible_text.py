"""The text a reader of an HTML page sees, and the page's own statements (M3-02, ADR-0015).

Standard library only (`html.parser`), so no HTML library joins the skill. One pass collects
the visible text and the facts `fetch.py` records: the title, `<meta>` values, JSON-LD blocks,
`<time datetime>` values and image URLs.

Hidden content is dropped: the elements `head`, `script`, `style`, `noscript`, `template`,
`svg`, `iframe` and `object`, comments, and any element with the `hidden` attribute,
`aria-hidden="true"`, or an inline `style` with `display:none`, `visibility:hidden`,
`font-size:0`, `opacity:0`, or a `color` equal to its `background-color`. End tags that HTML
lets a page leave out are implied as a browser does for the common cases (`head` ends at the
first body content, `p` at a block start, `li`, `dt`, `dd`, `tr`, `td`, `th` and `option` at
their next sibling), and `<tag/>` on an element that is not void is an open start tag, as in a
browser (so `<div hidden/>` hides what follows and `<script/>` still hides its body). Block
elements end a line, whitespace runs collapse, and invisible characters are removed last
(`untrusted.strip_invisible`; it drops unassigned code points, so the result can differ between
Python versions with different Unicode tables).

Known limitations (the text is untrusted data either way): stylesheet rules are not evaluated (a
class hidden by CSS stays visible); only literal inline styles are read (`display:/**/none`,
the `background` shorthand, and colours written two ways such as `white` and `#fff` are not
recognised as hiding); a `<title>` outside `head` counts as visible.

The result is what the page shows, not what is true: a page states things, nothing here checks
them.
"""

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

from irr_common.untrusted import strip_invisible

HIDDEN_TAGS = frozenset(
    {"head", "script", "style", "noscript", "template", "svg", "iframe", "object"}
)
BLOCK_TAGS = frozenset(
    {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
        "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
        "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td",
        "th", "tr", "ul", "body", "html", "title",
    }
)  # fmt: skip
HEAD_TAGS = frozenset({"title", "meta", "link", "base", "style", "script", "noscript", "template"})
P_CLOSERS = frozenset(
    {
        "address", "article", "aside", "blockquote", "details", "div", "dl", "fieldset",
        "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header",
        "hr", "main", "menu", "nav", "ol", "p", "pre", "section", "ul",
    }
)  # fmt: skip
# A start tag closes the open elements named here when one of them is the innermost.
IMPLIED_CLOSE: dict[str, frozenset[str]] = {
    "li": frozenset({"li"}),
    "dt": frozenset({"dt", "dd"}),
    "dd": frozenset({"dt", "dd"}),
    "tr": frozenset({"tr", "td", "th"}),
    "td": frozenset({"td", "th"}),
    "th": frozenset({"td", "th"}),
    "option": frozenset({"option"}),
}
FOREIGN_TAGS = frozenset({"svg", "math"})  # where `<x/>` really closes the element
VOID_TAGS = frozenset(
    {
        "area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta",
        "param", "source", "track", "wbr",
    }
)  # fmt: skip
MAX_COLLECTED = 200  # meta values, JSON-LD blocks, times and images kept per page
MAX_JSONLD_CHARS = 200_000
_ZERO = re.compile(r"^[+-]?0*(?:\.0*)?(?:px|em|rem|pt|%|vw|vh)?$")


@dataclass
class PageFacts:
    """What one parse of a page collected; every string is untrusted data from the page."""

    text: str = ""
    title: str | None = None
    metas: list[tuple[str, str]] = field(
        default_factory=list
    )  # (lowercase name or property, content)
    jsonld: list[str] = field(default_factory=list)
    times: list[str] = field(default_factory=list)
    images: list[str] = field(default_factory=list)  # src values as written, not resolved


def _style_hides(style: str) -> bool:
    props: dict[str, str] = {}
    for part in style.split(";"):
        name, sep, value = part.partition(":")
        if sep:
            props[name.strip().lower()] = re.sub(r"\s+", "", value.lower()).removesuffix(
                "!important"
            )
    if props.get("display") == "none" or props.get("visibility") in ("hidden", "collapse"):
        return True
    if "font-size" in props and _ZERO.match(props["font-size"]):
        return True
    if "opacity" in props and _ZERO.match(props["opacity"]):
        return True
    color, background = props.get("color"), props.get("background-color")
    return color is not None and color == background


def _hides(tag: str, attrs: dict[str, str | None]) -> bool:
    if tag in HIDDEN_TAGS or "hidden" in attrs:
        return True
    if (attrs.get("aria-hidden") or "").strip().lower() == "true":
        return True
    return _style_hides(attrs.get("style") or "")


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.facts = PageFacts()
        self._stack: list[tuple[str, bool]] = []  # (tag, hidden)
        self._parts: list[str] = []
        self._title: list[str] | None = None
        self._jsonld: list[str] | None = None

    def _hidden(self) -> bool:
        return bool(self._stack) and self._stack[-1][1]

    def _pop(self) -> None:
        open_tag, _ = self._stack.pop()
        if open_tag == "title" and self._title is not None and self.facts.title is None:
            self.facts.title = "".join(self._title)
        if open_tag == "script" and self._jsonld is not None:
            if len(self.facts.jsonld) < MAX_COLLECTED:
                self.facts.jsonld.append("".join(self._jsonld)[:MAX_JSONLD_CHARS])
            self._jsonld = None

    def _imply_end_tags(self, tag: str) -> None:
        """Close what a browser closes before `tag` opens (see the module docstring)."""
        # Only an innermost head ends: content of a `template` or `noscript` in it stays hidden.
        if self._stack and self._stack[-1][0] == "head" and tag not in HEAD_TAGS | {"head"}:
            self._pop()
        if tag in P_CLOSERS:
            while self._stack and self._stack[-1][0] == "p":
                self._pop()
        closes = IMPLIED_CLOSE.get(tag)
        while closes and self._stack and self._stack[-1][0] in closes:
            self._pop()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name.lower(): value for name, value in attrs}
        facts = self.facts
        if tag == "meta":
            key = (values.get("property") or values.get("name") or "").strip().lower()
            content = values.get("content")
            if key and content is not None and len(facts.metas) < MAX_COLLECTED:
                facts.metas.append((key, content))
        elif tag == "time":
            when = values.get("datetime")
            if when and len(facts.times) < MAX_COLLECTED:
                facts.times.append(when)
        elif tag == "img":
            src = values.get("src")
            if src and len(facts.images) < MAX_COLLECTED:
                facts.images.append(src)
        self._imply_end_tags(tag)
        if tag in BLOCK_TAGS:
            self._parts.append("\n")
        if tag in VOID_TAGS:
            return
        hidden = self._hidden() or _hides(tag, values)
        self._stack.append((tag, hidden))
        if tag == "title" and self._title is None:
            self._title = []
        if tag == "script" and (values.get("type") or "").strip().lower() == "application/ld+json":
            self._jsonld = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag in VOID_TAGS or not self._stack or self._stack[-1][0] != tag:
            return
        if tag in FOREIGN_TAGS:
            self._pop()  # an empty `<svg/>` or `<math/>`: nothing in it to show or hide
            return
        # Browsers ignore the `/` on HTML elements that are not void: `<div hidden/>` opens a
        # hidden div. Inside SVG or MathML `<x/>` closes the element, but only when that cannot
        # change what is visible (HTML elements such as `div` break out of MathML in a browser).
        in_foreign = any(name in FOREIGN_TAGS for name, _ in self._stack[:-1])
        parent_hidden = len(self._stack) > 1 and self._stack[-2][1]
        if in_foreign and self._stack[-1][1] == parent_hidden:
            self._pop()
        elif tag in self.CDATA_CONTENT_ELEMENTS:
            # `<script/>` still starts a script: its body is raw text up to `</script>`, so an
            # end tag inside it cannot close the script early and reveal what follows.
            self.set_cdata_mode(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in BLOCK_TAGS:
            self._parts.append("\n")
        if not any(open_tag == tag for open_tag, _ in self._stack):
            return  # an end tag that closes nothing is ignored
        while self._stack:
            open_tag = self._stack[-1][0]
            self._pop()
            if open_tag == tag:
                break

    def handle_data(self, data: str) -> None:
        if self._title is not None and self.facts.title is None:
            self._title.append(data)
        if self._jsonld is not None:
            self._jsonld.append(data)
        if not self._hidden():
            self._parts.append(data)

    def close(self) -> None:
        super().close()
        if self._title is not None and self.facts.title is None:
            self.facts.title = "".join(self._title)
        lines = []
        for line in strip_invisible("".join(self._parts), multiline=True).split("\n"):
            collapsed = " ".join(line.split())
            if collapsed:
                lines.append(collapsed)
        self.facts.text = "\n".join(lines)


def parse_page(html: str) -> PageFacts:
    """The visible text of `html` and the facts it states (see the module docstring).

    Never raises on malformed HTML: unclosed and stray tags are handled as a browser would
    roughly do (an end tag closes the nearest open element of that name). The title is the
    page's own `<title>` text, invisible characters removed and whitespace collapsed.
    """
    parser = _Parser()
    parser.feed(html)
    parser.close()
    facts = parser.facts
    if facts.title is not None:
        facts.title = " ".join(strip_invisible(facts.title).split()) or None
    return facts


def visible_text(html: str) -> str:
    """The text a reader sees in `html` (`parse_page(html).text`)."""
    return parse_page(html).text
