"""One scheduled check of one followed track (P4-4; docs/plan/phase-4.md P4-4)."""

from __future__ import annotations

import logging
import random
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Literal

import httpx

from oneshelf.core import clock
from oneshelf.db.connection import connect, transaction
from oneshelf.events.types import Event, EventPublisher
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.types import (
    CheckResult,
    DetectResult,
    ProfileRelease,
    ReleaseSink,
    WatchRow,
    check_state,
    is_followable,
)
from oneshelf.library import catalog_read, catalog_trust, catalog_write
from oneshelf.settings import defaults
from oneshelf.sources.base import CatalogResult, Priority, SourceError, SourceRegistry, Ticket

log = logging.getLogger("oneshelf.follows.checker")

CheckKind = Literal["full", "incremental"]

_SKIP_CODES = frozenset({"robots_disallowed", "capability", "disabled", "forbidden_host"})


@dataclass(frozen=True)
class CheckOutcome:
    track_id: str
    result: CheckResult
    kind: CheckKind
    new_units: int = 0
    error_code: str | None = None
    retry_after: float | None = None


class FollowChecker:
    """Fetch (BACKGROUND ticket) -> apply through ``library.catalog_write`` -> ``detect`` -> ``fan_out`` (same
    transaction) -> ReleaseSink -> events. ``fan_out_fn`` and ``detect_fn`` are injectable for tests."""

    def __init__(
        self,
        db_path: Path,
        registry: SourceRegistry,
        *,
        publisher: EventPublisher,
        sink: ReleaseSink,
        fan_out_fn: Callable[..., Any] | None = None,
        detect_fn: Callable[..., Any] | None = None,
        is_refreshing: Callable[[str], bool] = lambda _track_id: False,
        rng: random.Random | None = None,
    ) -> None:
        self._db_path = db_path
        self._registry = registry
        self._publisher = publisher
        self._sink = sink
        self._fan_out = fan_out_fn
        self._detect = detect_fn
        self._is_refreshing = is_refreshing
        self._rng = rng or random.Random()  # noqa: S311  (jitter, not security)

    # ---- timing ------------------------------------------------------------------------------
    def _normal_next(self, now: Any) -> str:
        jitter = defaults.FOLLOW_CHECK_JITTER_S
        delta = defaults.FOLLOW_CHECK_INTERVAL_S + self._rng.uniform(-jitter, jitter)
        return clock.to_iso(now + timedelta(seconds=delta))

    def _backoff_next(self, now: Any, failures: int, retry_after: float | None) -> str:
        cap = min(defaults.FOLLOW_RETRY_MAX_S, defaults.FOLLOW_RETRY_BASE_S * 2 ** min(failures - 1, 30))
        delay = max(retry_after or 0.0, self._rng.uniform(0, cap))  # full jitter, never before Retry-After
        return clock.to_iso(now + timedelta(seconds=delay))

    # ---- entry point -------------------------------------------------------------------------
    def check(self, track_id: str, *, full: bool) -> CheckOutcome:
        conn = connect(self._db_path)
        try:
            return self._check(conn, track_id, full)
        finally:
            conn.close()

    def _check(self, conn: Any, track_id: str, full: bool) -> CheckOutcome:
        kind: CheckKind = "full" if full else "incremental"
        now = clock.now()
        track = catalog_read.get_track(conn, track_id)
        watch = watch_repo.get(conn, track_id)
        if track is None or watch is None:
            return CheckOutcome(track_id, "skipped", kind)
        if self._is_refreshing(track_id):
            with transaction(conn):
                watch_repo.set_next_check(
                    conn,
                    track_id,
                    clock.to_iso(now + timedelta(seconds=defaults.FOLLOW_REFRESH_RETRY_S)),
                    now=clock.to_iso(now),
                )
            return CheckOutcome(track_id, "skipped", kind)

        try:
            info = self._registry.info(track.source_id)
            usable = self._registry.is_enabled(track.source_id) and is_followable(info)
        except KeyError:
            info, usable = None, False
        if not usable or info is None:
            return self._record_skipped(conn, watch, kind, now)

        first_page_only = not full and track.source_id in defaults.FOLLOW_FIRST_PAGE_ONLY_SOURCES
        progress = (lambda _batch: not first_page_only) if info.progressive_catalog else None
        try:
            adapter = self._registry.get(track.source_id)
            fetched: CatalogResult = adapter.list_units(
                track.source_key,
                track.language,
                ticket=Ticket(Priority.BACKGROUND),
                progress=progress,
            )
        except SourceError as e:
            if e.code in _SKIP_CODES:
                return self._record_skipped(conn, watch, kind, now)
            return self._record_error(conn, watch, kind, now, e.code, e.retry_after)
        except (httpx.HTTPError, OSError):
            return self._record_error(conn, watch, kind, now, "unavailable", None)
        except Exception:
            log.exception("follow check: fetching track %s failed", track_id)
            return self._record_error(conn, watch, kind, now, "parse_error", None)

        return self._apply(conn, watch, fetched, kind, full, now)

    # ---- outcomes ----------------------------------------------------------------------------
    def _record_skipped(self, conn: Any, watch: WatchRow, kind: CheckKind, now: Any) -> CheckOutcome:
        with transaction(conn):
            watch_repo.record_check(
                conn,
                watch.track_id,
                result="skipped",
                error_code=None,
                next_check_at=self._normal_next(now),
                failures=0,
                full=False,
                now=clock.to_iso(now),
            )
        return CheckOutcome(watch.track_id, "skipped", kind)

    def _record_error(
        self, conn: Any, watch: WatchRow, kind: CheckKind, now: Any, code: str, retry_after: float | None
    ) -> CheckOutcome:
        failures = watch.failures + 1
        next_at = (
            self._normal_next(now) if code == "not_found" else self._backoff_next(now, failures, retry_after)
        )
        with transaction(conn):
            watch_repo.record_check(
                conn,
                watch.track_id,
                result="error",
                error_code=code,
                next_check_at=next_at,
                failures=failures,
                full=False,
                now=clock.to_iso(now),
            )
        self._publish_state(conn, watch, new_release=False)
        return CheckOutcome(watch.track_id, "error", kind, error_code=code, retry_after=retry_after)

    def _apply(
        self, conn: Any, watch: WatchRow, fetched: CatalogResult, kind: CheckKind, full: bool, now: Any
    ) -> CheckOutcome:
        track_id = watch.track_id
        detect = self._detect or _default_detect()
        now_iso = clock.to_iso(now)
        try:
            with transaction(conn):
                catalog_write.apply_catalog(conn, track_id, fetched, fetched_at=now_iso)
                dr: DetectResult = detect(conn, track_id, now_iso=now_iso)
                result: CheckResult = {"new": "new", "suspicious": "suspicious"}.get(dr.state, "ok")  # type: ignore[assignment]
                if result == "suspicious":
                    next_at = clock.to_iso(now + timedelta(seconds=defaults.FOLLOW_SUSPICIOUS_RECHECK_S))
                else:
                    next_at = self._normal_next(now)
                watch_repo.record_check(
                    conn,
                    track_id,
                    result=result,
                    error_code=None,
                    next_check_at=next_at,
                    failures=0,
                    full=full and not fetched.stopped_early,
                    now=now_iso,
                )
                # fan-out inside the same transaction (DB-TXN-001): a failure rolls the batch back too, so the
                # next check releases and notifies again, exactly once
                fan = (
                    (self._fan_out or _default_fan_out())(conn, dr.batch)
                    if dr.batch and result == "new"
                    else None
                )
        except Exception:
            log.exception("follow check: applying track %s failed", track_id)
            return self._record_error(conn, watch, kind, now, "parse_error", None)

        batch = dr.batch if result == "new" else None
        new_units = len(batch.unit_ids) if batch is not None else 0
        releases: list[ProfileRelease] = []
        if fan is not None:
            releases = list(fan.releases)
            try:
                from oneshelf.notifications.service import publish_notified

                publish_notified(conn, fan.notified, self._publisher)  # after the commit
            except Exception:
                log.exception(
                    "follow check: publishing notifications for batch %s failed", batch.id if batch else "?"
                )
        self._publish_state(conn, watch, new_release=batch is not None)
        wanted = [r for r in releases if r.download_new]
        if wanted:
            try:
                self._sink.on_releases(conn, wanted)
            except Exception:
                log.exception("follow check: release sink failed for track %s", track_id)
        return CheckOutcome(track_id, result, kind, new_units=new_units)

    def _publish_state(self, conn: Any, before: WatchRow, *, new_release: bool) -> None:
        """Thin ``follow`` (and ``units``) hints to the followers once the check has committed."""
        try:
            after = watch_repo.get(conn, before.track_id)
            trust = catalog_trust.get_state(conn, before.track_id)
            state_after = check_state(after, trust)
            changed = check_state(before, trust) != state_after
            if not (changed or new_release):
                return
            for f in follows_repo.active_followers(conn, before.track_id):
                base = {"track_id": f.track_id, "work_id": f.work_id}
                self._publisher.publish(f.profile_id, Event("follow", {**base, "check_state": state_after}))
                if new_release:
                    self._publisher.publish(f.profile_id, Event("units", base))
        except Exception:
            log.exception("follow check: publishing events failed")


def _default_detect() -> Callable[..., Any]:
    from oneshelf.follows.detect import detect

    return detect


def _default_fan_out() -> Callable[..., Any]:
    from oneshelf.notifications.service import fan_out

    return fan_out


__all__ = ["CheckKind", "CheckOutcome", "FollowChecker"]
