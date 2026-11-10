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
from urllib.parse import parse_qsl, unquote_plus, urlsplit

from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import parse_json_bytes
from irr_common.jsonpointer import PointerError, resolve_pointer
from irr_common.untrusted import INVISIBLE_CHARS, strip_invisible

__all__ = [
    "MAX_TEXT_BYTES",
    "QUOTE_FILE_SUFFIXES",
    "check_quote_suffix",
    "normalize_text",
    "quote_echoes_url",
    "quote_in_bytes",
    "quote_in_file",
    "quote_letters",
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


def _contains_words(haystack: str, needle: str) -> bool:
    """True if `needle` occurs in `haystack` without starting or ending inside a word.

    Both are normalised. A boundary is required where the needle starts or ends with a word
    character (`_word_char`, which includes invisible joiners, so a quote cannot bring its own
    invisible edge): the character beyond that end must not be one. A quote ending in "." may
    be followed by anything. An invisible character next to a word keeps it whole, so a quote
    next to a zero-width space is refused; cite text without it.
    """
    if not needle:
        return False
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        before_ok = not _word_char(needle[0]) or start == 0 or not _word_char(haystack[start - 1])
        after_ok = (
            not _word_char(needle[-1]) or end == len(haystack) or not _word_char(haystack[end])
        )
        if before_ok and after_ok:
            return True
        start = haystack.find(needle, start + 1)
    return False


def _url_parts(url: str) -> tuple[list[str], list[str]]:
    """The query string and fragment of `url` as whole parts, and its query parameter values
    and fragment as values: percent-decoded, `+` read as a space, invisible characters removed
    (as `fetch.py` removes them from a page's text, so one hidden inside a query word cannot hide
    the echo), normalised as quotes are."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return [], []

    def clean(text: str) -> str:
        return normalize_text(strip_invisible(unquote_plus(text)))

    whole = [clean(parts.query), clean(parts.fragment)]
    values = [clean(value) for _, value in parse_qsl(parts.query, keep_blank_values=True)]
    values.append(whole[1])
    return [w for w in whole if w], [v for v in values if v]


def quote_echoes_url(quote: str, urls: Iterable[str]) -> bool:
    """True when a `read` quote repeats what the requester put in a URL (ADR-0023 section 1.2,
    B-089): the quote occurs in the query string or fragment of one of `urls`, or it contains
    one of their query parameter values, or a fragment, of at least 8 letters or digits (an echo
    quoted with the page's own words around it). Paths are not checked: news URLs repeat their
    headline, which may be quoted. True says the words may be the requester's own, not that the
    page did not also state them."""
    needle = normalize_text(quote)
    if not needle:
        return False
    for url in urls:
        whole, values = _url_parts(url)
        if any(needle in part for part in whole):
            return True
        if any(quote_letters(value) >= 8 and value in needle for value in values):
            return True
    return False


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
