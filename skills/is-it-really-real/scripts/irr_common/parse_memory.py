"""Parsed forms remembered within one process, keyed by the sha256 of the bytes (M11-04).

A claims run has hundreds of fetched pages, and each rule of the board that asks where a page
came from reads the run's fetch outputs and the output ledger again. The files are read and
hashed every time, so a file that changes between two reads is seen as it is; only the parsing
of bytes already parsed is saved. What is remembered therefore depends on nothing but the bytes:
never on a path, a run or a time.
"""

import hashlib
from collections import OrderedDict

__all__ = ["ParseMemory"]


class ParseMemory[T]:
    """The parsed forms of the byte strings seen last, up to `max_bytes` of those bytes.

    The caller passes the bytes themselves, never a hash of them, so no caller can file a parsed
    form under other bytes. `T` must be a value nobody can change, or the caller must hand out
    copies. Only a successful parse is stored: malformed bytes are parsed, and refused, each time.
    A remembered form says how the bytes parse, not that a file still holds them or that the
    ledger records them. It has no lock: the board reads its files from one thread.
    """

    def __init__(self, max_bytes: int) -> None:
        self._max_bytes = max_bytes
        self._held = 0
        self._parsed: OrderedDict[bytes, tuple[int, T]] = OrderedDict()

    def get(self, data: bytes) -> T | None:
        """The parsed form stored for exactly these bytes, or None."""
        key = hashlib.sha256(data).digest()
        found = self._parsed.get(key)
        if found is None:
            return None
        self._parsed.move_to_end(key)
        return found[1]

    def put(self, data: bytes, parsed: T) -> None:
        """Store `parsed` for `data`, dropping the forms used longest ago over the limit. Bytes
        larger than the whole limit are not stored."""
        if len(data) > self._max_bytes:
            return
        key = hashlib.sha256(data).digest()
        if key in self._parsed:
            self._held -= self._parsed.pop(key)[0]
        self._parsed[key] = (len(data), parsed)
        self._held += len(data)
        while self._held > self._max_bytes:
            _, (size, _) = self._parsed.popitem(last=False)
            self._held -= size
