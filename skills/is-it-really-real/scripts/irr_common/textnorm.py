"""Quote normalisation and verification for `read` evidence (EVIDENCE-RULES section 4).

A `read` item must quote text that occurs in the file it cites. Quote and file text are both
normalised (`normalize_text`) and compared as plain substrings: no stemming and no fuzzy
matching, so a missing word or a typo does not match. A match says that the words are in the
file, not that they are true or that the file is trustworthy.
"""

import unicodedata
from collections.abc import Iterator
from pathlib import Path

from irr_common.cli import BadInputError, RefusedError
from irr_common.envelope import load_json
from irr_common.jsonpointer import PointerError, resolve_pointer

__all__ = ["MAX_TEXT_BYTES", "QUOTE_FILE_SUFFIXES", "normalize_text", "quote_in_file"]

# Retrieved pages and outputs are far smaller; a larger file is refused (exit 4), not scanned.
MAX_TEXT_BYTES = 16 * 1024 * 1024
QUOTE_FILE_SUFFIXES = (".txt", ".md", ".json")
_HTML_SUFFIXES = (".html", ".htm", ".xhtml")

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


def _read_text(path: Path) -> str:
    size = path.stat().st_size
    if size > MAX_TEXT_BYTES:
        raise RefusedError(
            f"{path}: {size} bytes is over the {MAX_TEXT_BYTES}-byte limit for quoted files",
            hint="cite a smaller extract of the document",
        )
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as err:
        raise BadInputError(f"{path}: not UTF-8 text") from err
    except OSError as err:
        raise BadInputError(f"{path}: cannot read file: {err.strerror or err}") from err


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


def quote_in_file(path: Path, quote: str, *, pointer: str | None = None) -> bool:
    """True if the normalised `quote` occurs in the file at `path` after normalisation.

    `.txt` and `.md` files are searched as one text (UTF-8, BOM ignored). `.json` files are
    searched one string value at a time, so a quote never matches across two values, keys or
    JSON syntax; with `pointer`, only the values below the object it names are searched.
    Suffixes are compared case-insensitively. Raises BadInputError (exit 2) for other file
    types (HTML until visible-text extraction exists, M3-02), undecodable text, invalid JSON or
    an unresolvable pointer, and RefusedError (exit 4) for files over MAX_TEXT_BYTES.
    True means the words are in the file, not that the file is right or relevant.
    """
    suffix = path.suffix.lower()
    if suffix in _HTML_SUFFIXES:
        raise BadInputError(
            f"cannot verify a quote in HTML markup: {path.name}",
            hint="cite the page's extracted visible text (.txt) instead of the .html file",
        )
    if suffix not in QUOTE_FILE_SUFFIXES:
        raise BadInputError(
            f"cannot verify a quote in a {suffix or 'suffix-less'} file: {path.name}",
            hint=f"quotes are checked in {', '.join(QUOTE_FILE_SUFFIXES)} files",
        )
    needle = normalize_text(quote)
    if suffix != ".json":
        if pointer is not None:
            raise BadInputError(f"a pointer applies only to .json files, not {path.name}")
        return needle in normalize_text(_read_text(path))
    _read_text(path)  # size and encoding checks before parsing
    document = load_json(path)
    if pointer is not None:
        try:
            document = resolve_pointer(document, pointer)
        except PointerError as err:
            raise BadInputError(f"{path.name}: {err}") from err
    return any(needle in normalize_text(value) for value in _string_values(document))
