"""History seam (CONTRACT, docs/plan/phase-5.md 4.5).

Progress writes (E36, E37) hand a ``ProgressNote`` to the app's ``HistorySink`` after they commit. The sink keeps
reading sessions **in memory** and writes them in one background transaction per flush (HISTORY_FLUSH_INTERVAL_S,
and at shutdown): no database write per page view or per progress PUT (P-7, PERF-DB-009). ``note`` must never block
or raise into the request; ``forget`` drops a profile's pending sessions (clear history, INV-23; profile deletion)
and returns only once no session noted before the call can still be written (it waits for an in-flight flush), so
the caller's DELETE that follows leaves nothing behind. ``forget_session`` does the same for one session id (removing a
single history entry): the session is dropped whether or not it is dirty and a flush that took it earlier skips it, so
the deleted entry is never written again. History reads (E93/E94) merge ``snapshot`` (the profile's
unflushed sessions) with the stored rows instead of flushing: reads never write.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class ProgressNote:
    profile_id: str
    unit_id: str
    work_id: str
    state: str  # 'unread' | 'partial' | 'read' after the write
    fraction: float | None
    at: str  # ISO-8601 UTC, the progress row's updated_at
    finished: bool | None = None  # this write finished the unit; None = state == 'read'


@dataclass(frozen=True)
class HistorySession:
    """One reading session: the shape of a ``reading_history`` row (pending in memory or stored)."""

    id: str
    profile_id: str
    unit_id: str
    work_id: str
    started_at: str
    ended_at: str
    active_s: int
    fraction_start: float | None
    fraction_end: float | None
    completed: bool


@runtime_checkable
class HistorySink(Protocol):
    def note(self, note: ProgressNote) -> None: ...

    def forget(self, profile_id: str, work_id: str | None = None) -> None: ...

    def forget_session(self, profile_id: str, session_id: str) -> None: ...

    def flush(self) -> None: ...

    def snapshot(self, profile_id: str) -> list[HistorySession]: ...

    def close(self) -> None: ...


class NullHistorySink:
    """Records nothing. Used until P5-4's recorder is merged, and when the recorder cannot start."""

    def note(self, note: ProgressNote) -> None:
        return None

    def forget(self, profile_id: str, work_id: str | None = None) -> None:
        return None

    def forget_session(self, profile_id: str, session_id: str) -> None:
        return None

    def flush(self) -> None:
        return None

    def snapshot(self, profile_id: str) -> list[HistorySession]:
        return []

    def close(self) -> None:
        return None


__all__ = ["HistorySession", "HistorySink", "NullHistorySink", "ProgressNote"]
