"""In-memory reading-session recorder with a background flusher (docs/plan/phase-5.md P5-4, P-7, INV-23).

``note`` runs on the request path: it takes a lock, updates a dict and returns; it never touches the database and
never raises. A daemon thread (and ``close``) calls ``flush``: one ``BEGIN IMMEDIATE`` transaction of upserts on the
recorder's own connection (PERF-DB-009: batch commits, the HDD fsync is paid once per flush).

Locks: ``_lock`` guards the in-memory state and is held for microseconds. ``_write_lock`` serialises flushes and is
what ``forget`` waits on, so after ``forget`` returns no session noted before it can still be written (INV-23).
Per-profile (and per-work) generations let a flush that took its dirty set before a ``forget`` skip those sessions.
"""

from __future__ import annotations

import logging
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path
from typing import Any

from oneshelf.core import clock
from oneshelf.db.connection import connect, transaction
from oneshelf.history import history_repo
from oneshelf.history.types import HistorySession, HistorySink, ProgressNote
from oneshelf.settings import defaults

log = logging.getLogger(__name__)


@dataclass
class _Open:
    session: HistorySession
    last_at: float  # epoch seconds of the newest note
    dirty: bool = True


@dataclass(frozen=True)
class _Taken:
    session: HistorySession
    profile_gen: int
    work_gen: int


def _epoch(iso: str) -> float:
    return clock.from_iso(iso).timestamp()


