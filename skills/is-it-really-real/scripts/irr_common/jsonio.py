"""Canonical JSON serialisation and atomic file writes.

Every JSON file a script writes goes through these two functions, so outputs are
byte-stable (same content -> same bytes) and never left half-written.
"""

import contextlib
import json
import os
import stat
import tempfile
from pathlib import Path

from irr_common.cli import RefusedError

# mkstemp creates 0600 files; outputs are ordinary readable files like any other write.
_FILE_MODE = 0o644


def canonical_dumps(obj: object) -> str:
    """Serialise `obj` as canonical JSON: sorted keys, 2-space indent, UTF-8 text, final newline.

    Equal content gives byte-identical output regardless of dict insertion order. Non-ASCII
    characters are kept as-is. NaN and infinity are rejected (ValueError) because they are not
    valid JSON. This does not sort lists: list order is part of the content.
    """
    return json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def atomic_write_text(path: Path, text: str) -> None:
    """Write `text` (UTF-8, `\\n` newlines) to `path` atomically; see `atomic_write_bytes`.

    Text that cannot be encoded raises before anything is written.
    """
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write `data` to `path` atomically.

    The data goes to a temporary file in the same directory, is fsynced, and then replaces
    `path` with an atomic rename. Readers see either the old content or the complete new content,
    never a partial file; on failure the temporary file is removed and the error re-raised.
    The file gets mode 0644. A read-only target (for example an input copy, see
    `RunDir.copy_input`) is refused with RefusedError (exit 4) and left unchanged, on every
    platform: POSIX would allow the replace, Windows would not. This does not create missing
    parent directories and does not guard against concurrent writers (the last replace wins);
    callers choose the path (see `RunDir.resolve_inside`).
    """
    with contextlib.suppress(FileNotFoundError):
        if not path.stat().st_mode & stat.S_IWUSR:
            raise RefusedError(
                f"refusing to replace a read-only file: {path}",
                hint="write the output to another path; read-only files in a run are inputs",
            )
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        tmp.chmod(_FILE_MODE)
        tmp.replace(path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()
        raise
    _fsync_directory(path.parent)


def _fsync_directory(directory: Path) -> None:
    """Persist the rename on POSIX file systems; a no-op where directories cannot be opened."""
    try:
        dir_fd = os.open(directory, os.O_RDONLY)
    except OSError:
        return
    try:
        with contextlib.suppress(OSError):
            os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
