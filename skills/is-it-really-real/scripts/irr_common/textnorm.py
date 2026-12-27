"""Quote normalisation and verification for `read` evidence (EVIDENCE-RULES section 4).

A `read` item must quote text that occurs in the file it cites. Quote and file text are both
normalised (`normalize_text`) and compared as substrings that start and end on word
boundaries: no stemming and no fuzzy matching, so a missing word, a typo or a quote cut out of
a longer word ("authentic" in "inauthentic") does not match. Characters a reader does not see
as a gap (format characters such as a soft hyphen or a zero-width space, and combining marks
such as variation selectors) are part of the word they touch: "in\u00adauthentic" is one word.
Quotes are checked in plain text and JSON only: markup (HTML, Markdown) shows a reader other
text than its source, so it is cited through its extracted visible text. A match says that the
words are in the file, not that they are true or that the file is trustworthy.
"""

import re
import unicodedata
from collections.abc import Iterable, Iterator
from pathlib import Path
from urllib.parse import unquote, unquote_plus, urlsplit

from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import parse_json_bytes
from irr_common.jsonpointer import PointerError, resolve_pointer
from irr_common.untrusted import INVISIBLE_CHARS, strip_invisible

__all__ = [
    "ECHO_RUN_WORDS",
    "ECHO_VALUE_LETTERS",
    "MAX_TEXT_BYTES",
    "QUOTE_FILE_SUFFIXES",
    "SEARCH_ROUTE_SEGMENTS",
    "check_quote_suffix",
    "normalize_text",
    "quote_echoes_url",
    "quote_in_bytes",
    "quote_in_file",
    "quote_letters",
    "quote_places",
    "spans_overlap",
    "text_words",
    "url_words",
]

# Retrieved pages and outputs are far smaller; a larger file is refused (exit 4), not scanned.
MAX_TEXT_BYTES = 16 * 1024 * 1024
QUOTE_FILE_SUFFIXES = (".txt", ".json")
# Markup whose source is not the text a reader sees: HTML hides comments and attributes, and
# Markdown hides comments, link definitions, titles, and joins words (`in*authentic*`).
_MARKUP_SUFFIXES = {
    ".html": "HTML",
    ".htm": "HTML",
    ".xhtml": "HTML",
    ".md": "Markdown",
    ".markdown": "Markdown",
}
# Whitespace runs as Unicode defines them (White_Space). `str.split()` also splits at the
# ASCII separators U+001C-U+001F, which are not whitespace, so a regex is used instead.
_WHITESPACE_RE = re.compile(r"[^\S\x1c-\x1f]+")
# The runs of it that a reader sees as a gap wider than one space: a line break, a tab, two spaces.
_BREAK_RE = re.compile(
    r"[^\S\x1c-\x1f]*(?:[\t\n\v\f\r\x85\u2028\u2029]|[^\S\x1c-\x1f]{2})[^\S\x1c-\x1f]*"
)

# Applied after NFKC and casefolding. Single and double quote marks stay distinct.
_PUNCTUATION = str.maketrans(
    {
        **dict.fromkeys("\u2018\u2019\u201a\u201b\u2039\u203a", "'"),
        **dict.fromkeys("\u201c\u201d\u201e\u201f\u00ab\u00bb", '"'),
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63", "-"),
    }
)


def _nfkc_keeping_no(s: str) -> str:
    """NFKC on every character except those of category `No` (superscripts, subscripts, vulgar
    fractions, circled digits), which are kept as they are, so "10\u00b2" never becomes "102"
    (ADR-0015 section 8). The text between such characters is normalised as one run."""
    parts: list[str] = []
    run: list[str] = []
    for ch in s:
        if unicodedata.category(ch) == "No":
            parts.append(unicodedata.normalize("NFKC", "".join(run)))
            parts.append(ch)
            run = []
        else:
            run.append(ch)
    parts.append(unicodedata.normalize("NFKC", "".join(run)))
    return "".join(parts)


