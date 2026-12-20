"""Phase-4 exit (docs/plan/phase-4.md §8, ROADMAP phase 4) on the real app: HTTP for every profile action, the
app's own FollowScheduler driven by ``run_due``/``sweep`` and a FakeClock, a GrowingFakeAdapter as the source, and
phase 3's download queue behind the release sink."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import connect
from oneshelf.library import catalog_local
from oneshelf.library.catalog_local import LocalMeta
from oneshelf.profiles.models import ProfileRow
from oneshelf.settings import defaults
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.follows import FakeClock
from tests.fakes.release_source import GrowingFakeAdapter

KEY = "fake-long"  # 120 chapters in the FakeAdapter


@pytest.fixture
def adapter() -> GrowingFakeAdapter:
    return GrowingFakeAdapter()


@pytest.fixture
def app(config: Config, adapter: GrowingFakeAdapter) -> FastAPI:
    return create_app(config, registry=SimpleRegistry([adapter]))


@pytest.fixture
def fake_clock(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    return FakeClock(clock.now()).install(monkeypatch)  # sessions were created at the real "now"


@pytest.fixture
def world(conn: Any, fake_clock: FakeClock) -> Iterator[dict[str, Any]]:
    work = factories.make_work(conn, title="Exit Work")
    track = factories.make_track(conn, work.id, source_key=KEY, language="ar")  # no stored catalogue yet
    a, b, c = (factories.make_profile(conn, name=n) for n in ("Reader A", "Reader B", "Reader C"))
    yield {"work": work.id, "track": track.id, "a": a, "b": b, "c": c}


def _as(client: TestClient, as_profile: Callable[..., str], p: ProfileRow) -> TestClient:
    as_profile(client, p)
    return client


def _run(app: FastAPI, fake_clock: FakeClock, hours: float) -> int:
    fake_clock.advance(hours * 3600)
    n: int = app.state.follow_scheduler.run_due()
    return n


def _baseline(app: FastAPI, fake_clock: FakeClock) -> None:
    # E62 schedules the first (full) check FOLLOW_FIRST_CHECK_DELAY_S after a follow without a usable baseline
    assert _run(app, fake_clock, (defaults.FOLLOW_FIRST_CHECK_DELAY_S + 1) / 3600) == 1


def _check_state(client: TestClient, track_id: str) -> str:
    items = client.get("/api/follows").json()["items"]
    return next(i["check_state"] for i in items if i["track_id"] == track_id)


def test_adding_chapters_notifies_each_follower_exactly_once(
    app: FastAPI,
    client: TestClient,
    as_profile: Callable[..., str],
    fake_clock: FakeClock,
    adapter: GrowingFakeAdapter,
    world: dict[str, Any],
) -> None:
    tid, wid = world["track"], world["work"]
    for p in (world["a"], world["b"]):  # the third profile does not follow
        assert _as(client, as_profile, p).put(f"/api/follows/{tid}", json={}).status_code == 200
    _baseline(app, fake_clock)
    adapter.grow(KEY, 3)
    assert _run(app, fake_clock, 14) == 1
    assert _run(app, fake_clock, 14) == 1  # a second check finds nothing new
    for p in (world["a"], world["b"]):
        c = _as(client, as_profile, p)
        page = c.get("/api/notifications").json()
        assert [(n["work_id"], n["unit_count"]) for n in page["items"]] == [(wid, 3)]
        assert page["unread"] == 1
        assert [u["number"] for u in page["items"][0]["units"]] == ["121", "122", "123"]
        assert c.get("/api/follows/summary").json() == {
            "unread": 1,
            "works": [{"work_id": wid, "new_units": 3}],
        }
    c = _as(client, as_profile, world["c"])
    assert c.get("/api/notifications").json()["items"] == []
    assert c.get("/api/follows/summary").json() == {"unread": 0, "works": []}


def test_collapsing_catalogue_is_suspicious_and_silent(
    app: FastAPI,
    client: TestClient,
    conn: Any,
    as_profile: Callable[..., str],
    fake_clock: FakeClock,
    adapter: GrowingFakeAdapter,
    world: dict[str, Any],
) -> None:
    tid = world["track"]
    c = _as(client, as_profile, world["a"])
    assert c.put(f"/api/follows/{tid}", json={}).status_code == 200
    _baseline(app, fake_clock)
    listed = "SELECT COUNT(*) FROM units WHERE track_id = ? AND missing_since IS NULL"
    assert conn.execute(listed, (tid,)).fetchone()[0] == 120
    adapter.collapse(KEY, keep=3)  # an outage answers 3 of 120 chapters (INV-1)
    _run(app, fake_clock, 14)
    assert _check_state(c, tid) == "suspicious"
    assert c.get("/api/notifications").json()["items"] == []
    assert conn.execute(listed, (tid,)).fetchone()[0] == 120  # nothing marked missing
    adapter.restore(KEY)
    _run(app, fake_clock, defaults.FOLLOW_SUSPICIOUS_RECHECK_S / 3600 + 0.1)
    assert _check_state(c, tid) == "ok"
    assert c.get("/api/notifications").json()["items"] == []  # the "returning" chapters are not new
    assert conn.execute("SELECT COUNT(*) FROM release_batches").fetchone()[0] == 0
    assert conn.execute(listed, (tid,)).fetchone()[0] == 120


def test_unfollow_undo_restores_the_follow(
    app: FastAPI,
    client: TestClient,
    conn: Any,
    as_profile: Callable[..., str],
    fake_clock: FakeClock,
    world: dict[str, Any],
) -> None:
    tid = world["track"]
    c = _as(client, as_profile, world["a"])
    created = c.put(f"/api/follows/{tid}", json={}).json()["created_at"]
    removed = c.delete(f"/api/follows/{tid}")
    assert removed.status_code == 200 and removed.json()["undo_until"]
    assert c.get("/api/follows").json()["items"] == []
    fake_clock.advance(defaults.FOLLOW_UNDO_WINDOW_S - 60)
    restored = c.post(f"/api/follows/{tid}/restore")
    assert restored.status_code == 200 and restored.json()["created_at"] == created
    assert [i["track_id"] for i in c.get("/api/follows").json()["items"]] == [tid]
    # after the window: Undo is gone (404) and the sweep purges the row
    assert c.delete(f"/api/follows/{tid}").status_code == 200
    fake_clock.advance(defaults.FOLLOW_UNDO_WINDOW_S + 1)
    assert c.post(f"/api/follows/{tid}/restore").status_code == 404
    app.state.follow_scheduler.sweep()
    assert conn.execute("SELECT COUNT(*) FROM follows WHERE track_id = ?", (tid,)).fetchone()[0] == 0


def test_download_new_queues_jobs_only_when_opted_in(
    app: FastAPI,
    client: TestClient,
    conn: Any,
    as_profile: Callable[..., str],
    fake_clock: FakeClock,
    adapter: GrowingFakeAdapter,
    world: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = app.state.download_engine
    engine.pause()  # the queue is what is under test, not the transfer
    wakes: list[int] = []
    monkeypatch.setattr(engine, "wake", lambda: wakes.append(1))
    tid, a, b = world["track"], world["a"], world["b"]
    on = _as(client, as_profile, a).put(f"/api/follows/{tid}", json={"download_new": True})
    assert on.status_code == 200 and on.json()["download_new"] is True  # explicit opt-in (INV-9)
    off = _as(client, as_profile, b).put(f"/api/follows/{tid}", json={})
    assert off.status_code == 200 and off.json()["download_new"] is False  # default off
    _baseline(app, fake_clock)
    assert conn.execute("SELECT COUNT(*) FROM file_jobs").fetchone()[0] == 0  # the baseline releases nothing
    new_keys = adapter.grow(KEY, 2)
    assert _run(app, fake_clock, 14) == 1
    jobs = conn.execute(
        "SELECT u.source_key, j.requested_by FROM file_jobs j JOIN units u ON u.id = j.unit_id"
        " WHERE j.kind = 'download' ORDER BY u.source_key"
    ).fetchall()
    assert [(r["source_key"], r["requested_by"]) for r in jobs] == [(k, a.id) for k in sorted(new_keys)]
    assert wakes == [1]
    # both profiles were still notified; only the opt-in downloads
    for p in (a, b):
        assert _as(client, as_profile, p).get("/api/follows/summary").json()["unread"] == 1


def test_a_local_work_is_not_followable_and_deletes_cleanly(
    app: FastAPI, client: TestClient, conn: Any, as_profile: Callable[..., str], world: dict[str, Any]
) -> None:
    """Backend review L12: phase 3 deletes local works; the phase-4 tables must never block that (foreign_keys=1)."""
    meta = LocalMeta("Scan", None, "ar", "manga", "rtl", None, "1", None, "chapter", 3)
    conn.execute("BEGIN")
    _, track_id, unit_id = catalog_local.create_local_unit(conn, meta, None)
    conn.execute("COMMIT")
    c = _as(client, as_profile, world["a"])
    assert c.put(f"/api/follows/{track_id}", json={}).status_code == 409  # O-22: local is not followable
    app.state.follow_scheduler.sweep()
    fk = connect(app.state.config.db_path)
    try:
        assert fk.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert catalog_local.prune_after_file_delete(fk, unit_id) is not None
        assert fk.execute("SELECT COUNT(*) FROM tracks WHERE id = ?", (track_id,)).fetchone()[0] == 0
    finally:
        fk.close()
