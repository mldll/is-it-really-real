"""A saved search result page cleaned of what describes the person, before it is written (B-115).

`browsersearch.py` saves the engine's rendered page in `search/browser/<engine>-<sha8>.html`.
Google's footer names the person's approximate location from their network address ("From your
IP address"), Bing's header container `#id_h` their Microsoft Rewards counter, and some
attributes carry per-session tokens. `clean(html)` removes:

- every `<footer>` element and every element whose `id` is in `DROP_IDS`, with all it holds;
- every attribute named in `TOKEN_ATTRS` (the closed list of known session and click tokens).

Everything else is kept byte for byte, so the engine parsers (`engines/bing_web.py`,
`engines/lens_web.py`), which read none of these elements or attributes, give the same state
and the same hits on the cleaned page (`tests/test_result_page.py`). `scripts/dev/
trim_result_page.py` drops the same containers when it trims a page into a test fixture.

What it does not do: it does not remove everything a page may say about the person (text in
scripts, a name in an account menu the engine shows), and an element that is never closed is
kept, and so are the token attributes after it (cutting to the end of the page could cut the
results). The saved page stays an untrusted
local file that the agent does not read (`references/search-strategy.md`).

Standard library only.
"""

import re
from html.parser import HTMLParser

DROP_IDS = frozenset({"sfooter", "footcnt", "fbar", "fbarcnt", "id_h", "b_footer"})
DROP_TAGS = frozenset({"footer"})
# Known per-session or per-click tokens: Google `data-ved` and `data-ei` (event IDs),
# Bing `data-ig` (impression GUID), `ping` (click-tracking URLs), `nonce` (per-response CSP
# token).
TOKEN_ATTRS = frozenset({"data-ved", "data-ei", "data-ig", "ping", "nonce"})
VOID = frozenset(
    {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
     "track", "wbr"}
)  # fmt: skip


class _Spans(HTMLParser):
    """Collects the character spans to cut (dropped elements) and the start tags to rewrite."""

    def __init__(self, html: str) -> None:
        super().__init__(convert_charrefs=False)
        self.html = html
        self.line_starts = [0]
        for i, ch in enumerate(html):
            if ch == "\n":
                self.line_starts.append(i + 1)
        self.cuts: list[tuple[int, int]] = []
        self.rewrites: list[tuple[int, int, str]] = []
        self.open: list[tuple[str, int, int]] = []  # dropped element: tag, start, same-tag depth

    def _offset(self) -> int:
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def _tag_text(self, start: int) -> str:
        text = self.get_starttag_text() or ""
        return text if self.html.startswith(text, start) else ""

    def _start(self, tag: str, attrs: list[tuple[str, str | None]], closed: bool) -> None:
        start = self._offset()
        for i, (name, depth_start, depth) in enumerate(self.open):
            if name == tag and not closed:
                self.open[i] = (name, depth_start, depth + 1)
        if self.open:
            return  # inside a dropped element: cut with it
        if (
            not closed
            and tag not in VOID
            and (tag in DROP_TAGS or dict(attrs).get("id") in DROP_IDS)
        ):
            self.open.append((tag, start, 1))
            return
        if any(name in TOKEN_ATTRS for name, _ in attrs):
            text = self._tag_text(start)
            if text:
                self.rewrites.append((start, start + len(text), _without_tokens(text)))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, closed=False)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._start(tag, attrs, closed=True)

    def handle_endtag(self, tag: str) -> None:
        if not self.open:
            return
        name, start, depth = self.open[0]
        if name != tag:
            return
        if depth > 1:
            self.open[0] = (name, start, depth - 1)
            return
        end = self.html.find(">", self._offset())
        if end != -1:
            self.cuts.append((start, end + 1))
        self.open.clear()


# One attribute of a raw start tag, as `html.parser` reads it (name, optional `=` and value).
_ATTR = re.compile(r"""\s*([^\s/>"'=][^\s/>=]*)(\s*=\s*("[^"]*"|'[^']*'|[^\s>]*))?""")
_TAG_NAME = re.compile(r"<[^\s/>]+")


def _without_tokens(text: str) -> str:
    """The raw start tag with each token attribute cut out; every other byte is kept. A cut
    attribute directly followed by `/` or `>` leaves one space, so an unquoted value before it
    keeps its end (`src=x.png data-ig="1"/>` becomes `src=x.png />`, not `src=x.png/>`)."""
    name = _TAG_NAME.match(text)
    if name is None:
        return text
    out = [text[: name.end()]]
    pos = name.end()
    unquoted = False  # the last kept attribute ends in an unquoted value
    while True:
        m = _ATTR.match(text, pos)
        if m is None or m.end() == pos:
            break
        if m.group(1).lower() not in TOKEN_ATTRS:
            out.append(text[pos : m.end()])
            value = m.group(3)
            unquoted = bool(value) and value[0] not in "\"'"
        elif unquoted and text[m.end() : m.end() + 1] in ("/", ">"):
            out.append(" ")
            unquoted = False
        pos = m.end()
    out.append(text[pos:])
    return "".join(out)


def clean(html: str) -> str:
    """The page without its footer containers and known token attributes (module docstring).
    A page the parser cannot walk is returned as it was given only when there is nothing to
    cut; the result is never longer than the input."""
    spans = _Spans(html)
    spans.feed(html)
    spans.close()
    edits: list[tuple[int, int, str]] = [(a, b, "") for a, b in spans.cuts]
    edits += [
        (a, b, text) for a, b, text in spans.rewrites if not any(c <= a < d for c, d in spans.cuts)
    ]
    out: list[str] = []
    pos = 0
    for a, b, text in sorted(edits):
        if a < pos:
            continue
        out.append(html[pos:a])
        out.append(text)
        pos = b
    out.append(html[pos:])
    return "".join(out)
