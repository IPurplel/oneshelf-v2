"""The commit journal over ``file_ops`` (plan 4.3 "Journal"; ARCHITECTURE 8.7). Used only by ``ContentStoreImpl``.

Add: fsync(file), fsync(staging dir) -> journal row (one commit) -> mkdir + ``os.replace`` + fsync(target dir) ->
one transaction (``local_files`` row + op removed) -> ``LocalIndex.put``.
Delete: ``LocalIndex.remove`` + journal row -> unlink + fsync(dir) -> one transaction (row + op removed).
Every step is idempotent, so recovery may rerun any suffix. Crash points are injectable for tests only.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from oneshelf.core.ids import new_id
from oneshelf.files import content_repo
from oneshelf.files.types import LocalFile

ADD_POINTS = ("after_fsync", "after_op_row", "after_rename", "after_db")
DELETE_POINTS = ("delete_after_op_row", "delete_after_unlink", "delete_after_db")


class SimulatedCrash(BaseException):  # noqa: N818  (BaseException on purpose: no ``except Exception`` swallows it)
    """Raised at an injected crash point (tests only)."""


def fsync_file(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def fsync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Journal:
    def __init__(self) -> None:
        self.crash_at: str | None = None  # tests only

    def point(self, name: str) -> None:
        if self.crash_at == name:
            raise SimulatedCrash(name)

    # ---- add ---------------------------------------------------------------------------------
    def begin_add(self, conn: Any, entry: LocalFile, staged_rel: str) -> str:
        op_id = new_id()
        content_repo.insert_add_op(conn, op_id, entry, staged_rel)
        return op_id

    def place(self, staged: Path, target: Path) -> None:
        """Step 3: ``mkdir -p`` the folder (fsync each folder it created), atomic rename, fsync the folder."""
        missing: list[Path] = []
        for d in (target.parent, *target.parent.parents):
            if d.exists():
                break
            missing.append(d)
        target.parent.mkdir(parents=True, exist_ok=True)
        for d in reversed(missing):  # top down: each new folder's entry lives in its parent
            fsync_dir(d.parent)
        os.replace(staged, target)
        fsync_dir(target.parent)

    def finish_add(self, conn: Any, op_id: str, entry: LocalFile) -> None:
        content_repo.finish_add(conn, op_id, entry)

    # ---- delete ------------------------------------------------------------------------------
    def begin_delete(self, conn: Any, unit_id: str, rel_path: str) -> str:
        op_id = new_id()
        content_repo.insert_delete_op(conn, op_id, unit_id, rel_path)
        return op_id

    def unlink(self, target: Path, library: Path) -> None:
        """Step 2: unlink (a missing file is fine), fsync the folder, then drop folders left empty."""
        target.unlink(missing_ok=True)
        parent = target.parent
        if parent.is_dir():
            fsync_dir(parent)
        while parent != library and library in parent.parents:
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent
        if parent.is_dir():
            fsync_dir(parent)

    def finish_delete(self, conn: Any, op_id: str, unit_id: str, rel_path: str) -> None:
        content_repo.finish_delete(conn, op_id, unit_id, rel_path)
