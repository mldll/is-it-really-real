"""Patterns and length limits for strings read from untrusted files (design rule 6).

Every string that intake reads from a subject file (metadata, C2PA manifests) is either checked
against one of the strict patterns here, and dropped when it does not match, or stored as
`UntrustedText` cut to a length limit with `bounded_text`. Never as a plain unbounded `str`.

Matching a pattern says only that a value has the expected form (a date written as EXIF writes
dates), not that the value is true. Imports the standard library and pydantic only (through
`irr_common.envelope`), so result models can use the patterns without Pillow.
"""

import re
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
