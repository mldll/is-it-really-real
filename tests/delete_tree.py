"""Deleting a folder in a test, read-only files included (task M11-08).

A run's input is read-only (`RunDir.create`), and Windows deletes no read-only file, so
`shutil.rmtree` alone fails there on a run.
"""

import os
import shutil
import stat
from collections.abc import Callable
from pathlib import Path


def _clear_and_retry(delete: Callable[..., object], name: str, error: BaseException) -> None:
    """Clear the read-only flag of a file or folder that could not be deleted, then delete it. A
    link keeps its flag: `chmod` would change what it points to."""
    path = Path(name)
    if delete not in (os.unlink, os.rmdir) or path.is_symlink() or path.is_junction():
        raise error
    path.chmod(stat.S_IWRITE)
    delete(path)


def delete_tree(tree: Path) -> None:
    """Delete `tree` and all in it. A symbolic link or a junction in it is deleted itself; what it
    points to stays as it is."""
    shutil.rmtree(tree, onexc=_clear_and_retry)
