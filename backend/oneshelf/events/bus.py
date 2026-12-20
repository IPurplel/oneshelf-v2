"""In-process event bus behind ``GET /api/events`` (P4-6 implements; docs/plan/phase-4.md P4-6).

Stub until P4-6: constructing it raises NotImplementedError, and ``follows.runtime`` then uses ``NullPublisher``.
"""

from __future__ import annotations

from oneshelf.events.types import Event


class EventBus:
    """Thread-safe ``publish`` (EventPublisher); async ``subscribe`` for the SSE route; ``close`` ends every stream.

    P4-6 keeps the signatures below (the runtime and the route depend on them) and may add helpers."""

    def __init__(self) -> None:
        raise NotImplementedError("P4-6")

    def publish(self, profile_id: str, event: Event) -> None:
        raise NotImplementedError("P4-6")

    def close(self) -> None:
        raise NotImplementedError("P4-6")
