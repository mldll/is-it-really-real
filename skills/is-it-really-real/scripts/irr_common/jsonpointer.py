"""JSON pointers (RFC 6901): parse, escape and resolve against parsed JSON.

Evidence citing a JSON output names the one object it refers to with a pointer; the board
resolves it at add time and `check` resolves it again. Only existing values resolve: the `-`
array token ("after the last element") and out-of-range indices are errors.
"""

import re

__all__ = ["PointerError", "escape_token", "parse_pointer", "resolve_pointer"]

# Array index per RFC 6901 section 4: "0" or ASCII digits without a leading zero.
_INDEX_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_ESCAPE_RE = re.compile(r"~(?![01])")


class PointerError(ValueError):
    """A pointer is malformed or does not resolve to an existing value."""


def escape_token(token: str) -> str:
    """Return `token` escaped for use in a pointer (`~` -> `~0`, `/` -> `~1`)."""
    return token.replace("~", "~0").replace("/", "~1")


def parse_pointer(pointer: str) -> list[str]:
    """Split `pointer` into unescaped reference tokens; `""` (the whole document) gives `[]`.

    Raises PointerError if the pointer does not start with `/` or uses an escape other than
    `~0` and `~1`. `~1` is decoded before `~0`, so `~01` is the literal token `~1`.
    """
    if pointer == "":
        return []
    if not pointer.startswith("/"):
        raise PointerError(f"pointer must be empty or start with '/': {pointer!r}")
    tokens = pointer[1:].split("/")
    for token in tokens:
        if _ESCAPE_RE.search(token):
            raise PointerError(f"invalid escape in pointer {pointer!r} (only ~0 and ~1)")
    return [t.replace("~1", "/").replace("~0", "~") for t in tokens]


def resolve_pointer(document: object, pointer: str) -> object:
    """Return the value at `pointer` in `document` (parsed JSON: dicts, lists and scalars).

    Raises PointerError if the pointer is malformed, names a missing key, an array index that
    is not a canonical non-negative integer or is out of range, `-`, or descends into a scalar.
    A resolved value says only that the object exists, not what it means.
    """
    current = document
    for depth, token in enumerate(parse_pointer(pointer), start=1):
        if isinstance(current, dict):
            if token not in current:
                raise PointerError(f"pointer {pointer!r}: no key {token!r} at depth {depth}")
            current = current[token]
        elif isinstance(current, list):
            if not _INDEX_RE.fullmatch(token):
                raise PointerError(f"pointer {pointer!r}: {token!r} is not an array index")
            # Compared by length first: int() refuses strings over Python's digit limit.
            if len(token) > len(str(len(current))) or int(token) >= len(current):
                raise PointerError(
                    f"pointer {pointer!r}: index {token[:20]} out of range "
                    f"({len(current)} elements)"
                )
            current = current[int(token)]
        else:
            raise PointerError(f"pointer {pointer!r}: no value below depth {depth - 1}")
    return current
