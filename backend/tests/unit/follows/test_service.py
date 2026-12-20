"""P4-2 follows service: E62-E64, E60/E61 reads, E69 (docs/plan/phase-4.md P4-2)."""

from __future__ import annotations

import random
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.core.errors import ApiError
from oneshelf.db.connection import transaction
from oneshelf.follows import follows_repo, service, watch_repo
from oneshelf.settings import defaults
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.follows import FakeClock, RecordingPublisher, RecordingReleaseSink

T0 = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


class _Scheduler:
    def __init__(self, result: str | None) -> None:
        self.result = result
        self.calls: list[str] = []

    def request_check(self, track_id: str) -> str | None:
        self.calls.append(track_id)
        return self.result


@pytest.fixture
def fclock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    return FakeClock(T0).install(monkeypatch)


@pytest.fixture
def pub() -> RecordingPublisher:
    return RecordingPublisher()


def make_service(
    pub: RecordingPublisher,
    sink: Any = None,
    scheduler: Any = None,
    refreshing: bool = False,
) -> service.FollowService:
    return service.FollowService(
        SimpleRegistry([FakeAdapter()]),
        publisher=pub,
        sink=sink or RecordingReleaseSink(),
        scheduler=scheduler,
        is_refreshing=lambda _t: refreshing,
        rng=random.Random(1),
    )


def seed(
    db: sqlite3.Connection, *, fetched: bool = True, source_id: str = "fake", rating: str | None = None
) -> Any:
    w = factories.make_work(db, content_rating=rating)
    t = factories.make_track(db, w.id, source_id=source_id)
    if fetched:
        db.execute(
            "UPDATE tracks SET catalog_fetched_at = ?, catalog_complete = 1 WHERE id = ?",
            (clock.now_iso(), t.id),
        )
    return w, t


@pytest.fixture
def pid(db: sqlite3.Connection) -> str:
    return factories.make_profile(db, name="Member").id