class Recorder:
    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._open: OrderedDict[tuple[str, str], _Open] = OrderedDict()  # least recently noted first
        self._closed: dict[tuple[str, str], _Open] = {}  # closed by the open-sessions bound, awaiting a flush
        self._work_last: dict[tuple[str, str], float] = {}  # (profile, work) -> epoch of its newest note
        self._profile_gen: dict[str, int] = {}
        self._work_gen: dict[tuple[str, str], int] = {}
        self._tombstones: dict[str, set[str]] = {}  # session ids deleted while a flush may hold them
        self._flushing = 0
        self._conn: Any = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---- lifecycle ------------------------------------------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="history-flusher", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.wait(defaults.HISTORY_FLUSH_INTERVAL_S):
            try:
                self.flush()
            except Exception:  # noqa: BLE001  (a failed flush is retried at the next interval)
                log.warning("reading-history flush failed", exc_info=True)

    def close(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=10)
        try:
            self.flush()
        except Exception:  # noqa: BLE001  (history is best effort: shutdown must go on)
            log.warning("reading-history final flush failed", exc_info=True)
        finally:
            with self._write_lock:
                if self._conn is not None:
                    try:
                        self._conn.close()
                    except Exception:  # noqa: BLE001
                        log.warning("reading-history connection close failed", exc_info=True)
                    self._conn = None

    # ---- request path ---------------------------------------------------------------------------------------------------
    def note(self, note: ProgressNote) -> None:
        try:
            at = _epoch(note.at)
            key = (note.profile_id, note.unit_id)
            finished = note.state == "read" if note.finished is None else note.finished
            with self._lock:
                work_key = (note.profile_id, note.work_id)
                work_last = self._work_last.get(work_key)
                self._work_last[work_key] = at
                cur = self._open.get(key)
                if cur is not None and 0 <= at - cur.last_at <= defaults.HISTORY_SESSION_GAP_S:
                    s = cur.session
                    cur.session = replace(
                        s,
                        ended_at=note.at,
                        active_s=s.active_s + int(min(at - cur.last_at, defaults.HISTORY_ACTIVE_GAP_CAP_S)),
                        fraction_end=note.fraction,
                        completed=s.completed or finished,
                    )
                    cur.last_at = at
                    cur.dirty = True
                    self._open.move_to_end(key)
                    return
                if cur is not None:  # the gap passed: the old session is complete, keep it for the next flush
                    self._closed[(note.profile_id, cur.session.id)] = cur
                # The reader first writes when the reader moves, so the time on a chapter's first page would be lost:
                # it runs from the last write of the same work. A chapter marked read by hand is not reading.
                carried = 0
                if note.state == "partial" and work_last is not None:
                    gap = at - work_last
                    if 0 <= gap <= defaults.HISTORY_SESSION_GAP_S:
                        carried = int(min(gap, defaults.HISTORY_ACTIVE_GAP_CAP_S))
                started_at = note.at
                if carried:
                    started_at = clock.to_iso(clock.from_iso(note.at) - timedelta(seconds=carried))
                self._open[key] = _Open(
                    HistorySession(
                        id=uuid.uuid4().hex,
                        profile_id=note.profile_id,
                        unit_id=note.unit_id,
                        work_id=note.work_id,
                        started_at=started_at,
                        ended_at=note.at,
                        active_s=carried,
                        fraction_start=note.fraction,
                        fraction_end=note.fraction,
                        completed=finished,
                    ),
                    at,
                )
                self._open.move_to_end(key)
                while len(self._open) > defaults.HISTORY_OPEN_SESSIONS_MAX:
                    old_key, old = self._open.popitem(last=False)
                    if old.dirty:
                        self._closed[(old_key[0], old.session.id)] = old
        except Exception:  # noqa: BLE001  (never fail a progress write for history)
            log.warning("history note failed", exc_info=True)

    # ---- reads ----------------------------------------------------------------------------------------------------------
    def snapshot(self, profile_id: str) -> list[HistorySession]:
        with self._lock:
            pending = [
                o
                for o in (*self._open.values(), *self._closed.values())
                if o.session.profile_id == profile_id
            ]
            return [o.session for o in pending if o.dirty and (o.session.active_s > 0 or o.session.completed)]

    # ---- forget / flush -------------------------------------------------------------------------------------------------
    def forget(self, profile_id: str, work_id: str | None = None) -> None:
        with self._lock:
            if work_id is None:
                self._profile_gen[profile_id] = self._profile_gen.get(profile_id, 0) + 1
            else:
                k = (profile_id, work_id)
                self._work_gen[k] = self._work_gen.get(k, 0) + 1

            def match(o: _Open) -> bool:
                return o.session.profile_id == profile_id and (
                    work_id is None or o.session.work_id == work_id
                )

            for wk in [k for k in self._work_last if k[0] == profile_id and work_id in (None, k[1])]:
                del self._work_last[wk]
            for key in [k for k, o in self._open.items() if match(o)]:
                del self._open[key]
            for key in [k for k, o in self._closed.items() if match(o)]:
                del self._closed[key]
        with (
            self._write_lock
        ):  # waits for an in-flight flush; its matching sessions are skipped via the generations
            pass

    def forget_session(self, profile_id: str, session_id: str) -> None:
        with self._lock:
            self._tombstones.setdefault(profile_id, set()).add(session_id)
            for store in (self._open, self._closed):
                for key in [
                    k
                    for k, o in store.items()
                    if o.session.profile_id == profile_id and o.session.id == session_id
                ]:
                    self._work_last.pop((profile_id, store[key].session.work_id), None)  # a new start
                    del store[key]
        with self._write_lock:  # waits for an in-flight flush; it skips the id via the tombstone
            pass

    def _take_dirty(self) -> list[_Taken]:
        with self._lock:
            taken: list[_Taken] = []
            for o in (*self._open.values(), *self._closed.values()):
                if o.dirty:
                    s = o.session
                    taken.append(
                        _Taken(
                            s,
                            self._profile_gen.get(s.profile_id, 0),
                            self._work_gen.get((s.profile_id, s.work_id), 0),
                        )
                    )
                    o.dirty = False
            return taken

    def _redirty(self, taken: list[_Taken]) -> None:
        ids = {(t.session.profile_id, t.session.id) for t in taken}
        with self._lock:
            for o in (*self._open.values(), *self._closed.values()):
                if (o.session.profile_id, o.session.id) in ids:
                    o.dirty = True

    def flush(self) -> None:
        with self._lock:
            self._flushing += 1
        try:
            self._flush()
        finally:
            with self._lock:
                self._flushing -= 1
                if self._flushing == 0:  # no flush can still hold a deleted session
                    self._tombstones.clear()

    def _flush(self) -> None:
        taken = self._take_dirty()
        if not taken:
            self._drop_idle()
            return
        try:
            with self._write_lock:
                with self._lock:
                    keep = [
                        t.session
                        for t in taken
                        if (t.session.active_s > 0 or t.session.completed)  # a bare open is not history
                        and t.profile_gen == self._profile_gen.get(t.session.profile_id, 0)
                        and t.work_gen == self._work_gen.get((t.session.profile_id, t.session.work_id), 0)
                        and t.session.id not in self._tombstones.get(t.session.profile_id, ())
                    ]
                if keep:
                    if self._conn is None:
                        self._conn = connect(self._db_path)
                    conn = self._conn
                    pids = sorted({s.profile_id for s in keep})
                    existing = history_repo.existing_profiles(conn, pids)
                    enabled = history_repo.enabled_map(conn, pids)
                    live = [s for s in keep if s.profile_id in existing and enabled[s.profile_id]]
                    paused = {pid for pid in pids if pid in existing and not enabled[pid]}
                    if live:
                        with transaction(conn):
                            history_repo.upsert_sessions(conn, live)
                    if paused:  # history is off: nothing is kept for these profiles
                        with self._lock:
                            for pid in paused:
                                for key in [k for k in self._open if k[0] == pid]:
                                    del self._open[key]
                                for key in [k for k in self._closed if k[0] == pid]:
                                    del self._closed[key]
        except Exception:
            self._redirty(taken)
            raise
        self._drop_idle()

    def _drop_idle(self) -> None:
        """Forget flushed sessions that nothing can extend any more (idle longer than the gap)."""
        now = clock.now().timestamp()
        with self._lock:
            for key in [
                k
                for k, o in self._open.items()
                if not o.dirty and now - o.last_at > defaults.HISTORY_SESSION_GAP_S
            ]:
                del self._open[key]
            for wk in [k for k, at in self._work_last.items() if now - at > defaults.HISTORY_SESSION_GAP_S]:
                del self._work_last[wk]
            for key in [k for k, o in self._closed.items() if not o.dirty]:
                del self._closed[key]


def start_recorder(db_path: Path) -> HistorySink:
    recorder = Recorder(db_path)
    recorder.start()
    return recorder
