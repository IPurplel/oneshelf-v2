"""The content store: staging, journalled commit/delete, recovery (plan 4.3; ARCHITECTURE 8.7).

The ``ContentStore`` protocol lives in ``files.types`` (a contract file) and is re-exported here.
``ContentStoreImpl(config, roots, local_index)`` implements it. Nothing here is on a reader's hot path: readers use
``LocalIndex`` and ``path_of`` (no I/O). A root that is not ``ok`` is never written to (INV-18).
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import sqlite3
import threading
from pathlib import Path, PurePosixPath
from typing import Any

from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import content_repo, household_repo
from oneshelf.files.journal import Journal, fsync_dir, fsync_file
from oneshelf.files.local_index import LocalIndex
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import (
    ContentStore,
    LocalFile,
    Origin,
    RecoveryReport,
    RootState,
    RootStatus,
    StagedFile,
    StorageFull,
    StorageUnavailable,
)
from oneshelf.settings import defaults

__all__ = ["ContentStore", "ContentStoreImpl"]

log = logging.getLogger("oneshelf.content")
_JOB_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class ContentStoreImpl:
    def __init__(self, config: Config, roots: StorageRoots, local_index: LocalIndex) -> None:
        self._config = config
        self._roots = roots
        self._index = local_index
        self._journal = Journal()
        self._lock = threading.RLock()  # commit, delete and recover never interleave
        self._strays: tuple[str, ...] = ()
        self._scan_thread: threading.Thread | None = None
        self._last_state: RootState = roots.status("content").state
        roots.add_listener(self._on_root_state)

    # ---- test hook ---------------------------------------------------------------------------
    @property
    def _crash_at(self) -> str | None:
        return self._journal.crash_at

    @_crash_at.setter
    def _crash_at(self, point: str | None) -> None:
        self._journal.crash_at = point

    # ---- layout ------------------------------------------------------------------------------
    @property
    def root(self) -> Path:
        return self._config.content_dir

    @property
    def _staging_root(self) -> Path:
        return self.root / defaults.CONTENT_STAGING_DIR

    def status(self) -> RootStatus:
        return self._roots.status("content")

    def path_of(self, entry: LocalFile) -> Path:
        return self.root / entry.rel_path

    def _require_ok(self, *, adopt: bool = True) -> bool:
        """True when the root is ok. ``adopt``: write the marker of a fresh root (the first staging only);
        otherwise an unadopted root returns False and nothing is written. Raises ``StorageUnavailable``."""
        if adopt:
            self._roots.ensure_marker("content")  # adopts a fresh root; raises StorageUnavailable otherwise
        else:
            state = self._roots.check("content")
            if state == "unavailable" or self._roots.blocked_reason is not None:
                raise StorageUnavailable("content")
            if state != "ok":
                return False
        if self._index.root_state != "ok":
            self._index.set_root_state("ok")
        return True

    # ---- staging and space -------------------------------------------------------------------
    def staging_dir(self, job_id: str) -> Path:
        if not _JOB_ID.match(job_id):
            raise ValueError("bad job id")
        self._require_ok()
        d = self._staging_root / job_id
        d.mkdir(parents=True, exist_ok=True)
        return d

    def discard_staging(self, job_id: str) -> None:
        if _JOB_ID.match(job_id):
            shutil.rmtree(self._staging_root / job_id, ignore_errors=True)

    def ensure_space(self, need_bytes: int) -> None:
        self._require_ok(adopt=False)  # the marker waits for the first staging
        free = self._roots.status("content").free_bytes
        conn = connect(self._config.db_path)
        try:
            floor = household_repo.get_files_settings(conn).content_min_free_bytes
        finally:
            conn.close()
        if free is None or free - need_bytes < floor:
            raise StorageFull(f"{need_bytes} bytes would leave less than {floor} free")

    # ---- commit ------------------------------------------------------------------------------
    def _check_rel(self, target_rel: str) -> str:
        p = PurePosixPath(target_rel)
        if (
            not target_rel
            or p.is_absolute()
            or ".." in p.parts
            or "\\" in target_rel
            or len(p.parts) < 2
            or p.parts[0] != defaults.CONTENT_LIBRARY_DIR
        ):
            raise ValueError("target outside the library folder")
        return p.as_posix()

    def _distinct(self, conn: Any, rel: str, unit_id: str) -> str:
        p = PurePosixPath(rel)
        n, candidate = 1, rel
        while True:
            owner = content_repo.rel_path_owner(conn, candidate)
            taken = (owner is not None and owner != unit_id) or (
                owner is None and (self.root / candidate).exists()
            )
            if not taken:
                return candidate
            n += 1
            candidate = (p.parent / f"{p.stem} ({n}){p.suffix}").as_posix()

    def commit(
        self, conn: Any, staged: StagedFile, *, unit_id: str, target_rel: str, origin: Origin
    ) -> LocalFile:
        with self._lock:
            return self._commit(conn, staged, unit_id=unit_id, target_rel=target_rel, origin=origin)

    def _commit(
        self, conn: Any, staged: StagedFile, *, unit_id: str, target_rel: str, origin: Origin
    ) -> LocalFile:
        rel = self._check_rel(target_rel)
        self._require_ok()
        staging = self._staging_root.resolve()
        staged_abs = staged.path.resolve()
        if staging not in staged_abs.parents:
            raise ValueError("staged file is not inside the staging folder")
        previous = self._index.get(unit_id)
        rel = self._distinct(conn, rel, unit_id)
        j = self._journal
        fsync_file(staged.path)
        fsync_file_dir = staged.path.parent
        fsync_dir(fsync_file_dir)
        j.point("after_fsync")
        entry = LocalFile(
            unit_id=unit_id,
            rel_path=rel,
            format=staged.format,
            size_bytes=staged.size_bytes,
            sha256=staged.sha256,
            page_names=tuple(staged.page_names),
            page_count=staged.page_count,
            origin=origin,
            created_at=clock.now_iso(),
        )
        op_id = j.begin_add(conn, entry, staged_abs.relative_to(self.root.resolve()).as_posix())
        j.point("after_op_row")
        j.place(staged.path, self.root / rel)
        j.point("after_rename")
        j.finish_add(conn, op_id, entry)
        j.point("after_db")
        self._index.put(entry)
        if previous is not None and previous.rel_path != rel:
            try:  # the replaced file; a failure leaves a stray, which is reported
                self.path_of(previous).unlink(missing_ok=True)
            except OSError:
                log.warning("could not remove the replaced file %s", previous.rel_path)
        return entry

    # ---- delete ------------------------------------------------------------------------------
    def delete(self, conn: Any, unit_id: str) -> bool:
        with self._lock:
            return self._delete(conn, unit_id)

    def _delete(self, conn: Any, unit_id: str) -> bool:
        if not self._require_ok(adopt=False):
            return False  # an unadopted root holds nothing
        entry = self._index.get(unit_id)
        if entry is None:
            return False
        j = self._journal
        self._index.remove(unit_id)
        op_id = j.begin_delete(conn, unit_id, entry.rel_path)
        try:
            j.point("delete_after_op_row")
            j.unlink(self.path_of(entry), self.root / defaults.CONTENT_LIBRARY_DIR)
        except OSError:
            content_repo.drop_op(conn, op_id)
            self._index.put(entry)
            raise
        j.point("delete_after_unlink")
        j.finish_delete(conn, op_id, unit_id, entry.rel_path)
        j.point("delete_after_db")
        return True

    # ---- recovery ----------------------------------------------------------------------------
    def recover(self, conn: Any, *, sync_strays: bool = False) -> RecoveryReport:
        """Startup (and when the disk returns). Idempotent. Does nothing unless the content root is ``ok``;
        the stray scan is a background job unless ``sync_strays`` (tests, CLI). One bad op never stops the
        others or the start: an op whose unit is gone is dropped (its file stays, reported as a stray), any
        other error leaves the op pending and is counted in ``failed``."""
        with self._lock:
            return self._recover(conn, sync_strays=sync_strays)

    def _recover(self, conn: Any, *, sync_strays: bool) -> RecoveryReport:
        if self._roots.blocked_reason is not None or self._roots.status("content").state != "ok":
            return RecoveryReport()
        adds = deletes = failed = 0
        requeued: list[str] = []
        for op in content_repo.list_ops(conn):
            try:
                outcome = self._recover_op(conn, op)
            except sqlite3.IntegrityError:
                log.warning("journal op %s refers to a unit that no longer exists; dropped", op.id)
                content_repo.drop_op(conn, op.id)
                continue
            except Exception:
                log.warning("journal op %s could not be recovered; left pending", op.id, exc_info=True)
                failed += 1
                continue
            if outcome == "add":
                adds += 1
            elif outcome == "delete":
                deletes += 1
            else:
                requeued.append(op.unit_id)
        self._remove_orphan_staging(conn)
        strays: tuple[str, ...] = ()
        if sync_strays:
            strays = self.scan_strays(conn)
        else:
            self._start_background_scan()
        return RecoveryReport(adds, deletes, tuple(requeued), strays, failed)

    def _recover_op(self, conn: Any, op: Any) -> str:
        j = self._journal
        target = self.root / op.rel_path
        if op.op == "add":
            entry = content_repo.entry_of_op(op)
            staged = self.root / op.staged_path if op.staged_path else None
            if staged is not None and staged.is_file():
                j.place(staged, target)
            elif target.is_file() and target.stat().st_size == entry.size_bytes:
                pass
            else:
                content_repo.drop_op(conn, op.id)
                content_repo.requeue_download_jobs(conn, op.unit_id)
                return "requeued"
            j.finish_add(conn, op.id, entry)
            return "add"
        j.unlink(target, self.root / defaults.CONTENT_LIBRARY_DIR)
        j.finish_delete(conn, op.id, op.unit_id, op.rel_path)
        return "delete"

    def _remove_orphan_staging(self, conn: Any) -> None:
        try:
            dirs = [d for d in self._staging_root.iterdir() if d.is_dir()]
        except OSError:
            return
        active = content_repo.active_job_ids(conn)
        for d in dirs:
            if d.name not in active:
                shutil.rmtree(d, ignore_errors=True)

    # ---- strays ------------------------------------------------------------------------------
    @property
    def strays(self) -> tuple[str, ...]:
        return self._strays

    def scan_strays(self, conn: Any) -> tuple[str, ...]:
        """Files under ``library/`` that have no ``local_files`` row. Reported, never deleted."""
        known = content_repo.all_rel_paths(conn)
        library = self.root / defaults.CONTENT_LIBRARY_DIR
        found: list[str] = []
        stack = [library]
        while stack:
            d = stack.pop()
            try:
                with os.scandir(d) as it:
                    for e in it:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(Path(e.path))
                        elif e.is_file(follow_symlinks=False):
                            rel = Path(e.path).relative_to(self.root).as_posix()
                            if rel not in known:
                                found.append(rel)
            except OSError:
                continue
        self._strays = tuple(sorted(found))
        return self._strays

    def _start_background_scan(self) -> None:
        def run() -> None:
            c = connect(self._config.db_path)
            try:
                self.scan_strays(c)
            except Exception:
                log.warning("stray scan failed", exc_info=True)
            finally:
                c.close()

        self._scan_thread = threading.Thread(target=run, name="stray-scan", daemon=True)
        self._scan_thread.start()

    def wait_for_scan(self, timeout: float) -> None:
        t = self._scan_thread
        if t is not None:
            t.join(timeout)

    # ---- the disk returns --------------------------------------------------------------------
    def _on_root_state(self, state: RootState) -> None:
        was, self._last_state = self._last_state, state
        if state != "ok" or was == "ok":
            return
        conn = connect(self._config.db_path)  # the recheck thread's own connection
        try:
            self.recover(conn)
            self._index.reload(conn)
        except Exception:
            log.warning("journal recovery after the disk returned failed", exc_info=True)
        finally:
            conn.close()
