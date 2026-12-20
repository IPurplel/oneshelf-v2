"""Shared HistorySink fake for phase-5 tests (plan 4.5): records what the app hands the sink."""

from __future__ import annotations

from oneshelf.history.types import HistorySession, ProgressNote


class RecordingSink:
    """Keeps every note and forget call; ``pending`` is what ``snapshot`` returns (set it in a test)."""

    def __init__(self) -> None:
        self.notes: list[ProgressNote] = []
        self.forgotten: list[tuple[str, str | None]] = []
        self.forgotten_sessions: list[tuple[str, str]] = []
        self.pending: list[HistorySession] = []
        self.flushes = 0
        self.closed = False

    def note(self, note: ProgressNote) -> None:
        self.notes.append(note)

    def forget(self, profile_id: str, work_id: str | None = None) -> None:
        self.forgotten.append((profile_id, work_id))
        self.pending = [
            s
            for s in self.pending
            if not (s.profile_id == profile_id and (work_id is None or s.work_id == work_id))
        ]

    def forget_session(self, profile_id: str, session_id: str) -> None:
        self.forgotten_sessions.append((profile_id, session_id))
        self.pending = [s for s in self.pending if not (s.profile_id == profile_id and s.id == session_id)]

    def flush(self) -> None:
        self.flushes += 1

    def snapshot(self, profile_id: str) -> list[HistorySession]:
        return [s for s in self.pending if s.profile_id == profile_id]

    def close(self) -> None:
        self.closed = True


__all__ = ["RecordingSink"]
