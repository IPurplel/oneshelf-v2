"""The follow scheduler thread (P4-4; docs/plan/phase-4.md P4-4)."""

from __future__ import annotations

import random
from collections.abc import Callable
from pathlib import Path

from oneshelf.events.types import EventPublisher
from oneshelf.follows.types import ReleaseSink
from oneshelf.sources.base import SourceRegistry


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
    ) -> None:
        raise NotImplementedError("P4-4")

    def start(self) -> None:
        raise NotImplementedError("P4-4")

    def stop(self) -> None:
        raise NotImplementedError("P4-4")

    def wake(self) -> None:
        raise NotImplementedError("P4-4")

    def run_due(self) -> int:
        """One pass in the calling thread (tests): check every due track; returns how many were checked."""
        raise NotImplementedError("P4-4")

    def request_check(self, track_id: str) -> str | None:
        """E69: make the track due now unless it was checked less than FOLLOW_MANUAL_CHECK_MIN_S ago. Returns the
        new ``next_check_at`` (ISO) when queued, else None."""
        raise NotImplementedError("P4-4")
