"""Private folder for the uploaded PDF copies, deleted even after a sudden close.

Each running program holds a lock on its own folder. The operating system releases
the lock when the program ends in any way, so a folder that can be locked belongs to
a program that is gone and its copies can be deleted.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4

if os.name == "nt":
    import msvcrt
else:
    import fcntl

TEMPORARY_ROOT = Path(tempfile.gettempdir()).resolve() / "resumidor-obsidian"
SESSION_PREFIX = "session-"

logger = logging.getLogger(__name__)


class TemporarySession:
    def __init__(self, root: Path = TEMPORARY_ROOT) -> None:
        self._root = root
        self.folder = root / f"{SESSION_PREFIX}{uuid4().hex}"
        self._lock: BinaryIO | None = None

    def open(self) -> None:
        """Create the folder and delete those of programs that are no longer running."""
        self._root.mkdir(parents=True, exist_ok=True)
        self._lock = _try_lock(_lock_path(self.folder))  # first: nobody deletes it
        self.folder.mkdir()
        for folder in self._root.glob(f"{SESSION_PREFIX}*"):
            if folder != self.folder and folder.is_dir():
                _delete_if_abandoned(folder)

    def close(self) -> None:
        if self._lock:
            _delete_and_unlock(self.folder, self._lock)
            self._lock = None


def _lock_path(folder: Path) -> Path:
    return folder.with_name(f"{folder.name}.lock")


def _try_lock(path: Path) -> BinaryIO | None:
    """None when a running program holds the lock."""
    lock = path.open("ab")
    try:
        if os.name == "nt":
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def _delete_if_abandoned(folder: Path) -> None:
    try:
        lock = _try_lock(_lock_path(folder))
    except OSError:
        logger.warning("Could not check temporary folder %s", folder, exc_info=True)
        return
    if lock:
        _delete_and_unlock(folder, lock)


def _delete_and_unlock(folder: Path, lock: BinaryIO) -> None:
    try:
        shutil.rmtree(folder)
    except OSError:  # e.g. an antivirus reading a copy: the next start tries again
        logger.warning("Could not delete temporary folder %s", folder, exc_info=True)
    lock.close()
    try:
        _lock_path(folder).unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not delete the lock of %s", folder, exc_info=True)