def normalize_text(s: str) -> str:
    """Normalise text for quote matching: NFKC except for characters of category `No`,
    casefold, unify quotes and dashes, collapse whitespace runs to one space and trim the ends.

    Nothing else changes: punctuation, word forms, superscript and subscript digits and
    invisible characters (such as zero-width spaces) are kept, so two strings that differ in
    them still differ ("10\u00b2" is not "102", ADR-0015 section 8). Full-width and ligature
    forms are folded. Idempotent.
    """
    folded = _nfkc_keeping_no(_nfkc_keeping_no(s).casefold())
    return " ".join(part for part in _WHITESPACE_RE.split(folded.translate(_PUNCTUATION)) if part)


def quote_letters(s: str) -> int:
    """The number of letters and decimal digits (categories `L*` and `Nd`) in `s` after
    `normalize_text`: what the quote minimum counts (ADR-0015 section 8). Punctuation, symbols,
    spaces, superscripts and invisible characters (also the letters in
    `untrusted.INVISIBLE_CHARS`, such as Hangul fillers) do not count."""
    return sum(
        1
        for ch in normalize_text(s)
        if ch not in INVISIBLE_CHARS  # Hangul fillers and the like are letters nobody sees
        and (unicodedata.category(ch)[0] == "L" or unicodedata.category(ch) == "Nd")
    )


def _word_char(ch: str) -> bool:
    """A letter or digit, or a character that joins the one next to it without a visible gap:
    a format character (soft hyphen, zero-width space, word joiner, ...) or a combining mark
    (combining grapheme joiner, variation selectors, ...)."""
    return ch.isalnum() or unicodedata.category(ch)[0] == "M" or unicodedata.category(ch) == "Cf"


def _word_places(haystack: str, needle: str) -> Iterator[tuple[int, int]]:
    """Where `needle` occurs in `haystack` without starting or ending inside a word, as (start,
    end) in order.

    Both are normalised. A boundary is required where the needle starts or ends with a word
    character (`_word_char`, which includes invisible joiners, so a quote cannot bring its own
    invisible edge): the character beyond that end must not be one. A quote ending in "." may
    be followed by anything. An invisible character next to a word keeps it whole, so a quote
    next to a zero-width space is refused; cite text without it.
    """
    if not needle:
        return
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        before_ok = not _word_char(needle[0]) or start == 0 or not _word_char(haystack[start - 1])
        after_ok = (
            not _word_char(needle[-1]) or end == len(haystack) or not _word_char(haystack[end])
        )
        if before_ok and after_ok:
            yield start, end
        start = haystack.find(needle, start + 1)


def _contains_words(haystack: str, needle: str) -> bool:
    """True if `needle` occurs in `haystack` without starting or ending inside a word
    (`_word_places`)."""
    return next(_word_places(haystack, needle), None) is not None


def quote_places(text: str, quote: str) -> tuple[str, tuple[tuple[int, int], ...]]:
    """`text` normalised as for a quote (`normalize_text`), but with a line feed where it breaks a
    line, has a tab or more than one space, and the (start, end) of each place where `quote`
    occurs in it (the rule of `quote_in_bytes`). It shows what stands around the quoted words, and
    which of their gaps the text itself has: a quote reads two table cells as one line (M11-01).
    No place when the quote does not occur."""
    pieces = (normalize_text(piece) for piece in _BREAK_RE.sub("\n", text).split("\n"))
    marked = "\n".join(piece for piece in pieces if piece)
    return marked, tuple(_word_places(marked.replace("\n", " "), normalize_text(quote)))


def spans_overlap(text: str, a: str, b: str) -> bool:
    """Whether some occurrence of `a` in `text` shares a character with some occurrence of `b`,
    each found as a quote is (`quote_in_bytes`: normalised, whole words). Words that only stand
    next to each other share none. False when one of them does not occur; it compares places, not
    what the words mean."""
    haystack = normalize_text(text)
    first = list(_word_places(haystack, normalize_text(a)))
    second = list(_word_places(haystack, normalize_text(b)))
    i = j = 0  # each list is in order, and its places have one length
    while i < len(first) and j < len(second):
        if first[i][0] < second[j][1] and second[j][0] < first[i][1]:
            return True
        if first[i][1] <= second[j][1]:
            i += 1
        else:
            j += 1
    return False


