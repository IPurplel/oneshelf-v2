"""Phase-1 LATER 10: CatalogService.close() stops its refresh threads (called from the lifespan shutdown)."""

from __future__ import annotations

import time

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
