"""The nightly backup scheduler thread (plan 6 P3-5).

One daemon thread wakes every ``TICK_S`` and decides from the owner's settings (E55, read each tick, so a change
needs no restart) whether a slot (``backup_time``, server local time) has arrived. A slot that passed while the
server was down is made up ``BACKUP_CATCH_UP_DELAY_S`` after startup. A run goes in its own thread; there is never
more than one. The last error code stays in memory for E56.
"""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from oneshelf.api.schemas import BackupItem
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.files import backup as backup_mod
from oneshelf.files import household_repo
from oneshelf.files.household_repo import FilesSettings
from oneshelf.files.storage import StorageRoots
from oneshelf.files.types import RootState, StorageFull, StorageUnavailable
from oneshelf.settings import defaults

log = logging.getLogger("oneshelf.backup")

TICK_S = 60.0


@dataclass(frozen=True)
class SchedulerState:
    running: bool
    last_error_code: str | None
    next_run_at: str | None
    location_state: RootState


def _error_code(e: BaseException) -> str:
    if isinstance(e, StorageUnavailable):
        return "STORAGE_UNAVAILABLE"
    if isinstance(e, StorageFull):
        return "STORAGE_FULL"
    return "INTERNAL"


def _slot_on(day: datetime, at: str) -> datetime:
    hh, mm = at.split(":")
    slot = datetime.combine(day.date(), time(int(hh), int(mm)), tzinfo=day.tzinfo)
    if isinstance(
        day.tzinfo, ZoneInfo
    ):  # wall time in the zone: the offset is that day's, and a gap is normalised
        slot = slot.astimezone(UTC).astimezone(day.tzinfo)
    return slot


def _local_zone() -> tzinfo | None:
    """The server's IANA zone (``TZ`` or ``/etc/localtime``), so slots follow DST; ``None`` when unknown."""
    name = os.environ.get("TZ", "").lstrip(":")
    if not name:
        try:
            parts = Path("/etc/localtime").resolve().parts
            name = "/".join(parts[parts.index("zoneinfo") + 1 :]) if "zoneinfo" in parts else ""
        except OSError:
            name = ""
    try:
        return ZoneInfo(name) if name else None
    except (ZoneInfoNotFoundError, ValueError):
        return None


def _previous_slot(now: datetime, at: str) -> datetime:
    slot = _slot_on(now, at)
    return slot if slot <= now else _slot_on(now - timedelta(days=1), at)


def _next_slot(now: datetime, at: str) -> datetime:
    slot = _slot_on(now, at)
    return slot if slot > now else _slot_on(now + timedelta(days=1), at)


class BackupScheduler:
    def __init__(
        self,
        config: Config,
        roots: StorageRoots,
        *,
        run: Callable[..., BackupItem] = backup_mod.run_backup,
        local_now: Callable[[], datetime] | None = None,
        tick_s: float = TICK_S,
    ) -> None:
        self._config = config
        self._roots = roots
        self._run = run
        self._local_now = local_now or (lambda: clock.now().astimezone(_local_zone()))
        self._tick_s = tick_s
        self._lock = threading.Lock()
        self._running = False
        self._last_error: str | None = None
        self._worker: threading.Thread | None = None
        self._loop: threading.Thread | None = None
        self._stop = threading.Event()
        self._last_slot: datetime | None = None
        self._catch_up_at: datetime | None = None

    # ---- lifecycle ------------------------------------------------------------------------------------------
    def start(self) -> None:
        self.start_state()
        self._stop.clear()
        self._loop = threading.Thread(target=self._loop_body, name="backup-scheduler", daemon=True)
        self._loop.start()

    def stop(self) -> None:
        self._stop.set()
        if self._loop is not None:
            self._loop.join(timeout=5)
        self.join(timeout=30)

    def is_alive(self) -> bool:
        return self._loop is not None and self._loop.is_alive()

    def join(self, timeout: float | None = None) -> None:
        worker = self._worker
        if worker is not None:
            worker.join(timeout)

    def start_state(self) -> None:
        """Decide at startup whether the last slot was served (a backup at or after it exists) or is owed."""
        now = self._local_now()
        settings = self._settings()
        previous = _previous_slot(now, settings.backup_time)
        self._last_slot = previous
        newest = backup_mod.list_backups(self._backup_dir())
        served = bool(newest) and clock.from_iso(newest[0].created_at) >= previous
        self._catch_up_at = None
        if settings.backup_enabled and not served:
            self._catch_up_at = now + timedelta(seconds=defaults.BACKUP_CATCH_UP_DELAY_S)

    def _loop_body(self) -> None:
        while not self._stop.wait(self._tick_s):
            try:
                self.tick()
            except Exception:
                log.exception("backup scheduler tick failed")

    # ---- decisions ------------------------------------------------------------------------------------------
    def tick(self) -> None:
        now = self._local_now()
        settings = self._settings()
        if not settings.backup_enabled:
            self._catch_up_at = None
            self._last_slot = _previous_slot(now, settings.backup_time)
            return
        previous = _previous_slot(now, settings.backup_time)
        due = False
        if self._last_slot is None or previous > self._last_slot:
            self._last_slot = previous
            due = True
        if self._catch_up_at is not None and now >= self._catch_up_at:
            due = True
        if due:
            self._catch_up_at = None
            self.run_now()

    def run_now(self) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True
        self._worker = threading.Thread(target=self._run_once, name="backup-run", daemon=True)
        self._worker.start()
        return True

    def _run_once(self) -> None:
        try:
            self._run(self._config, self._roots)
            self._last_error = None
        except Exception as e:
            self._last_error = _error_code(e)
            log.warning(
                "backup failed: %s (%s)",
                self._last_error,
                type(e).__name__,
                exc_info=self._last_error == "INTERNAL",
            )
        finally:
            with self._lock:
                self._running = False

    # ---- E56 ------------------------------------------------------------------------------------------------
    def state(self) -> SchedulerState:
        settings = self._settings()
        next_run = (
            clock.to_iso(_next_slot(self._local_now(), settings.backup_time))
            if settings.backup_enabled
            else None
        )
        return SchedulerState(
            running=self._running,
            last_error_code=self._last_error,
            next_run_at=next_run,
            location_state=self._roots.status("backup").state,
        )

    def list_items(self) -> list[BackupItem]:
        status = self._roots.status("backup")
        if status.state == "unavailable":
            return []
        return backup_mod.list_backups(status.path)

    def _backup_dir(self) -> Path:
        return self._roots.status("backup").path

    def _settings(self) -> FilesSettings:
        conn = connect(self._config.db_path)
        try:
            return household_repo.get_files_settings(conn)
        finally:
            conn.close()