# ADR-0025 section 3: route segments after which a path carries the requester's search words
# (case-insensitive, whole segment, the name before any `;` parameter). A closed list.
SEARCH_ROUTE_SEGMENTS: frozenset[str] = frozenset(
    {
        "search", "s", "find", "q", "query", "results", "tag", "tags",  # English
        "buscar", "busca",  # Spanish, Portuguese
        "recherche",  # French
        "suche",  # German
        "cerca", "ricerca",  # Italian
        "szukaj",  # Polish
        "zoeken",  # Dutch
        "poisk", "poshuk",  # Russian, Ukrainian (transliterated)
        "sok",  # Swedish, Norwegian
        "haku",  # Finnish
    }
)  # fmt: skip
# A shared run of this many consecutive words makes a quote an echo (ADR-0025 section 3).
ECHO_RUN_WORDS = 4
# B-089: a URL part of at least this many letters or digits inside a quote makes it an echo.
ECHO_VALUE_LETTERS = 8


def text_words(text: str) -> tuple[str, ...]:
    """The words of `text` as the echo rule counts them: after `normalize_text` with invisible
    characters removed, each maximal run of letters and decimal digits (categories `L*` and
    `Nd`). Hyphens, `+`, `_`, `/`, `%` and every other character separate words; no
    percent-decoding happens here."""
    words: list[str] = []
    current: list[str] = []
    for ch in normalize_text(strip_invisible(text, multiline=True)):
        category = unicodedata.category(ch)
        if category[0] == "L" or category == "Nd":
            current.append(ch)
        elif current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return tuple(words)


def _route_rest(path: str) -> str | None:
    """The part of `path` after its first search-like route segment (`SEARCH_ROUTE_SEGMENTS`),
    still percent-encoded, or None when it has none. The remaining segments are read as one
    part, so search words split over segments (`/search/made/by/an/ai`) stay one run."""
    segments = path.split("/")
    for index, segment in enumerate(segments):
        name = unquote(segment.split(";", 1)[0]).casefold()
        if name in SEARCH_ROUTE_SEGMENTS:
            return "/".join(segments[index + 1 :])
    return None


