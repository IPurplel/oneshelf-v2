"""Notifications (P4-5; docs/plan/phase-4.md P4-5). The fan-out entry point used by the follow checker."""

from __future__ import annotations

from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.db.connection import transaction
from oneshelf.events.types import Event, EventPublisher
from oneshelf.follows import follows_repo
from oneshelf.follows.types import ProfileRelease, ReleaseBatch
from oneshelf.library import shelf_repo
from oneshelf.library.catalog_read import rating_allowed
from oneshelf.notifications import notifications_repo
from oneshelf.profiles.settings_repo import allowed_ratings, get_hidden_sources
from oneshelf.settings import defaults


def work_visible_to(conn: Any, profile_id: str, work_id: str) -> bool:
    """Content filter (ARCHITECTURE 4.5) and hidden sources (O-8), as the shelf applies them."""
    exists, rating = shelf_repo.work_rating(conn, work_id)
    if not exists or not rating_allowed(rating, allowed_ratings(conn, profile_id, "mangadex")):
        return False
    return shelf_repo.work_visible(conn, work_id, get_hidden_sources(conn, profile_id))


def notify_release(conn: Any, batch: ReleaseBatch, *, publisher: EventPublisher) -> list[ProfileRelease]:
    """Fan one committed release batch out to the track's active followers, in its own transaction: one
    notification per profile (dedupe key ``release:{batch.id}``) for followers with ``notify`` who can see the
    work, holding only units first seen after that profile's follow; then, after the commit, a ``notification``
    event per notified profile. Returns a ProfileRelease for every active follower with new units (``notify`` or
    not) so the caller can hand the ``download_new`` ones to the ReleaseSink. Never touches reading_state (INV-22)."""
    if not batch.unit_ids:
        return []
    marks = ",".join("?" for _ in batch.unit_ids)
    seen = {
        r["id"]: r["first_seen_at"]
        for r in conn.execute(
            f"SELECT id, first_seen_at FROM units WHERE id IN ({marks})",  # noqa: S608
            batch.unit_ids,
        )
    }
    releases: list[ProfileRelease] = []
    notified: list[tuple[str, str, str, str]] = []  # profile, work, notification id, track
    with transaction(conn):
        now = clock.now_iso()
        for f in follows_repo.active_followers(conn, batch.track_id):
            units = tuple(u for u in batch.unit_ids if u in seen and seen[u] > f.created_at)
            if not units or not work_visible_to(conn, f.profile_id, f.work_id):
                continue
            releases.append(ProfileRelease(f.profile_id, f.track_id, f.work_id, units, f.download_new))
            if not f.notify:
                continue
            nid = new_id()
            if notifications_repo.insert(
                conn,
                f.profile_id,
                id=nid,
                dedupe_key=f"release:{batch.id}",
                work_id=f.work_id,
                track_id=f.track_id,
                batch_id=batch.id,
                unit_ids=units[: defaults.NOTIFY_UNITS_MAX],
                unit_count=len(units),
                created_at=now,
            ):
                notified.append((f.profile_id, f.work_id, nid, f.track_id))
                notifications_repo.prune(conn, f.profile_id, now=now)
    for profile_id, work_id, nid, track_id in notified:
        unread = notifications_repo.unread_count(
            conn,
            profile_id,
            allowed=allowed_ratings(conn, profile_id, "mangadex"),
            hidden=get_hidden_sources(conn, profile_id),
        )
        publisher.publish(
            profile_id,
            Event(
                "notification",
                {"unread": unread, "work_id": work_id, "track_id": track_id, "notification_id": nid},
            ),
        )
    return releases
