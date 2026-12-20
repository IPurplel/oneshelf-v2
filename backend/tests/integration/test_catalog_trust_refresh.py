"""INV-1 through E26/E27: a collapsing source keeps its chapters listed; a restore returns to trusted."""

from __future__ import annotations

import time
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.db.connection import connect
from oneshelf.library import catalog_read, catalog_trust
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories
from tests.fakes.release_source import GrowingFakeAdapter


@pytest.fixture
def fake() -> GrowingFakeAdapter:
    return GrowingFakeAdapter()


@pytest.fixture
def pclient(config: Config, fake: GrowingFakeAdapter) -> Iterator[TestClient]:
    app = create_app(config, registry=SimpleRegistry([fake]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        yield c


def _track(c: TestClient, config: Config) -> str:
    conn = connect(config.db_path)
    p = factories.make_profile(conn)
    c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
    conn.close()
    r = c.post("/api/works/resolve", json={"source_id": "fake", "source_key": "fake-long", "language": "ar"})
    assert r.status_code == 201
    return str(r.json()["track_id"])


def _refresh(c: TestClient, tid: str) -> dict[str, Any]:
    c.post(f"/api/tracks/{tid}/refresh")
    end = time.monotonic() + 15
    while True:
        body: dict[str, Any] = c.get(f"/api/tracks/{tid}/units").json()
        if not body["catalog"]["refreshing"] or time.monotonic() > end:
            return body
        time.sleep(0.05)


def _state(config: Config, tid: str) -> tuple[str, int]:
    conn = connect(config.db_path)
    try:
        st = catalog_trust.get_state(conn, tid)
        n = sum(1 for x in catalog_read.list_units(conn, tid) if x.missing_since is None)
        return st.state, n
    finally:
        conn.close()


def test_collapse_keeps_units_listed_and_restore_returns_to_trusted(
    pclient: TestClient, fake: GrowingFakeAdapter, config: Config
) -> None:
    tid = _track(pclient, config)
    first = _refresh(pclient, tid)
    assert len(first["units"]) == 120
    assert _state(config, tid) == ("trusted", 120)

    fake.collapse("fake-long", 3)
    held = _refresh(pclient, tid)
    assert len(held["units"]) == 120
    assert _state(config, tid) == ("suspicious", 120)

    fake.restore("fake-long")
    back = _refresh(pclient, tid)
    assert len(back["units"]) == 120
    assert _state(config, tid) == ("trusted", 120)
