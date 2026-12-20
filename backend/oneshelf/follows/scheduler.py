"""The follow scheduler thread (P4-4; docs/plan/phase-4.md P4-4)."""

from __future__ import annotations

import logging
import random
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

from oneshelf.core import clock
from oneshelf.db.connection import connect, transaction
from oneshelf.events.types import EventPublisher
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.checker import FollowChecker
from oneshelf.follows.types import DueTrack, ReleaseSink
from oneshelf.library import catalog_trust
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceRegistry

log = logging.getLogger("oneshelf.follows.scheduler")

STOP_JOIN_S = 5.0


class FollowScheduler:
    """Every FOLLOW_SCHEDULER_TICK_S: due watches, grouped by source, checked at BACKGROUND priority.

    P4-4 keeps these signatures (``follows.runtime`` and E69 depend on them)."""

    def __init__(
        self,
        db_path: Path,
        registry: SourceRegistry,
        *,
        publisher: EventPublisher,
        sink: ReleaseSink,
        is_refreshing: Callable[[str], bool] = lambda _track_id: False,
        rng: random.Random | None = None,
        checker: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        start_delay_s: float | None = None,
        tick_s: float | None = None,
    ) -> None:
        self._db_path = db_path
        rng = rng or random.Random()  # noqa: S311  (jitter, not security)
        self._checker = checker or FollowChecker(
            db_path, registry, publisher=publisher, sink=sink, is_refreshing=is_refreshing, rng=rng
        )
        self._sleep = sleep
        self._start_delay_s = (
            defaults.FOLLOW_SCHEDULER_START_DELAY_S if start_delay_s is None else start_delay_s
        )
        self._tick_s = defaults.FOLLOW_SCHEDULER_TICK_S if tick_s is None else tick_s
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_sweep: float | None = None

    # ---- thread ------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="follow-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
        t = self._thread
        if t is not None:
            t.join(STOP_JOIN_S)
        self._thread = None

    def wake(self) -> None:
        self._wake.set()

    def _loop(self) -> None:
        if self._stop.wait(self._start_delay_s):
            return
        while not self._stop.is_set():
            try:
                self.run_due()
                if self._sweep_due():
                    self.sweep()
            except Exception:
                log.exception("follow scheduler tick failed")
            self._wake.wait(self._tick_s)
            self._wake.clear()

    def _sweep_due(self) -> bool:
        now = time.monotonic()
        if self._last_sweep is None or now - self._last_sweep >= defaults.FOLLOW_SWEEP_INTERVAL_S:
            self._last_sweep = now
            return True
        return False

    # ---- one pass ----------------------------------------------------------------------------
    def run_due(self) -> int:
        """One pass in the calling thread (tests): check every due track; returns how many were checked."""
        conn = connect(self._db_path)
        try:
            now = clock.now()
            due = watch_repo.due(conn, now=clock.to_iso(now), limit=defaults.FOLLOW_CHECK_BATCH)
            if not due:
                return 0  # idle: one indexed SELECT (F-6)
            groups: dict[str, list[tuple[str, bool]]] = {}
            for d in due:
                groups.setdefault(d.source_id, []).append((d.track_id, self._needs_full(conn, d, now)))
        finally:
            conn.close()
        checked = 0
        with ThreadPoolExecutor(
            max_workers=defaults.FOLLOW_CHECK_PARALLEL_SOURCES, thread_name_prefix="follow-check"
        ) as pool:
            for n in pool.map(self._run_group, groups.values()):
                checked += n
        return checked

    @staticmethod
    def _needs_full(conn: Any, d: DueTrack, now: Any) -> bool:
        if d.baseline_at is None or d.last_full_at is None:
            return True
        if catalog_trust.get_state(conn, d.track_id).state == "suspicious":
            return True
        age = (now - clock.from_iso(d.last_full_at)).total_seconds()
        return age > defaults.FOLLOW_FULL_CHECK_EVERY_S

    def _run_group(self, items: list[tuple[str, bool]]) -> int:
        """One source: its checks run in sequence with spacing, so the source never sees parallel checks."""
        done = 0
        for i, (track_id, full) in enumerate(items):
            if self._stop.is_set():
                break
            if i:
                self._sleep(defaults.FOLLOW_CHECK_SPACING_S)
            try:
                self._checker.check(track_id, full=full)
            except Exception:
                log.exception("follow check of track %s failed", track_id)
            done += 1
        return done

    # ---- E69 ---------------------------------------------------------------------------------
    def request_check(self, track_id: str) -> str | None:
        """E69: make the track due now unless it was checked less than FOLLOW_MANUAL_CHECK_MIN_S ago. Returns the
        new ``next_check_at`` (ISO) when queued, else None."""
        conn = connect(self._db_path)
        try:
            now = clock.now()
            iso = clock.to_iso(now)
            with transaction(conn):
                w = watch_repo.get(conn, track_id)
                if w is None:
                    return None
                if w.last_check_at is not None:
                    since = (now - clock.from_iso(w.last_check_at)).total_seconds()
                    if since < defaults.FOLLOW_MANUAL_CHECK_MIN_S:
                        return None
                watch_repo.set_next_check(conn, track_id, iso, now=iso)
        finally:
            conn.close()
        self.wake()
        return iso

    # ---- sweep -------------------------------------------------------------------------------
    def sweep(self) -> None:
        """Hourly household upkeep: expired unfollows, orphan watches, old notifications."""
        conn = connect(self._db_path)
        try:
            now = clock.now()
            with transaction(conn):
                follows_repo.purge_removed(
                    conn, removed_before=clock.to_iso(now - timedelta(seconds=defaults.FOLLOW_UNDO_WINDOW_S))
                )
                watch_repo.drop_orphans(conn)
            self._prune_notifications(conn, now)
        finally:
            conn.close()

    @staticmethod
    def _prune_notifications(conn: Any, now: Any) -> None:
        try:
            from oneshelf.notifications import service

            prune = getattr(service, "prune", None)
            if prune is not None:  # P4-5; it manages its own transaction
                prune(conn, clock.to_iso(now))
        except Exception:
            log.exception("notification prune failed")
