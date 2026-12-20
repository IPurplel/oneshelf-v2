"""Follow checks end to end on a real database (P4-4): follow -> grow 3 -> run_due -> one batch, one
notification per follower, with the real ``detect`` (P4-3), ``notify_release`` (P4-5) and the INV-1 trust hook
(P4-1). A collapsing or re-keyed catalogue is held and never produces a release."""

from __future__ import annotations

import random
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.checker import FollowChecker
from oneshelf.follows.detect import detect
from oneshelf.follows.scheduler import FollowScheduler
from oneshelf.library import catalog_trust, catalog_write
from oneshelf.notifications.service import notify_release
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.follows import FakeClock, RecordingPublisher, RecordingReleaseSink
from tests.fakes.release_source import GrowingFakeAdapter

KEY = "fake-long"


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, Any]]:
    path = tmp_path / "db" / "oneshelf.db"
    migrate(path, tmp_path / "snaps")
    conn = connect(path)
    fc = FakeClock(datetime(2026, 3, 1, 12, tzinfo=UTC)).install(monkeypatch)
    adapter = GrowingFakeAdapter()
    work = factories.make_work(conn)
    track = factories.make_track(conn, work.id, source_key=KEY, language="ar")
    a = factories.make_profile(conn, name="A")
    b = factories.make_profile(conn, name="B")
    now = clock.now_iso()
    for p in (a, b):
        follows_repo.upsert(conn, p.id, track.id, work.id, notify=True, download_new=False, now=now)
    watch_repo.ensure(conn, track.id, baseline_at=None, next_check_at=now, now=now)
    pub = RecordingPublisher()
    checker = FollowChecker(
        path,
        SimpleRegistry([adapter]),
        publisher=pub,
        sink=RecordingReleaseSink(),
        notify=notify_release,
        detect_fn=detect,
        rng=random.Random(1),
    )
    sched = FollowScheduler(
        path,
        SimpleRegistry([adapter]),
        publisher=pub,
        sink=RecordingReleaseSink(),
        checker=checker,
        sleep=lambda _s: None,
    )
    yield {
        "conn": conn,
        "clock": fc,
        "adapter": adapter,
        "track": track.id,
        "sched": sched,
        "profiles": (a.id, b.id),
        "pub": pub,
    }
    conn.close()


def test_follow_grow_run_due_one_batch_one_notification_per_follower(world: dict[str, Any]) -> None:
    conn, sched, tid = world["conn"], world["sched"], world["track"]
    assert sched.run_due() == 1  # first check: full, sets the baseline
    assert conn.execute("SELECT COUNT(*) FROM release_batches").fetchone()[0] == 0
    world["clock"].advance(13 * 3600 + 3600)  # next check is due
    world["adapter"].grow(KEY, 3)
    assert sched.run_due() == 1
    batches = conn.execute("SELECT id, unit_count FROM release_batches WHERE track_id = ?", (tid,)).fetchall()
    assert [r["unit_count"] for r in batches] == [3]
    rows = conn.execute(
        "SELECT profile_id FROM notifications WHERE batch_id = ?", (batches[0]["id"],)
    ).fetchall()
    assert sorted(r["profile_id"] for r in rows) == sorted(world["profiles"])
    # nothing is due right after a check
    assert sched.run_due() == 0
    # a third check with no growth releases nothing
    world["clock"].advance(14 * 3600)
    assert sched.run_due() == 1
    assert conn.execute("SELECT COUNT(*) FROM release_batches").fetchone()[0] == 1
    w = watch_repo.get(conn, tid)
    assert w is not None and w.last_result == "ok"


def _baseline(world: dict[str, Any]) -> None:
    assert world["sched"].run_due() == 1  # first full check: sets the baseline
    assert world["conn"].execute("SELECT COUNT(*) FROM release_batches").fetchone()[0] == 0


def _check(world: dict[str, Any], hours: float) -> str | None:
    world["clock"].advance(int(hours * 3600))
    world["sched"].run_due()
    w = watch_repo.get(world["conn"], world["track"])
    assert w is not None
    return w.last_result


def _counts(world: dict[str, Any]) -> tuple[int, int, int]:
    c, tid = world["conn"], world["track"]
    return (
        c.execute("SELECT COUNT(*) FROM notifications").fetchone()[0],
        c.execute("SELECT COUNT(*) FROM release_batches").fetchone()[0],
        c.execute(
            "SELECT COUNT(*) FROM units WHERE track_id = ? AND missing_since IS NOT NULL", (tid,)
        ).fetchone()[0],
    )


def test_rekeyed_catalogue_is_held_then_absorbed_without_notifications(world: dict[str, Any]) -> None:
    _baseline(world)
    world["adapter"].rekey(KEY)
    assert _check(world, 14) == "suspicious"
    assert _counts(world) == (0, 0, 0)
    assert _check(world, 3) == "ok"  # after the 2 h suspicious re-check: the same loss again, confirmed
    conn, tid = world["conn"], world["track"]
    trust = catalog_trust.get_state(conn, tid)
    watch = watch_repo.get(conn, tid)
    assert watch is not None
    assert trust.state == "trusted" and trust.rebased_at is not None
    assert watch.baseline_at >= trust.rebased_at  # absorbed: re-baselined
    assert _counts(world) == (0, 0, 120)  # the old keys are missing now, and nothing was released
    assert _counts(world)[:2] == (0, 0)
    # the next growth after the rebase is a genuine release
    world["adapter"].grow(KEY, 2)
    _check(world, 14)
    assert _counts(world)[:2] == (2, 1)  # one batch, one notification per follower


def test_collapsing_catalogue_is_suspicious_and_never_marks_missing(world: dict[str, Any]) -> None:
    _baseline(world)
    world["adapter"].collapse(KEY, 3)
    assert _check(world, 14) == "suspicious"
    assert _counts(world) == (0, 0, 0)
    world["adapter"].restore(KEY)  # the source recovers: the old units are still there, nothing is released
    assert _check(world, 14) == "ok"
    assert _counts(world) == (0, 0, 0)


def test_partial_result_does_not_clear_a_collapse_hold(world: dict[str, Any]) -> None:
    _baseline(world)
    world["adapter"].collapse(KEY, 3)
    assert _check(world, 14) == "suspicious"
    # a stopped-early page that shares one key with the stored list must not clear the hold
    from oneshelf.sources.base import CatalogResult, UnitMeta

    conn, tid = world["conn"], world["track"]
    first = conn.execute(
        "SELECT source_key FROM units WHERE track_id = ? ORDER BY source_order LIMIT 1", (tid,)
    ).fetchone()["source_key"]
    page = CatalogResult(
        (UnitMeta(source_key=first, title="x", number="1", availability="available"),),
        complete=False,
        stopped_early=True,
    )
    from oneshelf.db.connection import transaction

    with transaction(conn):
        catalog_write.apply_catalog(conn, tid, page, fetched_at=clock.now_iso())
    assert catalog_trust.get_state(conn, tid).state == "suspicious"
    assert _counts(world) == (0, 0, 0)
