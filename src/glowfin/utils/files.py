"""Deleting folders Glowfin made (clones, snapshots, indexes) on every platform."""

from __future__ import annotations

import os
import shutil
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from glowfin.utils.logger import get_logger

log = get_logger(__name__)

_DELETES = (os.unlink, os.remove, os.rmdir)


def remove_tree(path: str | Path) -> bool:
    """Delete ``path`` and everything in it; a missing path is fine.

    Windows refuses to delete read-only files, and git marks its object files read-only, so
    those are made writable and deleted again. Whatever still can't be deleted (on Windows, a
    file another program has open) is left and logged rather than raised. Returns whether the
    path is gone.
    """
    target = Path(path)
    if not os.path.lexists(target):
        return True
    failed: list[str] = []

    def retry_writable(func: Callable[..., Any], failed_path: str, _exc: object) -> None:
        if func in _DELETES:
            try:
                # Add write permission, keeping the rest (on Windows: clear the read-only flag).
                os.chmod(failed_path, os.lstat(failed_path).st_mode | stat.S_IWRITE)
                func(failed_path)
                return
            except OSError:
                pass
        failed.append(str(failed_path))

    if sys.version_info >= (3, 12):
        shutil.rmtree(target, onexc=retry_writable)
    else:
        shutil.rmtree(target, onerror=retry_writable)
    if failed:
        log.warning(
            "Could not delete %d item(s) in %s (first: %s); close programs using it and delete "
            "the folder by hand.",
            len(failed),
            target,
            failed[0],
        )
    return not os.path.lexists(target)
