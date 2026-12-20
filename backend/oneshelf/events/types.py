"""Live-event contract (CONTRACT FILE, P4-0; docs/plan/phase-4.md §4.2). Implemented by ``events/bus.py`` (P4-6).

Events are thin hints (ids and counts, API-EVENT-009): a client refetches what it shows. ``publish`` is called
from background threads after the write it announces has committed; it never blocks and never raises.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol

EventType = Literal["hello", "notification", "notifications_read", "follow", "units", "resync"]


@dataclass(frozen=True)
class Event:
    type: EventType
    data: Mapping[str, Any] = field(default_factory=dict)  # the LiveEvent fields except ``type``


class EventPublisher(Protocol):
    def publish(self, profile_id: str, event: Event) -> None:
        """Deliver to every open stream of that profile only (P-1). Thread-safe, non-blocking, never raises."""
        ...


class NullPublisher:
    """Used until P4-6's EventBus exists, and wherever no live updates are wanted."""

    def publish(self, profile_id: str, event: Event) -> None:
        return None

    def close(self) -> None:
        return None
