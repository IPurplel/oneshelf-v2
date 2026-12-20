"""Phase-4 fakes (P4-0): a recording EventPublisher, a recording ReleaseSink and a settable clock."""

from __future__ import annotations

import threading
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.events.types import Event
from oneshelf.follows.types import ProfileRelease


class RecordingPublisher:
    """EventPublisher that keeps every (profile_id, event) in order."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.events: list[tuple[str, Event]] = []

    def publish(self, profile_id: str, event: Event) -> None:
        with self._lock:
            self.events.append((profile_id, event))

    def for_profile(self, profile_id: str) -> list[Event]:
        with self._lock:
            return [e for p, e in self.events if p == profile_id]

    def close(self) -> None:
        return None


class RecordingReleaseSink:
    """ReleaseSink that allows downloads for the given source ids and records every ``on_releases`` call."""

    def __init__(self, allowed: Iterable[str] = ()) -> None:
        self.allowed = set(allowed)
        self.calls: list[list[ProfileRelease]] = []

    def download_allowed(self, source_id: str) -> bool:
        return source_id in self.allowed

    def on_releases(self, conn: Any, releases: Sequence[ProfileRelease]) -> None:
        self.calls.append(list(releases))


class FakeClock:
    """``FakeClock(start).install(monkeypatch)`` makes ``core.clock.now()`` (and so ``now_iso``) return its time."""

    def __init__(self, start: datetime) -> None:
        self._now = start
        self._lock = threading.Lock()

    def now(self) -> datetime:
        with self._lock:
            return self._now

    def advance(self, seconds: float) -> None:
        with self._lock:
            self._now = self._now + timedelta(seconds=seconds)

    def set(self, when: datetime) -> None:
        with self._lock:
            self._now = when

    def install(self, monkeypatch: pytest.MonkeyPatch) -> FakeClock:
        monkeypatch.setattr(clock, "now", self.now)
        return self
