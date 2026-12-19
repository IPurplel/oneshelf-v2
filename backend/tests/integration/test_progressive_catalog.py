"""Progressive catalogue (fake-long, catalog_latency_s 0.2): batches of 50/50/20, newest first."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.library import catalog_read
from oneshelf.sources.base import Priority
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry

AsProfile = Callable[..., str]


@pytest.fixture
def fake() -> FakeAdapter:
    return FakeAdapter(catalog_latency_s=0.2)


@pytest.fixture
def pclient(config: Config, fake: FakeAdapter) -> Any:
    app = create_app(config, registry=SimpleRegistry([fake]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        yield c


@pytest.fixture
def setup(pclient: TestClient, config: Config, as_profile_for: Any) -> str:
    return as_profile_for(pclient)


@pytest.fixture
def as_profile_for(config: Config) -> Callable[[TestClient], str]:
    from oneshelf.db.connection import connect
    from tests import factories

    def go(c: TestClient) -> str:
        conn = connect(config.db_path)
        p = factories.make_profile(conn)
        c.cookies.set("oneshelf_session", factories.make_session(conn, p.id))
        conn.close()
        r = c.post(
            "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-long", "language": "ar"}
        )
        assert r.status_code == 201
        return str(r.json()["track_id"])

    return go


def poll(c: TestClient, tid: str, timeout: float = 15.0) -> dict[str, Any]:
    end = time.monotonic() + timeout
    while True:
        body: dict[str, Any] = c.get(f"/api/tracks/{tid}/units").json()
        if not body["catalog"]["refreshing"] or time.monotonic() > end:
            return body
        time.sleep(0.05)


def test_first_batch_then_polling_to_completion(pclient: TestClient, fake: FakeAdapter, setup: str) -> None:
    first = pclient.get(f"/api/tracks/{setup}/units").json()
    assert first["catalog"]["refreshing"] is True
    assert len(first["units"]) == 50
    nums = [int(u["number"]) for u in first["units"]]
    assert nums == sorted(nums) == list(range(71, 121))  # reading order: oldest of the newest page first
    # a second E26 during the refresh joins it
    second = pclient.get(f"/api/tracks/{setup}/units").json()
    assert second["catalog"]["refreshing"] is True
    assert len([c for c in fake.calls if c[0] == "list_units"]) == 1
    assert fake.calls[0][3] == Priority.INTERACTIVE

    done = poll(pclient, setup)
    assert done["catalog"]["refreshing"] is False and done["catalog"]["complete"] is True
    assert len(done["units"]) == 120 and done["catalog"]["unit_count"] == 120
    assert [u["order"] for u in done["units"]] == [float(i) for i in range(120)]
    assert [int(u["number"]) for u in done["units"]] == list(range(1, 121))
    assert done["refresh_error"] is None


def test_failure_after_first_batch_keeps_units_incomplete(
    pclient: TestClient, fake: FakeAdapter, setup: str, config: Config
) -> None:
    from oneshelf.db.connection import connect

    fake.fail_catalog_after(1)
    pclient.get(f"/api/tracks/{setup}/units")
    done = poll(pclient, setup)
    assert len(done["units"]) == 50 and done["catalog"]["complete"] is False
    # fail_catalog_after(n) stops BEFORE batch n+1 (index n), so n=1 leaves one batch of 50; 100 needs n=2
    conn = connect(config.db_path)
    assert all(u.missing_since is None for u in catalog_read.list_units(conn, setup))
    conn.close()


def test_failure_after_two_batches_keeps_100_incomplete_no_missing(
    pclient: TestClient, fake: FakeAdapter, setup: str, config: Config
) -> None:
    from oneshelf.db.connection import connect

    fake.fail_catalog_after(2)
    pclient.get(f"/api/tracks/{setup}/units")
    done = poll(pclient, setup)
    assert len(done["units"]) == 100 and done["catalog"]["complete"] is False
    conn = connect(config.db_path)
    assert all(u.missing_since is None for u in catalog_read.list_units(conn, setup))
    # a later full listing: still no unit is lost or marked missing while incomplete
    fake.fail_catalog_after(None)
    pclient.post(f"/api/tracks/{setup}/refresh")
    final = poll(pclient, setup)
    assert len(final["units"]) == 120 and final["catalog"]["complete"] is True
    conn.close()


def test_incremental_refresh_stops_early_and_keeps_complete_flag(
    pclient: TestClient, fake: FakeAdapter, setup: str, config: Config
) -> None:
    pclient.get(f"/api/tracks/{setup}/units")
    poll(pclient, setup)
    before = len([c for c in fake.calls if c[0] == "list_units"])
    from oneshelf.db.connection import connect

    conn = connect(config.db_path)
    conn.execute("UPDATE tracks SET catalog_fetched_at = '2020-01-01T00:00:00.000Z' WHERE id = ?", (setup,))
    t0 = time.monotonic()
    pclient.get(f"/api/tracks/{setup}/units")
    done = poll(pclient, setup)
    assert len([c for c in fake.calls if c[0] == "list_units"]) == before + 1
    assert (
        time.monotonic() - t0 < 0.35
    )  # stopped after the first batch (no known-new chapter): no 0.4 s of batches
    assert done["catalog"]["complete"] is True and len(done["units"]) == 120
    assert [u["order"] for u in done["units"]] == [float(i) for i in range(120)]
    t = catalog_read.get_track(conn, setup)
    assert t is not None and t.catalog_complete
    conn.close()
