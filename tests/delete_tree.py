"""Deleting a folder in a test, read-only files included (task M11-08).

A run's input is read-only (`RunDir.create`), and Windows deletes no read-only file, so
`shutil.rmtree` alone fails there on a run. Linux asks for the folder's permission only.
"""

import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path


def _clear_and_retry(delete: Callable[..., object], name: str, error: BaseException) -> None:
    """Clear the read-only flag of what could not be deleted, then delete it. The flag of a link is
    its own: what it points to is not touched."""
    if delete not in (os.unlink, os.rmdir) or os.chmod not in os.supports_follow_symlinks:
        raise error
    Path(name).chmod(stat.S_IWRITE, follow_symlinks=False)
    delete(name)


def delete_tree(tree: Path) -> None:
    """Delete `tree` and all in it. A symbolic link or a junction in it is deleted itself; what it
    points to stays as it is. (A hard link is the file itself: on Windows the flag of a read-only
    one is cleared under its other names too.)"""
    shutil.rmtree(tree, onexc=_clear_and_retry)
