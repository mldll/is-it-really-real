"""Patterns and length limits for strings read from untrusted files (design rule 6).

Every string that intake reads from a subject file (metadata, C2PA manifests) is either checked
against one of the strict patterns here, and dropped when it does not match, or stored as
`UntrustedText` cut to a length limit with `bounded_text`. Never as a plain unbounded `str`.

Matching a pattern says only that a value has the expected form (a date written as EXIF writes
dates), not that the value is true. Imports the standard library and pydantic only (through
`irr_common.envelope`), so result models can use the patterns without Pillow.
"""

import re
import unicodedata
from typing import NamedTuple

from irr_common.envelope import UntrustedText

# Patterns in the form pydantic accepts (`Field(pattern=...)`); Python code matches them with
# `matches`, which uses `re.fullmatch` (a `$` alone would also accept a trailing newline).
TAG_KEY_RE = r"^[A-Za-z0-9_-]{1,64}:[A-Za-z0-9_-]{1,128}$"  # `Group:Name`; names come from files
EXIF_DATETIME_RE = r"^[0-9]{4}:[0-9]{2}:[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}$"
OFFSET_RE = r"^[+-][0-9]{2}:[0-9]{2}$"
# C2PA manifests (M2-03). A time must carry its zone (RFC 3339); a fraction has 1-9 digits.
# Capitals occur in real custom actions ("c2pa.adjustedColor", M2-08) and are matched exactly.
ACTION_RE = r"^[A-Za-z0-9_.]{1,64}$"  # e.g. "c2pa.created"
SOURCE_TYPE_RE = r"^https?://[A-Za-z0-9./_-]{1,200}$"  # an IPTC digital source type URI
ISO_TIME_RE = (
    r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}"
    r"(\.[0-9]{1,9})?(Z|[+-][0-9]{2}:[0-9]{2})$"
)
LABEL_RE = r"^[A-Za-z0-9:._/-]{1,200}$"  # a manifest label, e.g. "urn:c2pa:<uuid>"
CODE_RE = r"^[A-Za-z0-9._]{1,100}$"  # a validation status code, e.g. "signingCredential.untrusted"

_COMPILED: dict[str, re.Pattern[str]] = {}


def matches(pattern: str, value: object) -> bool:
    """True when `value` is a string that matches `pattern` as a whole (ASCII, no newline)."""
    if not isinstance(value, str):
        return False
    compiled = _COMPILED.get(pattern)
    if compiled is None:
        compiled = _COMPILED[pattern] = re.compile(pattern.removeprefix("^").removesuffix("$"))
    return compiled.fullmatch(value) is not None


class Bounded(NamedTuple):
    """A bounded untrusted text and whether `bounded_text` had to cut it."""

    text: UntrustedText
    cut: bool


def bounded_text(value: str, max_chars: int) -> Bounded:
    """`value` as `UntrustedText` of at most `max_chars` code points.

    Characters that cannot be written as UTF-8 (lone surrogates from undecodable bytes) become
    `?`. `cut` is true when the value was longer than `max_chars`; callers turn it into their
    result's `truncated` flag. The text is kept as data: hidden and control characters are not
    removed here (renderers strip them, M2-06).
    """
    if max_chars < 1:
        raise ValueError(f"max_chars must be at least 1, got {max_chars}")
    clean = value.encode("utf-8", "replace").decode("utf-8")
    cut = len(clean) > max_chars
    return Bounded(UntrustedText(text=clean[:max_chars] if cut else clean), cut)


# Invisible in rendered text, or used to hide or disguise text (B-056): control, format,
# private-use and unassigned characters and line or paragraph separators by category, plus the
# variation selectors, the "filler" letters some fonts draw as nothing, and the default-ignorable
# nonspacing marks that render as nothing (U+034F combining grapheme joiner, U+17B4-17B5 Khmer
# inherent vowels, U+180B-180D and U+180F Mongolian free variation selectors): one inside a word
# hid "wrongly" from the ratings table's denials (ADR-0030 section 11, M6-18 audit).
INVISIBLE_CATEGORIES = frozenset({"Cc", "Cf", "Co", "Cn", "Zl", "Zp"})
INVISIBLE_CHARS = frozenset(
    {chr(c) for c in range(0xFE00, 0xFE10)}
    | {chr(c) for c in range(0xE0100, 0xE01F0)}
    | {"\u115f", "\u1160", "\u3164", "\uffa0", "\u2800"}
    | {"\u034f", "\u17b4", "\u17b5", "\u180b", "\u180c", "\u180d", "\u180f"}
)


def strip_invisible(text: str, *, multiline: bool = False) -> str:
    """`text` without invisible characters (`INVISIBLE_CATEGORIES`, `INVISIBLE_CHARS`).

    With `multiline`, line breaks (`\\n`, `\\r\\n`, `\\r`, U+2028, U+2029) become `\\n` and a
    tab becomes a space; otherwise they are removed like any control or separator character
    (callers that want a space there translate them first). What remains is still untrusted
    data: removing hidden characters makes text show what it is, not safe to follow.
    """
    if multiline:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        text = text.replace("\u2028", "\n").replace("\u2029", "\n").replace("\t", " ")
    return "".join(
        ch
        for ch in text
        if (multiline and ch == "\n")
        or (ch not in INVISIBLE_CHARS and unicodedata.category(ch) not in INVISIBLE_CATEGORIES)
    )


IPTC_SOURCE_TYPE_PREFIX = "http://cv.iptc.org/newscodes/digitalsourcetype/"
# ASCII only, case-insensitive in the scheme and host only (U+017F or U+0131 must not fold into `s`
# or `i`, and the path keeps its case), as ADR-0017 section 1 lists.
_IPTC_SPELLING = re.compile(
    r"(?:[Hh][Tt][Tt][Pp][Ss]?://[Cc][Vv]\.[Ii][Pp][Tt][Cc]\.[Oo][Rr][Gg]"
    r"/newscodes/digitalsourcetype/)?([A-Za-z]{1,80})/?",
    re.ASCII,
)


def normalise_source_type(value: str) -> str:
    """An IPTC digital source type in one form: `http://cv.iptc.org/newscodes/digitalsourcetype/
    <term>` (ADR-0017 section 1).

    `http` or `https`, any case in the scheme and host part, a trailing slash, and a bare term
    (`trainedAlgorithmicMedia`) all give that form; the term keeps its case (IPTC terms are
    case-sensitive). Nothing else is folded: surrounding whitespace or control characters leave
    the value as written (refused by `SOURCE_TYPE_RE` downstream). A value of another
    vocabulary is returned unchanged, so it stays visible and, not being a known type, blocks
    the capture tag.
    """
    match = _IPTC_SPELLING.fullmatch(value) if value.isascii() else None
    if match is None:
        return value
    return IPTC_SOURCE_TYPE_PREFIX + match.group(1)
