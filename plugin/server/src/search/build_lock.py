"""One semantic index build at a time per card database, across every process on the machine.

Two builds on one database interleave their per-chunk commits, and each classifies cards against
the hashes it loaded when it started. A plain build that loaded them before a ``rebuild`` dropped
the index goes on skipping cards the new index no longer holds, then clears the build-incomplete
flag (:func:`~src.search.schema.clear_index_build_incomplete`) while the rebuild is still filling
it, so both search tools answer over a part of the cards. Two MCP sessions, or the
``build_card_embeddings.py`` script beside one, can each start a build on the same ``cards.db``,
so the guard is an OS file lock next to the database rather than anything held in one process.

The lock follows the companion's instance lock (``src/companion/app/singleton.py``, which this
leaf may not import): ``flock`` on POSIX, never ``lockf``, because record locks belong to the
process and a second build in the same server process would get one too; ``msvcrt.LK_NBLCK`` on
Windows, never ``LK_LOCK``, which retries for ten seconds. The kernel drops the lock when the
holder dies, so a crashed build never leaves the database locked. The file holds nothing and is
left in place: deleting it would let a build that opened the old file and one that opens a new
file each hold "the" lock.
"""

import errno
import logging
import os
import sqlite3
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

logger = logging.getLogger(__name__)

LOCK_SUFFIX = ".index-build.lock"
"""Appended to the database file's name to name its build lock (``cards.db.index-build.lock``)."""

_LOCK_BYTES = 1

_CONTENTION_ERRNOS = frozenset({errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK, errno.EDEADLK})
"""The errnos that mean another build holds the lock; any other lock failure propagates."""


class IndexBuildInProgressError(RuntimeError):
    """Another semantic index build holds this card database's build lock."""


def build_lock_path(conn: sqlite3.Connection) -> Path | None:
    """Return the build lock's path for the database ``conn`` is open on.

    Args:
        conn: A ``sqlite3.Connection`` on the card database.

    Returns:
        The database file's path with :data:`LOCK_SUFFIX` appended, or ``None`` for an in-memory
        or temporary database, which no other connection can reach.
    """
    for _seq, name, file in conn.execute("PRAGMA database_list").fetchall():
        if name == "main":
            return Path(file + LOCK_SUFFIX) if file else None
    return None


@contextmanager
def index_build_lock(conn: sqlite3.Connection) -> Iterator[None]:
    """Hold the card database's build lock for the body, or refuse at once if it is taken.

    Args:
        conn: A ``sqlite3.Connection`` on the card database the build will write.

    Yields:
        Nothing; the lock is held until the body exits, by return or by raise.

    Raises:
        IndexBuildInProgressError: If another build, in this process or any other, holds the lock.
        OSError: If the lock file cannot be opened, or the lock call fails for any reason other
            than contention (a filesystem that cannot lock).
    """
    path = build_lock_path(conn)
    if path is None:
        yield
        return
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            if sys.platform == "win32":
                msvcrt.locking(fd, msvcrt.LK_NBLCK, _LOCK_BYTES)
            else:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno not in _CONTENTION_ERRNOS:
                raise
            raise IndexBuildInProgressError(
                f"Another semantic index build holds this card database's build lock ({path})"
            ) from exc
        logger.debug("Index build lock acquired at %s", path)
        try:
            yield
        finally:
            if sys.platform == "win32":
                try:
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, _LOCK_BYTES)
                except OSError:
                    logger.debug("Explicit unlock of %s failed", path, exc_info=True)
    finally:
        os.close(fd)
