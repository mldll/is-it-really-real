"""JSON pointers (RFC 6901): parse, escape and resolve against parsed JSON.

Evidence citing a JSON output names the one object it refers to with a pointer; the board
resolves it at add time and `check` resolves it again. Only existing values resolve: the `-`
array token ("after the last element") and out-of-range indices are errors.

`msys_rewrite_candidates` undoes Git for Windows' argument rewriting (MSYS turns `/result/x` into
`C:/Program Files/Git/result/x`); the caller keeps a candidate only if it resolves.
"""

import re

__all__ = [
    "PointerError",
    "escape_token",
    "msys_rewrite_candidates",
    "parse_pointer",
    "resolve_pointer",
]

# Array index per RFC 6901 section 4: "0" or ASCII digits without a leading zero.
_INDEX_RE = re.compile(r"^(0|[1-9][0-9]*)$")
_ESCAPE_RE = re.compile(r"~(?![01])")
_DRIVE_RE = re.compile(r"^[A-Za-z]:$")
# The last folder of a Git for Windows install, which MSYS puts before a rewritten argument.
_INSTALL_FOLDER = "git"
# Longer values are not read as rewrites (a real pointer of this board is far shorter); the
# split costs O(n) per `Git` folder, so the bound keeps it fast.
MAX_REWRITE_CHARS = 4096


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


def msys_rewrite_candidates(value: str) -> list[tuple[str, str]]:
    """The pointers `value` may have been before Git Bash rewrote it, as (prefix, pointer) pairs.

    Git for Windows (MSYS) converts an argument that starts with `/` into a Windows path under
    its install directory: `/result/x` becomes `C:/Program Files/Git/result/x`. A candidate is
    every split of `value` into a prefix of a drive letter and non-empty folders ending in one
    named `Git` (any case), and a non-empty rest, which gives the pointer `/<rest>`; the
    leftmost split comes first. The separator is `/`; only a value without any `/` is split at
    `\\` (the same path written with backslashes). MSYS writes its prefix with `/`, so a
    backslash in a value that has one is part of a key and stays (`.../Git/result/a\\b` gives
    `/result/a\\b`). A value that is a pointer already (empty or starting with `/`), or one longer
    than MAX_REWRITE_CHARS, gives none.

    A candidate is only a guess: it does not say the value was rewritten, nor that the pointer
    resolves. The caller must keep one only if it resolves in the cited file.
    """
    if value == "" or value.startswith("/") or len(value) > MAX_REWRITE_CHARS:
        return []
    separator = "/" if "/" in value else "\\"
    parts = value.split(separator)
    if not _DRIVE_RE.fullmatch(parts[0]):
        return []
    found: list[tuple[str, str]] = []
    for index in range(1, len(parts) - 1):
        if parts[index] == "":
            break  # an empty folder name (`C://Git`) is no install path
        rest = "/".join(parts[index + 1 :])
        if parts[index].casefold() == _INSTALL_FOLDER and rest != "":
            found.append(("/".join(parts[: index + 1]), "/" + rest))
    return found
