"""Follows service (P4-2; docs/plan/phase-4.md §4.3 E60-E64, E69).

Each write is one ``transaction(conn)``; the ``follow`` event is published after the commit. Reads (E60/E61) issue
no writes. A track the profile cannot see (hidden source, content filter) answers 404 on writes and is absent
from reads; its rows stay and return when the profile can see it again (ARCHITECTURE 4.5, O-8).
"""

from __future__ import annotations

import random
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from oneshelf.api.schemas import (
    FollowCheckRequested,
    FollowItem,
    FollowRemoved,
    TrackFollow,
    WorkFollows,
)
from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.events.types import Event, EventPublisher
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.types import FollowRow, ReleaseSink, WatchRow, check_state, is_followable
from oneshelf.library import catalog_read, catalog_trust
from oneshelf.library.catalog_read import TrackRow, WorkRow, cover_id_for, rating_allowed
from oneshelf.profiles import settings_repo
from oneshelf.settings import defaults
from oneshelf.sources.base import SourceInfo, SourceRegistry


def _not_found() -> ApiError:
    return ApiError(404, "NOT_FOUND", "not found")


class FollowService:
    def __init__(
        self,
        registry: SourceRegistry,
        *,
        publisher: EventPublisher,
        sink: ReleaseSink,
        scheduler: Any = None,
        is_refreshing: Callable[[str], bool] = lambda _track_id: False,
        rng: random.Random | None = None,
    ) -> None:
        self.registry = registry
        self.publisher = publisher
        self.sink = sink
        self.scheduler = scheduler
        self.is_refreshing = is_refreshing
        self.rng = rng or random.Random()  # noqa: S311  (jitter, not security)

    # ---- visibility ---------------------------------------------------------------------------
    def _info(self, source_id: str) -> SourceInfo | None:
        try:
            return self.registry.info(source_id)
        except KeyError:
            return None

    def _visible(
        self, conn: Any, profile_id: str, track: TrackRow, work: WorkRow | None = None
    ) -> WorkRow | None:
        """The track's work when the profile may see it (hidden sources and content filter), else None."""
        if track.source_id in settings_repo.get_hidden_sources(conn, profile_id):
            return None
        work = work or catalog_read.get_work(conn, track.work_id)
        if work is None:
            return None
        info = self._info(track.source_id)
        allowed = settings_repo.allowed_ratings(conn, profile_id, info.rating_scheme if info else None)
        return work if rating_allowed(work.content_rating, allowed) else None

    def _visible_track(self, conn: Any, profile_id: str, track_id: str) -> tuple[TrackRow, WorkRow]:
        track = catalog_read.get_track(conn, track_id)
        work = self._visible(conn, profile_id, track) if track is not None else None
        if track is None or work is None:
            raise _not_found()
        return track, work

    # ---- shaping ------------------------------------------------------------------------------
    def _item(self, conn: Any, row: FollowRow, track: TrackRow, work: WorkRow) -> FollowItem:
        return self._shape(
            row,
            track,
            work,
            watch_repo.get(conn, track.id),
            catalog_trust.get_state(conn, track.id),
            len(follows_repo.new_unit_ids(conn, row.profile_id, track.id)),
            self.sink.download_allowed(track.source_id),
        )

    @staticmethod
    def _shape(
        row: FollowRow,
        track: TrackRow,
        work: WorkRow,
        watch: WatchRow | None,
        trust: catalog_trust.TrustState,
        new_units: int,
        download_allowed: bool,
    ) -> FollowItem:
        return FollowItem(
            track_id=track.id,
            work_id=work.id,
            work_title=work.title,
            cover_id=cover_id_for(track.source_id, track.cover_url) if track.cover_url else None,
            source_id=track.source_id,
            language=track.language,
            notify=row.notify,
            download_new=row.download_new,
            download_allowed=download_allowed,
            created_at=row.created_at,
            new_units=new_units,
            check_state=check_state(watch, trust),
            last_check_at=watch.last_check_at if watch else None,
            next_check_at=watch.next_check_at if watch else None,
        )

    def _publish(self, profile_id: str, track: TrackRow) -> None:
        self.publisher.publish(profile_id, Event("follow", {"track_id": track.id, "work_id": track.work_id}))

    @staticmethod
    def _baseline_ready(track: TrackRow, now: Any) -> bool:
        """A baseline may come from the stored catalogue only if it is complete and fresh (review M2)."""
        if not track.catalog_complete or track.catalog_fetched_at is None:
            return False
        age = (now - clock.from_iso(track.catalog_fetched_at)).total_seconds()
        return age <= defaults.CATALOG_STALE_AFTER_S

    # ---- E62 ----------------------------------------------------------------------------------
    def follow(
        self, conn: Any, profile_id: str, track_id: str, *, notify: bool, download_new: bool
    ) -> FollowItem:
        track, work = self._visible_track(conn, profile_id, track_id)
        info = self._info(track.source_id)
        if info is None or not is_followable(info):
            raise ApiError(409, "CAPABILITY_UNAVAILABLE", "this source cannot be followed")
        if download_new and not self.sink.download_allowed(track.source_id):
            raise ApiError(422, "VALIDATION_FAILED", "download_new is not allowed for this source")
        now = clock.now()
        now_iso = clock.to_iso(now)
        with transaction(conn):
            existing = follows_repo.get(conn, profile_id, track_id)
            is_new = existing is None or existing.removed_at is not None
            if is_new and follows_repo.count_active(conn, profile_id) >= defaults.FOLLOW_MAX_PER_PROFILE:
                raise ApiError(422, "VALIDATION_FAILED", "too many follows")
            row = follows_repo.upsert(
                conn,
                profile_id,
                track_id,
                track.work_id,
                notify=notify,
                download_new=download_new,
                now=now_iso,
            )
            if self._baseline_ready(track, now) and not self.is_refreshing(track_id):
                jitter = self.rng.uniform(-defaults.FOLLOW_CHECK_JITTER_S, defaults.FOLLOW_CHECK_JITTER_S)
                nxt = now + timedelta(seconds=defaults.FOLLOW_CHECK_INTERVAL_S + jitter)
                watch_repo.ensure(
                    conn, track_id, baseline_at=now_iso, next_check_at=clock.to_iso(nxt), now=now_iso
                )
            else:
                nxt = now + timedelta(seconds=defaults.FOLLOW_FIRST_CHECK_DELAY_S)
                watch_repo.ensure(
                    conn, track_id, baseline_at=None, next_check_at=clock.to_iso(nxt), now=now_iso
                )
        self._publish(profile_id, track)
        return self._item(conn, row, track, work)

    # ---- E63 / E64 ----------------------------------------------------------------------------
    def unfollow(self, conn: Any, profile_id: str, track_id: str) -> FollowRemoved:
        now = clock.now()
        with transaction(conn):
            if not follows_repo.remove(conn, profile_id, track_id, now=clock.to_iso(now)):
                raise _not_found()
        track = catalog_read.get_track(conn, track_id)
        if track is not None:
            self._publish(profile_id, track)
        undo = now + timedelta(seconds=defaults.FOLLOW_UNDO_WINDOW_S)
        return FollowRemoved(track_id=track_id, undo_until=clock.to_iso(undo))

    def restore(self, conn: Any, profile_id: str, track_id: str) -> FollowItem:
        track, work = self._visible_track(conn, profile_id, track_id)
        after = clock.to_iso(clock.now() - timedelta(seconds=defaults.FOLLOW_UNDO_WINDOW_S))
        with transaction(conn):
            if not follows_repo.restore(conn, profile_id, track_id, removed_after=after):
                raise _not_found()
        row = follows_repo.get(conn, profile_id, track_id)
        assert row is not None  # noqa: S101
        self._publish(profile_id, track)
        return self._item(conn, row, track, work)

    # ---- E60 / E61 (read only) ----------------------------------------------------------------
    def list_for_profile(self, conn: Any, profile_id: str) -> list[FollowItem]:
        """Every table is read once for the whole list, never once per follow."""
        rows = follows_repo.list_active(conn, profile_id)
        ids = [r.track_id for r in rows]
        tracks = catalog_read.get_tracks(conn, ids)
        works = catalog_read.get_works(conn, list({t.work_id for t in tracks.values()}))
        watches = watch_repo.get_many(conn, ids)
        trust = catalog_trust.get_states(conn, ids)
        new_units = follows_repo.new_unit_counts(conn, profile_id)
        hidden = settings_repo.get_hidden_sources(conn, profile_id)
        allowed: dict[str | None, frozenset[str] | None] = {}
        downloads: dict[str, bool] = {}  # the sink opens its own connection for each question
        items: list[FollowItem] = []
        for row in rows:
            track = tracks.get(row.track_id)
            work = works.get(track.work_id) if track is not None else None
            if track is None or work is None or track.source_id in hidden:
                continue
            info = self._info(track.source_id)
            scheme = info.rating_scheme if info else None
            if scheme not in allowed:
                allowed[scheme] = settings_repo.allowed_ratings(conn, profile_id, scheme)
            if not rating_allowed(work.content_rating, allowed[scheme]):
                continue
            if track.source_id not in downloads:
                downloads[track.source_id] = self.sink.download_allowed(track.source_id)
            items.append(
                self._shape(
                    row,
                    track,
                    work,
                    watches.get(track.id),
                    trust.get(track.id) or catalog_trust.TrustState.trusted(track.id),
                    new_units.get(track.id, 0),
                    downloads[track.source_id],
                )
            )
        return items

    def for_work(self, conn: Any, profile_id: str, work_id: str) -> WorkFollows:
        work = catalog_read.get_work(conn, work_id)
        if work is None:
            raise _not_found()
        active = {f.track_id: f for f in follows_repo.for_work(conn, profile_id, work_id)}
        out: list[TrackFollow] = []
        for track in catalog_read.list_tracks(conn, work_id):
            if self._visible(conn, profile_id, track, work) is None:
                continue
            info = self._info(track.source_id)
            row = active.get(track.id)
            out.append(
                TrackFollow(
                    track_id=track.id,
                    source_id=track.source_id,
                    language=track.language,
                    followable=info is not None and is_followable(info),
                    following=self._item(conn, row, track, work) if row else None,
                    new_unit_ids=follows_repo.new_unit_ids(conn, profile_id, track.id) if row else [],
                )
            )
        if not out:
            raise _not_found()
        return WorkFollows(work_id=work_id, tracks=out)

    # ---- E69 ----------------------------------------------------------------------------------
    def request_check(self, conn: Any, profile_id: str, track_id: str) -> FollowCheckRequested:
        row = follows_repo.get(conn, profile_id, track_id)
        if row is None or row.removed_at is not None:
            raise _not_found()
        self._visible_track(conn, profile_id, track_id)
        queued_at = self.scheduler.request_check(track_id) if self.scheduler is not None else None
        if queued_at is not None:
            return FollowCheckRequested(track_id=track_id, queued=True, next_check_at=queued_at)
        watch = watch_repo.get(conn, track_id)
        return FollowCheckRequested(
            track_id=track_id, queued=False, next_check_at=watch.next_check_at if watch else None
        )