def test_follow_with_complete_catalogue_sets_baseline(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    item = make_service(pub).follow(db, pid, t.id, notify=True, download_new=False)
    watch = watch_repo.get(db, t.id)
    assert watch is not None and watch.baseline_at == clock.now_iso()
    lo = T0 + timedelta(seconds=defaults.FOLLOW_CHECK_INTERVAL_S - defaults.FOLLOW_CHECK_JITTER_S)
    hi = T0 + timedelta(seconds=defaults.FOLLOW_CHECK_INTERVAL_S + defaults.FOLLOW_CHECK_JITTER_S)
    assert lo <= clock.from_iso(watch.next_check_at) <= hi
    assert item.track_id == t.id and item.created_at == clock.now_iso()
    assert item.check_state == "pending" and item.new_units == 0 and item.download_new is False


def test_follow_without_catalogue_leaves_baseline_null_and_check_due_in_120s(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db, fetched=False)
    make_service(pub).follow(db, pid, t.id, notify=True, download_new=False)
    watch = watch_repo.get(db, t.id)
    assert watch is not None and watch.baseline_at is None
    assert clock.from_iso(watch.next_check_at) == T0 + timedelta(seconds=defaults.FOLLOW_FIRST_CHECK_DELAY_S)


def test_follow_while_refreshing_leaves_baseline_null(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    make_service(pub, refreshing=True).follow(db, pid, t.id, notify=True, download_new=False)
    watch = watch_repo.get(db, t.id)
    assert watch is not None and watch.baseline_at is None


def test_follow_with_incomplete_catalogue_leaves_baseline_null(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    db.execute("UPDATE tracks SET catalog_complete = 0 WHERE id = ?", (t.id,))
    make_service(pub).follow(db, pid, t.id, notify=True, download_new=False)
    watch = watch_repo.get(db, t.id)
    assert watch is not None and watch.baseline_at is None
    assert clock.from_iso(watch.next_check_at) == T0 + timedelta(seconds=defaults.FOLLOW_FIRST_CHECK_DELAY_S)


def test_follow_with_stale_catalogue_leaves_baseline_null(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    old = clock.to_iso(T0 - timedelta(seconds=defaults.CATALOG_STALE_AFTER_S + 1))
    db.execute("UPDATE tracks SET catalog_fetched_at = ? WHERE id = ?", (old, t.id))
    make_service(pub).follow(db, pid, t.id, notify=True, download_new=False)
    watch = watch_repo.get(db, t.id)
    assert watch is not None and watch.baseline_at is None


def test_follow_is_idempotent_and_update_changes_only_settings(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    svc = make_service(pub)
    first = svc.follow(db, pid, t.id, notify=True, download_new=False)
    watch1 = watch_repo.get(db, t.id)
    fclock.advance(60)
    again = svc.follow(db, pid, t.id, notify=False, download_new=False)
    assert again.created_at == first.created_at and again.notify is False
    assert follows_repo.count_active(db, pid) == 1
    assert watch_repo.get(db, t.id) == watch1  # the watch is not touched by an update


def test_follow_refused_for_excluded_source(
    db: sqlite3.Connection, pid: str, pub: RecordingPublisher
) -> None:
    _, t = seed(db, source_id="gutenberg")
    svc = make_service(pub)  # 'gutenberg' is not in the registry and is in FOLLOW_EXCLUDED_SOURCES
    with pytest.raises(ApiError) as e:
        svc.follow(db, pid, t.id, notify=True, download_new=False)
    assert e.value.status == 409 and e.value.code == "CAPABILITY_UNAVAILABLE"


def test_follow_refused_over_cap(
    db: sqlite3.Connection, pid: str, pub: RecordingPublisher, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(defaults, "FOLLOW_MAX_PER_PROFILE", 1)
    _, t1 = seed(db)
    _, t2 = seed(db)
    svc = make_service(pub)
    svc.follow(db, pid, t1.id, notify=True, download_new=False)
    with pytest.raises(ApiError) as e:
        svc.follow(db, pid, t2.id, notify=True, download_new=False)
    assert e.value.status == 422 and e.value.code == "VALIDATION_FAILED"
    svc.follow(db, pid, t1.id, notify=False, download_new=False)  # an update is not a new follow


def test_download_new_refused_with_null_sink_allowed_with_recording_sink(
    db: sqlite3.Connection, pid: str, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    with pytest.raises(ApiError) as e:
        make_service(pub, sink=RecordingReleaseSink()).follow(db, pid, t.id, notify=True, download_new=True)
    assert e.value.status == 422 and e.value.code == "VALIDATION_FAILED"
    assert follows_repo.get(db, pid, t.id) is None
    item = make_service(pub, sink=RecordingReleaseSink(allowed=["fake"])).follow(
        db, pid, t.id, notify=True, download_new=True
    )
    assert item.download_new is True and item.download_allowed is True


def test_unknown_track_is_404(db: sqlite3.Connection, pid: str, pub: RecordingPublisher) -> None:
    with pytest.raises(ApiError) as e:
        make_service(pub).follow(db, pid, "nope", notify=True, download_new=False)
    assert e.value.status == 404


def test_follow_publishes_one_event_after_commit(
    db: sqlite3.Connection, pid: str, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    svc = make_service(pub)
    svc.follow(db, pid, t.id, notify=True, download_new=False)
    assert [(p, e.type) for p, e in pub.events] == [(pid, "follow")]
    assert pub.events[0][1].data["track_id"] == t.id


def test_unfollow_then_restore_within_window(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    svc = make_service(pub)
    first = svc.follow(db, pid, t.id, notify=False, download_new=False)
    fclock.advance(30)
    removed = svc.unfollow(db, pid, t.id)
    assert clock.from_iso(removed.undo_until) == clock.now() + timedelta(
        seconds=defaults.FOLLOW_UNDO_WINDOW_S
    )
    assert svc.list_for_profile(db, pid) == []
    with pytest.raises(ApiError) as e:
        svc.unfollow(db, pid, t.id)
    assert e.value.status == 404
    fclock.advance(5)
    back = svc.restore(db, pid, t.id)
    assert back.created_at == first.created_at and back.notify is False


def test_undo_after_check_keeps_created_at(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    svc = make_service(pub)
    first = svc.follow(db, pid, t.id, notify=True, download_new=False)
    fclock.advance(10)
    svc.unfollow(db, pid, t.id)
    fclock.advance(10)
    with transaction(db):  # a scheduled check runs in between
        watch_repo.record_check(
            db,
            t.id,
            result="ok",
            error_code=None,
            next_check_at=clock.now_iso(),
            failures=0,
            full=True,
            now=clock.now_iso(),
        )
    fclock.advance(10)
    back = svc.restore(db, pid, t.id)
    assert back.created_at == first.created_at
    assert back.check_state == "ok"


def test_restore_after_window_is_404(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    svc = make_service(pub)
    svc.follow(db, pid, t.id, notify=True, download_new=False)
    svc.unfollow(db, pid, t.id)
    fclock.advance(defaults.FOLLOW_UNDO_WINDOW_S + 1)
    with pytest.raises(ApiError) as e:
        svc.restore(db, pid, t.id)
    assert e.value.status == 404
    assert follows_repo.count_active(db, pid) == 0


def test_refollow_after_removal_is_a_new_follow(
    db: sqlite3.Connection, pid: str, fclock: FakeClock, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    svc = make_service(pub)
    first = svc.follow(db, pid, t.id, notify=True, download_new=False)
    svc.unfollow(db, pid, t.id)
    fclock.advance(100)
    again = svc.follow(db, pid, t.id, notify=True, download_new=False)
    assert again.created_at > first.created_at


def _notify(
    db: sqlite3.Connection, pid: str, work_id: str, track_id: str, units: list[str], *, read: bool = False
) -> None:
    nid = factories.new_id()
    import json

    db.execute(
        "INSERT INTO notifications(profile_id, id, kind, dedupe_key, work_id, track_id, unit_ids_json, unit_count,"
        " created_at, read_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (
            pid,
            nid,
            "release",
            f"release:{nid}",
            work_id,
            track_id,
            json.dumps(units),
            len(units),
            clock.now_iso(),
            clock.now_iso() if read else None,
        ),
    )


def test_new_units_are_unread_notification_units_minus_opened(
    db: sqlite3.Connection, pid: str, pub: RecordingPublisher
) -> None:
    w, t = seed(db)
    units = factories.make_units(db, t.id, 4)
    svc = make_service(pub)
    svc.follow(db, pid, t.id, notify=True, download_new=False)
    _notify(db, pid, w.id, t.id, [units[3].id, units[2].id, units[1].id])
    _notify(db, pid, w.id, t.id, [units[0].id], read=True)  # read notification: not new
    db.execute(
        "INSERT INTO reading_state(profile_id, unit_id, work_id, state, revision, updated_at) VALUES (?,?,?,?,1,?)",
        (pid, units[2].id, w.id, "partial", clock.now_iso()),
    )
    [item] = svc.list_for_profile(db, pid)
    assert item.new_units == 2
    wf = svc.for_work(db, pid, w.id)
    assert [u for tr in wf.tracks for u in tr.new_unit_ids] == [units[1].id, units[3].id]  # reading order


def test_reads_issue_no_writes(db: sqlite3.Connection, pid: str, pub: RecordingPublisher) -> None:
    w, t = seed(db)
    svc = make_service(pub)
    svc.follow(db, pid, t.id, notify=True, download_new=False)
    before = db.total_changes
    svc.list_for_profile(db, pid)
    svc.for_work(db, pid, w.id)
    assert db.total_changes == before


def test_request_check_follower_only_and_rate_limited(
    db: sqlite3.Connection, pid: str, pub: RecordingPublisher
) -> None:
    _, t = seed(db)
    other = factories.make_profile(db, name="Other").id
    sched = _Scheduler("2026-12-20T12:00:00.000Z")
    svc = make_service(pub, scheduler=sched)
    svc.follow(db, pid, t.id, notify=True, download_new=False)
    with pytest.raises(ApiError) as e:
        svc.request_check(db, other, t.id)
    assert e.value.status == 404 and sched.calls == []
    out = svc.request_check(db, pid, t.id)
    assert out.queued is True and out.next_check_at == "2026-12-20T12:00:00.000Z"
    sched.result = None
    out2 = svc.request_check(db, pid, t.id)
    assert out2.queued is False and out2.next_check_at is not None  # the existing next check
