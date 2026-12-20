"""Notifications (P4-5; docs/plan/phase-4.md P4-5). The fan-out used by the follow checker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.db.connection import transaction
from oneshelf.events.types import Event, EventPublisher
from oneshelf.follows import follows_repo
from oneshelf.follows.types import ProfileRelease, ReleaseBatch
from oneshelf.library import catalog_read, shelf_repo
from oneshelf.library.catalog_read import rating_allowed
from oneshelf.notifications import notifications_repo
from oneshelf.profiles import repo as profiles_repo
from oneshelf.profiles.settings_repo import allowed_ratings, get_hidden_sources
from oneshelf.settings import defaults


@dataclass(frozen=True)
class Notified:
    profile_id: str
    work_id: str
    notification_id: str
    track_id: str


@dataclass(frozen=True)
class FanOut:
    """What one fan-out did: a ProfileRelease per active follower with new units (``notify`` or not), and the
    notifications it inserted (events for them are published after the caller's commit)."""

    releases: list[ProfileRelease]
    notified: list[Notified]


def work_visible_to(conn: Any, profile_id: str, work_id: str) -> bool:
    """Content filter (ARCHITECTURE 4.5) and hidden sources (O-8), as the shelf applies them."""
    exists, rating = shelf_repo.work_rating(conn, work_id)
    if not exists or not rating_allowed(rating, allowed_ratings(conn, profile_id, "mangadex")):
        return False
    return shelf_repo.work_visible(conn, work_id, get_hidden_sources(conn, profile_id))


def fan_out(conn: Any, batch: ReleaseBatch) -> FanOut:
    """Fan one release batch out to the track's active followers: one notification per profile (dedupe key
    ``release:{batch.id}``) for followers with ``notify`` who can see the work and the track's source, holding
    only units first seen after that profile's follow. Does NOT commit: the caller's transaction owns the batch
    and its notifications (DB-TXN-001), so a failure rolls both back and the next check notifies once. Never
    touches reading_state (INV-22)."""
    if not batch.unit_ids:
        return FanOut([], [])
    seen: dict[str, str] = {}
    for uid in batch.unit_ids:
        unit = catalog_read.get_unit(conn, uid)
        if unit is not None:
            seen[uid] = unit.first_seen_at
    track = catalog_read.get_track(conn, batch.track_id)
    releases: list[ProfileRelease] = []
    notified: list[Notified] = []
    now = clock.now_iso()
    for f in follows_repo.active_followers(conn, batch.track_id):
        units = tuple(u for u in batch.unit_ids if u in seen and seen[u] > f.created_at)
        if not units or not work_visible_to(conn, f.profile_id, f.work_id):
            continue
        if track is not None and track.source_id in get_hidden_sources(conn, f.profile_id):
            continue  # the owner hid this track's source for the profile (O-8), whatever the work's other tracks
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
            notified.append(Notified(f.profile_id, f.work_id, nid, f.track_id))
            notifications_repo.prune(conn, f.profile_id, now=now)
    return FanOut(releases, notified)


def publish_notified(conn: Any, notified: list[Notified], publisher: EventPublisher) -> None:
    """One ``notification`` event per notified profile; call after the transaction committed."""
    for n in notified:
        unread = notifications_repo.unread_count(
            conn,
            n.profile_id,
            allowed=allowed_ratings(conn, n.profile_id, "mangadex"),
            hidden=get_hidden_sources(conn, n.profile_id),
        )
        publisher.publish(
            n.profile_id,
            Event(
                "notification",
                {
                    "unread": unread,
                    "work_id": n.work_id,
                    "track_id": n.track_id,
                    "notification_id": n.notification_id,
                },
            ),
        )


def notify_release(conn: Any, batch: ReleaseBatch, *, publisher: EventPublisher) -> list[ProfileRelease]:
    """``fan_out`` in its own transaction, then the events. For callers outside the checker's transaction."""
    with transaction(conn):
        out = fan_out(conn, batch)
    publish_notified(conn, out.notified, publisher)
    return out.releases


def prune(conn: Any, now_iso: str) -> int:
    """The hourly sweep (O-23): drop old notifications of every profile, in one transaction."""
    removed = 0
    with transaction(conn):
        for p in profiles_repo.list_profiles(conn):
            removed += notifications_repo.prune(conn, p.id, now=now_iso)
    return removed
