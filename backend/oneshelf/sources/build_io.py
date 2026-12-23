"""Where index builds write. The data disk also holds ``oneshelf.db``, whose every commit waits for an fsync: a
build that writes and syncs heavily beside it makes writers there give up ("database is locked"). So builds do
their scratch work under ``cache_dir/build/<source id>`` and only the finished index is put on the data disk.
"""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
import sqlite3
from pathlib import Path

from oneshelf.settings import defaults


def scratch_db(path: Path) -> sqlite3.Connection:
    """A build's own staging or half-written database: it can be rebuilt, so nothing waits for the disk. The
    journal stays on, so a build cut by a restart of the server still resumes. Never for ``oneshelf.db``."""
    db = sqlite3.connect(path)
    db.execute("PRAGMA synchronous=OFF")
    return db


def cache_reserve(work_dir: Path) -> int:
    """Room on the cache disk that the caches may still grow into (their caps less what they hold now), so a
    build there does not leave them short. Zero for a work dir that is not ``<cache_dir>/build/<id>``."""
    if work_dir.parent.name != "build":
        return 0
    root, builds = work_dir.parent.parent, work_dir.parent
    used = 0
    for folder, subfolders, names in os.walk(root):
        if Path(folder) == root:
            subfolders[:] = [d for d in subfolders if d != builds.name]
        for name in names:
            with contextlib.suppress(OSError):  # the caches add and evict files meanwhile
                used += os.stat(os.path.join(folder, name)).st_size
    caps = defaults.CACHE_PAGES_MAX_BYTES + defaults.CACHE_BOOKS_MAX_BYTES + defaults.BOOK_OFFLINE_MAX_BYTES
    return max(0, caps - used)


def empty_dir(work_dir: Path | None, default: Path) -> Path:
    """``work_dir``, made and emptied: what is in it was left by a build of this source that a stopped server
    cut off. Only for a build that starts over each time. Without a work dir, ``default`` as it is."""
    if work_dir is None:
        default.mkdir(parents=True, exist_ok=True)
        return default
    shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    return work_dir


def _sync(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _copy(src: Path, dest: Path) -> None:
    """Synced in steps: a large copy left in the page cache would be flushed at once, in the way of other
    writers to that disk. Not started when it would leave that disk (the database's) nearly full."""
    if shutil.disk_usage(dest.parent).free < src.stat().st_size + defaults.BUILD_KEEP_FREE_BYTES:
        raise OSError(errno.ENOSPC, "not enough free space for the finished index", str(dest.parent))
    with src.open("rb") as source, dest.open("wb") as out:
        while chunk := source.read(defaults.BUILD_COPY_SYNC_BYTES):
            out.write(chunk)
            out.flush()
            os.fdatasync(out.fileno())
        os.fsync(out.fileno())


def install(src: Path, dest: Path) -> None:
    """Put the finished file ``src`` in ``dest``'s place, atomically for readers of ``dest``, and on disk. The
    two may be on different file systems."""
    _sync(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.replace(src, dest)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        near = dest.with_name(dest.name + ".new")
        try:
            _copy(src, near)
            os.replace(near, dest)
        finally:
            near.unlink(missing_ok=True)
        src.unlink()
    _sync(dest.parent)
