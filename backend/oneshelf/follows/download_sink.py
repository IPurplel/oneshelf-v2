"""``DownloadReleaseSink``: "download new releases" for follows that opted in (INV-9; docs/plan/phase-4.md P4-12).

Phase 4 ships the ``ReleaseSink`` seam; this is its phase-3 implementation. A release only ever becomes a download
job through phase 3's own gate: the household source policy (O-16, ``DOWNLOADS_NEVER``) and ``eligibility.check``
for the profile that follows (content filter, hidden sources, readable kind, not already local or queued). The
checker calls ``on_releases`` after its transaction committed, in the scheduler thread; nothing here runs on a
read path. It never raises: a failure is logged and counted, and the follow check carries on.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from oneshelf.core.caches import Caches
from oneshelf.db.connection import connect
from oneshelf.files import eligibility, jobs_repo, limits
from oneshelf.files.household_repo import get_files_settings, source_download_allowed
from oneshelf.files.local_index import LocalIndex
from oneshelf.follows.types import ProfileRelease
from oneshelf.sources.base import SourceRegistry

log = logging.getLogger("oneshelf.follows.download_sink")


class _Waker(Protocol):
    def wake(self) -> None: ...


class DownloadReleaseSink:
    def __init__(
        self,
        db_path: Path,
        registry: SourceRegistry,
        local_index: LocalIndex,
        engine: _Waker,
        caches: Caches | None,
    ) -> None:
        self._db_path = db_path
        self._registry = registry
        self._index = local_index
        self._engine = engine
        self._caches = caches
        self._lock = threading.Lock()
        self.queued = 0  # counters for logs and tests
        self.skipped = 0
        self.failures = 0

    def download_allowed(self, source_id: str) -> bool:
        """May a follow of this source opt in (E62): the household policy allows permanent copies of it."""
        try:
            conn = connect(self._db_path)
            try:
                settings = get_files_settings(conn)
            finally:
                conn.close()
            return source_download_allowed(settings, source_id) and self._known(source_id)
        except Exception:  # noqa: BLE001  (a settings read failure means "not allowed", never a 500)
            log.warning("download sink: reading the files settings failed", exc_info=True)
            return False

    def on_releases(self, conn: Any, releases: Sequence[ProfileRelease]) -> None:
        queued = skipped = failures = 0
        try:
            settings = get_files_settings(conn)
        except Exception:  # noqa: BLE001
            log.warning("download sink: reading the files settings failed", exc_info=True)
            self._count(0, 0, 1)
            return
        for release in releases:
            if not release.download_new:
                continue  # INV-9: only an explicit per-follow opt-in downloads
            for unit_id in release.unit_ids:
                try:
                    verdict = eligibility.check(
                        conn,
                        self._registry,
                        self._index,
                        settings,
                        release.profile_id,
                        unit_id,
                        caches=self._caches,
                    )
                    if verdict != "ok" or limits.refusal(conn, release.profile_id) is not None:
                        skipped += 1
                        continue
                    # autocommit connection: each insert is its own transaction
                    if jobs_repo.insert_download(conn, unit_id, release.profile_id) is None:
                        skipped += 1  # another request queued it meanwhile
                    else:
                        queued += 1
                except Exception:  # noqa: BLE001  (one bad unit never stops the others)
                    failures += 1
                    log.warning("download sink: queueing unit %s failed", unit_id, exc_info=True)
        if queued:
            try:
                self._engine.wake()
            except Exception:  # noqa: BLE001
                failures += 1
                log.warning("download sink: waking the download engine failed", exc_info=True)
        self._count(queued, skipped, failures)
        if queued or failures:
            log.info("download sink: %d queued, %d skipped, %d failed", queued, skipped, failures)

    def _known(self, source_id: str) -> bool:
        with contextlib.suppress(KeyError):
            self._registry.info(source_id)
            return True
        return False

    def _count(self, queued: int, skipped: int, failures: int) -> None:
        with self._lock:
            self.queued += queued
            self.skipped += skipped
            self.failures += failures
