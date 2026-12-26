"""History reads and clears (E93-E95; docs/plan/phase-5.md P5-4).

Reads merge the stored rows with the recorder's ``snapshot`` (a pending id replaces the stored row of the same id) and
never write (P-7). Works the profile may not see are left out (P-9); corrections are applied to work titles (INV-4).
Clearing calls ``HistorySink.forget`` first and then deletes ``reading_history`` rows only (INV-23).
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from oneshelf.api import schemas
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.history import history_repo, stats
from oneshelf.history.types import HistorySession, HistorySink
from oneshelf.organise import visibility
from oneshelf.organise.corrections import CorrectionStore, overlay_summary


# ---- cursor ----------------------------------------------------------------------------------------------------------
def encode_cursor(s: HistorySession) -> str:
    return base64.urlsafe_b64encode(f"{s.started_at}|{s.id}".encode()).decode().rstrip("=")


def decode_cursor(value: str) -> tuple[str, str]:
    try:
        raw = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)).decode()
        started_at, _, sid = raw.partition("|")
        clock.from_iso(started_at)
    except (binascii.Error, UnicodeDecodeError, ValueError) as e:
        raise ApiError(422, "VALIDATION_FAILED", "bad cursor") from e
    if not sid:
        raise ApiError(422, "VALIDATION_FAILED", "bad cursor")
    return started_at, sid


def _sorted(sessions: list[HistorySession]) -> list[HistorySession]:
    by_id = sorted(sessions, key=lambda s: s.id)
    return sorted(by_id, key=lambda s: s.started_at, reverse=True)  # stable: ties keep id ascending


def _after(s: HistorySession, cursor: tuple[str, str]) -> bool:
    return s.started_at < cursor[0] or (s.started_at == cursor[0] and s.id > cursor[1])


class _Visible:
    def __init__(self, conn: Any, profile_id: str) -> None:
        self._conn = conn
        self._vis = visibility.for_profile(conn, profile_id)
        self._memo: dict[str, bool] = {}

    def load(self, sessions: list[HistorySession]) -> None:
        """Ask about every work not yet known in one statement."""
        new = list({s.work_id for s in sessions} - self._memo.keys())
        if not new:
            return
        seen = self._vis.allowed_ids(self._conn, new)
        self._memo.update((work_id, work_id in seen) for work_id in new)

    def __call__(self, work_id: str) -> bool:
        return self._memo[work_id]


def _pending(conn: Any, sink: HistorySink, profile_id: str) -> list[HistorySession]:
    if not history_repo.history_enabled(conn, profile_id):
        return []
    return sink.snapshot(profile_id)


# ---- E93 -------------------------------------------------------------------------------------------------------------
def list_page(
    conn: Any,
    sink: HistorySink,
    store: CorrectionStore,
    profile_id: str,
    before: str | None,
    limit: int,
) -> schemas.HistoryPage:
    cursor = decode_cursor(before) if before else None
    pending = {s.id: s for s in _pending(conn, sink, profile_id)}
    visible = _Visible(conn, profile_id)
    candidates = [s for s in pending.values() if cursor is None or _after(s, cursor)]
    stored_after = cursor
    stored_done = False
    out: list[HistorySession] = []
    # fetch stored rows in batches until limit + 1 visible, merged entries are known (the +1 tells if there is more)
    while True:
        batch: list[HistorySession] = []
        if not stored_done:
            batch = history_repo.page(conn, profile_id, stored_after, limit + 1)
            if len(batch) < limit + 1:
                stored_done = True
            if batch:
                stored_after = (batch[-1].started_at, batch[-1].id)
        candidates += [s for s in batch if s.id not in pending]
        visible.load(candidates)
        merged = [s for s in _sorted(candidates) if visible(s.work_id)]
        # unfetched stored rows sort after the last fetched one, so only entries up to it are final
        last = stored_after
        final = merged if stored_done or last is None else [s for s in merged if not _after(s, last)]
        if len(final) > limit or stored_done:
            out = final
            break
    page, more = out[:limit], len(out) > limit
    return schemas.HistoryPage(
        items=_entries(conn, store, profile_id, page),
        next_before=encode_cursor(page[-1]) if more and page else None,
    )


def _entries(
    conn: Any, store: CorrectionStore, profile_id: str, sessions: list[HistorySession]
) -> list[schemas.HistoryEntry]:
    works = history_repo.work_cards(conn, sorted({s.work_id for s in sessions}))
    units = history_repo.unit_cards(conn, sorted({s.unit_id for s in sessions}))
    corrections = store.for_profile(conn, profile_id)
    items: list[schemas.HistoryEntry] = []
    for s in sessions:
        w, u = works.get(s.work_id), units.get(s.unit_id)
        if w is None or u is None:
            continue
        summary = schemas.WorkSummary(
            id=w.id, title=w.title, content_type=w.content_type, creator=w.creator, cover_id=w.cover_id
        )
        items.append(
            schemas.HistoryEntry(
                id=s.id,
                work=overlay_summary(summary, corrections.get(s.work_id)),
                unit=schemas.ContinueUnit(id=u.id, track_id=u.track_id, title=u.title, number=u.number),
                started_at=s.started_at,
                ended_at=s.ended_at,
                active_seconds=s.active_s,
                completed=s.completed,
            )
        )
    return items


# ---- clears ----------------------------------------------------------------------------------------------------------
def clear(conn: Any, sink: HistorySink, profile_id: str, work_id: str | None) -> None:
    if work_id is not None:
        visibility.require_work(conn, profile_id, work_id)
    sink.forget(profile_id, work_id)  # first: waits for an in-flight flush, so nothing can be written after
    with transaction(conn):
        if work_id is None:
            history_repo.delete_all(conn, profile_id)
        else:
            history_repo.delete_by_work(conn, profile_id, work_id)


def delete_one(conn: Any, sink: HistorySink, profile_id: str, session_id: str) -> None:
    pending = any(s.id == session_id for s in sink.snapshot(profile_id))
    if not pending and history_repo.get(conn, profile_id, session_id) is None:
        raise ApiError(404, "NOT_FOUND", "history entry not found")
    sink.forget_session(
        profile_id, session_id
    )  # first: the open session is dropped, a running flush skips it
    with transaction(conn):
        history_repo.delete_by_id(conn, profile_id, session_id)


# ---- E94 -------------------------------------------------------------------------------------------------------------
def reading_stats(
    conn: Any,
    sink: HistorySink,
    store: CorrectionStore,
    profile_id: str,
    range_: str,
    tz: ZoneInfo,
    now: datetime | None = None,
) -> schemas.ReadingStats:
    now = now or clock.now()
    stored = history_repo.since(conn, profile_id, None)  # streaks need days outside the range
    pending = {s.id: s for s in _pending(conn, sink, profile_id)}
    visible = _Visible(conn, profile_id)
    every = [*(s for s in stored if s.id not in pending), *pending.values()]
    visible.load(every)
    sessions = [s for s in every if visible(s.work_id)]
    result = stats.compute(sessions, range_, tz, now)
    cards = history_repo.work_cards(conn, [w for w, _ in result.top_works])
    corrections = store.for_profile(conn, profile_id)
    top = []
    for work_id, seconds in result.top_works:
        c = cards.get(work_id)
        if c is None:
            continue
        summary = schemas.WorkSummary(
            id=c.id, title=c.title, content_type=c.content_type, creator=c.creator, cover_id=c.cover_id
        )
        top.append(
            schemas.StatsWork(work=overlay_summary(summary, corrections.get(work_id)), active_seconds=seconds)
        )
    return schemas.ReadingStats(
        range=range_,
        tz=tz.key,
        active_seconds=result.active_seconds,
        sessions=result.sessions,
        days_read=result.days_read,
        units_completed=result.units_completed,
        works_read=result.works_read,
        current_streak_days=result.current_streak_days,
        longest_streak_days=result.longest_streak_days,
        top_works=top,
    )


# ---- E95 -------------------------------------------------------------------------------------------------------------
def get_settings(conn: Any, profile_id: str) -> schemas.HistorySettings:
    return schemas.HistorySettings(enabled=history_repo.history_enabled(conn, profile_id))


def put_settings(conn: Any, sink: HistorySink, profile_id: str, enabled: bool) -> schemas.HistorySettings:
    was = history_repo.history_enabled(conn, profile_id)
    with transaction(conn):
        history_repo.set_history_enabled(conn, profile_id, enabled)
    if was != enabled:
        # after the commit, on pause and on resume: pending sessions (and any noted while paused) are dropped;
        # stored rows stay until the user clears them
        sink.forget(profile_id)
    return schemas.HistorySettings(enabled=enabled)
