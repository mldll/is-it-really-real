"""Quote normalisation and verification for `read` evidence (EVIDENCE-RULES section 4).

A `read` item must quote text that occurs in the file it cites. Quote and file text are both
normalised (`normalize_text`) and compared as substrings that start and end on word
boundaries: no stemming and no fuzzy matching, so a missing word, a typo or a quote cut out of
a longer word ("authentic" in "inauthentic") does not match. A match says that the words are
in the file, not that they are true or that the file is trustworthy.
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
# Raw HTML in Markdown (a comment or a tag; not an autolink such as <https://...>): its text
# may be invisible to a reader, so it cannot back a quote until visible-text extraction (M3-02).
_RAW_HTML_RE = re.compile(r"<!--|</?[A-Za-z][A-Za-z0-9-]*(?=[\s/>])")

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
    return " ".join(folded.translate(_PUNCTUATION).split())


def _contains_words(haystack: str, needle: str) -> bool:
    """True if `needle` occurs in `haystack` without starting or ending inside a word.

    Both are normalised. A boundary is required only where the needle itself starts or ends
    with a letter or digit: a quote ending in "." may be followed by anything.
    """
    if not needle:
        return False
    start = haystack.find(needle)
    while start != -1:
        end = start + len(needle)
        before_ok = not needle[0].isalnum() or start == 0 or not haystack[start - 1].isalnum()
        after_ok = not needle[-1].isalnum() or end == len(haystack) or not haystack[end].isalnum()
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
    if suffix == ".md" and _RAW_HTML_RE.search(text):
        raise BadInputError(
            f"{name} contains raw HTML, whose text may be hidden from readers",
            hint="cite the page's extracted visible text (.txt) instead",
        )
    return _contains_words(normalize_text(text), needle)


def quote_in_file(path: Path, quote: str, *, pointer: str | None = None) -> bool:
    """True if the normalised `quote` occurs in the file at `path` after normalisation, without
    starting or ending inside a word.

    `.txt` and `.md` files are searched as one text (UTF-8, BOM ignored); a `.md` file with raw
    HTML (comments or tags) is refused. `.json` files are searched one string value at a time,
    so a quote never matches across two values, keys or JSON syntax; in an output envelope only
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
