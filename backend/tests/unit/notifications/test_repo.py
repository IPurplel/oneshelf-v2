from __future__ import annotations

import sqlite3

from oneshelf.core import clock
from oneshelf.core.ids import new_id
from oneshelf.notifications import notifications_repo as repo
from tests import factories
from tests.unit.notifications.conftest import make_scene

NO_HIDDEN: frozenset[str] = frozenset()


def add(db: sqlite3.Connection, profile_id: str, scene, at: str, key: str | None = None) -> str:  # type: ignore[no-untyped-def]
    nid = new_id()
    ok = repo.insert(
        db,
        profile_id,
        id=nid,
        dedupe_key=key or f"release:{nid}",
        work_id=scene.work_id,
        track_id=scene.track_id,
        batch_id=None,
        unit_ids=scene.unit_ids[:1],
        unit_count=1,
        created_at=at,
    )
    assert ok
    return nid


def test_insert_dedupes(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db)
    add(db, p.id, sc, "2026-03-01T00:00:00.000Z", key="release:b1")
    nid = new_id()
    assert not repo.insert(
        db, p.id, id=nid, dedupe_key="release:b1", work_id=sc.work_id, track_id=sc.track_id,
        batch_id=None, unit_ids=[], unit_count=1, created_at="2026-03-02T00:00:00.000Z",
    )  # fmt: skip


def test_keyset_paging_is_stable_with_equal_timestamps(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db)
    ids = [add(db, p.id, sc, "2026-03-01T00:00:00.000Z") for _ in range(5)]
    seen: list[str] = []
    before = None
    while True:
        rows = repo.page(db, p.id, before=before, limit=2, allowed=None, hidden=NO_HIDDEN)
        seen += [r.id for r in rows[:2]]
        if len(rows) <= 2:
            break
        before = (rows[1].created_at, rows[1].id)
    assert sorted(seen) == sorted(ids) and len(set(seen)) == 5
    assert seen == sorted(ids, reverse=True)  # same timestamp: id descending


def test_profile_scoping(db: sqlite3.Connection) -> None:
    a, b = factories.make_profile(db), factories.make_profile(db)
    sc = make_scene(db)
    nid = add(db, a.id, sc, "2026-03-01T00:00:00.000Z")
    assert repo.page(db, b.id, before=None, limit=10, allowed=None, hidden=NO_HIDDEN) == []
    assert repo.mark_read_ids(db, b.id, [nid], now="2026-03-02T00:00:00.000Z") == 0
    assert repo.mark_read_work(db, b.id, sc.work_id, now="x") == 0
    assert repo.mark_read_all(db, b.id, now="x") == 0
    assert repo.unread_count(db, b.id, allowed=None, hidden=NO_HIDDEN) == 0
    assert repo.unread_count(db, a.id, allowed=None, hidden=NO_HIDDEN) == 1


def test_mark_read_variants_and_unread_by_work(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    s1, s2 = make_scene(db), make_scene(db)
    n1 = add(db, p.id, s1, "2026-03-01T00:00:00.000Z")
    add(db, p.id, s1, "2026-03-02T00:00:00.000Z")
    add(db, p.id, s2, "2026-03-03T00:00:00.000Z")
    assert repo.unread_by_work(db, p.id, allowed=None, hidden=NO_HIDDEN) == {s1.work_id: 2, s2.work_id: 1}
    assert repo.mark_read_ids(db, p.id, [n1], now="2026-03-04T00:00:00.000Z") == 1
    assert repo.mark_read_ids(db, p.id, [n1], now="2026-03-04T00:00:00.000Z") == 0  # already read
    assert repo.mark_read_work(db, p.id, s1.work_id, now="2026-03-04T00:00:00.000Z") == 1
    assert repo.unread_count(db, p.id, allowed=None, hidden=NO_HIDDEN) == 1
    assert repo.mark_read_all(db, p.id, now="2026-03-04T00:00:00.000Z") == 1
    assert repo.unread_by_work(db, p.id, allowed=None, hidden=NO_HIDDEN) == {}


def test_prune_keeps_500_and_90_days(db: sqlite3.Connection) -> None:
    p, other = factories.make_profile(db), factories.make_profile(db)
    sc = make_scene(db)
    now = "2026-06-01T00:00:00.000Z"
    old = "2026-01-01T00:00:00.000Z"  # > 90 days before now
    add(db, p.id, sc, old)
    add(db, other.id, sc, old)
    base = clock.from_iso("2026-05-01T00:00:00.000Z")
    from datetime import timedelta

    for i in range(502):
        add(db, p.id, sc, clock.to_iso(base + timedelta(seconds=i)))
    removed = repo.prune(db, p.id, now=now)
    assert removed == 3  # 1 too old + 2 beyond the newest 500
    assert db.execute("SELECT count(*) FROM notifications WHERE profile_id = ?", (p.id,)).fetchone()[0] == 500
    assert (
        db.execute("SELECT count(*) FROM notifications WHERE profile_id = ?", (other.id,)).fetchone()[0] == 1
    )


def test_unit_previews_in_reading_order_and_empty(db: sqlite3.Connection) -> None:
    w = factories.make_work(db)
    t = factories.make_track(db, w.id)
    us = factories.make_units(db, t.id, 3)
    got = repo.unit_previews(db, [us[2].id, us[0].id])
    assert [g[0] for g in got] == [us[0].id, us[2].id]
    assert repo.unit_previews(db, []) == []
