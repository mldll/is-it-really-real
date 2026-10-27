"""Quote normalisation and verification for `read` evidence (EVIDENCE-RULES section 4).

A `read` item must quote text that occurs in the file it cites. Quote and file text are both
normalised (`normalize_text`) and compared as substrings that start and end on word
boundaries: no stemming and no fuzzy matching, so a missing word, a typo or a quote cut out of
a longer word ("authentic" in "inauthentic") does not match. Characters a reader does not see
(format characters such as a soft hyphen or a zero-width space, and in Markdown the emphasis
markers `*`, `_`, `~`) do not make a word boundary: "in\u00adauthentic" is one word. A match
says that the words are in the file, not that they are true or that the file is trustworthy.
"""

import re
import unicodedata
from collections.abc import Iterator
from pathlib import Path

from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import parse_json_bytes
from irr_common.jsonpointer import PointerError, resolve_pointer

__all__ = [
    "MAX_TEXT_BYTES",
    "QUOTE_FILE_SUFFIXES",
    "check_quote_suffix",
    "normalize_text",
    "quote_in_bytes",
    "quote_in_file",
]

# Retrieved pages and outputs are far smaller; a larger file is refused (exit 4), not scanned.
MAX_TEXT_BYTES = 16 * 1024 * 1024
QUOTE_FILE_SUFFIXES = (".txt", ".md", ".json")
_HTML_SUFFIXES = (".html", ".htm", ".xhtml")
# Markdown whose text a reader may not see, or sees otherwise than written, so it cannot back
# a quote until visible-text extraction (M3-02): raw HTML (comments, processing instructions,
# declarations, CDATA, tags; not an autolink such as <https://...>), character references
# (`&shy;` renders as an invisible soft hyphen) and link reference definitions (never rendered;
# `[//]: # (...)` is the usual Markdown comment).
_HIDDEN_MD_RE = re.compile(
    r"<[!?]|</?[A-Za-z][A-Za-z0-9-]*(?=[\s/>])"
    r"|&(?:[A-Za-z][A-Za-z0-9]*|#[0-9]+|#[xX][0-9A-Fa-f]+);"
    r"|^ {0,3}\[[^\]\n]+\]:",
    re.MULTILINE,
)
# Whitespace runs as Unicode defines them (White_Space). `str.split()` also splits at the
# ASCII separators U+001C-U+001F, which are not whitespace, so a regex is used instead.
_WHITESPACE_RE = re.compile(r"[^\S\x1c-\x1f]+")
# Emphasis delimiters, invisible in rendered Markdown (also inside a word, `in*authentic*`).
_MD_MARKUP = frozenset("*_~")

# Applied after NFKC and casefolding. Single and double quote marks stay distinct.
_PUNCTUATION = str.maketrans(
    {
        **dict.fromkeys("\u2018\u2019\u201a\u201b\u2039\u203a", "'"),
        **dict.fromkeys("\u201c\u201d\u201e\u201f\u00ab\u00bb", '"'),
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63", "-"),
    }
)


def normalize_text(s: str) -> str:
    """Normalise text for quote matching: NFKC, casefold, unify quotes and dashes, collapse
    whitespace runs to one space and trim the ends.

    Nothing else changes: punctuation, word forms and invisible characters (such as zero-width
    spaces) are kept, so two strings that differ in them still differ. Idempotent.
    """
    folded = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", s).casefold())
    return " ".join(part for part in _WHITESPACE_RE.split(folded.translate(_PUNCTUATION)) if part)


def _inside_word(haystack: str, index: int, step: int, markdown: bool) -> bool:
    """Whether the first visible character from `index` in direction `step` (+1 or -1) is a
    letter or digit. Format characters (soft hyphen, zero-width space, word joiner, ...) and,
    in Markdown, emphasis markers are skipped: they do not separate words for a reader."""
    while 0 <= index < len(haystack):
        ch = haystack[index]
        if unicodedata.category(ch) != "Cf" and not (markdown and ch in _MD_MARKUP):
            return ch.isalnum()
        index += step
    return False


def _contains_words(haystack: str, needle: str, *, markdown: bool = False) -> bool:
    """True if `needle` occurs in `haystack` without starting or ending inside a word.

    Both are normalised. A boundary is required only where the needle itself starts or ends
    with a letter or digit: a quote ending in "." may be followed by anything. Invisible
    characters next to the match do not count as a boundary (`_inside_word`).
    """
    if not needle:
        return False
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        before_ok = not needle[0].isalnum() or not _inside_word(haystack, start - 1, -1, markdown)
        after_ok = not needle[-1].isalnum() or not _inside_word(haystack, end, 1, markdown)
        if before_ok and after_ok:
            return True
        start = haystack.find(needle, start + 1)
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

    BadInputError (exit 2) for HTML (cite the extracted visible text, M3-02) and for any type
    other than `.txt`, `.md` and `.json`.
    """
    suffix = Path(name).suffix.lower()
    if suffix in _HTML_SUFFIXES:
        raise BadInputError(
            f"cannot verify a quote in HTML markup: {name}",
            hint="cite the page's extracted visible text (.txt) instead of the .html file",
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
    if suffix == ".md" and _HIDDEN_MD_RE.search(text):
        raise BadInputError(
            f"{name} contains raw HTML, character references or link reference definitions, "
            "whose text may be hidden from readers",
            hint="cite the page's extracted visible text (.txt) instead",
        )
    return _contains_words(normalize_text(text), needle, markdown=suffix == ".md")


def quote_in_file(path: Path, quote: str, *, pointer: str | None = None) -> bool:
    """True if the normalised `quote` occurs in the file at `path` after normalisation, without
    starting or ending inside a word.

    `.txt` and `.md` files are searched as one text (UTF-8, BOM ignored); a `.md` file with raw
    HTML, character references or link reference definitions is refused (`_HIDDEN_MD_RE`).
    `.json` files are searched one string value at a time, so a quote never matches across two
    values, keys or JSON syntax; in an output envelope only
    `result` is searched, and with `pointer` only the values below the object it names (which
    must then lie in `/result`). Suffixes are compared case-insensitively. Raises BadInputError
    (exit 2) for other file types (HTML until visible-text extraction exists, M3-02),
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
