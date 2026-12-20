"""E19 with a changed `access` (review focus 3): tracks of the source go stale, caches are cleared, and the
next E26 flips the units to the new availability; the reader then refuses them without touching the source."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from oneshelf.app import create_app
from oneshelf.config import Config
from oneshelf.core import clock
from oneshelf.db.connection import transaction
from oneshelf.library import catalog_write
from oneshelf.profiles.models import ProfileRow
from oneshelf.sources.fake import FakeAdapter
from oneshelf.sources.registry_core import SimpleRegistry
from tests import factories

AsProfile = Callable[..., str]
PAGE_CALLS = ("page_descriptor", "fetch_page")


@pytest.fixture
def fake() -> FakeAdapter:
    return FakeAdapter(access_levels=True)


@pytest.fixture
def client(config: Config, fake: FakeAdapter) -> Iterator[TestClient]:
    app = create_app(config, registry=SimpleRegistry([fake]))
    with TestClient(app, base_url="http://127.0.0.1", client=("127.0.0.1", 50000)) as c:
        yield c


def page_calls(fake: FakeAdapter) -> int:
    return sum(1 for c in fake.calls if c[0] in PAGE_CALLS)


def list_units(c: TestClient, track_id: str) -> list[dict[str, Any]]:
    """E26 until the refresh it started has finished (the fake is a progressive source: the first answer is the
    stored list, the refresh runs behind it)."""
    end = time.monotonic() + 10
    while True:
        body = c.get(f"/api/tracks/{track_id}/units").json()
        if not body["catalog"]["refreshing"] or time.monotonic() > end:
            return list(body["units"])
        time.sleep(0.02)


def test_access_change_marks_tracks_stale_and_units_follow(
    client: TestClient,
    fake: FakeAdapter,
    conn: Any,
    owner: ProfileRow,
    member: ProfileRow,
    as_profile: AsProfile,
) -> None:
    as_profile(client, member)
    r = client.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-manga", "language": "en"}
    )
    track_id = r.json()["track_id"]
    before = client.get(f"/api/tracks/{track_id}/units").json()["units"]
    assert [u["availability"] for u in before].count("available") == 4
    readable = next(u for u in before if u["availability"] == "available")
    assert client.get(f"/api/reader/units/{readable['id']}/pages").status_code == 200
    assert client.get(f"/api/reader/units/{readable['id']}/pages/0").status_code == 200
    client.app.state.fetcher.wait_idle(10)  # type: ignore[attr-defined]

    as_profile(client, owner, pin_verified_at=clock.now_iso())
    patched = client.patch("/api/sources/fake", json={"settings": {"access": "catalog"}})
    assert patched.status_code == 200
    fetched = conn.execute("SELECT catalog_fetched_at FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]
    assert fetched is None  # marked stale

    as_profile(client, member)
    calls_before = page_calls(fake)
    after = list_units(client, track_id)  # E26 refreshes
    assert {u["availability"] for u in after} == {"external"}
    assert all(u["external_url"] for u in after)
    for path in ("pages", "pages/0"):
        r2 = client.get(f"/api/reader/units/{readable['id']}/{path}")
        assert r2.status_code == 409 and r2.json()["code"] == "UNIT_NOT_READABLE"
    assert page_calls(fake) == calls_before  # the source was asked for no page
    assert client.get(f"/api/reader/units/{readable['id']}").json()["kind"] == "external"


def test_raising_access_back_makes_units_readable_again(
    client: TestClient,
    fake: FakeAdapter,
    conn: Any,
    owner: ProfileRow,
    member: ProfileRow,
    as_profile: AsProfile,
) -> None:
    as_profile(client, member)
    track_id = client.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-manga", "language": "en"}
    ).json()["track_id"]
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    client.patch("/api/sources/fake", json={"settings": {"access": "link"}})
    as_profile(client, member)
    assert {u["availability"] for u in list_units(client, track_id)} == {"external"}
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    client.patch("/api/sources/fake", json={"settings": {"access": "read"}})
    as_profile(client, member)
    avail = [u["availability"] for u in list_units(client, track_id)]
    assert avail.count("available") == 4


def test_a_rejected_access_value_stales_nothing(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    track_id = client.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-manga", "language": "en"}
    ).json()["track_id"]
    client.get(f"/api/tracks/{track_id}/units")
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    r = client.patch("/api/sources/fake", json={"settings": {"access": "nonsense"}})
    assert r.status_code == 422
    assert conn.execute("SELECT catalog_fetched_at FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]


def test_a_patch_that_keeps_access_does_not_stale_tracks(
    client: TestClient, conn: Any, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    track_id = client.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-manga", "language": "en"}
    ).json()["track_id"]
    client.get(f"/api/tracks/{track_id}/units")
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    assert client.patch("/api/sources/fake", json={"settings": {"access": "read"}}).status_code == 200
    assert client.patch("/api/sources/fake", json={"enabled": True}).status_code == 200
    assert conn.execute("SELECT catalog_fetched_at FROM tracks WHERE id = ?", (track_id,)).fetchone()[0]


def test_the_search_and_latest_caches_are_cleared(
    client: TestClient, fake: FakeAdapter, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    as_profile(client, member)
    client.get("/api/sources/fake/search", params={"q": "fake"})
    client.get("/api/sources/fake/latest")
    n_search = len(fake.search_calls)
    n_latest = sum(1 for c in fake.calls if c[0] == "latest")
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    client.patch("/api/sources/fake", json={"settings": {"access": "catalog"}})
    as_profile(client, member)
    client.get("/api/sources/fake/search", params={"q": "fake"})
    client.get("/api/sources/fake/latest")
    assert len(fake.search_calls) == n_search + 1
    assert sum(1 for c in fake.calls if c[0] == "latest") == n_latest + 1


def test_mark_source_stale_touches_only_that_sources_tracks(conn: Any) -> None:
    factories.ensure_source(conn, "other")
    _, mine, _ = factories.seed_fake(conn, "fake-manga", "en")
    other_work = factories.make_work(conn, title="Other")
    other = factories.make_track(
        conn, other_work.id, source_id="other", source_key="o", language="en", title="O"
    )
    with transaction(conn):
        conn.execute("UPDATE tracks SET catalog_fetched_at = '2026-01-01T00:00:00.000Z'")
        n = catalog_write.mark_source_stale(conn, "fake")
    assert n == 1
    rows = {
        r["id"]: r["catalog_fetched_at"] for r in conn.execute("SELECT id, catalog_fetched_at FROM tracks")
    }
    assert rows[mine.id] is None and rows[other.id] == "2026-01-01T00:00:00.000Z"


def test_an_access_change_clears_the_readers_unit_memo(
    client: TestClient, fake: FakeAdapter, owner: ProfileRow, member: ProfileRow, as_profile: AsProfile
) -> None:
    """Phase-2 LATER 6: E19 clears ``fetcher.unit_memo`` itself, not only when the later refresh finishes."""
    as_profile(client, member)
    track_id = client.post(
        "/api/works/resolve", json={"source_id": "fake", "source_key": "fake-manga", "language": "en"}
    ).json()["track_id"]
    unit = next(u for u in list_units(client, track_id) if u["availability"] == "available")
    assert client.get(f"/api/reader/units/{unit['id']}").status_code == 200
    memo = client.app.state.fetcher.unit_memo  # type: ignore[attr-defined]
    assert memo._data, "the reader context was memoised"  # noqa: SLF001
    as_profile(client, owner, pin_verified_at=clock.now_iso())
    assert client.patch("/api/sources/fake", json={"settings": {"access": "catalog"}}).status_code == 200
    assert not memo._data  # noqa: SLF001
