"""In-memory reading-session recorder with a background flusher (P5-4 implements; stub until then).

Contract: ``start_recorder(db_path) -> HistorySink`` returns a started recorder (its own flusher thread); the app
calls ``close()`` at shutdown, which flushes. See docs/plan/phase-5.md P5-4 for the session rules.
"""

from __future__ import annotations

from pathlib import Path

from oneshelf.history.types import HistorySink


def start_recorder(db_path: Path) -> HistorySink:
    raise NotImplementedError("P5-4")
