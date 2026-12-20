"""Follow checks end to end on a real database (P4-4): follow -> grow 3 -> run_due -> one batch, one
notification per follower. Uses P4-3's ``detect`` and P4-5's ``notify_release`` once they exist; until then the
same behaviour is provided by small stand-ins so this file proves the checker/scheduler wiring either way."""

from __future__ import annotations

import random
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.db.migrate import migrate
from oneshelf.events.types import Event
from oneshelf.follows import follows_repo, watch_repo
from oneshelf.follows.checker import FollowChecker
from oneshelf.follows.scheduler import FollowScheduler
from oneshelf.follows.types import DetectResult, ProfileRelease, ReleaseBatch
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.follows import FakeClock, RecordingPublisher, RecordingReleaseSink
from tests.fakes.release_source import GrowingFakeAdapter

KEY = "fake-long"


def _stand_in_detect() -> Callable[..., Any]:
    known: set[str] = set()

    def detect(conn: Any, track_id: str, *, now_iso: str) -> DetectResult:
        ids = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM units WHERE track_id = ? ORDER BY source_order", (track_id,)
            )
        ]
        w = watch_repo.get(conn, track_id)
        assert w is not None
        if w.baseline_at is None:
            watch_repo.set_baseline(conn, track_id, now_iso, now=now_iso)
            known.update(ids)
            return DetectResult(track_id, "baseline")
        batch = watch_repo.insert_batch(
            conn, track_id, [u for u in ids if u not in known], detected_at=now_iso
        )
        return DetectResult(track_id, "new", batch) if batch else DetectResult(track_id, "none")

    return detect


def _stand_in_notify(conn: Any, batch: ReleaseBatch, *, publisher: Any) -> list[ProfileRelease]:
    from oneshelf.db.connection import transaction

    out: list[ProfileRelease] = []
    with transaction(conn):
        for f in follows_repo.active_followers(conn, batch.track_id):
            conn.execute(
                "INSERT INTO notifications(profile_id, id, kind, dedupe_key, work_id, track_id, batch_id,"
                " unit_ids_json, unit_count, created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (
                    f.profile_id,
                    f"n-{f.profile_id[:6]}",
                    "release",
                    f"release:{batch.id}",
                    f.work_id,
                    f.track_id,
                    batch.id,
                    "[]",
                    len(batch.unit_ids),
                    clock.now_iso(),
                ),
            )
            out.append(ProfileRelease(f.profile_id, f.track_id, f.work_id, batch.unit_ids, f.download_new))
    for r in out:
        publisher.publish(r.profile_id, Event("notification", {}))
    return out


def _impl() -> tuple[Callable[..., Any], Callable[..., Any]]:
    from oneshelf.follows.detect import detect
    from oneshelf.notifications.service import notify_release

    try:
        detect(None, "x", now_iso="")
    except NotImplementedError:
        return _stand_in_detect(), _stand_in_notify
    except Exception:  # noqa: BLE001, S110  (the real one ran and rejected the dummy input)
        pass
    return detect, notify_release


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
    detect, notify = _impl()
    pub = RecordingPublisher()
    checker = FollowChecker(
        path,
        SimpleRegistry([adapter]),
        publisher=pub,
        sink=RecordingReleaseSink(),
        notify=notify,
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