def _url_parts(url: str) -> tuple[list[str], list[str], list[str]]:
    """The parts of `url` that can carry the requester's own words (ADR-0023 section 1.2,
    ADR-0025 section 3), percent-decoded, `+` read as a space in the query and fragment,
    invisible characters removed (as `fetch.py` removes them from a page's text, so one hidden
    inside a query word cannot hide the echo) and normalised as quotes are.

    Returns (whole parts, values, names): the whole query string and fragment; as values every
    query value (split on `&` and `;`, and each `&` value whole), the fragment, every `;`
    parameter of a path segment, and the rest of the path after a search-like route segment;
    and as names every query parameter name (split as values are; ADR-0028 Q8, B-200: a
    request can carry its words in a name, `?the+photo+shows+the+flood=1`). Other path
    segments are not read: news URLs repeat their headline as a slug (the stated gap of
    ADR-0025 section 3)."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return [], [], []

    def clean(text: str, *, plus: bool = True) -> str:
        decoded = unquote_plus(text) if plus else unquote(text)
        # line breaks and tabs are gaps between words, as in a page's visible text
        return normalize_text(strip_invisible(decoded, multiline=True))

    whole = [clean(parts.query), clean(parts.fragment)]
    values = [
        clean(pair.partition("=")[2] if "=" in pair else pair)
        for chunk in parts.query.split("&")
        for pair in chunk.split(";")
    ]
    # each `&` value whole as well: `;` may be part of the value itself (M5-08: the requested
    # URL is recorded as requested, where `;` is no longer `%3B`)
    values.extend(
        clean(chunk.partition("=")[2] if "=" in chunk else chunk)
        for chunk in parts.query.split("&")
        if ";" in chunk
    )
    names = [
        clean(pair.partition("=")[0])
        for chunk in parts.query.split("&")
        for pair in chunk.split(";")
        if "=" in pair
    ]
    names.extend(clean(chunk.partition("=")[0]) for chunk in parts.query.split("&") if "=" in chunk)
    values.append(whole[1])
    for segment in parts.path.split("/"):
        values.extend(clean(param, plus=False) for param in segment.split(";")[1:])
    rest = _route_rest(parts.path)
    if rest is not None:
        values.append(clean(rest, plus=False))
    return [w for w in whole if w], [v for v in values if v], [n for n in names if n]


def url_words(url: str) -> tuple[str, ...]:
    """Every part of `url` that can carry the requester's own words, as `quote_echoes_url` reads
    them: the query, its values and parameter names, the fragment, `;` path parameters and the
    path after a search-like route segment. Other path segments are left out (its stated gap)."""
    whole, values, names = _url_parts(url)
    return (*whole, *values, *names)


def _word_runs(words: tuple[str, ...], length: int) -> set[tuple[str, ...]]:
    return {words[i : i + length] for i in range(len(words) - length + 1)}


def quote_echoes_url(quote: str, urls: Iterable[str]) -> bool:
    """True when a `read` quote repeats what the requester put in a URL (ADR-0023 section 1.2,
    B-089; ADR-0025 section 3, B-159, B-160). `urls` are every URL the fetch passed through:
    the requested URL, each redirect hop and the final URL. For each listed part of them
    (`_url_parts`: query values split on `&` and `;`, the fragment, `;` path parameters, the
    path after a search-like route segment) the quote is an echo when it occurs inside the
    part, as text or as consecutive words (`text_words`), or inside the whole query string or
    fragment; when it contains a part of at least 8 letters or digits, as text or as words (an
    echo quoted with the page's own words around it); or when it shares a run of 4 or more
    consecutive words with the part. Every query parameter name is read as a value (ADR-0028
    Q8 (a)), so a request carrying its words in names (`?the+photo=1&shows+the+flood=2`) is no
    hiding place; the cost: a quote that holds a long parameter name as words (`utm source`) is
    refused. Comparing words makes `+`, `-`, `_` and a trailing `/`
    in a path no hiding place.

    Other path segments are not read: a headline slug that a genuine headline quote repeats is
    the stated gap. True says the words may be the requester's own, not that the page did not
    also state them; False does not say the page wrote them."""
    needle = normalize_text(quote)
    if not needle:
        return False
    words = text_words(quote)
    runs = _word_runs(words, ECHO_RUN_WORDS)
    for url in urls:
        whole, values, names = _url_parts(url)
        if any(needle in part for part in (*whole, *values, *names)):
            return True
        for value in (*values, *names):  # B-200: a parameter name is read as a value
            value_words = text_words(value)
            if words and _has_run(value_words, words):
                return True  # the quote's words inside the part, whatever separates them
            if quote_letters(value) >= ECHO_VALUE_LETTERS and (
                value in needle or (value_words and _has_run(words, value_words))
            ):
                return True
            if runs and runs & _word_runs(value_words, ECHO_RUN_WORDS):
                return True
    return False


def _has_run(haystack: tuple[str, ...], needle: tuple[str, ...]) -> bool:
    """True when `needle` occurs in `haystack` as consecutive words."""
    size = len(needle)
    return any(haystack[i : i + size] == needle for i in range(len(haystack) - size + 1))


def _string_values(value: object) -> Iterator[str]:
    """Yield every string value in parsed JSON, depth first in document order (not keys)."""
    stack = [value]
    while stack:
        current = stack.pop()
        if isinstance(current, str):
            yield current
        elif isinstance(current, dict):
            stack.extend(reversed(list(current.values())))
        elif isinstance(current, list):
            stack.extend(reversed(current))


def _is_envelope(document: object) -> bool:
    return isinstance(document, dict) and "schema" in document and "result" in document


def _quote_scope(document: object, pointer: str | None, name: str) -> object:
    """The part of a JSON document a quote may come from.

    In an output envelope only `result` holds retrieved content; `params` and `warnings` can
    echo the agent's own arguments, so they cannot back a quote.
    """
    envelope = _is_envelope(document)
    if pointer is None:
        return document["result"] if envelope and isinstance(document, dict) else document
    if envelope and not (pointer == "/result" or pointer.startswith("/result/")):
        raise BadInputError(f"{name}: a quote in an output envelope must come from /result")
    try:
        return resolve_pointer(document, pointer)
    except PointerError as err:
        raise BadInputError(f"{name}: {err}") from err


def check_quote_suffix(name: str) -> str:
    """Return the lower-cased suffix of `name` if quotes can be checked in it; else raise.

    BadInputError (exit 2) for markup (HTML and Markdown: cite the extracted visible text,
    M3-02) and for any type other than `.txt` and `.json`.
    """
    suffix = Path(name).suffix.lower()
    if suffix in _MARKUP_SUFFIXES:
        raise BadInputError(
            f"cannot verify a quote in {_MARKUP_SUFFIXES[suffix]} markup: {name}",
            hint=f"cite the page's extracted visible text (.txt) instead of the {suffix} file",
        )
    if suffix not in QUOTE_FILE_SUFFIXES:
        raise BadInputError(
            f"cannot verify a quote in a {suffix or 'suffix-less'} file: {name}",
            hint=f"quotes are checked in {', '.join(QUOTE_FILE_SUFFIXES)} files",
        )
    return suffix


def quote_in_bytes(data: bytes, name: str, quote: str, *, pointer: str | None = None) -> bool:
    """True if `quote` occurs in the content `data` of the file called `name`; see
    `quote_in_file` for the rules. Callers that hash the bytes they checked use this.
    """
    suffix = check_quote_suffix(name)
    needle = normalize_text(quote)
    if suffix == ".json":
        scope = _quote_scope(parse_json_bytes(data, name), pointer, name)
        return any(_contains_words(normalize_text(v), needle) for v in _string_values(scope))
    if pointer is not None:
        raise BadInputError(f"a pointer applies only to .json files, not {name}")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as err:
        raise BadInputError(f"{name}: not UTF-8 text") from err
    return _contains_words(normalize_text(text), needle)


def quote_in_file(path: Path, quote: str, *, pointer: str | None = None) -> bool:
    """True if the normalised `quote` occurs in the file at `path` after normalisation, without
    starting or ending inside a word.

    `.txt` files are searched as one text (UTF-8, BOM ignored); HTML and Markdown are refused.
    `.json` files are searched one string value at a time, so a quote never matches across two
    values, keys or JSON syntax; in an output envelope only
    `result` is searched, and with `pointer` only the values below the object it names (which
    must then lie in `/result`). Suffixes are compared case-insensitively. Raises BadInputError
    (exit 2) for other file types (HTML and Markdown: cite their extracted visible text, M3-02),
    undecodable text, invalid JSON or an unresolvable pointer, and RefusedError (exit 4) for
    files over MAX_TEXT_BYTES. True means the words are in the file, not that the file is
    right or relevant.
    """
    check_quote_suffix(path.name)
    try:
        size = path.stat().st_size
        if size > MAX_TEXT_BYTES:
            raise RefusedError(
                f"{path}: {size} bytes is over the {MAX_TEXT_BYTES}-byte limit for quoted files",
                hint="cite a smaller extract of the document",
            )
        data = path.read_bytes()
    except OSError as err:
        raise BadInputError(f"{path}: cannot read file: {err.strerror or err}") from err
    return quote_in_bytes(data, path.name, quote, pointer=pointer)
