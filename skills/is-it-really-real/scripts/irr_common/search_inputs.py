"""What the text-search scripts read from their caller (`factcheck.py`, M5-03; `search.py`,
M9-07): external texts and queries cleaned for a record, language codes, results files. Moved
here from `factcheck.py` unchanged. Cleaning removes invisible characters and cuts; the text stays
untrusted data.
"""

import re
from pathlib import Path

from irr_common.cli import BadInputError
from irr_common.envelope import UntrustedText
from irr_common.factcheck_model import LANGUAGE_RE, QUERY_CHARS
from irr_common.untrusted import bounded_text, strip_invisible

__all__ = ["check_language", "clean_query", "clean_text", "is_language", "read_text_file"]

_LANGUAGE = re.compile(LANGUAGE_RE.removeprefix("^").removesuffix("$"))


def clean_text(value: str | None, max_chars: int) -> UntrustedText | None:
    """External text for the record: invisible characters removed, whitespace collapsed, cut
    to `max_chars`; None when nothing is left. It stays untrusted data."""
    if not value:
        return None
    text = " ".join(strip_invisible(value, multiline=True).split())
    return bounded_text(text, max_chars).text if text else None


def clean_query(value: str) -> str:
    """A query as it is searched and recorded (cleaned as `clean_text`, at most QUERY_CHARS).
    Raises BadInputError (exit 2) when nothing is left."""
    cleaned = clean_text(value, QUERY_CHARS)
    if cleaned is None:
        raise BadInputError("the query is empty")
    return cleaned.text


def is_language(value: str) -> bool:
    """Whether `value` has the form of a language code (`en`, `pt-BR`); not that it exists."""
    return _LANGUAGE.fullmatch(value) is not None


def check_language(language: str | None) -> str | None:
    """`language` when it has the form of a language code (or is None), else BadInputError."""
    if language is not None and not is_language(language):
        raise BadInputError(f"--language must be a language code such as en or pt-BR: {language!r}")
    return language


def read_text_file(results: Path, limit: int) -> bytes:
    """The bytes of a results file: a regular file of at most `limit` bytes of UTF-8 text, else
    BadInputError (exit 2), as `revsearch.py import`."""
    if not results.is_file():
        raise BadInputError(f"results file not found or not a regular file: {results}")
    try:
        with results.open("rb") as handle:
            data = handle.read(limit + 1)
    except OSError as err:
        raise BadInputError(f"cannot read results file {results}: {err.strerror or err}") from err
    if len(data) > limit:
        raise BadInputError(f"results file over {limit} bytes: {results}")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as err:
        raise BadInputError(f"results file is not UTF-8 text: {results}") from err
    return data
