from __future__ import annotations

import json
import sqlite3

from oneshelf.events.types import Event
from oneshelf.notifications import notifications_repo
from oneshelf.notifications.service import fan_out, notify_release, prune
from tests import factories
from tests.fakes.follows import RecordingPublisher
from tests.unit.notifications.conftest import follow, make_scene, release, set_first_seen

T0 = "2026-03-01T10:00:00.000Z"
T1 = "2026-03-02T10:00:00.000Z"
T2 = "2026-03-03T10:00:00.000Z"


def rows(db: sqlite3.Connection, profile_id: str) -> list[sqlite3.Row]:
    return db.execute("SELECT * FROM notifications WHERE profile_id = ?", (profile_id,)).fetchall()


def test_one_notification_per_profile_per_batch(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db, n=2)
    follow(db, p.id, sc, at=T0)
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)
    pub = RecordingPublisher()
    out1 = notify_release(db, batch, publisher=pub)
    out2 = notify_release(db, batch, publisher=pub)
    assert len(rows(db, p.id)) == 1
    assert rows(db, p.id)[0]["dedupe_key"] == f"release:{batch.id}"
    assert [r.profile_id for r in out1] == [p.id] == [r.profile_id for r in out2]
    assert out1[0].unit_ids == tuple(sc.unit_ids)


def test_units_before_follow_are_not_notified(db: sqlite3.Connection) -> None:
    early, late = factories.make_profile(db), factories.make_profile(db)
    sc = make_scene(db, n=3)
    follow(db, early.id, sc, at=T0)
    set_first_seen(db, sc.unit_ids[:1], T0)  # seen before `late` followed
    set_first_seen(db, sc.unit_ids[1:], T2)
    follow(db, late.id, sc, at=T1)
    batch = release(db, sc, sc.unit_ids, at=T2)
    out = {r.profile_id: r for r in notify_release(db, batch, publisher=RecordingPublisher())}
    assert out[late.id].unit_ids == tuple(sc.unit_ids[1:])
    assert out[early.id].unit_ids == tuple(sc.unit_ids[1:])  # first_seen_at == follow time is not "after"
    n = rows(db, late.id)[0]
    assert json.loads(n["unit_ids_json"]) == sc.unit_ids[1:] and n["unit_count"] == 2


def test_follower_with_no_units_after_follow_gets_nothing(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db, n=2)
    set_first_seen(db, sc.unit_ids, T0)
    follow(db, p.id, sc, at=T1)
    batch = release(db, sc, sc.unit_ids, at=T2)
    assert notify_release(db, batch, publisher=RecordingPublisher()) == []
    assert rows(db, p.id) == []


def test_notify_false_gets_no_notification_but_is_returned(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db, n=1)
    follow(db, p.id, sc, at=T0, notify=False, download_new=True)
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)
    pub = RecordingPublisher()
    out = notify_release(db, batch, publisher=pub)
    assert rows(db, p.id) == [] and pub.events == []
    assert len(out) == 1 and out[0].download_new is True and out[0].work_id == sc.work_id


def test_filtered_profile_gets_nothing(db: sqlite3.Connection) -> None:
    strict, hidden_src, ok = (factories.make_profile(db) for _ in range(3))
    sc = make_scene(db, n=1, rating="erotica", source="mangadex")
    for p in (strict, hidden_src, ok):
        follow(db, p.id, sc, at=T0)
    now = T1
    db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (strict.id, "content_filter", json.dumps({"mangadex": ["safe"]}), now),
    )
    db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (hidden_src.id, "hidden_sources", json.dumps({"source_ids": ["mangadex"]}), now),
    )
    db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (ok.id, "content_filter", json.dumps({"mangadex": ["safe", "erotica"]}), now),
    )
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)
    out = notify_release(db, batch, publisher=RecordingPublisher())
    assert [r.profile_id for r in out] == [ok.id]
    assert rows(db, strict.id) == [] and rows(db, hidden_src.id) == [] and len(rows(db, ok.id)) == 1


def test_never_touches_reading_state(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db, n=2)
    follow(db, p.id, sc, at=T0)
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)

    def snap() -> list[int]:
        return [
            db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608
            for t in ("reading_state", "shelf_entries")
        ]

    before = snap()
    notify_release(db, batch, publisher=RecordingPublisher())
    assert snap() == before


def test_events_published_after_commit(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db, n=1)
    follow(db, p.id, sc, at=T0)
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)
    seen: list[tuple[bool, int]] = []

    class Probe:
        def publish(self, profile_id: str, event: Event) -> None:
            seen.append((db.in_transaction, len(rows(db, profile_id))))
            assert event.type == "notification" and event.data["unread"] == 1
            assert event.data["work_id"] == sc.work_id

        def close(self) -> None:
            return None

    notify_release(db, batch, publisher=Probe())
    assert seen == [(False, 1)]


def test_fan_out_skips_a_follower_whose_track_source_is_hidden(db: sqlite3.Connection) -> None:
    hides, plain = factories.make_profile(db), factories.make_profile(db)
    sc = make_scene(db, n=1, source="mangadex")
    factories.make_track(db, sc.work_id, source_id="fake")  # the work stays visible through its other track
    for p in (hides, plain):
        follow(db, p.id, sc, at=T0)
    db.execute(
        "INSERT INTO profile_settings(profile_id, key, value_json, updated_at) VALUES (?,?,?,?)",
        (hides.id, "hidden_sources", json.dumps({"source_ids": ["mangadex"]}), T1),
    )
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)
    out = notify_release(db, batch, publisher=RecordingPublisher())
    assert [r.profile_id for r in out] == [plain.id]
    assert rows(db, hides.id) == [] and len(rows(db, plain.id)) == 1


def test_fan_out_does_not_commit(db: sqlite3.Connection) -> None:
    p = factories.make_profile(db)
    sc = make_scene(db, n=1)
    follow(db, p.id, sc, at=T0)
    set_first_seen(db, sc.unit_ids, T1)
    batch = release(db, sc, sc.unit_ids, at=T1)
    db.execute("BEGIN IMMEDIATE")
    out = fan_out(db, batch)
    assert len(out.notified) == 1 and db.in_transaction  # the caller's transaction owns the commit
    db.execute("ROLLBACK")
    assert rows(db, p.id) == []


def test_prune_removes_old_notifications_of_every_profile(db: sqlite3.Connection) -> None:
    a, b = factories.make_profile(db), factories.make_profile(db)
    sc = make_scene(db, n=1)
    for p, key, at in ((a, "old", T0), (b, "old", T0), (b, "new", "2026-06-10T10:00:00.000Z")):
        notifications_repo.insert(
            db, p.id, id=f"{p.id}-{key}", dedupe_key=key, work_id=sc.work_id, track_id=sc.track_id,
            batch_id=None, unit_ids=[], unit_count=1, created_at=at,
        )  # fmt: skip
    prune(db, "2026-06-15T10:00:00.000Z")
    assert rows(db, a.id) == []
    assert [r["dedupe_key"] for r in rows(db, b.id)] == ["new"]
