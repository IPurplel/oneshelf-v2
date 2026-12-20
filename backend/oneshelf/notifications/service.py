"""Notifications (P4-5; docs/plan/phase-4.md P4-5). The fan-out entry point used by the follow checker."""

from __future__ import annotations

from typing import Any

from oneshelf.events.types import EventPublisher
from oneshelf.follows.types import ProfileRelease, ReleaseBatch


def notify_release(conn: Any, batch: ReleaseBatch, *, publisher: EventPublisher) -> list[ProfileRelease]:
    """Fan one committed release batch out to the track's active followers, in its own transaction: one
    notification per profile (dedupe key ``release:{batch.id}``) for followers with ``notify`` who can see the
    work, holding only units first seen after that profile's follow; then, after the commit, a ``notification``
    event per notified profile. Returns a ProfileRelease for every active follower with new units (``notify`` or
    not) so the caller can hand the ``download_new`` ones to the ReleaseSink. Never touches reading_state (INV-22)."""
    raise NotImplementedError("P4-5")
