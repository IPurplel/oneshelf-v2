"""Phase-1 LATER 10: CatalogService.close() stops its refresh threads (called from the lifespan shutdown)."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.library import catalog_read
from oneshelf.library.catalog import CatalogService
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories


def test_close_stops_a_running_refresh_before_the_next_batch(config: Config) -> None:
    fake = FakeAdapter()
    fake.catalog_latency_s = 0.4  # between batches
    app = create_app(config, registry=SimpleRegistry([fake]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        track = c.post(
            "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-long", "language": "ar"}
        ).json()["track_id"]
        c.get(f"/api/tracks/{track}/units")  # starts the refresh, returns after the first batch
        svc: CatalogService = app.state.catalog_service
        assert svc.is_refreshing(track)
        svc.close()
        deadline = time.monotonic() + 3
        while svc.is_refreshing(track) and time.monotonic() < deadline:
            time.sleep(0.02)
        assert not svc.is_refreshing(track)
        assert all(not t.is_alive() for t in svc._workers)  # noqa: SLF001
        conn = connect(config.db_path)
        assert len(catalog_read.list_units(conn, track)) < 120  # it stopped after the batch in flight
        conn.close()


def test_units_never_reports_incomplete_and_not_refreshing(
    config: Config, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Root cause of the "progressive catalog" flake: ``units()`` read the stored rows/status first and asked
    ``is_refreshing`` afterwards. If the refresh finished in between, the answer was ``complete=False,
    refreshing=False`` -- a state that never exists -- and a client polling on ``refreshing`` stopped on stale
    data. ``refreshing`` must be sampled before the database is read (a refresh commits before it deregisters)."""
    fake = FakeAdapter()
    fake.catalog_latency_s = 0.2
    app = create_app(config, registry=SimpleRegistry([fake]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        track = c.post(
            "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-long", "language": "ar"}
        ).json()["track_id"]
        svc: CatalogService = app.state.catalog_service
        real_list = catalog_read.list_units
        hit = {"n": 0}

        def list_then_let_the_refresh_finish(conn_: object, track_id: str) -> list[object]:
            rows = real_list(conn_, track_id)  # type: ignore[arg-type]
            if not threading.current_thread().name.startswith("catalog-") and not hit["n"]:
                hit["n"] += 1
                deadline = time.monotonic() + 10
                while svc.is_refreshing(track) and time.monotonic() < deadline:
                    time.sleep(0.01)  # the refresh completes between the read and the status
            return rows  # type: ignore[return-value]

        monkeypatch.setattr(catalog_read, "list_units", list_then_let_the_refresh_finish)
        out = svc.units(conn, p.id, track)
        assert hit["n"] == 1 and not svc.is_refreshing(track)
        assert out.catalog.refreshing or out.catalog.complete
        conn.close()


def test_close_with_4_stuck_workers_returns_within_one_shared_deadline(config: Config) -> None:
    """Phase-2 LATER 11: ``close`` joins against one deadline, not 2 s per worker."""
    stuck = threading.Event()
    caches = SimpleNamespace(covers=None)
    svc = CatalogService(SimpleRegistry([FakeAdapter()]), caches=caches, db_path=config.db_path)  # type: ignore[arg-type]
    workers = [threading.Thread(target=stuck.wait, daemon=True) for _ in range(4)]
    for w in workers:
        w.start()
    svc._workers.extend(workers)  # noqa: SLF001
    started = time.monotonic()
    svc.close()
    elapsed = time.monotonic() - started
    stuck.set()
    assert elapsed <= 2.2, elapsed
