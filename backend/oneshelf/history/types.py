"""History seam (CONTRACT, docs/plan/phase-5.md 4.5).

Progress writes (E36, E37) hand a ``ProgressNote`` to the app's ``HistorySink`` after they commit. The sink keeps
reading sessions **in memory** and writes them in one background transaction per flush (HISTORY_FLUSH_INTERVAL_S,
and at shutdown): no database write per page view or per progress PUT (P-7, PERF-DB-009). ``note`` must never block
or raise into the request; ``forget`` drops a profile's pending sessions (clear history, INV-23; profile deletion).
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


@runtime_checkable
class HistorySink(Protocol):
    def note(self, note: ProgressNote) -> None: ...

    def forget(self, profile_id: str, work_id: str | None = None) -> None: ...

    def flush(self) -> None: ...

    def close(self) -> None: ...


class NullHistorySink:
    """Records nothing. Used until P5-4's recorder is merged, and when the recorder cannot start."""

    def note(self, note: ProgressNote) -> None:
        return None

    def forget(self, profile_id: str, work_id: str | None = None) -> None:
        return None

    def flush(self) -> None:
        return None

    def close(self) -> None:
        return None


__all__ = ["HistorySink", "NullHistorySink", "ProgressNote"]
